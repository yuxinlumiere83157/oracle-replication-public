"""Materialise the frozen item files that the paid batches need beyond the pilot / main stage files (READY-ORACLE).

Reads the Zenodo package (run with `python -I`); writes JSONL item files plus a meta file with counts and hashes, so
the paid runs on/after 2026-11-20 do not depend on the raw data and the stage files are fixed before the pilot
(protocol §5.2 freeze rule). Deterministic: same manifest + design + package -> byte-identical files.

  ext1000_paired_items.jsonl  design stage ext1000 (700 pairs, CC+CA/WC+CA), design order; ids sha256 must equal
                              runs/2026-11-13/pairs/pairs_meta.json stages.ext1000.ids_sha256 (c157a405...)
  gitbug100_items.jsonl       GitBug-Java stratum (protocol §5.2): first 100 RQ2-original records in manifest rank order
  rq2_anon_items.jsonl        P9 step 5 (RQ2 anonymisation re-run): first --rq2-max records per RQ2 variant
                              (RQ2-original, RQ2-names, RQ2-names+vars; independent seeded samples, D3) in rank order,
                              interleaved original, names, names+vars per rank position, so "first N per variant" is
                              the first 3N lines. The anonymised variants are the package's own files (the paper's
                              transformation), not re-anonymised by us.
  items_meta.json             per file: count, ids_sha256 (sha256 of the ids joined by newlines), file sha256

  .venv/bin/python -I scripts/batch_items.py ~/data/oracle-replication/23347378-extracted/input_datasets/input_datasets \
      --out runs/2026-11-14/batch_items
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls.data import materialise  # noqa: E402

RQ2_VARIANTS = ("RQ2-original", "RQ2-names", "RQ2-names+vars")


def ids_sha(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(ids).encode()).hexdigest()


def write(items, path: Path) -> dict:
    with open(path, "w", encoding="utf-8") as f:
        for it in items:
            f.write(it.to_json() + "\n")
    ids = [it.id for it in items]
    return dict(file=path.name, items=len(ids), ids_sha256=ids_sha(ids),
                file_sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", help="input_datasets directory of the Zenodo package")
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", default="runs/2026-11-13/sample/sample_manifest.tsv.gz")
    ap.add_argument("--design", default="runs/2026-11-13/pairs/design_items.tsv")
    ap.add_argument("--pairs-meta", default="runs/2026-11-13/pairs/pairs_meta.json")
    ap.add_argument("--gitbug-n", type=int, default=100)
    ap.add_argument("--rq2-max", type=int, default=400)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    meta: dict = dict(manifest=a.manifest, design=a.design, files={})

    with open(ROOT / a.design, newline="") as f:
        ext_ids = [r["item_id"] for r in csv.DictReader(f, delimiter="\t") if r["stage"] == "ext1000"]
    want = json.loads((ROOT / a.pairs_meta).read_text())["stages"]["ext1000"]["ids_sha256"]
    if ids_sha(ext_ids) != want:
        print(f"ext1000 ids sha256 {ids_sha(ext_ids)} != pairs_meta {want}", file=sys.stderr)
        return 4
    meta["files"]["ext1000"] = write(materialise(a.root, ext_ids), out / "ext1000_paired_items.jsonl")
    print("ext1000", meta["files"]["ext1000"], flush=True)

    with gzip.open(ROOT / a.manifest, "rt") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    by_var = {v: sorted((r for r in rows if r["scenario"] == v), key=lambda r: r["rank"]) for v in RQ2_VARIANTS}
    gb_ids = [r["id"] for r in by_var["RQ2-original"][: a.gitbug_n]]
    meta["files"]["gitbug100"] = write(materialise(a.root, gb_ids), out / "gitbug100_items.jsonl")
    print("gitbug100", meta["files"]["gitbug100"], flush=True)

    n = min(a.rq2_max, *(len(v) for v in by_var.values()))
    rq2_ids = [by_var[v][i]["id"] for i in range(n) for v in RQ2_VARIANTS]
    meta["files"]["rq2_anon"] = write(materialise(a.root, rq2_ids), out / "rq2_anon_items.jsonl")
    meta["files"]["rq2_anon"]["per_variant"] = n
    print("rq2_anon", meta["files"]["rq2_anon"], flush=True)
    (out / "items_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
