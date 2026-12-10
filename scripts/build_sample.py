"""Build the reproducible classification sample (§3.4.3 filter + seeded <=1000 per repo x scenario).

Usage (read downloaded data with -I; repo code is put on sys.path explicitly):
  .venv/bin/python -I scripts/build_sample.py ~/data/oracle-replication/23347378-extracted/input_datasets/input_datasets \
      --out runs/<date>/sample [--seed p4-2026-11-13] [--workers 6]

Writes:
  sample_manifest.tsv.gz  one row per selected item: id, repo, scenario, label, ordinal, rank (first 16 hex), content_sha,
                       chars_pv1..3 (characters of the rendered Figure 3a prompt, used by docs/budget.md)
  sample_summary.tsv   per file: records, passing the filter, selected, experiment_case mismatches
  sample_meta.json     seed, cap, template version, sha256 of the manifest ids
async_http_client is excluded (paper §3.4.3). RQ2 (GitBug-Java) variants are sampled independently
(1000 each) — see docs/deviations.md D3.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls.data import CAP, DEFAULT_SEED, EXCLUDED_REPOS, classify_file, list_input_files, sample_file  # noqa: E402
from oracle_cls.prompt import V1_VERSION, render_v1  # noqa: E402  (PAID-FORMAT C5: pinned layer-1/2 artefact, cls-v1)


def lengths(it) -> dict:
    d = it.__dict__
    return {f"chars_pv{pv}": len(render_v1(d, pv)) for pv in (1, 2, 3)}


def work(args):
    path, seed, cap = args
    n, nf, mism, rows = sample_file(Path(path), seed=seed, cap=cap, length_fn=lengths)
    return str(path), n, nf, mism, rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", default=DEFAULT_SEED)
    ap.add_argument("--cap", type=int, default=CAP)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    files = [p for p in list_input_files(a.root) if classify_file(p.stem)[0] not in EXCLUDED_REPOS]
    # biggest first for better load balance
    files.sort(key=lambda p: -p.stat().st_size)
    results = []
    with ProcessPoolExecutor(a.workers) as ex:
        for res in ex.map(work, [(str(p), a.seed, a.cap) for p in files]):
            results.append(res)
            print(f"done {Path(res[0]).name}: records={res[1]} filtered={res[2]} selected={len(res[4])}",
                  flush=True)
    results.sort(key=lambda r: Path(r[0]).name)
    cols = ["id", "repo", "scenario", "label", "ordinal", "rank", "content_sha", "chars_pv1", "chars_pv2", "chars_pv3"]
    ids = []
    with gzip.open(out / "sample_manifest.tsv.gz", "wt", compresslevel=9) as f:
        f.write("\t".join(cols) + "\n")
        for _, _, _, _, rows in results:
            for r in rows:
                ids.append(r["id"])
                f.write("\t".join(str(r[c])[:16] if c == "rank" else str(r[c]) for c in cols) + "\n")
    with open(out / "sample_summary.tsv", "w") as f:
        f.write("file\trepo\tscenario\trecords\tpassing_filter\tselected\texperiment_case_mismatch\n")
        for path, n, nf, mism, rows in results:
            repo, scen, _, _ = classify_file(Path(path).stem)
            f.write(f"{Path(path).name}\t{repo}\t{scen}\t{n}\t{nf}\t{len(rows)}\t{mism}\n")
    meta = dict(seed=a.seed, cap=a.cap, template=V1_VERSION, n_items=len(ids),
                ids_sha256=hashlib.sha256("\n".join(ids).encode()).hexdigest(),
                excluded_repos=sorted(EXCLUDED_REPOS), source=str(a.root))
    (out / "sample_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
