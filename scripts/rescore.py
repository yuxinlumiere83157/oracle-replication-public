"""Re-decode a finished run with the current decoder + audit table (after the blind human audit, protocol §9 H2).

The scorer decodes at run time; strings that were "pending" then stay unparsed in samples.tsv. After a human has
mapped them in oracle_cls/decode_map_d2.tsv, this re-applies `decode_detail` to every answered / unparsed row
(refusal, truncated and error rows keep their outcome: they are never decoded) and writes a complete aggregate set
to <run>/rescore-<decoder sha8>/ (samples.tsv, summary.json/.txt, decode_gate.json, unique_answers.tsv,
rescore.json). The original run files are not changed. `make analyse RUN=<run>/rescore-<sha8>` then reads it.

  .venv/bin/python -I scripts/rescore.py runs/<date>/<run> [--quiet] [--strict] [--audit-table <path>]

PAID-H2 (DD-096; an internal memo, B2, as changed by review C3 and C7):
  --quiet   prints one line (output folder, decoder, decode basis, decode_gate_passed) instead of the accuracy table
            and rescore.json; the files written are the same.
  --strict  the strict decoding of the two-table rule (protocol.md §9 H2(a) item 9): a copy of the audit table in
            which every row whose auditor starts with `model-audit:` has label `unparsed` and note "model mark
            counted as unparsed" (no row dropped, so no string becomes pending; its gate is computed from (b)-(e) for
            those strings), written with the run's re-score to <run>/sens-ownerrows-<sha8>/ (sha of that copy).
            The folder name does not start with `rescore-`, so oracle_cls.batches.h2_passed never reads it.
  --audit-table  another table (tests and sandboxes); default the repository's oracle_cls/decode_map_d2.tsv.
rescore.json also records `audit_table`, `strict` and `decode_basis` (C14: "model-audited (owner step not done)",
"owner audit", or for --strict "model marks counted as unparsed").
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import aggregate  # noqa: E402
from oracle_cls import model_audit as MA  # noqa: E402
from oracle_cls.decode import DECODER_VERSION, MAP_PATH, decode_detail  # noqa: E402


def unescape(s: str) -> str:
    return s.replace("\\t", "\t").replace("\\n", "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--quiet", action="store_true", help="one line only (no accuracy table)")
    ap.add_argument("--strict", action="store_true", help="model-audit rows read as unparsed -> sens-ownerrows-<sha8>/")
    ap.add_argument("--audit-table", default=None, help="audit table (default oracle_cls/decode_map_d2.tsv)")
    a = ap.parse_args()
    run = Path(a.run)
    from oracle_cls.template_versions import exploratory_problem
    xprob = exploratory_problem(run)  # X-FORMAT-BUILD (DD-122, X-MEMO B7; D29): an exploratory cls-x1 run is refused before any row is read
    if xprob:
        print(xprob, file=sys.stderr)
        return 4
    table = Path(a.audit_table) if a.audit_table else MAP_PATH
    if a.strict:
        data = MA.strict_table_bytes(table)
        sha = MA.decoder_sha_for_bytes(data)
        out = run / f"sens-ownerrows-{sha[:8]}"
        out.mkdir(parents=True, exist_ok=True)
        map_path = out / "audit_table_strict.tsv"
        map_path.write_bytes(data)
    else:
        sha = MA.decoder_sha_for(table)
        out = run / f"rescore-{sha[:8]}"
        map_path = table
    with open(run / "samples.tsv", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    changed = Counter()
    for r in rows:
        r["pv"] = int(r["pv"]) if r["pv"] else None
        for k in ("input_tokens", "output_tokens"):
            r[k] = int(r[k] or 0)
        r["reasoning_tokens"] = int(r["reasoning_tokens"]) if r.get("reasoning_tokens") else None
        r["refusal"] = r["refusal"] == "True"
        r["error"] = r["error"] or None
        r["answer"] = unescape(r.get("answer") or "")
        old = (r["outcome"], r["decoded"] or None)
        if r["outcome"] in ("answered", "unparsed"):
            dd = decode_detail(r["answer"], map_path)
            r["decoded"], r["decode_rule"], r["normalised"] = dd["label"], dd["rule"], dd["normalised"]
            r["outcome"] = "answered" if dd["label"] is not None else "unparsed"
        else:
            r["decoded"] = r["decoded"] or None
            r["normalised"] = decode_detail(r["answer"])["normalised"]
        r["hit"] = r["outcome"] == "answered" and r["decoded"] == r["label"]
        if (r["outcome"], r["decoded"]) != old:
            changed[f"{old[0]}->{r['outcome']}"] += 1
    summ = aggregate.write_outputs(rows, out)
    (out / "summary.txt").write_text(aggregate.format_table(summ))
    info = dict(source_run=str(run), decoder=DECODER_VERSION, decoder_sha256=sha, rows=len(rows), changed=dict(changed),
                decode_gate_passed=summ["decode_gate"]["passed"], audit_table=str(table), strict=a.strict,
                decode_basis=MA.decode_basis(rows, table, strict=a.strict))
    if a.strict:
        info.update(strict_table=str(map_path), gate_role="strict decoding: reported beside the model-audited gate; "
                    "never opens a batch (DD-096)")
    (out / "rescore.json").write_text(json.dumps(info, indent=1) + "\n")
    if a.quiet:
        print(f"rescore {out}: decoder {DECODER_VERSION} {sha[:12]}; decode basis: {info['decode_basis']}; "
              f"decode_gate_passed: {info['decode_gate_passed']}")
        return 0
    print(aggregate.format_table(summ))
    print(json.dumps(info, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
