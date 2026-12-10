"""Quick layer-1 probe: recompute v2 Table 6 (RQ4 mutation scores) from mutants_killed/*.csv.

Per repository and model file: MS = sum(Killed_X) / sum(Generated_X) over all PiTest mutators,
then the unweighted mean over repositories (the paper says "Average mutation score", §4.4 / Table 6).
This is a probe for docs/feasibility.md, not the P9 discrepancy ledger.
Usage: .venv/bin/python -I scripts/rq4_table6_check.py <extracted mutants_killed/mutants_killed dir>
"""
import csv
import glob
import os
import sys
from collections import defaultdict

PVS = ["MUT + TP", "Docstring + MUT + TP", "CUT + Docstring + MUT + TP"]
FILES = {"GPT-3.5-turbo.csv": "GPT-3.5-Turbo", "gpt4omini_acc5.csv": "GPT-4o-mini",
         "codestral_acc5.csv": "Codestral", "deepseek_chat_acc5.csv": "DeepSeek V3"}


def main() -> int:
    root = sys.argv[1]
    per = defaultdict(list)  # (model, pv, side) -> list of repo MS
    for path in sorted(glob.glob(os.path.join(root, "*", "*", "*.csv"))):
        fn = os.path.basename(path)
        if fn not in FILES:
            continue
        model = FILES[fn]
        gen = defaultdict(float)
        kil = defaultdict(float)
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                for k, v in row.items():
                    if k.startswith("Generated_"):
                        gen[k[len("Generated_"):]] += float(v or 0)
                    elif k.startswith("Killed_"):
                        kil[k[len("Killed_"):]] += float(v or 0)
        for pv in PVS:
            for side in ("LLM", "EvoSuite"):
                key = f"{side} ({pv})"
                if gen.get(key):
                    per[(model, pv, side)].append(100 * kil[key] / gen[key])
    print("model\tPV\tLLM_MS_mean\tEvoSuite_MS_mean\tn_repos")
    for model in FILES.values():
        for pv in PVS:
            a, b = per[(model, pv, "LLM")], per[(model, pv, "EvoSuite")]
            if a:
                print(f"{model}\t{pv}\t{sum(a)/len(a):.2f}\t{sum(b)/len(b):.2f}\t{len(a)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
