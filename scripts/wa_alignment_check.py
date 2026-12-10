"""Check how WC+WA records relate to CC+WA records (data-quality probe, docs/deviations.md D10).

For every repo with both files, compare record k of CC+WA with record k of WC+WA:
  same_assertion  assertion text identical
  same_prefix     test prefix identical
  same_mut_name   first line (signature) of the method under test identical
Also: share of WC+WA assertions that occur anywhere among the repo's CC+WA assertions.

  .venv/bin/python -I scripts/wa_alignment_check.py <input_datasets dir> > runs/<date>/wa_alignment_check.txt
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls.data import EXCLUDED_REPOS, classify_file, iter_file, list_input_files  # noqa: E402


def sig(m: str) -> str:
    return next((ln.strip() for ln in m.splitlines() if ln.strip()), "")


def main() -> int:
    files = {}
    for p in list_input_files(sys.argv[1]):
        repo, scen, _, _ = classify_file(p.stem)
        if scen in ("CC+WA", "WC+WA") and repo not in EXCLUDED_REPOS:
            files.setdefault(repo, {})[scen] = p
    print("repo\tn_ccwa\tn_wcwa\tpairs\tsame_assertion\tsame_prefix\tsame_mut_signature\twcwa_assertion_in_ccwa_set")
    tot = [0, 0, 0, 0, 0]
    for repo in sorted(files):
        if len(files[repo]) < 2:
            continue
        cc = list(iter_file(files[repo]["CC+WA"]))
        wc = list(iter_file(files[repo]["WC+WA"]))
        pairs = min(len(cc), len(wc))
        sa = sum(cc[i].assertion.strip() == wc[i].assertion.strip() for i in range(pairs))
        sp = sum(cc[i].tp.strip() == wc[i].tp.strip() for i in range(pairs))
        sm = sum(sig(cc[i].mut) == sig(wc[i].mut) for i in range(pairs))
        cset = {c.assertion.strip() for c in cc}
        inset = sum(w.assertion.strip() in cset for w in wc)
        print(f"{repo}\t{len(cc)}\t{len(wc)}\t{pairs}\t{sa}\t{sp}\t{sm}\t{inset}")
        for j, v in enumerate((pairs, sa, sp, sm, inset)):
            tot[j] += v
    print(f"TOTAL\t-\t-\t{tot[0]}\t{tot[1]}\t{tot[2]}\t{tot[3]}\t{tot[4]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
