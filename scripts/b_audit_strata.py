"""B-AUDIT step 2: contamination strata.

Stratum A = the 24 RQ1 repositories (TOGA re-evaluation artifact, EvoSuite-generated tests; RQ1, RQ3, RQ4, §5.3).
Stratum B = GitBug-Java (developer tests, bug-fix commits from 2023; RQ2 only, correct code + correct assertion).

Writes two TSVs:
  strata_published.tsv  published numbers per stratum and model (no recomputation possible for classification):
                        A: Table 1 CC+CA (EvoSuite tests, correct code+assertion)  B: Table 2 "Original"
                        plus their difference (descriptive only, confounded by test origin, naming, repos, sample)
  strata_sample.tsv     our P4 seeded sample manifest split by stratum (for B-LADDER / layer-3 reporting)

Usage: .venv/bin/python -I scripts/b_audit_strata.py --paper <paper_values.json> --manifest <sample_manifest.tsv.gz> --outdir <dir>
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import sys
from collections import Counter

MODELS = ["DeepSeek V3", "GPT-3.5-turbo", "GPT-4o-mini", "Codestral"]
PVS = ["PV1", "PV2", "PV3"]


def stratum(scenario: str) -> str:
    return "B GitBug-Java" if scenario.startswith("RQ2") else "A 24 repos (EvoSuite)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    v2 = json.load(open(a.paper, encoding="utf-8"))["v2"]
    out = ["model\tPV\tA_T1_CC+CA\tA_T1_WC+CA\tB_T2_original\tB_T2_names+vars\tB_minus_A_correct_code_correct_assertion"]
    for m in MODELS:
        for i, pv in enumerate(PVS):
            a_cc, a_wc = v2["T1"][m][i][0], v2["T1"][m][i][1]
            b_o, b_nv = v2["T2"][m][i][0], v2["T2"][m][i][2]
            out.append(f"{m}\t{pv}\t{a_cc:.2f}\t{a_wc:.2f}\t{b_o:.2f}\t{b_nv:.2f}\t{b_o - a_cc:+.2f}")
    open(os.path.join(a.outdir, "strata_published.tsv"), "w").write("\n".join(out) + "\n")
    cnt: Counter = Counter()
    repos: dict[str, set] = {}
    with gzip.open(a.manifest, "rt", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            s = stratum(r["scenario"])
            cnt[(s, r["scenario"])] += 1
            repos.setdefault(s, set()).add(r["repo"])
    lines = ["stratum\tscenario\titems_in_P4_sample_manifest"]
    lines += [f"{s}\t{sc}\t{n}" for (s, sc), n in sorted(cnt.items())]
    lines += [f"{s}\tALL\t{sum(n for (t, _), n in cnt.items() if t == s)}" for s in sorted(repos)]
    lines += [f"{s}\trepos\t{len(repos[s])}" for s in sorted(repos)]
    open(os.path.join(a.outdir, "strata_sample.tsv"), "w").write("\n".join(lines) + "\n")
    print("\n".join(out))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
