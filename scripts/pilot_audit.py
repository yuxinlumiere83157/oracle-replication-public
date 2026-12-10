"""Blind decode audit of the pilot runs (and the layer-3 runs that follow) while the owner is away: PAID-H2, DD-096.

Authority: DD-096, applying an internal memo (Q1, B1) as changed by
its review (C4, C5, C6). protocol.md §9 "H2(a) labelling rule" items 6, 7 and 9.

Subcommands (exit 0 done, 4 refused / nothing written, 6 stopped for the owner):

  sheet --runs <run dir>... --out <dir> [--confirm-rows N]
      The pending strings (decoder d2 rule `pending` under the current audit table) of the named runs, merged,
      de-duplicated and sorted by the string, on one blind sheet with the layer-2 sheet's columns
      (normalised, decoded, rule, outcome, audit) and nothing else: no model, tier, run, scenario, PV, label, hit,
      item, repository or count. Writes <dir>/sheet.tsv, two byte-identical auditor copies <dir>/auditor-1/sheet.tsv
      and <dir>/auditor-2/sheet.tsv, and <dir>/sheet_meta.json (row count, sheet sha256, run paths, decoder sha).
      Prints the row count only. Above 300 rows nothing is written (exit 6): nobody confirms a row count for the
      owner (C4), so `--confirm-rows` is the owner's alone. A sheet that exists and differs is never overwritten.
  apply --dir <dir> --auditor-1 <model id> --auditor-2 <model id>
      Checks both marks files (<dir>/auditor-N/marks.tsv: the sheet with the `audit` column filled, nothing else
      changed) against the sheet, applies the merge rule (a string is `correct` or `incorrect` only when both
      auditors gave that mark, otherwise `unparsed`), appends the rows to the audit table with auditor
      `model-audit:<id1>+<id2> (owner step not done)`, reads them back. Refuses if the two ids are the same model
      (C5), if the table already maps a string of the sheet, if the sheet's strings are no longer exactly the runs'
      pending strings, or after 2026-12-11 (C6). Prints the rows written and the rows where the auditors differed.
  transcript-check --transcript <jsonl> --sheet-copy <path> --marks <path>
      C5: prints, for each tool call of one auditor's transcript, the tool name and the path (for a shell call only
      the program's name: a command line could hold sheet strings), never a tool result or a written content.
      Allowed: one Read (or consecutive chunked Reads, owner 2026-12-03, D22) of the auditor's own sheet copy, Write of its own marks file, and the harness's own calls
      (exactly SubagentHandback, mcp__ccd_turn__wrap_up, mcp__ccd_turn__update_plan) only when the call carries no
      file path or path-like argument at all; these print `harness (no path)` and never their arguments
      (PAID-H2-TCHECK-FIX, D22). Any other call, or a transcript the check cannot read, voids that auditor's marks
      (exit 4).
  owner-sheet --out <dir> [--runs <run dir>...] [--confirm-rows N]
      The owner's later blind audit: every string with a `model-audit:` row plus the pending strings of the named
      runs, without the model marks, on <dir>/owner_sheet.tsv (header: the owner is the auditor).
  owner-apply --dir <dir> --auditor <name>
      Refuses a model name (layer2_run.NOT_AN_AUDITOR); moves the model rows of the sheet's strings to
      oracle_cls/decode_map_d2.model_audit_superseded.tsv (kept, never deleted), appends the owner's rows, reads them
      back, and writes <dir>/owner_apply.json (the agreement of the model marks with his marks is in that file only).

`--table <path>` (every subcommand) points at another audit table (tests and sandboxes); default the repository's
oracle_cls/decode_map_d2.tsv. Nothing here opens a model, a network connection or a result file of a run other than
the `samples.tsv` the decoder reads, and nothing prints a string or an accuracy.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from oracle_cls import decode as DEC  # noqa: E402
from oracle_cls import model_audit as MA  # noqa: E402
import layer2_run as L2R  # noqa: E402  (the layer-2 sheet's columns, marks, labelling-rule text and name check)

NZ = ZoneInfo("Pacific/Auckland")
EXIT_DONE, EXIT_REFUSED, EXIT_OWNER = 0, 4, 6
SHEET = "sheet.tsv"
MARKS = "marks.tsv"
META = "sheet_meta.json"
APPLY = "apply.json"
OWNER_SHEET = "owner_sheet.tsv"
OWNER_META = "owner_sheet_meta.json"
OWNER_APPLY = "owner_apply.json"
AUDITORS = ("auditor-1", "auditor-2")
MODEL_ID = re.compile(r"[a-z0-9][a-z0-9._-]*")
PILOT_RULE_HEAD = (
    "Auditor: one model in a fresh context, on its own copy of this sheet (DD-096). No other agent opens this file.",
)


class Refused(Exception):
    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code, self.reason = code, reason


def now_nz() -> dt.datetime:
    return dt.datetime.now(NZ)


def today_nz() -> dt.date:
    return now_nz().date()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def absrun(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else ROOT / q


def relpath(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def pending_strings(runs: list[str], table: Path) -> list[str]:
    """Every unique normalised answer of the runs that decoder d2 leaves `pending` under `table` (re-decoded from each
    run's samples.tsv, as scripts/rescore.py does: answered and unparsed rows only), sorted by the string."""
    out: set[str] = set()
    DEC._load_map.cache_clear()            # the table may have changed since it was last read in this process
    for run in runs:
        p = absrun(run) / "samples.tsv"
        if not p.exists():
            raise Refused(EXIT_REFUSED, f"no samples.tsv in {run}: nothing written")
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("outcome") not in ("answered", "unparsed"):
                    continue
                ans = (r.get("answer") or "").replace("\\t", "\t").replace("\\n", "\n")
                dd = DEC.decode_detail(ans, table)
                if dd["rule"] == "pending":
                    out.add(dd["normalised"])
    strings = sorted(out)
    if any(c in s for s in strings for c in "\t\n\r"):
        raise Refused(EXIT_REFUSED, "a normalised string holds a tab or a line break (decoder d2 never yields one)")
    return strings


def sheet_text(title: str, rule_lines: tuple[str, ...], strings: list[str], table: Path, tail: str) -> str:
    digest = sha256_bytes("\n".join(strings).encode("utf-8"))
    head = [title, f"generated {now_nz().isoformat(timespec='seconds')}; decoder {DEC.DECODER_VERSION} "
            f"{MA.decoder_sha_for(table)[:12]}; rows {len(strings)}; strings sha256 {digest}", *rule_lines, tail]
    lines = [f"# {x}" for x in head] + ["\t".join(L2R.SHEET_COLUMNS)] + [f"{s}\t\tpending\tunparsed\t" for s in strings]
    return "\n".join(lines) + "\n"


def split_sheet(text: str) -> tuple[list[str], list[list[str]]]:
    """(lines up to and including the column line, data rows split by tab)."""
    lines = text.split("\n")
    col = "\t".join(L2R.SHEET_COLUMNS)
    if col not in lines:
        raise Refused(EXIT_REFUSED, f"the column line `{col}` is missing: nothing written")
    i = lines.index(col)
    return lines[:i + 1], [x.split("\t") for x in lines[i + 1:] if x != ""]


def same_strings(existing: Path, strings: list[str]) -> bool:
    _head, rows = split_sheet(existing.read_text(encoding="utf-8"))
    return [r[0] for r in rows] == strings and all(len(r) == 5 and r[1:] == ["", "pending", "unparsed", ""]
                                                   for r in rows)


def row_count_gate(n: int, confirm_rows: int | None, what: str) -> None:
    if confirm_rows is not None and confirm_rows != n:
        raise Refused(EXIT_REFUSED, f"--confirm-rows {confirm_rows} does not equal the row count {n}: nothing written")
    if n > L2R.SHEET_MAX_ROWS and confirm_rows is None:
        raise Refused(EXIT_OWNER, f"more than {L2R.SHEET_MAX_ROWS} rows ({n}): no {what} written. No agent confirms "
                                  "a row count for the owner (DD-096, review C4); the audit of these runs waits for "
                                  "him")


def check_open(today: dt.date) -> None:
    if not MA.model_audit_open(today):
        raise Refused(EXIT_REFUSED, f"model-audit rows are written only through {MA.MODEL_AUDIT_LAST_DAY} (the "
                                    "owner's standing note of 2026-12-01 05:16 NZ; DD-096, review C6): these runs "
                                    "wait for the owner's audit or his word (make pilot-audit-owner-sheet)")


# ------------------------------------------------------------------------------------------------------------- sheet
def _no_exploratory(runs: list[str]) -> None:
    """X-FORMAT-BUILD (DD-122, X-MEMO B7; D29): an exploratory cls-x1 run never enters an audit sheet."""
    from oracle_cls.template_versions import exploratory_problem
    line = exploratory_problem(runs)
    if line:
        raise Refused(EXIT_REFUSED, line)


def cmd_sheet(runs: list[str], out: Path, table: Path, confirm_rows: int | None) -> int:
    _no_exploratory(runs)
    check_open(today_nz())
    strings = pending_strings(runs, table)
    n = len(strings)
    print(f"[pilot audit sheet] rows: {n} (one per unique answer string pending audit, all runs merged)")
    if n == 0:
        print("[pilot audit sheet] nothing to audit: H2 condition (a) is met for these runs; no sheet written")
        return EXIT_DONE
    row_count_gate(n, confirm_rows, "sheet")
    p = out / SHEET
    if p.exists():
        if same_strings(p, strings):
            print(f"[pilot audit sheet] {relpath(p)} exists with the same rows and no mark: left as it is")
            return EXIT_DONE
        raise Refused(EXIT_REFUSED, f"{relpath(p)} exists and differs: nothing written; it is never overwritten")
    text = sheet_text("Blind decode audit sheet (model audit while the owner is away)", PILOT_RULE_HEAD +
                      tuple(L2R.SHEET_RULE[2:]), strings, table,
                      f"Write marks.tsv next to your copy: this sheet with the column `audit` filled in every row, "
                      "nothing else changed.")
    out.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    for a in AUDITORS:
        (out / a).mkdir(exist_ok=True)
        (out / a / SHEET).write_text(text, encoding="utf-8")
    meta = dict(rows=n, sheet_sha256=sha256_bytes(text.encode("utf-8")),
                strings_sha256=sha256_bytes("\n".join(strings).encode("utf-8")), runs=list(runs),
                audit_table=relpath(table), decoder=DEC.DECODER_VERSION, decoder_sha256=MA.decoder_sha_for(table),
                generated=now_nz().isoformat(timespec="seconds"), authority="DD-096",
                copies=[relpath(out / a / SHEET) for a in AUDITORS], marks=[relpath(out / a / MARKS) for a in AUDITORS])
    (out / META).write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(f"[pilot audit sheet] wrote {relpath(p)} and the two auditor copies ({', '.join(meta['copies'])})")
    return EXIT_DONE


def read_marks(sheet: str, marks_path: Path, who: str) -> list[str]:
    """The marks of one auditor; refuses unless the marks file is the sheet with only the `audit` column filled."""
    if not marks_path.exists():
        raise Refused(EXIT_REFUSED, f"{who}: no marks file {relpath(marks_path)}: nothing written")
    s_head, s_rows = split_sheet(sheet)
    text = marks_path.read_text(encoding="utf-8")
    compact = [ln for ln in text.splitlines() if ln.strip()]
    if compact and all(re.fullmatch(r"\d+\t[A-Za-z]+", ln.strip()) for ln in compact):
        # owner decision 2026-12-03 (D22): a sheet too long to copy back in one reply is marked as `<line>\t<mark>`,
        # <line> = the sheet copy's own line number of the row; every data row exactly once, in sheet order
        all_lines = sheet.rstrip("\n").split("\n")
        first = len(all_lines) - len(s_rows) + 1
        if [ln.split("\t") for ln in all_lines[first - 1:]] != [list(r) for r in s_rows]:
            raise Refused(EXIT_REFUSED, f"{who}: the sheet's data rows are not its last lines: nothing written")
        keys = [int(ln.split("\t")[0]) for ln in compact]
        if keys != list(range(first, len(all_lines) + 1)):
            raise Refused(EXIT_REFUSED, f"{who}: nothing written: the line numbers are not every data row exactly once "
                                        "in sheet order")
        marks = [ln.strip().split("\t")[1].lower() for ln in compact]
        wrong = [i for i, x in enumerate(marks, 1) if x not in L2R.AUDIT_MARKS]
        if wrong:
            raise Refused(EXIT_REFUSED, f"{who}: nothing written: no mark or a mark other than "
                                        f"{', '.join(L2R.AUDIT_MARKS)} in data rows {wrong[:10]}")
        return marks
    try:
        m_head, m_rows = split_sheet(text)
    except Refused as e:
        raise Refused(EXIT_REFUSED, f"{who}: {e.reason}") from None
    if m_head != s_head:
        raise Refused(EXIT_REFUSED, f"{who}: the lines above the rows differ from the sheet: nothing written")
    if len(m_rows) != len(s_rows):
        raise Refused(EXIT_REFUSED, f"{who}: the marks file has another number of rows than the sheet: nothing written")
    bad = [i for i, (m, s) in enumerate(zip(m_rows, s_rows), 1) if len(m) != 5 or m[:4] != s[:4]]
    marks = [m[4].strip().lower() if len(m) == 5 else "" for m in m_rows]
    wrong = [i for i, x in enumerate(marks, 1) if x not in L2R.AUDIT_MARKS]
    if bad or wrong:
        raise Refused(EXIT_REFUSED, f"{who}: nothing written: " + "; ".join(
            f"{what} in data rows {xs[:10]}{' ...' if len(xs) > 10 else ''}" for what, xs in
            (("columns other than `audit` changed", bad), (f"no mark or a mark other than "
                                                           f"{', '.join(L2R.AUDIT_MARKS)}", wrong)) if xs))
    return marks


def merge(m1: str, m2: str) -> str:
    """Memo Q1 item 3: a verdict needs both auditors; every other case is unparsed."""
    return m1 if m1 == m2 and m1 in ("correct", "incorrect") else "unparsed"


def cmd_apply(d: Path, a1: str, a2: str, table: Path) -> int:
    check_open(today_nz())
    ids = [(a1 or "").strip(), (a2 or "").strip()]
    if not all(MODEL_ID.fullmatch(x) for x in ids):
        raise Refused(EXIT_REFUSED, "--auditor-1 and --auditor-2 are the model ids the two auditors reported "
                                    "(lower-case letters, digits, '.', '-', '_')")
    if ids[0] == ids[1]:
        raise Refused(EXIT_REFUSED, "the two auditors ran as the same model: no rows are written and the audit stops "
                                    "(DD-096, review C5)")
    if not (d / META).exists() or not (d / SHEET).exists():
        raise Refused(EXIT_REFUSED, f"no sheet in {relpath(d)}: run the sheet first")
    meta = json.loads((d / META).read_text(encoding="utf-8"))
    sheet = (d / SHEET).read_text(encoding="utf-8")
    if sha256_bytes(sheet.encode("utf-8")) != meta["sheet_sha256"]:
        raise Refused(EXIT_REFUSED, "the sheet differs from the one written by the sheet command: nothing written")
    for a in AUDITORS:
        if (d / a / SHEET).read_text(encoding="utf-8") != sheet:
            raise Refused(EXIT_REFUSED, f"{a}: its sheet copy was changed: nothing written")
    strings = [r[0] for r in split_sheet(sheet)[1]]
    if strings != pending_strings(meta["runs"], table):
        raise Refused(EXIT_REFUSED, "the sheet's strings are no longer exactly the runs' pending strings under the "
                                    "current table: nothing written")
    header, _lines, rows = MA.read_table(table)
    if set(strings) & {r["normalised"] for r in rows}:
        raise Refused(EXIT_REFUSED, f"{relpath(table)} already maps a string of the sheet: nothing written")
    m1 = read_marks(sheet, d / AUDITORS[0] / MARKS, AUDITORS[0])
    m2 = read_marks(sheet, d / AUDITORS[1] / MARKS, AUDITORS[1])
    label = MA.label_for(ids)
    day = today_nz().isoformat()
    sha12 = meta["sheet_sha256"][:12]
    add, differed = [], 0
    for s, x, y in zip(strings, m1, m2):
        differed += x != y
        note = f"pilot blind sheet {sha12}; " + ("agreed" if x == y else "auditors differed -> unparsed")
        add.append(f"{s}\t{merge(x, y)}\t{label}\t{day}\t{note}")
    text = table.read_text(encoding="utf-8") if table.exists() else header + "\n"
    table.write_text(text + ("" if text.endswith("\n") else "\n") + "\n".join(add) + "\n", encoding="utf-8")
    DEC._load_map.cache_clear()
    back = DEC._load_map(str(table))
    if any(back.get(s) != merge(x, y) for s, x, y in zip(strings, m1, m2)):
        raise RuntimeError(f"{table}: rows written but not read back as written")
    rec = dict(applied=now_nz().isoformat(timespec="seconds"), authority="DD-096", auditor_label=label,
               auditor_ids=ids, sheet_sha256=meta["sheet_sha256"], rows_written=len(add), audit_table=relpath(table),
               decoder_sha256_after=MA.decoder_sha_for(table), marks_sha256={
                   a: sha256_bytes((d / a / MARKS).read_bytes()) for a in AUDITORS})
    (d / APPLY).write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    print(f"[pilot audit apply] {len(add)} rows written to {relpath(table)} (auditor {label}, {day}); rows where the "
          f"auditors differed (written as unparsed): {differed}; decoder {DEC.DECODER_VERSION} "
          f"{rec['decoder_sha256_after'][:12]}. Next: commit the table and this folder, then make rescore and "
          "make rescore-strict (QUIET=1) for every run whose gate or figures are read later")
    return EXIT_DONE


# ------------------------------------------------------------------------------------------------- transcript check
PATH_KEYS = ("file_path", "notebook_path", "path")
# PAID-H2-TCHECK-FIX (2026-12-01, D22): the harness's own calls, a closed constant list. The auditor's mandatory
# report call, and the app's turn tools (a hook may refuse them). Each is allowed only when it carries no file path or
# path-like argument at all; it is printed with the mark HARNESS_MARK and its arguments are never printed.
HARNESS_CALLS = ("SubagentHandback", "mcp__ccd_turn__wrap_up", "mcp__ccd_turn__update_plan")
HARNESS_MARK = "harness (no path)"
PATHLIKE_KEY = re.compile(r"path|file|dir|folder|cwd|url|uri", re.IGNORECASE)
PATHLIKE_VALUE = re.compile(r"^(?:[/~.]|[A-Za-z]:[\\/]|file:)|[/\\]")


def pathlike_keys(value, key: str = "") -> list[str]:
    """The argument names (dotted, list positions as [i]) that hold a file path or a path-like value, at any depth.
    Path-like: a key whose name says path, file, dir, folder, cwd, url or uri (whatever its value), or a string value
    with no white space that starts with '/', '~', '.', a drive letter or 'file:', or holds a '/' or a '\\'. Prose with
    white space is not a path argument; a single token such as `and/or` is read strictly as path-like."""
    hits: list[str] = []
    if key and PATHLIKE_KEY.search(key.rsplit(".", 1)[-1].split("[", 1)[0]):
        return [key]
    if isinstance(value, dict):
        for k, v in value.items():
            hits += pathlike_keys(v, f"{key}.{k}" if key else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            hits += pathlike_keys(v, f"{key}[{i}]")
    elif isinstance(value, str):
        s = value.strip()
        if s and not any(c.isspace() for c in s) and PATHLIKE_VALUE.search(s):
            hits.append(key or "(input)")
    return hits


def tool_calls(transcript: Path) -> list[tuple[str, dict, bool]]:
    """(tool name, input, refused) of every tool_use block of a Claude Code transcript (JSON lines). refused is True
    only when the tool_result block paired with that call by its tool_use_id carries `is_error: true` (the
    reading of 2026-12-03, not the owner's words; D22 dated facts, DD-129: a call the tool refused
    delivered no content). Only that flag is read from a result; result
    content is never read, kept or printed. A call with no paired result, or a result without `is_error: true`, is not
    refused."""
    calls, refused_ids = [], set()
    for n, line in enumerate(transcript.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            raise Refused(EXIT_REFUSED, f"line {n} of the transcript is not JSON: the check cannot read it") from None
        msg = obj.get("message") if isinstance(obj, dict) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    calls.append((str(b.get("name")), b.get("input") if isinstance(b.get("input"), dict) else {},
                                  b.get("id")))
                elif isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error") is True:
                    if isinstance(b.get("tool_use_id"), str):
                        refused_ids.add(b["tool_use_id"])
    return [(name, inp, isinstance(tid, str) and tid in refused_ids) for name, inp, tid in calls]


def shown(name: str, inp: dict) -> str:
    for k in PATH_KEYS:
        if isinstance(inp.get(k), str):
            return inp[k]
    if isinstance(inp.get("command"), str):
        words = inp["command"].split()
        return f"program {words[0][:60] if words else '(empty)'} (command line not printed)"
    return "(no path)"


def cmd_transcript_check(transcript: Path, sheet_copy: Path, marks: Path) -> int:
    try:
        calls = tool_calls(transcript)
    except (OSError, UnicodeDecodeError):
        calls = None
    if not calls:
        print("[transcript check] VOID: the transcript cannot be read or holds no tool call")
        return EXIT_REFUSED
    allowed = {("Read", sheet_copy.resolve()), ("Write", marks.resolve())}
    bad = reads = prev_off = 0
    prev_lim = None
    for i, (name, inp, refused) in enumerate(calls, 1):
        flag = "\trefused (no content)" if refused else ""
        if name in HARNESS_CALLS:
            keys = pathlike_keys(inp)
            ok = not keys
            p = "(no path)" if ok else f"path-like argument {', '.join(keys[:5])} (value not printed)"
            bad += not ok
            print(f"[transcript check] {i}\t{name}\t{p}\t{HARNESS_MARK if ok else 'NOT ALLOWED'}{flag}")
            continue
        p = shown(name, inp)
        ok = any(isinstance(inp.get("file_path"), str) and (name, Path(inp["file_path"]).resolve()) == x
                 for x in allowed)
        if ok and name == "Read" and not refused:
            reads += 1
            # one Read of the own copy; or (owner decision 2026-12-03, D22) consecutive chunked Reads of the same copy:
            # every Read then carries a limit, the first starts at offset 0 or 1, and each later offset is above the
            # previous one with no gap. Anything else voids. A Read the tool refused (is_error result) delivered no
            # content: it must still target the own copy, but it is not counted and does not move prev_off / prev_lim
            # (decided 2026-12-03, before any mark was applied). Read arguments are not restricted (allow_large too).
            off, lim = inp.get("offset") or 0, inp.get("limit")
            if reads == 1:
                ok = off <= 1
            else:
                ok = (isinstance(prev_lim, int) and isinstance(lim, int) and prev_off < off <= prev_off + prev_lim + 1)
            prev_off, prev_lim = off, lim
        bad += not ok
        print(f"[transcript check] {i}\t{name}\t{p}\t{'ok' if ok else 'NOT ALLOWED'}{flag}")
    if bad:
        print(f"[transcript check] VOID: {bad} call(s) outside the list (one Read or consecutive chunked Reads of the own sheet copy, Write of the "
              f"own marks file, and the harness calls {', '.join(HARNESS_CALLS)} with no path); these marks are not "
              "applied")
        return EXIT_REFUSED
    print("[transcript check] ok: every call is on the list")
    return EXIT_DONE


# -------------------------------------------------------------------------------------------------- the owner's audit
def owner_strings(runs: list[str], table: Path) -> list[str]:
    return sorted(MA.model_audit_strings(table) | set(pending_strings(runs, table) if runs else []))


def cmd_owner_sheet(out: Path, runs: list[str], table: Path, confirm_rows: int | None) -> int:
    _no_exploratory(runs)
    strings = owner_strings(runs, table)
    n = len(strings)
    print(f"[pilot audit owner sheet] rows: {n} (strings with a model-audit row, plus pending strings of the runs)")
    if n == 0:
        print("[pilot audit owner sheet] nothing to audit; no sheet written")
        return EXIT_DONE
    row_count_gate(n, confirm_rows, "sheet")
    p = out / OWNER_SHEET
    if p.exists():
        if same_strings(p, strings):
            print(f"[pilot audit owner sheet] {relpath(p)} exists with the same rows and no mark: left as it is")
            return EXIT_DONE
        raise Refused(EXIT_REFUSED, f"{relpath(p)} exists and differs (it may hold the owner's marks): nothing written")
    text = sheet_text("Blind decode audit sheet for the owner (replaces the model-audit rows; the model marks are not "
                      "shown)", tuple(L2R.SHEET_RULE), strings, table,
                      f"Then the owner runs: make pilot-audit-owner-apply DIR={relpath(out)} AUDITOR=\"<name>\", "
                      "commits the table and the superseded file, and re-scores every affected run.")
    out.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    (out / OWNER_META).write_text(json.dumps(dict(
        rows=n, sheet_sha256=sha256_bytes(text.encode("utf-8")), runs=list(runs), audit_table=relpath(table),
        decoder_sha256=MA.decoder_sha_for(table), generated=now_nz().isoformat(timespec="seconds")), indent=1) + "\n",
        encoding="utf-8")
    print(f"[pilot audit owner sheet] wrote {relpath(p)}")
    return EXIT_DONE


def cmd_owner_apply(d: Path, auditor: str, table: Path) -> int:
    who = (auditor or "").strip()
    if not who or "\t" in who:
        raise Refused(EXIT_REFUSED, "--auditor NAME is required (the owner)")
    if L2R.NOT_AN_AUDITOR.search(who) or who.startswith(MA.MODEL_AUDIT_PREFIX):
        raise Refused(EXIT_REFUSED, f"auditor {who!r} refused: this sheet is the owner's, never an agent's or a model's")
    if not (d / OWNER_SHEET).exists() or not (d / OWNER_META).exists():
        raise Refused(EXIT_REFUSED, f"no owner sheet in {relpath(d)}: run the owner sheet first")
    meta = json.loads((d / OWNER_META).read_text(encoding="utf-8"))
    _head, rows = split_sheet((d / OWNER_SHEET).read_text(encoding="utf-8"))
    strings = owner_strings(meta["runs"], table)
    if [r[0] for r in rows] != strings:
        raise Refused(EXIT_REFUSED, "the sheet's strings are not exactly the strings now to audit, in order: nothing "
                                    "written")
    bad = [i for i, r in enumerate(rows, 1) if len(r) != 5 or r[1:4] != ["", "pending", "unparsed"]]
    marks = [r[4].strip().lower() if len(r) == 5 else "" for r in rows]
    wrong = [i for i, m in enumerate(marks, 1) if m not in L2R.AUDIT_MARKS]
    if bad or wrong:
        raise Refused(EXIT_REFUSED, f"nothing written: rows {sorted(set(bad + wrong))[:10]} changed or without a valid "
                                    "mark")
    header, lines, trows = MA.read_table(table)
    sset = set(strings)
    owner_rows = [r["normalised"] for r in trows if r["normalised"] in sset and not MA.is_model_row(r.get("auditor"))]
    if owner_rows:
        raise Refused(EXIT_REFUSED, f"{relpath(table)} already holds a non-model row for a string of the sheet: nothing "
                                    "written")
    day = today_nz().isoformat()
    keep, moved, model_mark = [], [], {}
    for line, r in zip(lines, trows):
        if r["normalised"] in sset and MA.is_model_row(r.get("auditor")):
            moved.append(f"{line}\t{day}\t{who}")
            model_mark[r["normalised"]] = r["label"]
        else:
            keep.append(line)
    add = [f"{s}\t{m}\t{who}\t{day}\towner blind sheet {meta['sheet_sha256'][:12]}" for s, m in zip(strings, marks)]
    sup = table.with_name(f"{table.stem}.model_audit_superseded.tsv")
    old = sup.read_text(encoding="utf-8") if sup.exists() else "\t".join(MA.SUPERSEDED_COLUMNS) + "\n"
    if moved:
        sup.write_text(old + ("" if old.endswith("\n") else "\n") + "\n".join(moved) + "\n", encoding="utf-8")
    table.write_text("\n".join([header, *keep, *add]) + "\n", encoding="utf-8")
    DEC._load_map.cache_clear()
    back = DEC._load_map(str(table))
    if any(back.get(s) != m for s, m in zip(strings, marks)) or MA.model_audit_strings(table) & sset:
        raise RuntimeError(f"{table}: rows written but not read back as written")
    agree = sum(1 for s, m in zip(strings, marks) if s in model_mark and model_mark[s] == m)
    rec = dict(applied=now_nz().isoformat(timespec="seconds"), auditor=who, rows_written=len(add),
               model_rows_superseded=len(moved), superseded_file=relpath(sup), audit_table=relpath(table),
               decoder_sha256_after=MA.decoder_sha_for(table),
               agreement_with_model_marks=dict(same=agree, different=len(model_mark) - agree))
    (d / OWNER_APPLY).write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    print(f"[pilot audit owner apply] {len(add)} rows written to {relpath(table)} (auditor {who}, {day}); "
          f"{len(moved)} model-audit rows moved to {relpath(sup)}; decoder {DEC.DECODER_VERSION} "
          f"{rec['decoder_sha256_after'][:12]}; agreement with the model marks in {relpath(d / OWNER_APPLY)}. Next: "
          "commit both files, then make rescore for every affected run")
    return EXIT_DONE


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheet")
    s.add_argument("--runs", nargs="+", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--confirm-rows", type=int, default=None, help="the owner's alone (never passed by an agent)")
    s = sub.add_parser("apply")
    s.add_argument("--dir", required=True)
    s.add_argument("--auditor-1", required=True)
    s.add_argument("--auditor-2", required=True)
    s = sub.add_parser("transcript-check")
    s.add_argument("--transcript", required=True)
    s.add_argument("--sheet-copy", required=True)
    s.add_argument("--marks", required=True)
    s = sub.add_parser("owner-sheet")
    s.add_argument("--out", required=True)
    s.add_argument("--runs", nargs="*", default=[])
    s.add_argument("--confirm-rows", type=int, default=None)
    s = sub.add_parser("owner-apply")
    s.add_argument("--dir", required=True)
    s.add_argument("--auditor", required=True)
    for p in sub.choices.values():
        p.add_argument("--table", default=None, help="audit table (default oracle_cls/decode_map_d2.tsv)")
    a = ap.parse_args(argv)
    table = Path(a.table) if a.table else DEC.MAP_PATH
    try:
        if a.cmd == "sheet":
            return cmd_sheet(a.runs, absrun(a.out), table, a.confirm_rows)
        if a.cmd == "apply":
            return cmd_apply(absrun(a.dir), a.auditor_1, a.auditor_2, table)
        if a.cmd == "transcript-check":
            return cmd_transcript_check(Path(a.transcript), Path(a.sheet_copy), Path(a.marks))
        if a.cmd == "owner-sheet":
            return cmd_owner_sheet(absrun(a.out), a.runs, table, a.confirm_rows)
        return cmd_owner_apply(absrun(a.dir), a.auditor, table)
    except Refused as e:
        print(f"[pilot audit] exit {e.code}: {e.reason}", file=sys.stderr)
        return e.code
    except L2R.Stop as e:
        print(f"[pilot audit] exit {EXIT_REFUSED}: {e.reason}", file=sys.stderr)
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())
