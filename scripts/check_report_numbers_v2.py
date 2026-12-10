#!/usr/bin/env python3
"""REPL-FOLLOWUPS: successor of the B5-DRAFT number trace of REPORT.md.

Usage (repository root or anywhere; no ~/data, no network, no model call):

    .venv/bin/python -I scripts/check_report_numbers_v2.py [--report REPORT.md] [--list] [--no-git]

Why a successor. The original check, `runs/2026-11-14/b5_draft/check_report_numbers.py`, lives under `runs/`, which
only grows, so it is not edited. Its fact "no paid batch submitted" can never pass again: the three P10 pilot batches
were started by the owner on 2026-11-24 and are settled. This script loads the original file as it is and keeps every
one of its checks, with two changes and one output rule:

1. Fact replaced. "no paid batch submitted (no runs/*/paid/, workspace ledger empty for this repository)" becomes
   "settled paid batches: exactly the registered run folders" (SETTLED_PAID_RUNS). The batches are named by run
   folder only. The fact checks that the `runs/*/paid/<batch>` folders are exactly the registered ones, that each has
   its settlement file and batch-id file tracked by git, that every oracle / noncl row of the workspace ledger belongs
   to one of them (by batch id or settlement-row name; amounts are never read), and that REPORT.md §4 carries the
   dated update that names them and supersedes the old "No paid batch has been submitted" sentence. No file under a
   run folder is parsed except the `batch_id` field of its `batch_ids.jsonl`.
2. Coverage extended. Date and time strings (2026-11-24, 04:53, 04:53:10) inside a dated update count as labels
   ("update date" / "update time"). A dated update starts at a line whose text begins, after an optional list marker,
   with `*Update (` or `**Update (` followed by a task name and a YYYY-MM-DD date, and runs to the next blank line,
   heading, table row or list item. Dates and times anywhere else still need a claim, as before; any other digit run
   inside an update also still needs a claim.
3. No digits in the coverage output. An uncovered digit run is reported by line number and kind only (kind "date/time"
   when it is part of a date or time string, otherwise "other"), never by its digits or its context, because some
   numbers of the report come from a paid run. The claims and the other facts print as in the original (their texts
   are derived from committed, non-paid sources).

Exit codes are the original's: 0 all checks pass · 1 a claim's text is missing from the report · 2 a number is not
covered · 3 a fact check failed · 4 a source file is missing, untracked or modified.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
V1_PATH = ROOT / "runs/2026-11-14/b5_draft/check_report_numbers.py"
SELF = "scripts/check_report_numbers_v2.py"
V1_PAID_FACT = "no paid batch submitted (no runs/*/paid/, workspace ledger empty for this repository)"

# The settled paid batches, by run folder (REPL-STALE-STATUS update of REPORT.md §4). A new
# paid run folder makes the fact fail until it is registered here and the report says what happened to it.
SETTLED_PAID_RUNS = {
    "runs/2026-11-24/paid/pilot-haiku": "P10-pilot",
    "runs/2026-11-24/paid/pilot-opus": "P10-pilot",
    "runs/2026-11-24/paid/pilot-fable": "P10-pilot",
}
SUB_RUN = "pilot/run"  # the one sub-run of each pilot batch (oracle_cls/batches.py: pilot 52 x PV0-3)
RUN_FILES = ("batch_ids.jsonl", "settlements.jsonl")  # presence only, except batch_ids.jsonl's batch_id field
# Sentences of the REPORT.md §4 update that the fact requires (whitespace-normalised).
UPDATE_MUST = (
    'supersedes "Status: not run", "No paid batch has been submitted"',
    "The three pilot batches `pilot-haiku`, `pilot-opus` and `pilot-fable` have run.",
    "All three are settled.",
    "this draft still reports no layer-3 number.",
)

UPDATE_START = re.compile(r"^\s*(?:[-*]\s+|\d+\.\s+)?\*{1,2}Update \([A-Za-z0-9-]+, \d{4}-\d{2}-\d{2}")
DATE = re.compile(r"(?<![\d-])\d{4}-\d{2}-\d{2}(?![\d-])")
TIME = re.compile(r"(?<![\d:.])\d{1,2}:\d{2}(?::\d{2})?(?![\d:])")


def load_v1(path: Path = V1_PATH):
    """The original check as committed, loaded under its own module name (its claims and facts register on import)."""
    name = "check_report_numbers_v1"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses resolve string annotations through sys.modules
    spec.loader.exec_module(mod)
    if mod.ROOT != ROOT:
        raise RuntimeError(f"original check resolves ROOT {mod.ROOT}, this script {ROOT}")
    return mod


V1 = load_v1()


# ----------------------------------------------------------------------------- normalising with line positions
def normalise_lines(report: str) -> tuple[str, list[tuple[int, int, str]], list[tuple[int, int, int]]]:
    """The original normalise() (same text, same heading / list-marker spans) plus, for every kept line, its
    (start, end, 1-based line number) in the normalised text."""
    parts, spans, lines, pos = [], [], [], 0
    for no, line in enumerate(report.splitlines(), 1):
        s = " ".join(line.split())
        if not s:
            continue
        if s.startswith("#"):
            spans.append((pos, pos + len(s), "heading"))
        else:
            m = re.match(r"\d+\.\s", s)
            if m:
                spans.append((pos, pos + m.end(), "list marker"))
        parts.append(s)
        lines.append((pos, pos + len(s), no))
        pos += len(s) + 1
    return " ".join(parts), spans, lines


def update_blocks(report: str) -> list[tuple[int, int]]:
    """1-based (first, last) line numbers of each dated update (see the module docstring)."""
    raw = report.splitlines()
    out, i = [], 0
    while i < len(raw):
        if UPDATE_START.match(raw[i]):
            j = i + 1
            while j < len(raw):
                s = raw[j].strip()
                if not s or s.startswith(("#", "|")) or re.match(r"(?:[-*]|\d+\.)\s", s) or UPDATE_START.match(raw[j]):
                    break
                j += 1
            out.append((i + 1, j))
            i = j
        else:
            i += 1
    return out


def update_spans(report: str, lines: list[tuple[int, int, int]]) -> list[tuple[int, int, str]]:
    """Label spans for the date and time strings inside dated updates (normalised coordinates)."""
    by_no = {no: (a, b) for a, b, no in lines}
    spans = []
    for first, last in update_blocks(report):
        kept = [by_no[no] for no in range(first, last + 1) if no in by_no]
        if not kept:
            continue
        lo, hi = kept[0][0], kept[-1][1]
        spans.append((lo, hi, "_update"))
    return spans


def date_time_labels(norm: str, blocks: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    out = []
    for lo, hi, _ in blocks:
        seg = norm[lo:hi]
        out += [(lo + m.start(), lo + m.end(), "update date") for m in DATE.finditer(seg)]
        out += [(lo + m.start(), lo + m.end(), "update time") for m in TIME.finditer(seg)]
    return out


# ----------------------------------------------------------------------------- coverage (positions, no digits)
def uncovered_positions(norm: str, extra_spans: list[tuple[int, int, str]], claim_texts: list[str]) -> list[tuple[int, int]]:
    """The original uncovered() rule, returning (start, end) of each uncovered digit run instead of its text."""
    spans = list(extra_spans)
    for t in claim_texts:
        for m in re.finditer(re.escape(t), norm):
            spans.append((m.start(), m.end(), "claim"))
    for _name, pat in V1.LABELS:
        for m in re.finditer(pat, norm):
            spans.append((m.start(), m.end(), _name))
    out = []
    for m in V1.NUMBER.finditer(norm):
        a, b = m.start(), m.end()
        before = norm[a - 1] if a else " "
        after = norm[b] if b < len(norm) else " "
        if re.match(r"[A-Za-z_@]", before) or re.match(r"[A-Za-z_]", after):
            continue
        if not any(s <= a and b <= e for s, e, _ in spans):
            out.append((a, b))
    return out


def kind_of(norm: str, a: int, b: int) -> str:
    """'date/time' when the digit run is part of a date or time string, else 'other'."""
    for pat in (DATE, TIME):
        for m in pat.finditer(norm, max(0, a - 10), min(len(norm), b + 10)):
            if m.start() <= a and b <= m.end():
                return "date/time"
    return "other"


def line_of(lines: list[tuple[int, int, int]], a: int) -> int:
    for s, e, no in lines:
        if s <= a <= e:
            return no
    return 0


def coverage(report: str, claim_texts: list[str]) -> tuple[int, list[tuple[int, str]]]:
    """(digit runs in the report, [(line number, kind) of each uncovered run])."""
    norm, spans, lines = normalise_lines(report)
    labels = date_time_labels(norm, update_spans(report, lines))
    gaps = uncovered_positions(norm, spans + labels, claim_texts)
    return sum(1 for _ in V1.NUMBER.finditer(norm)), [(line_of(lines, a), kind_of(norm, a, b)) for a, b in gaps]


# ----------------------------------------------------------------------------- the replaced fact
def git_tracked(root: Path, rel: str) -> bool:
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "--", rel], capture_output=True, text=True,
                             check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return True  # not a git checkout (e.g. a package export): presence is checked instead
    return bool(out.strip())


def ledger_rows(root: Path) -> list[dict] | None:
    """oracle / noncl rows of the workspace ledger, only their batch_id and workspace (None outside the workspace)."""
    sys.path.insert(0, str(root))
    from oracle_cls.paid import repo_workspace_ops  # noqa: E402 — the ops/ dir scripts/paid_batch.py records into
    ops = repo_workspace_ops(root)
    if ops is None:
        return None
    led = ops / "ledger" / "batches.jsonl"
    rows = [json.loads(x) for x in led.read_text().splitlines() if x.strip()] if led.is_file() else []
    return [{"batch_id": str(r.get("batch_id", "")), "workspace": r.get("workspace")} for r in rows
            if r.get("workspace") in ("oracle", "noncl")]


def settled_paid_fact(report: str, root: Path = ROOT, registered: dict[str, str] | None = None,
                      ledger: list[dict] | None | Callable[[], list[dict] | None] = ledger_rows) -> str:
    registered = SETTLED_PAID_RUNS if registered is None else registered
    norm = " ".join(report.split())
    for must in UPDATE_MUST:
        if must not in norm:
            return f"REPORT.md §4 lacks the dated update sentence {must!r}"
    found = sorted(str(x.relative_to(root)) for x in (root / "runs").glob("*/paid/*") if x.is_dir())
    if found != sorted(registered):
        extra = sorted(set(found) - set(registered))
        gone = sorted(set(registered) - set(found))
        return f"paid run folders differ from the registered settled ones (new: {extra}; missing: {gone})"
    ids: set[str] = set()
    for run in sorted(registered):
        for f in RUN_FILES:
            rel = f"{run}/{SUB_RUN}/{f}"
            fp = root / rel
            if not fp.is_file() or fp.stat().st_size == 0:
                return f"{rel} is missing or empty (not settled)"
            if not git_tracked(root, rel):
                return f"{rel} is not tracked by git"
        rows = (root / run / SUB_RUN / "batch_ids.jsonl").read_text(encoding="utf-8").splitlines()
        ids |= {str(json.loads(x).get("batch_id", "")) for x in rows if x.strip()}
    rows = ledger(root) if callable(ledger) else ledger
    if rows is None:
        return ""  # outside the workspace: only the folder checks apply
    names = {Path(r).name for r in registered}
    tasks = set(registered.values())
    for r in rows:
        bid = r["batch_id"]
        if bid in ids:
            continue  # a provider batch id recorded in one of the settled run folders
        if any(bid.startswith(f"settle-{t}-{nm}-") for t in tasks for nm in names):
            continue  # the settlement row of a registered run folder (oracle_cls/paid.py settlement id)
        kind = "settlement row" if bid.startswith("settle-") else "batch row"
        return f"a workspace-ledger {r['workspace']} {kind} does not belong to a registered settled run folder"
    return ""


SETTLED_FACT_ID = "settled paid batches: exactly the registered run folders, each settled, and REPORT.md §4 says so"


def facts() -> list[tuple[str, Callable[[str], str]]]:
    """The original facts in their order, with the paid-batch fact replaced (exactly one)."""
    out, replaced = [], 0
    for fid, fn in V1.FACTS:
        if fid == V1_PAID_FACT:
            out.append((SETTLED_FACT_ID, settled_paid_fact))
            replaced += 1
        else:
            out.append((fid, fn))
    if replaced != 1:
        raise RuntimeError(f"expected one original fact {V1_PAID_FACT!r}, replaced {replaced}")
    return out


# ----------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--report", default=str(ROOT / "REPORT.md"))
    ap.add_argument("--list", action="store_true", help="print every claim's rendered text")
    ap.add_argument("--no-git", action="store_true", help="skip the committed-source check")
    a = ap.parse_args(argv)
    report = Path(a.report).read_text(encoding="utf-8")
    norm, _spans, _lines = normalise_lines(report)

    code = 0
    print(f"REPORT: {a.report}")
    print(f"original check: {V1_PATH.relative_to(ROOT)} (loaded unchanged)")
    print(f"{'claim':<22} {'kind':<11} status  sources")
    all_texts: list[str] = []
    for c in V1.CLAIMS:
        c.texts, c.error = [], ""
        try:
            c.texts = c.derive()
        except Exception as e:  # noqa: BLE001 — report the derivation failure as a claim failure
            c.error = f"derivation failed: {type(e).__name__}: {e}"
        missing = [t for t in c.texts if " ".join(t.split()) not in norm]
        if missing:
            c.error = c.error or "not in REPORT.md: " + " | ".join(missing)
        status = "FAIL" if c.error else "ok"
        if c.error:
            code = code or 1
        print(f"{c.cid:<22} {c.kind:<11} {status:<7} {', '.join(c.sources)}")
        if c.error:
            print(f"    -> {c.error}")
        if a.list:
            for t in c.texts:
                print(f"       “{t}”")
        all_texts += [" ".join(t.split()) for t in c.texts]

    tokens, gaps = coverage(report, all_texts)
    kinds = Counter(k for _, k in gaps)
    print(f"\ncoverage: {tokens} digit runs in REPORT.md; uncovered: {len(gaps)} "
          f"(date/time {kinds.get('date/time', 0)}, other {kinds.get('other', 0)})")
    for no, k in gaps:
        print(f"    UNCOVERED line {no} ({k})")
    if gaps and not code:
        code = 2

    print()
    fs = facts()
    for fid, fn in fs:
        try:
            msg = fn(report)
        except Exception as e:  # noqa: BLE001
            msg = f"check failed: {type(e).__name__}: {e}"
        print(f"fact {'ok  ' if not msg else 'FAIL'} {fid}" + (f"\n    -> {msg}" if msg else ""))
        if msg and not code:
            code = 3

    if a.no_git:
        print("\ngit: skipped (--no-git)")
    else:
        sources = ({s for c in V1.CLAIMS for s in c.sources} | {V1.SANITY, SELF}
                   | {f"{r}/{SUB_RUN}/{f}" for r in SETTLED_PAID_RUNS for f in RUN_FILES})
        probs, ran = V1.git_problems(sources)
        print(f"\ngit: {'not a git checkout, skipped' if not ran else f'{len(sources)} sources, {len(probs)} problems'}")
        for x in probs:
            print(f"    {x}")
        if probs and not code:
            code = 4

    n_rec = sum(c.kind == "recomputed" for c in V1.CLAIMS)
    print(f"\n{len(V1.CLAIMS)} claims ({n_rec} recomputed, {len(V1.CLAIMS) - n_rec} read), {len(all_texts)} texts; "
          f"{len(fs)} facts; exit {code}")
    return code


if __name__ == "__main__":
    sys.exit(main())
