"""Verify the CC+CA <-> WC+CA (+ CC+WA) pairing on all 24 RQ1 repositories and build the paired design.

  .venv/bin/python -I scripts/build_pairs.py ~/data/oracle-replication/23347378-extracted/input_datasets/input_datasets \
      --manifest runs/2026-11-13/sample/sample_manifest.tsv.gz --out runs/<date>/pairs [--workers 6]

Writes (all deterministic for the seed):
  pairing_coverage.tsv   per repository: records, filtered, WC+CA with a CC+CA partner (exact key / loose key /
                         partner passing the filter), identical-MUT mutants, extra mutants of an already used test,
                         eligible pairs, pairs with a CC+WA partner, tests with a mutant, max mutants per test
  pair_manifest.tsv.gz   every eligible pair in draw order per repository (oracle_cls.pairs)
  design_items.tsv       stage, repo, pair_id, role, item_id, ccwa_paired (oracle_cls.sampler, stages pilot/main/ext1000)
  pairs_meta.json        seed, stages, counts, sha256 of each stage's item-id list and of the files above,
                         sha256 of the ≤1000 manifest used for fillers (unchanged by this script)
The ≤1000 manifest (`sample_manifest.tsv.gz`) is only read, never rewritten.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls.data import DEFAULT_SEED, EXCLUDED_REPOS, classify_file, list_input_files  # noqa: E402
from oracle_cls.pairs import PAIR_SCENARIOS, build_repo_pairs, scan_file  # noqa: E402
from oracle_cls.sampler import DEFAULT_STAGES, draw_stages, stage_items  # noqa: E402

PAIR_COLS = ["pair_id", "repo", "pos", "cc_id", "wc_id", "ccwa_id", "wc_rank", "cc_chars_pv0", "cc_chars_pv1",
             "cc_chars_pv2", "cc_chars_pv3", "wc_chars_pv1", "wc_chars_pv2", "wc_chars_pv3", "ccwa_chars_pv3"]
COV_COLS = ["repo", "cc_records", "cc_filtered", "cc_duplicate_keys", "wc_records", "wc_filtered", "wc_partner_any",
            "wc_partner_loose", "wc_partner_filtered", "wc_identical_mut", "wc_extra_mutant", "pairs",
            "pairs_with_ccwa", "ccwa_filtered", "tests_with_mutant", "max_mutants_per_test"]


def work(args):
    repo, files, seed = args
    scans = {}
    for p in files:
        s = scan_file(p, seed)
        scans[s["scenario"]] = s
    pairs, cov = build_repo_pairs(scans)
    return repo, pairs, cov


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", default=DEFAULT_SEED)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    by_repo = defaultdict(list)
    for p in list_input_files(a.root):
        repo, scen, _, _ = classify_file(p.stem)
        if repo in EXCLUDED_REPOS or scen not in PAIR_SCENARIOS:
            continue
        by_repo[repo].append(str(p))
    jobs = sorted(by_repo.items(), key=lambda kv: -sum(Path(f).stat().st_size for f in kv[1]))
    results = {}
    with ProcessPoolExecutor(a.workers) as ex:
        for repo, pairs, cov in ex.map(work, [(r, f, a.seed) for r, f in jobs]):
            results[repo] = (pairs, cov)
            print(f"done {repo}: wc_filtered={cov['wc_filtered']} partner={cov['wc_partner_filtered']} "
                  f"pairs={cov['pairs']} with_ccwa={cov['pairs_with_ccwa']}", flush=True)
    repos = sorted(results)

    tot = defaultdict(int)
    with open(out / "pairing_coverage.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(COV_COLS)
        for r in repos:
            cov = results[r][1]
            w.writerow([cov[c] for c in COV_COLS])
            for c in COV_COLS[1:]:
                if c == "max_mutants_per_test":
                    tot[c] = max(tot[c], cov[c])
                else:
                    tot[c] += cov[c]
        w.writerow(["TOTAL"] + [tot[c] for c in COV_COLS[1:]])

    with gzip.open(out / "pair_manifest.tsv.gz", "wt", compresslevel=9) as f:
        f.write("\t".join(PAIR_COLS) + "\n")
        for r in repos:
            for p in results[r][0]:
                f.write("\t".join(str(p[c]) for c in PAIR_COLS) + "\n")

    man = defaultdict(list)
    with gzip.open(a.manifest, "rt") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    rows.sort(key=lambda r: r["rank"])
    for r in rows:
        man[(r["repo"], r["scenario"])].append(r["id"])
    staged = draw_stages({r: results[r][0] for r in repos}, a.seed)
    items = stage_items(staged, man)
    cols = ["stage", "repo", "pair_id", "role", "item_id", "ccwa_paired"]
    with open(out / "design_items.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(cols)
        for it in items:
            w.writerow([it[c] for c in cols])
    ids_all = [it["item_id"] for it in items]
    assert len(ids_all) == len(set(ids_all)), "an item appears twice in the design"

    stage_meta = {}
    for name, n, ca_only in DEFAULT_STAGES:
        sel = [it for it in items if it["stage"] == name]
        ids = [it["item_id"] for it in sel]
        roles = defaultdict(int)
        for it in sel:
            roles[it["role"]] += 1
        stage_meta[name] = dict(requested_pairs=n, pairs=len(staged[name]), ca_only=ca_only, items=len(ids),
                                by_role=dict(roles),
                                ccwa_paired=sum(1 for it in sel if it["ccwa_paired"] == "1"),
                                repos=len({it["repo"] for it in sel}),
                                ids_sha256=hashlib.sha256("\n".join(ids).encode()).hexdigest())
    meta = dict(seed=a.seed, stages=stage_meta, coverage_total=dict(tot), n_repos=len(repos),
                eligible_pairs=sum(len(results[r][0]) for r in repos),
                files={p: sha(out / p) for p in ("pairing_coverage.tsv", "pair_manifest.tsv.gz", "design_items.tsv")},
                filler_manifest=dict(path=str(a.manifest), sha256=sha(Path(a.manifest)), rewritten=False),
                source=str(a.root))
    (out / "pairs_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
