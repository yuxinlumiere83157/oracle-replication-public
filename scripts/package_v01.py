#!/usr/bin/env python3
"""REPL-PACKAGE-PREP: replication package v0.1 for layers 1-2 (package/v0.1/).

Two commands:

  .venv/bin/python -I scripts/package_v01.py manifest --write | --check [--quick] [--data-root DIR]
      package/v0.1/MANIFEST.tsv: every input and every pinned output of layers 1-2 (path, size, md5, sha256,
      source, licence, used by, rebuilt by). Data files live outside the repository under ~/data/oracle-replication/
      and are never copied into git. `make package-manifest` = --write.

  .venv/bin/python -I scripts/package_v01.py check [--quick] [--network] [--keep DIR] [--only a,b] [--list]
      The one command of the package (`make package-check`). Check mode only: it verifies the data against the
      Zenodo API metadata and the manifest, reruns `make audit-probe`, the item counts, `make audit`, `make sanity`
      and the layer-2 checks into a temporary directory, and compares every rebuilt table byte for byte with the
      committed one. It never writes inside the repository (--keep must be outside it).
      --quick    skips what reads the 17.9 GB extracted inputs (WA probe, item counts, hashing that tree; ~2 min);
      --network  adds the layer-2 Hugging Face re-fetch (scripts/layer2_hf_revisions.py --check; read-only GETs,
                 no account); off by default, so the default check is offline;
      --only     runs the named steps only; --list prints the steps and their commands without running them.

Exit codes: 0 every selected step passed; 1 a step failed or a rebuilt file differs from the committed one;
2 an input is missing (e.g. no ~/data/oracle-replication on this machine) and nothing failed.

Hashes: md5 and sha256 of each file; a tree (directory) gets sha256 over the sorted lines
"<path relative to the tree>\\t<bytes>\\t<sha256>\\n" of its files (.DS_Store and __MACOSX/ excluded; for a tree in
the repository, the files git tracks).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "package" / "v0.1"
MANIFEST = PKG / "MANIFEST.tsv"
DEFAULT_DATA = Path.home() / "data" / "oracle-replication"
DATA_PREFIX = "~/data/oracle-replication/"
ZENODO_API = "runs/2026-11-13/zenodo_api/record_23347378_latest.json"
ZEN_URL = "https://zenodo.org/api/records/23347378/files/{}/content"
AUDIT_REF = "runs/2026-11-14/b_audit_next2"  # the committed `make audit` run (B-GEN-NEXT2; B5-DRAFT cmp-verified)
LAYER2 = "runs/2026-11-14/layer2"
ZIPS = ("gitbug_classes", "input_datasets", "input_mbert", "mutants_killed")
EXCLUDE_NAMES = {".DS_Store"}

LIC_SRC = "CC-BY-4.0 (source package, Zenodo 23347378)"
LIC_WORK = "CC-BY-4.0 (this work; derived from the source package)"
COLS = ["id", "location", "path", "kind", "n_files", "bytes", "md5", "sha256", "source", "licence", "used_by",
        "rebuilt_by"]


@dataclass
class Item:
    id: str
    location: str  # "data" (outside git, under the data root) or "repo" (committed)
    rel: str  # relative to the data root or the repository root
    kind: str  # "file" or "tree"
    source: str
    licence: str
    used_by: str
    rebuilt_by: str
    heavy: bool = False  # hashed only without --quick

    def display(self) -> str:
        p = (DATA_PREFIX + self.rel) if self.location == "data" else self.rel
        return p + ("/" if self.kind == "tree" else "")


def _zen(key: str, used_by: str, rebuilt_by: str = "check: zenodo-md5 (size, md5 = Zenodo API)") -> Item:
    return Item(f"Z-{key.split('.')[0]}", "data", f"23347378/{key}", "file", ZEN_URL.format(key), LIC_SRC, used_by,
                rebuilt_by)


ITEMS: list[Item] = [
    # ---- source package (Zenodo record 23347378), as downloaded
    _zen("README.md", "not read by layers 1-2 (the authors' README)"),
    _zen("gitbug_classes.zip", "extracted to X-gitbug_classes"),
    _zen("input_datasets.zip", "extracted to X-input_datasets"),
    _zen("input_mbert.zip", "not used by layers 1-2"),
    _zen("mutants_killed.zip", "extracted to X-mutants_killed"),
    # ---- extracted copies actually read by the scripts
    Item("X-mutants_killed", "data", "23347378-extracted/mutants_killed/mutants_killed", "tree",
         "unzip of Z-mutants_killed", LIC_SRC, "make audit; make sanity (RQ4: v2 Table 6, v1 Table V)",
         "check: extracted (names, sizes = zip entries)"),
    Item("X-gitbug_classes", "data", "23347378-extracted/gitbug_classes/gitbug_classes", "tree",
         "unzip of Z-gitbug_classes", LIC_SRC, "make audit (GitBug-Java bug and project counts)",
         "check: extracted (names, sizes = zip entries)"),
    Item("X-input_datasets", "data", "23347378-extracted/input_datasets/input_datasets", "tree",
         "unzip of Z-input_datasets", LIC_SRC, "make audit-probe; scripts/count_items.py (inputs of R-wa-probe, "
         "R-item-counts)", "check: extracted (names, sizes = zip entries)", heavy=True),
    # ---- paper copies (reference only, not redistributed)
    Item("P-v1-html", "data", "paper/2410.21136v1.html", "file",
         "https://arxiv.org/html/2410.21136v1 (fetched 2026-11-13)", "not recorded here (copy not redistributed)",
         "make audit (scripts/b_audit_paper.py: v1 tables and quotes)", "-"),
    Item("P-v1-pdf", "data", "paper/2410.21136v1.pdf", "file", "arXiv 2410.21136v1, PDF (fetched 2026-11-13)",
         "not recorded here (copy not redistributed)", "make audit (PDF page numbers via pdftotext)", "-"),
    Item("P-v2-html", "data", "paper/2410.21136v2.html", "file",
         "https://arxiv.org/html/2410.21136v2 (fetched 2026-11-13)",
         "CC-BY-4.0 (arXiv; docs/paper_notes.md; copy not redistributed)",
         "make audit (scripts/b_audit_paper.py: v2 tables and quotes)", "-"),
    Item("P-v2-pdf", "data", "paper/2410.21136v2.pdf", "file", "arXiv 2410.21136v2, PDF (fetched 2026-11-13)",
         "CC-BY-4.0 (arXiv; docs/paper_notes.md; copy not redistributed)",
         "make audit (PDF page numbers via pdftotext)", "-"),
    # ---- layer-2 public web sources (saved copies; URLs and hashes in L2-web-sources)
    Item("W-layer2-web", "data", "layer2_web", "tree", "public web pages, one row each in L2-web-sources",
         "each publisher's terms (not redistributed)", "replication/layer2.md (layer 2)",
         "check: layer2-offline (sha256 of every copy = L2-web-sources)"),
    # ---- committed inputs
    Item("R-zenodo-api", "repo", ZENODO_API, "file", "Zenodo API record 23347378 (fetched 2026-11-13)",
         "Zenodo record metadata", "check: zenodo-md5 (sizes, md5, licence id)", "pinned (download-time metadata)"),
    Item("R-item-counts", "repo", "runs/2026-11-13/item_counts.tsv", "file",
         "scripts/count_items.py on X-input_datasets (P1)", LIC_WORK, "make audit (--counts)",
         "check: item-counts (full mode only)"),
    Item("R-wa-probe", "repo", "runs/2026-11-13/b_audit/wa_probe.tsv", "file",
         "make audit-probe on X-input_datasets (P9)", LIC_WORK, "make audit; make sanity",
         "check: wa-probe (full mode only)"),
    Item("R-sample", "repo", "runs/2026-11-13/sample/sample_manifest.tsv.gz", "file",
         "make sample on X-input_datasets (seeded; P4)", LIC_WORK, "make audit (strata)",
         "pinned (make sample, not part of the check)"),
    Item("R-bgen", "repo", "runs/2026-11-14/bgen", "tree",
         "B-GEN, B-GEN-NEXT, B-GEN-NEXT2: PIT reruns of 3 rebuilt repositories in Docker "
         "(docs/generation_feasibility.md)", LIC_WORK, "make audit (generation-task rows GEN-*)",
         "pinned (Docker rebuild per docs/generation_feasibility.md §3, §7.4, §8.3; not part of the check)"),
    Item("R-paper-values", "repo", "runs/2026-11-14/b_audit_ledger_rev/paper_values.json", "file",
         "scripts/b_audit_paper.py on P-v1-*, P-v2-* (LEDGER-REV)", LIC_WORK, "make sanity (SANITY_PAPER)",
         "check: audit (= rebuilt paper_values.json)"),
    # ---- layer-1 outputs
    Item("O-ledger", "repo", "replication/discrepancy_ledger.csv", "file", "make audit", LIC_WORK,
         "results/sanity_check.md; REPORT.md §1-2", "check: audit"),
    Item("O-sanity", "repo", "results/sanity_check.md", "file", "make sanity", LIC_WORK, "REPORT.md §2",
         "check: sanity"),
] + [
    Item(f"O-audit-{f.split('.')[0]}", "repo", f"{AUDIT_REF}/{f}", "file", "make audit (B-GEN-NEXT2 run)", LIC_WORK,
         use, "check: audit")
    for f, use in (("paper_values.json", "make audit (paper numbers parsed from the HTML copies)"),
                   ("table6_recompute.tsv", "REPORT.md §2.2 (Table 6, both conventions)"),
                   ("rq4_denominators.tsv", "REPORT.md §2.2 (non-modal counts, sensitivity)"),
                   ("derivations.txt", "make audit log of derived counts"),
                   ("strata_published.tsv", "replication/contamination_split.md"),
                   ("strata_sample.tsv", "replication/contamination_split.md"))
] + [
    # ---- layer 2
    Item("L2-doc", "repo", "replication/layer2.md", "file", "LAYER2 (written record; sources W01 onwards)",
         LIC_WORK, "REPORT.md §3", "pinned (text); check: layer2-offline"),
    Item("L2-hf-revisions", "repo", f"{LAYER2}/hf_revisions.tsv", "file",
         "scripts/layer2_hf_revisions.py (Hugging Face public API, LAYER2)", LIC_WORK, "replication/layer2.md",
         "check: layer2-offline (head, commit count); layer2-network (full re-fetch)"),
    Item("L2-hf-commits", "repo", f"{LAYER2}/hf_commits", "tree",
         "scripts/layer2_hf_revisions.py (commit id, date, title per repository)", "Hugging Face API metadata",
         "L2-hf-revisions", "check: layer2-offline"),
    Item("L2-web-sources", "repo", f"{LAYER2}/web_sources.tsv", "file", "LAYER2 source log (URL, time, sha256)",
         LIC_WORK, "replication/layer2.md", "check: layer2-offline"),
]


# ---------------------------------------------------------------------------------------------------- hashing
def file_digests(p: Path) -> tuple[int, str, str]:
    md5, sha = hashlib.md5(), hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            md5.update(chunk)
            sha.update(chunk)
    return p.stat().st_size, md5.hexdigest(), sha.hexdigest()


def sha256_file(p: Path) -> str:
    return file_digests(p)[2]


def tree_files(base: Path, git_tracked: bool) -> list[str]:
    if git_tracked:
        out = subprocess.run(["git", "ls-files", "-z", "--", str(base.relative_to(ROOT))], cwd=ROOT,
                             capture_output=True, check=True).stdout.decode()
        return sorted(str(Path(p).relative_to(base.relative_to(ROOT)).as_posix()) for p in out.split("\0") if p)
    files = []
    for d, dirs, names in os.walk(base):
        dirs[:] = [x for x in dirs if x != "__MACOSX"]
        for n in names:
            if n not in EXCLUDE_NAMES:
                files.append((Path(d) / n).relative_to(base).as_posix())
    return sorted(files)


def tree_digest(base: Path, git_tracked: bool, hash_files: bool = True) -> tuple[int, int, str]:
    h = hashlib.sha256()
    n = total = 0
    for rel in tree_files(base, git_tracked):
        p = base / rel
        size = p.stat().st_size
        n, total = n + 1, total + size
        if hash_files:
            h.update(f"{rel}\t{size}\t{sha256_file(p)}\n".encode())
    return n, total, (h.hexdigest() if hash_files else "-")


# ---------------------------------------------------------------------------------------------------- manifest
def item_path(it: Item, data_root: Path) -> Path:
    return (data_root if it.location == "data" else ROOT) / it.rel


def manifest_row(it: Item, data_root: Path, quick: bool) -> dict | None:
    """The manifest row of one item, or None if it is missing on this machine."""
    p = item_path(it, data_root)
    row = dict(id=it.id, location=it.location, path=it.display(), kind=it.kind, source=it.source,
               licence=it.licence, used_by=it.used_by, rebuilt_by=it.rebuilt_by)
    if it.kind == "file":
        if not p.is_file():
            return None
        size, md5, sha = file_digests(p)
        row.update(n_files="1", bytes=str(size), md5=md5, sha256=sha)
    else:
        if not p.is_dir():
            return None
        n, total, digest = tree_digest(p, it.location == "repo", hash_files=not (quick and it.heavy))
        row.update(n_files=str(n), bytes=str(total), md5="-", sha256=digest)
    return row


def render(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, delimiter="\t", lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def read_manifest(path: Path = MANIFEST) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def manifest_check(data_root: Path, quick: bool) -> tuple[str, list[str]]:
    """Compare MANIFEST.tsv with the files on this machine. Returns (status, details)."""
    if not MANIFEST.is_file():
        return "FAIL", [f"{MANIFEST.relative_to(ROOT)} missing"]
    committed = {r["id"]: r for r in read_manifest()}
    bad, missing = [], []
    if set(committed) != {it.id for it in ITEMS}:
        bad.append(f"manifest ids differ from scripts/package_v01.py ITEMS: "
                   f"{sorted(set(committed) ^ {it.id for it in ITEMS})}")
    for it in ITEMS:
        row = manifest_row(it, data_root, quick)
        if row is None:
            missing.append(f"{it.id}: {it.display()} not present")
            continue
        old = committed.get(it.id)
        if old is None:
            continue
        for c in COLS:
            if c == "sha256" and row[c] == "-" and quick and it.heavy:
                continue  # --quick: size and file count only for the 17.9 GB tree
            if row[c] != old[c]:
                bad.append(f"{it.id}: {c} {old[c]!r} -> {row[c]!r}")
    if bad:
        return "FAIL", bad + missing
    if missing:
        return "MISSING", missing
    return "PASS", [f"{len(ITEMS)} rows" + (" (X-input_datasets: count and size only, --quick)" if quick else "")]


# ---------------------------------------------------------------------------------------------------- check steps
@dataclass
class Ctx:
    data: Path
    tmp: Path
    quick: bool
    network: bool
    py: str = sys.executable
    log: list[str] = field(default_factory=list)


@dataclass
class Step:
    name: str
    what: str
    needs: tuple[str, ...]  # data-root relative paths that must exist
    full_only: bool = False
    network: bool = False

    def command(self, c: Ctx) -> str:
        return CMDS[self.name](c)


def _run(cmd: list[str], c: Ctx) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    c.log.append(f"$ {' '.join(cmd)}\n[exit {r.returncode}]\n{r.stdout}{r.stderr}")
    return r


def _cmp(rebuilt: Path, committed_rel: str) -> str | None:
    """None if equal, else a one-line description of the first difference."""
    ref = ROOT / committed_rel
    if not rebuilt.is_file():
        return f"{committed_rel}: not rebuilt"
    a, b = rebuilt.read_bytes(), ref.read_bytes()
    if a == b:
        return None
    la, lb = a.decode("utf-8", "replace").splitlines(), b.decode("utf-8", "replace").splitlines()
    for i, (x, y) in enumerate(zip(la, lb), 1):
        if x != y:
            return f"{committed_rel}: differs from line {i}"
    return f"{committed_rel}: differs in length ({len(la)} vs {len(lb)} lines)"


def _cmp_paper_values(rebuilt: Path, committed_rel: str, data: Path) -> str | None:
    """Like _cmp, except for the one machine-dependent field of paper_values.json: `source_dir`, the absolute path
    of the paper copies (b_audit_paper.py writes it; the committed value is this machine's ~/data path). Equal if the
    files are byte-identical, or if every other field is equal and the rebuilt source_dir is this run's paper dir."""
    d = _cmp(rebuilt, committed_rel)
    if d is None or not rebuilt.is_file():
        return d
    a = json.loads(rebuilt.read_text(encoding="utf-8"))
    b = json.loads((ROOT / committed_rel).read_text(encoding="utf-8"))
    sa, sb = a.pop("source_dir", None), b.pop("source_dir", None)
    if sa == str(data / "paper") and sb is not None and a == b:
        return None
    return d


def _make(target: str, c: Ctx, **vars_: str) -> list[str]:
    return ["make", "-s", target] + [f"{k}={v}" for k, v in vars_.items()]


def _extracted(c: Ctx) -> Path:
    return c.data / "23347378-extracted"


CMDS = {
    "zenodo-md5": lambda c: f"{c.py} -I scripts/verify_package.py {ZENODO_API} {c.data}/23347378 "
                            "(+ licence id cc-by-4.0 in the API record)",
    "manifest": lambda c: "scripts/package_v01.py manifest --check" + (" --quick" if c.quick else ""),
    "extracted": lambda c: "compare each extracted tree with its zip's entries (names, sizes)",
    "wa-probe": lambda c: " ".join(_make("audit-probe", c, AUDIT_OUT=f"{c.tmp}/probe",
                                         DATA=f"{_extracted(c)}/input_datasets/input_datasets")),
    "item-counts": lambda c: f"{c.py} -I scripts/count_items.py {_extracted(c)}/input_datasets/input_datasets "
                             f"--out {c.tmp}/item_counts.tsv",
    "audit": lambda c: " ".join(_make("audit", c, AUDIT_OUT=f"{c.tmp}/audit",
                                      AUDIT_LEDGER=f"{c.tmp}/audit/discrepancy_ledger.csv", PAPER=f"{c.data}/paper",
                                      EXTRACTED=str(_extracted(c)))),
    "sanity": lambda c: " ".join(_make("sanity", c, SANITY_OUT=f"{c.tmp}/sanity/sanity_check.md",
                                       EXTRACTED=str(_extracted(c)))),
    "layer2-offline": lambda c: f"recompute head_rev, head_date, n_commits of {LAYER2}/hf_revisions.tsv from "
                                f"{LAYER2}/hf_commits/; sha256 of every web source copy under {c.data}/layer2_web",
    "layer2-network": lambda c: f"{c.py} -I scripts/layer2_hf_revisions.py --out {LAYER2} --check",
}

STEPS: list[Step] = [
    Step("zenodo-md5", "source package files = Zenodo API metadata (size, md5); licence id", ("23347378",)),
    Step("manifest", "package/v0.1/MANIFEST.tsv = size, md5, sha256 of every listed file and tree", ()),
    Step("extracted", "extracted copies = zip entries (names, sizes)", ("23347378", "23347378-extracted")),
    Step("wa-probe", "make audit-probe -> runs/2026-11-13/b_audit/wa_probe.tsv",
         ("23347378-extracted/input_datasets/input_datasets",), full_only=True),
    Step("item-counts", "scripts/count_items.py -> runs/2026-11-13/item_counts.tsv",
         ("23347378-extracted/input_datasets/input_datasets",), full_only=True),
    Step("audit", f"make audit -> replication/discrepancy_ledger.csv + 6 files of {AUDIT_REF}/ + "
                  "R-paper-values", ("paper", "23347378-extracted/mutants_killed/mutants_killed",
                                     "23347378-extracted/gitbug_classes/gitbug_classes")),
    Step("sanity", "make sanity -> results/sanity_check.md", ("23347378-extracted/mutants_killed/mutants_killed",)),
    Step("layer2-offline", "layer-2 revision table vs saved commit lists; web source copies vs their sha256", ()),
    Step("layer2-network", "scripts/layer2_hf_revisions.py --check (Hugging Face re-fetch)", (), network=True),
]


def do_zenodo(c: Ctx) -> tuple[str, list[str]]:
    r = _run([c.py, "-I", "scripts/verify_package.py", ZENODO_API, str(c.data / "23347378")], c)
    rec = json.loads((ROOT / ZENODO_API).read_text(encoding="utf-8"))
    lic = (rec.get("metadata", {}).get("license") or {}).get("id")
    det = [f"verify_package.py exit {r.returncode}", f"licence id {lic}", f"doi {rec.get('doi')}"]
    ok = r.returncode == 0 and lic == "cc-by-4.0" and rec.get("doi") == "10.5281/zenodo.23347378"
    return ("PASS" if ok else "FAIL"), det


def do_manifest(c: Ctx) -> tuple[str, list[str]]:
    return manifest_check(c.data, c.quick)


def do_extracted(c: Ctx) -> tuple[str, list[str]]:
    det, bad = [], False
    for name in ZIPS:
        z, base = c.data / "23347378" / f"{name}.zip", _extracted(c) / name
        if not z.is_file() or not base.is_dir():
            return "MISSING", [f"{z} or {base} not present"]
        with zipfile.ZipFile(z) as zf:
            want = {i.filename: i.file_size for i in zf.infolist()
                    if not i.is_dir() and not i.filename.startswith("__MACOSX/")
                    and Path(i.filename).name not in EXCLUDE_NAMES}
        have = {rel: (base / rel).stat().st_size for rel in tree_files(base, git_tracked=False)}
        diff = sorted(k for k in set(want) | set(have) if want.get(k) != have.get(k))
        bad |= bool(diff)
        det.append(f"{name}: {len(want)} zip entries, {len(have)} files" + (f", {len(diff)} differ: {diff[:3]}"
                                                                              if diff else ", equal"))
    return ("FAIL" if bad else "PASS"), det


def do_wa_probe(c: Ctx) -> tuple[str, list[str]]:
    r = _run(_make("audit-probe", c, AUDIT_OUT=f"{c.tmp}/probe",
                   DATA=f"{_extracted(c)}/input_datasets/input_datasets"), c)
    d = _cmp(c.tmp / "probe" / "wa_probe.tsv", "runs/2026-11-13/b_audit/wa_probe.tsv")
    return ("PASS" if r.returncode == 0 and d is None else "FAIL"), [f"make exit {r.returncode}", d or "byte-identical"]


def do_item_counts(c: Ctx) -> tuple[str, list[str]]:
    r = _run([c.py, "-I", "scripts/count_items.py", f"{_extracted(c)}/input_datasets/input_datasets",
              "--out", f"{c.tmp}/item_counts.tsv"], c)
    d = _cmp(c.tmp / "item_counts.tsv", "runs/2026-11-13/item_counts.tsv")
    return ("PASS" if r.returncode == 0 and d is None else "FAIL"), [f"exit {r.returncode}", d or "byte-identical"]


def do_audit(c: Ctx) -> tuple[str, list[str]]:
    out = c.tmp / "audit"
    r = _run(_make("audit", c, AUDIT_OUT=str(out), AUDIT_LEDGER=str(out / "discrepancy_ledger.csv"),
                   PAPER=str(c.data / "paper"), EXTRACTED=str(_extracted(c))), c)
    diffs = [_cmp(out / "discrepancy_ledger.csv", "replication/discrepancy_ledger.csv"),
             _cmp_paper_values(out / "paper_values.json", "runs/2026-11-14/b_audit_ledger_rev/paper_values.json",
                               c.data),
             _cmp_paper_values(out / "paper_values.json", f"{AUDIT_REF}/paper_values.json", c.data)]
    diffs += [_cmp(out / f, f"{AUDIT_REF}/{f}") for f in ("table6_recompute.tsv", "rq4_denominators.tsv",
                                                           "derivations.txt", "strata_published.tsv",
                                                           "strata_sample.tsv")]
    diffs = [d for d in diffs if d]
    return ("PASS" if r.returncode == 0 and not diffs else "FAIL"), (
        [f"make exit {r.returncode}"] + (diffs or ["ledger, paper values and 6 run files byte-identical "
                                                   "(paper_values.json: except its source_dir path, if elsewhere)"]))


def do_sanity(c: Ctx) -> tuple[str, list[str]]:
    out = c.tmp / "sanity" / "sanity_check.md"
    r = _run(_make("sanity", c, SANITY_OUT=str(out), EXTRACTED=str(_extracted(c))), c)
    d = _cmp(out, "results/sanity_check.md")
    return ("PASS" if r.returncode == 0 and d is None else "FAIL"), [f"make exit {r.returncode}", d or "byte-identical"]


def do_layer2_offline(c: Ctx) -> tuple[str, list[str]]:
    det, bad, missing = [], [], []
    with open(ROOT / LAYER2 / "hf_revisions.tsv", newline="", encoding="utf-8") as f:
        revs = list(csv.DictReader(f, delimiter="\t"))
    for r in revs:
        commits = json.loads((ROOT / LAYER2 / "hf_commits" / (r["repo"].split("/")[1] + ".json")).read_text())
        asc = sorted(commits, key=lambda x: x["date"])
        got = (asc[-1]["id"], asc[-1]["date"], str(len(asc)), r["release_rev"] in {x["id"] for x in asc})
        if got != (r["head_rev"], r["head_date"], r["n_commits"], True):
            bad.append(f"{r['repo']}: saved commit list gives {got[:3]}, release in list {got[3]}")
    det.append(f"hf_revisions.tsv: {len(revs)} repositories, head/date/count from saved commit lists"
               + (" differ" if bad else " equal"))
    with open(ROOT / LAYER2 / "web_sources.tsv", newline="", encoding="utf-8") as f:
        web = list(csv.DictReader(f, delimiter="\t"))
    n_ok = 0
    for w in web:
        loc = w["local_copy (outside repo)"]
        if not loc.startswith(DATA_PREFIX):
            bad.append(f"{w['id']}: local copy outside {DATA_PREFIX}: {loc}")
            continue
        p = c.data / loc[len(DATA_PREFIX):]
        if not p.is_file():
            missing.append(f"{w['id']}: {loc}")
            continue
        size, _, sha = file_digests(p)
        if (str(size), sha) != (w["bytes"], w["sha256"]):
            bad.append(f"{w['id']}: {loc} size/sha256 differ from web_sources.tsv")
        else:
            n_ok += 1
    det.append(f"web sources: {n_ok} of {len(web)} local copies match their sha256"
               + (f", {len(missing)} not present" if missing else ""))
    if bad:
        return "FAIL", det + bad
    if missing:
        return "MISSING", det + missing[:5]
    return "PASS", det


def do_layer2_network(c: Ctx) -> tuple[str, list[str]]:
    r = _run([c.py, "-I", "scripts/layer2_hf_revisions.py", "--out", LAYER2, "--check"], c)
    lines = (r.stdout.strip() or r.stderr.strip()).splitlines()
    return ("PASS" if r.returncode == 0 else "FAIL"), [f"exit {r.returncode}", (lines[0] if lines else "")[:200]]


RUNNERS = {"zenodo-md5": do_zenodo, "manifest": do_manifest, "extracted": do_extracted, "wa-probe": do_wa_probe,
           "item-counts": do_item_counts, "audit": do_audit, "sanity": do_sanity,
           "layer2-offline": do_layer2_offline, "layer2-network": do_layer2_network}


def selected(steps: list[Step], quick: bool, network: bool, only: set[str] | None) -> list[tuple[Step, str | None]]:
    """(step, reason it is skipped or None)."""
    out = []
    for s in steps:
        if only is not None:
            out.append((s, None if s.name in only else "not in --only"))
        elif s.full_only and quick:
            out.append((s, "--quick"))
        elif s.network and not network:
            out.append((s, "needs --network"))
        else:
            out.append((s, None))
    return out


def run_check(data: Path, quick: bool, network: bool, keep: Path | None, only: set[str] | None,
              list_only: bool = False) -> tuple[int, list[dict], list[str]]:
    with tempfile.TemporaryDirectory(prefix="pkg-v01-") as td:
        tmp = keep if keep is not None else Path(td)
        tmp.mkdir(parents=True, exist_ok=True)
        c = Ctx(data=data, tmp=tmp, quick=quick, network=network)
        results = []
        for s, skip in selected(STEPS, quick, network, only):
            row = dict(step=s.name, what=s.what, command=s.command(c), status="", seconds="", detail="")
            if skip:
                row.update(status="SKIP", detail=skip)
            elif list_only:
                row.update(status="WOULD RUN")
            elif any(not (data / n).exists() for n in s.needs):
                row.update(status="MISSING", detail="; ".join(f"{DATA_PREFIX}{n} not present"
                                                               for n in s.needs if not (data / n).exists()))
            else:
                print(f"[package-check] {s.name} ...", file=sys.stderr, flush=True)
                t0 = time.time()
                try:
                    status, det = RUNNERS[s.name](c)
                except Exception as e:  # a crashed step is a failed step, reported, not a traceback
                    status, det = "FAIL", [f"{type(e).__name__}: {e}"]
                row.update(status=status, seconds=f"{time.time() - t0:.1f}", detail="; ".join(det))
            results.append(row)
        if keep is not None and not list_only:
            (tmp / "commands.log").write_text("\n".join(c.log) + "\n", encoding="utf-8")
        log = c.log
    st = {r["status"] for r in results}
    code = 1 if "FAIL" in st else 2 if "MISSING" in st else 0
    return code, results, log


def report(results: list[dict], code: int, data: Path, quick: bool, network: bool) -> str:
    home = str(Path.home())
    shown = "~" + str(data)[len(home):] if str(data).startswith(home) else str(data)
    L = [f"# package v0.1 check (layers 1-2): exit {code}", "",
         f"data root: {shown}; mode: {'quick' if quick else 'full'}, {'network' if network else 'offline'}", "",
         "| step | status | seconds | detail |", "| --- | --- | --- | --- |"]
    L += [f"| {r['step']} | {r['status']} | {r['seconds']} | {r['detail'].replace('|', '/')} |" for r in results]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("manifest")
    g = m.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    m.add_argument("--quick", action="store_true")
    m.add_argument("--data-root", default=str(DEFAULT_DATA))
    k = sub.add_parser("check")
    k.add_argument("--quick", action="store_true")
    k.add_argument("--network", action="store_true")
    k.add_argument("--keep")
    k.add_argument("--only", help="comma-separated step names: " + ",".join(s.name for s in STEPS))
    k.add_argument("--list", action="store_true")
    k.add_argument("--data-root", default=str(DEFAULT_DATA))
    a = ap.parse_args(argv)
    data = Path(os.path.expanduser(a.data_root))

    if a.cmd == "manifest":
        if a.check:
            status, det = manifest_check(data, a.quick)
            print(f"manifest check: {status}")
            for d in det:
                print("  " + d)
            return {"PASS": 0, "FAIL": 1, "MISSING": 2}[status]
        rows, missing = [], []
        for it in ITEMS:
            row = manifest_row(it, data, quick=False)
            (rows.append(row) if row else missing.append(it.display()))
        if missing:
            print("cannot write the manifest, missing: " + ", ".join(missing), file=sys.stderr)
            return 2
        PKG.mkdir(parents=True, exist_ok=True)
        MANIFEST.write_text(render(rows), encoding="utf-8")
        print(f"wrote {MANIFEST.relative_to(ROOT)}: {len(rows)} rows")
        return 0

    only = set(a.only.split(",")) if a.only else None
    if only and not only <= {s.name for s in STEPS}:
        print(f"unknown step(s): {sorted(only - {s.name for s in STEPS})}", file=sys.stderr)
        return 2
    keep = None
    if a.keep:
        keep = Path(a.keep).resolve()
        if keep == ROOT.resolve() or ROOT.resolve() in keep.parents:
            print("--keep must be outside the repository (check mode never writes inside it)", file=sys.stderr)
            return 2
    code, results, _ = run_check(data, a.quick, a.network, keep, only, list_only=a.list)
    if a.list:
        for r in results:
            print(f"{r['step']:15} {r['status']:9} {r['command']}" + (f"   [{r['detail']}]" if r["detail"] else ""))
        return 0
    text = report(results, code, data, a.quick, a.network)
    print(text, end="")
    if keep is not None:
        (keep / "check_report.md").write_text(text, encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
