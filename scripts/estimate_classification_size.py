"""Estimate the full classification-task size from runs/<date>/item_counts.tsv (output of count_items.py).

RQ1: 24 repos (async_http_client excluded, §3.4.3) x 4 scenarios; paper filter = non-empty CUT/docstring/MUT;
cap = 1000 records per scenario per repo (interpretation of §3.4.3, recorded as an assumption).
RQ2: GitBug-Java, 1000 test prefixes (§4.2) x 3 variants (original, names, names+vars).
Each item is asked once per prompt variation (3 PVs) per model.
Usage: .venv/bin/python -I scripts/estimate_classification_size.py runs/2026-11-13/item_counts.tsv
"""
import csv
import sys
from collections import defaultdict

rows = list(csv.DictReader(open(sys.argv[1]), delimiter="\t"))
raw = defaultdict(int); filt = defaultdict(int); cap = defaultdict(int); repos = set()
for r in rows:
    repo, scen = r["repo"], r["scenario"]
    if repo in ("async_http_client", "gitbug_java"):
        continue
    repos.add(repo)
    n, f = int(r["records"]), int(r["records_with_cut_doc_mut"])
    raw[scen] += n; filt[scen] += f; cap[scen] += min(f, 1000)
print(f"RQ1 repos: {len(repos)}")
print("scenario\traw\tcut_doc_mut_nonempty\tcapped_1000_per_repo")
for s in ("CC+CA", "WC+CA", "CC+WA", "WC+WA"):
    print(f"{s}\t{raw[s]}\t{filt[s]}\t{cap[s]}")
R, F, C = sum(raw.values()), sum(filt.values()), sum(cap.values())
print(f"TOTAL\t{R}\t{F}\t{C}")
g = {r["scenario"]: (int(r["records"]), int(r["records_with_cut_doc_mut"])) for r in rows if r["repo"] == "gitbug_java"}
print("RQ2 GitBug-Java files (records, cut/doc/mut non-empty):", g)
rq2 = 1000 * 3
print(f"RQ1 unique items (capped): {C}; prompts per model (x3 PV): {3*C}")
print(f"RQ2 unique items (paper: 1000 x 3 variants): {rq2}; prompts per model (x3 PV): {3*rq2}")
print(f"Full classification per model (RQ1+RQ2, 3 PV): {3*C + 3*rq2}")
print(f"Upper bound without cap (RQ1 filtered + RQ2 filtered, 3 PV): {3*F + 3*sum(v[1] for v in g.values())}")
