"""B-AUDIT data probe: how the wrong-assertion (WA) scenario files are built.

Independent of oracle_cls/ (stdlib csv only), so it can cross-check P4's wa_alignment_check.py.
For every RQ1 repository (async_http_client excluded, as in the paper) it reads the CC+WA and WC+WA
files completely and reports, per repository:

  n_ccwa, n_wcwa            records in each file
  same_assertion_at_index   record k of WC+WA has the same assertion text as record k of CC+WA
  same_prefix_at_index      ... the same test prefix (tp)
  unbound_ccwa / unbound_wcwa
                            records whose assertion uses an EvoSuite-style local variable
                            ([a-z][A-Za-z]*\\d+, e.g. string0) that does not occur in the record's own
                            test prefix (heuristic for "assertion does not belong to this test")
  wcwa_prefix_in_wcca       share of WC+WA prefixes found among the repository's WC+CA prefixes
                            (only computed when the WC+CA file is < 150 MB; else -1)

Usage (read-only on the data; run with -I):
  .venv/bin/python -I scripts/b_audit_wa_probe.py <input_datasets dir> > runs/<date>/b_audit/wa_probe.tsv
"""
from __future__ import annotations

import csv
import os
import re
import sys

csv.field_size_limit(sys.maxsize)
EXCLUDED = {"async_http_client"}
VAR = re.compile(r"\b([a-z][A-Za-z]*\d+)\b")
WCCA_LIMIT = 150 * 1024 * 1024


def rows(path: str):
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for rec in csv.DictReader(f):
            yield (rec.get("tp") or "").strip(), (rec.get("assertion") or "").strip()


def unbound(tp: str, assertion: str) -> bool:
    names = set(VAR.findall(assertion))
    return any(re.search(r"\b" + re.escape(n) + r"\b", tp) is None for n in names)


def main() -> int:
    root = sys.argv[1]
    files = os.listdir(root)
    repos = sorted(f[len("inputs_"):-len("_correct_code_wrong_assertions.csv")]
                   for f in files if f.endswith("_correct_code_wrong_assertions.csv"))
    print("repo\tn_ccwa\tn_wcwa\tpairs\tsame_assertion_at_index\tsame_prefix_at_index\t"
          "unbound_ccwa\tunbound_wcwa\twcwa_prefix_in_wcca")
    tot = [0] * 7
    for repo in repos:
        if repo in EXCLUDED:
            continue
        p_cc = os.path.join(root, f"inputs_{repo}_correct_code_wrong_assertions.csv")
        p_wc = os.path.join(root, f"inputs_{repo}_wrong_code_wrong_assertions.csv")
        p_wcca = os.path.join(root, f"inputs_{repo}_wrong_code_correct_assertions.csv")
        if not os.path.exists(p_wc):
            continue
        cc = list(rows(p_cc))
        wc = list(rows(p_wc))
        pairs = min(len(cc), len(wc))
        sa = sum(cc[i][1] == wc[i][1] for i in range(pairs))
        sp = sum(cc[i][0] == wc[i][0] for i in range(pairs))
        ub_cc = sum(unbound(t, a) for t, a in cc)
        ub_wc = sum(unbound(t, a) for t, a in wc)
        in_wcca = -1
        if os.path.exists(p_wcca) and os.path.getsize(p_wcca) < WCCA_LIMIT:
            wcca_tps = {t for t, _ in rows(p_wcca)}
            in_wcca = sum(t in wcca_tps for t, _ in wc)
        print(f"{repo}\t{len(cc)}\t{len(wc)}\t{pairs}\t{sa}\t{sp}\t{ub_cc}\t{ub_wc}\t{in_wcca}", flush=True)
        for j, v in enumerate((len(cc), len(wc), pairs, sa, sp, ub_cc, ub_wc)):
            tot[j] += v
    print("TOTAL\t" + "\t".join(map(str, tot)) + "\t-")
    return 0


if __name__ == "__main__":
    sys.exit(main())
