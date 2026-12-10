"""Model-audit rows of the shared decode audit table (PAID-H2, DD-096; an internal memo as
changed by its review, changes C2, C3, C6, C14).

While the owner's standing note of 2026-12-01 05:16 NZ is in force (through 2026-12-11), the pending decode strings of
the pilot runs and of the layer-3 runs that follow are marked by a blind two-model audit (`scripts/pilot_audit.py`).
Those rows enter `oracle_cls/decode_map_d2.tsv` with an auditor that starts with `model-audit:` and ends with
"(owner step not done)". This module holds what the other tools need to know about such rows:

- which strings of a table carry a model-audit row (`model_audit_strings`);
- the strict copy of a table, in which every model-audit row has label `unparsed` and note "model mark counted as
  unparsed" (C3: no row is dropped, so no string becomes pending; H2(a) is met for it and its rows are misses under
  `acc_all` and parse failures under H2(b));
- the decoder sha of a table given by path or bytes (the same formula as `oracle_cls.decode.decoder_sha256`);
- the decode basis of a set of decoded rows (C14: column `decode_basis`, value "model-audited (owner step not done)"
  or "owner audit"; a strict re-score says "model marks counted as unparsed");
- the layer-2 guard (C2): a model-audit row never decodes a layer-2 answer (`layer2_guard`, called from the one line
  `scripts/layer2_run.py` `sample_rows` returns through);
- the two-table rule for a statement word (C3, protocol §9 H2(a) item 9): `two_table_statement`.

Nothing here reads a run's answers by itself, computes an accuracy or prints a string or a count.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import inspect
import io
from pathlib import Path

from . import decode as DEC

MODEL_AUDIT_PREFIX = "model-audit:"
OWNER_STEP_NOT_DONE = "(owner step not done)"
STRICT_NOTE = "model mark counted as unparsed"
TABLE_COLUMNS = ("normalised", "label", "auditor", "date", "note")
SUPERSEDED_COLUMNS = TABLE_COLUMNS + ("superseded_on", "superseded_by")
# C6: model-audit rows are written only while the owner's standing note of 2026-12-01 05:16 NZ is in force
MODEL_AUDIT_LAST_DAY = dt.date(2026, 12, 11)

DECODE_BASIS_COLUMN = "decode_basis"
BASIS_MODEL = "model-audited (owner step not done)"
BASIS_OWNER = "owner audit"
BASIS_STRICT = "model marks counted as unparsed"
INCONCLUSIVE = "inconclusive (decode basis)"
GATE_WORDING = "H2 passed (model-audited decode; owner step not done)"
STRICT_GATE_NOT_PASSED = "strict decoding, gate not passed"
LAYER2_REFUSAL = "a model-audit row would decode a layer-2 answer: refused (the layer-2 auditor is the owner)"


def label_for(auditor_ids: list[str]) -> str:
    """The auditor field of a model-audit row: `model-audit:<id1>+<id2> (owner step not done)` (memo Q1 item 4)."""
    return f"{MODEL_AUDIT_PREFIX}{'+'.join(auditor_ids)} {OWNER_STEP_NOT_DONE}"


def t5_label(auditor_ids_text: str) -> str:
    """Text T5: the first line of every table or section that uses a model row."""
    return (f"Decode basis: model-audited (two-model blind audit, `{MODEL_AUDIT_PREFIX}{auditor_ids_text}`; owner step "
            "not done). The same figures with the model marks counted as unparsed are given beside them.")


def is_model_row(auditor: str | None) -> bool:
    return (auditor or "").startswith(MODEL_AUDIT_PREFIX)


def read_table(path: str | Path) -> tuple[str, list[str], list[dict]]:
    """(header line, the data lines as written, one dict per data line) of an audit table; ([], []) when absent."""
    p = Path(path)
    if not p.exists():
        return "\t".join(TABLE_COLUMNS), [], []
    text = p.read_text(encoding="utf-8")
    lines = [x for x in text.split("\n") if x != ""]
    if not lines or lines[0] != "\t".join(TABLE_COLUMNS):
        raise ValueError(f"{p}: header is not {TABLE_COLUMNS}")
    rows = list(csv.DictReader(io.StringIO("\n".join(lines) + "\n"), delimiter="\t"))
    return lines[0], lines[1:], rows


def model_audit_strings(path: str | Path) -> set[str]:
    """Every normalised string of the table whose row's auditor starts with `model-audit:`."""
    return {r["normalised"] for r in read_table(path)[2] if is_model_row(r.get("auditor"))}


def strict_table_bytes(path: str | Path) -> bytes:
    """C3: a copy of the table in which every model-audit row has label `unparsed` and note STRICT_NOTE; every other
    line (header and owner rows) is byte-identical; no row is dropped."""
    header, lines, rows = read_table(path)
    out = [header]
    for line, r in zip(lines, rows):
        if is_model_row(r.get("auditor")):
            f = line.split("\t")
            f[1], f[4] = "unparsed", STRICT_NOTE
            line = "\t".join(f)
        out.append(line)
    return ("\n".join(out) + "\n").encode("utf-8")


def decoder_sha_for_bytes(table_bytes: bytes) -> str:
    """oracle_cls.decode.decoder_sha256() for a table given by its bytes (same formula: decoder source, NUL, table)."""
    return hashlib.sha256(inspect.getsource(DEC).encode() + b"\x00" + table_bytes).hexdigest()


def decoder_sha_for(table: str | Path) -> str:
    """decoder_sha256() for a table given by path (the repository's table gives exactly decoder_sha256())."""
    p = Path(table)
    if p.resolve() == DEC.MAP_PATH.resolve():
        return DEC.decoder_sha256()
    return decoder_sha_for_bytes(p.read_bytes() if p.exists() else b"")


def _normalised(r: dict) -> str:
    if r.get("normalised") is not None:
        return r["normalised"] or ""
    return DEC.normalise((r.get("answer") or "").replace("\\t", "\t").replace("\\n", "\n"))[0]


def rows_use_model_audit(rows: list[dict], strings: set[str]) -> bool:
    """True if any row was decoded by rule `map` through one of `strings` (the model-audit strings of its table)."""
    return bool(strings) and any(r.get("decode_rule") == "map" and _normalised(r) in strings for r in rows)


def decode_basis(rows: list[dict], table: str | Path, strict: bool = False) -> str:
    """C14: the value of the `decode_basis` column for figures computed from `rows` decoded under `table`."""
    if not rows_use_model_audit(rows, model_audit_strings(table)):
        return BASIS_OWNER
    return BASIS_STRICT if strict else BASIS_MODEL


def layer2_guard(rows: list[dict], map_path: str | Path, refusal):
    """C2: called on the rows `scripts/layer2_run.py` `sample_rows` is about to return. If any layer-2 answer is
    decoded by rule `map` through a model-audit row, raise `refusal()` (the runner's own refusal, whose text is
    LAYER2_REFUSAL: no string, no count); otherwise return the rows unchanged."""
    if rows_use_model_audit(rows, model_audit_strings(map_path)):
        raise refusal()
    return rows


def two_table_statement(full_class: str | None, strict_class: str | None, strict_gate_passed: bool) -> str | None:
    """C3 / protocol §9 H2(a) item 9: a statement word needs the strict decoding's gate passed and the same class
    under both decodings; otherwise the entry reads INCONCLUSIVE. None (no statement under the full table) stays
    None."""
    if full_class is None:
        return None
    if strict_gate_passed and strict_class == full_class:
        return full_class
    return INCONCLUSIVE


def model_audit_open(today: dt.date) -> bool:
    """C6: model-audit rows may be written on `today` (NZ date) only through MODEL_AUDIT_LAST_DAY."""
    return today <= MODEL_AUDIT_LAST_DAY


def model_auditor_ids(path: str | Path) -> list[str]:
    """The `<model ids>` parts of the table's model-audit auditors (for the T5 label), sorted."""
    out = set()
    for r in read_table(path)[2]:
        a = r.get("auditor") or ""
        if is_model_row(a):
            out.add(a[len(MODEL_AUDIT_PREFIX):].replace(OWNER_STEP_NOT_DONE, "").strip())
    return sorted(out)


def basis_lines(basis: str, table: str | Path, gate_passed: bool) -> list[str]:
    """Report lines that go first in a table or section (T5, C3, C14); none for the owner's audit."""
    if basis == BASIS_MODEL:
        return [t5_label(", ".join(model_auditor_ids(table)) or "<model ids>")]
    if basis == BASIS_STRICT:
        return ["Decode basis: model marks counted as unparsed (strict decoding of the two-table rule, protocol.md §9 "
                "H2(a) item 9; owner step not done)." + ("" if gate_passed else f" Label: {STRICT_GATE_NOT_PASSED}; "
                                                         "these figures carry no statement.")]
    return []
