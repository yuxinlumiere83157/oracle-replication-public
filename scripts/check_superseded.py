#!/usr/bin/env python3
"""Superseded-file check (task ANCHOR-INPLACE; owner decision 2026-11-14 ~13:25, item 1).

A superseded file is superseded in place: it stays where it is, byte-identical (runs/ is append-only, nothing is moved
or deleted), and a SUPERSEDED.md beside it points to the current version (paths + SHA-256). Each such case is one entry
in REGISTRY below. The check fails when

  1. integrity: an old (superseded) or new (current) file is missing, no longer has its registered SHA-256, or is not
     tracked by git at its registered path; or the SUPERSEDED.md note is missing, untracked, or lacks one of the old
     paths, new paths or SHA-256 values;
  2. citations: a tracked file outside the allowed records cites a superseded file, by path (slash form, or a quoted
     path join such as "local-main-paired-212206" / "analysis") or by SHA-256 (the full value or any hex run starting
     with its first 8 digits).

Allowed records (per entry, `allow`, fnmatch patterns on the repo-relative path): the SUPERSEDED.md note, the run's
EXPLORATORY.md, task records under handoffs/ and reviews/ (dated records of what was true when they were written; the
HANDOFF.md index at the repo root is a living document and is checked), and this check with its test.
Untracked files and binary files (a NUL byte in the first 8,000 bytes, as git grep -I) are not scanned.

Run by `make test` through tests/test_check_superseded.py.
Usage: .venv/bin/python -I scripts/check_superseded.py [--root DIR] [--verbose]
Exit: 0 clean; 1 integrity problems or citations found; 2 not a git checkout.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REGISTRY = [
    {
        "id": "local-anchor-main-analysis",
        "decision": "owner decision 2026-11-14 ~13:25 item 1 (ANCHOR-INPLACE): supersede in place, no move, no guard "
                    "exception",
        "note": "runs/2026-11-13/local-main-paired-212206/analysis/SUPERSEDED.md",
        "old": {
            "runs/2026-11-13/local-main-paired-212206/analysis/analysis.json":
                "2d418b6aeeacec811d24f528d9e41de64a5a744170a498c4442f1a6c2687f8ef",
            "runs/2026-11-13/local-main-paired-212206/analysis/analysis.md":
                "1e79fccea7147110effc89d7b4df7db0b9334120ee49132033dd59def3deeab7",
        },
        "new": {
            "runs/2026-11-14/local-main-analysis-xr-f5/analysis.json":
                "8dd2a581a2a1264bb3228950a4591786efe4a9d731d83c7da6291721710d0f43",
            "runs/2026-11-14/local-main-analysis-xr-f5/analysis.md":
                "f72d617dfbdf8ea05e35e1e731f47da85eb412624da439cacd0fc07f1c755600",
        },
        # the old analysis folder or a file in it, by path: slash form, or a quoted path join ("..." / "..." or
        # "...", "..."). The folder's EXPLORATORY.md and SUPERSEDED.md are notes, not the analysis; the run folder
        # itself (raw outputs: samples.tsv, logs/, decode_gate.json, run_manifest.json) is still current.
        "needle": "local-main-paired-212206",
        "path_re": r"local-main-paired-212206(?:/|[\"']\s*[/,]\s*[\"'])analysis(?![\w-])"
                   r"(?![\"']?\s*[/,]\s*[\"']?(?:EXPLORATORY|SUPERSEDED)\.md)",
        "allow": [
            "runs/2026-11-13/local-main-paired-212206/analysis/SUPERSEDED.md",
            "runs/2026-11-13/local-main-paired-212206/analysis/EXPLORATORY.md",
            "handoffs/*",
            "reviews/*",
            "scripts/check_superseded.py",
            "tests/test_check_superseded.py",
        ],
    },
]


class NotAGitCheckout(RuntimeError):
    pass


@dataclass(frozen=True)
class Hit:
    entry: str
    path: str
    line: int
    kind: str          # "path" or "sha256"
    text: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: [{self.entry}, {self.kind}] {self.text}"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def repo_root(start: Path) -> Path:
    r = subprocess.run(["git", "-C", str(start), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode != 0:
        raise NotAGitCheckout(f"{start}: not a git checkout ({r.stderr.strip()})")
    return Path(r.stdout.strip()).resolve()


def tracked_files(root: Path) -> list[str]:
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True)
    if r.returncode != 0:
        raise NotAGitCheckout(f"{root}: git ls-files failed ({r.stderr.decode(errors='replace').strip()})")
    return [p for p in r.stdout.decode("utf-8", errors="surrogateescape").split("\0") if p]


def verify(root: Path, tracked: set[str], registry: list[dict] = REGISTRY) -> list[str]:
    """Integrity problems: registered bytes, tracking, and the SUPERSEDED.md note."""
    problems: list[str] = []
    for e in registry:
        for side in ("old", "new"):
            for rel, want in e[side].items():
                p = root / rel
                if not p.is_file():
                    problems.append(f"{e['id']}: {side} file missing: {rel}")
                    continue
                got = sha256(p)
                if got != want:
                    problems.append(f"{e['id']}: {side} file {rel} has SHA-256 {got}, registered {want}")
                if rel not in tracked:
                    problems.append(f"{e['id']}: {side} file not tracked by git at {rel}")
        note = root / e["note"]
        if not note.is_file():
            problems.append(f"{e['id']}: note missing: {e['note']}")
            continue
        if e["note"] not in tracked:
            problems.append(f"{e['id']}: note not tracked by git: {e['note']}")
        text = note.read_text(encoding="utf-8", errors="replace")
        for needle in [*e["old"], *e["new"], *e["old"].values(), *e["new"].values()]:
            if needle not in text:
                problems.append(f"{e['id']}: note {e['note']} lacks {needle}")
    return problems


def _compiled(e: dict) -> tuple[list[bytes], list[tuple[str, re.Pattern]]]:
    needles = [e["needle"].lower().encode()] + [sha[:8].encode() for sha in e["old"].values()]
    pats = [("path", re.compile(e["path_re"]))]
    pats += [("sha256", re.compile(rf"(?<![0-9a-f]){sha[:8]}[0-9a-f]*", re.I)) for sha in e["old"].values()]
    return needles, pats


def allowed(rel: str, e: dict) -> bool:
    return any(fnmatch.fnmatchcase(rel, pat) for pat in e["allow"])


def scan(root: Path, files: list[str], registry: list[dict] = REGISTRY) -> tuple[list[Hit], list[Hit]]:
    """(citations outside the allowed records, citations inside them)."""
    comp = [(e, *_compiled(e)) for e in registry]
    bad: list[Hit] = []
    ok: list[Hit] = []
    for rel in files:
        p = root / rel
        if not p.is_file() or p.is_symlink():
            continue
        data = p.read_bytes()
        if b"\0" in data[:8000]:
            continue
        low = data.lower()
        live = [(e, pats) for e, needles, pats in comp if any(n in low for n in needles)]
        if not live:
            continue
        text = data.decode("utf-8", errors="replace")
        lines = text.splitlines()
        for e, pats in live:
            seen: set[tuple[int, str]] = set()
            for kind, pat in pats:
                for m in pat.finditer(text):
                    ln = text.count("\n", 0, m.start()) + 1
                    if (ln, kind) in seen:
                        continue
                    seen.add((ln, kind))
                    excerpt = lines[ln - 1].strip() if ln - 1 < len(lines) else ""
                    hit = Hit(e["id"], rel, ln, kind, excerpt[:160])
                    (ok if allowed(rel, e) else bad).append(hit)
    return bad, ok


def run(root: Path, registry: list[dict] = REGISTRY) -> tuple[list[str], list[Hit], list[Hit], int]:
    root = repo_root(root)
    files = tracked_files(root)
    problems = verify(root, set(files), registry)
    bad, ok = scan(root, files, registry)
    return problems, bad, ok, len(files)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="repository (default: this repo)")
    ap.add_argument("--verbose", action="store_true", help="also list citations inside the allowed records")
    a = ap.parse_args(argv)
    try:
        problems, bad, ok, n = run(Path(a.root))
    except NotAGitCheckout as exc:
        print(f"check_superseded: {exc}", file=sys.stderr)
        return 2
    n_sha = sum(len(e["old"]) + len(e["new"]) for e in REGISTRY)
    for p in problems:
        print(f"INTEGRITY: {p}")
    for h in bad:
        print(f"CITES SUPERSEDED: {h}")
    if a.verbose:
        for h in ok:
            print(f"allowed record: {h}")
    print(f"check_superseded: {n} tracked files scanned; {len(REGISTRY)} registry entries, {n_sha} SHA-256 values; "
          f"{len(problems)} integrity problems; {len(bad)} citations outside allowed records "
          f"({len(ok)} inside allowed records)")
    for e in REGISTRY:
        if bad:
            print(f"  {e['id']}: cite the current version instead: {', '.join(e['new'])} (see {e['note']})")
    return 1 if problems or bad else 0


if __name__ == "__main__":
    sys.exit(main())
