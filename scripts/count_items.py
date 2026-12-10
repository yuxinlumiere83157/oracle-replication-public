"""Count records in the extracted input_datasets CSVs (classification task sizing).

Usage:
  .venv/bin/python -I scripts/count_items.py <extracted input_datasets dir> [--out <tsv>]

For each CSV: scenario (from file-name suffix), repository, header, number of records (parsed with
the csv module, so multi-line quoted Java source counts as one record), and the number of records
with non-empty class-under-test, docstring and method-under-test fields (the paper's §3.4.3 filter:
records missing any of CUT / docstring / MUT were excluded for all prompt variations).
The column names used for CUT / docstring / MUT are detected from the header and printed.
"""
import csv
import os
import sys

csv.field_size_limit(sys.maxsize)

SUFFIXES = [
    ("_correct_code_wrong_assertions", "CC+WA"),
    ("_wrong_code_correct_assertions", "WC+CA"),
    ("_wrong_code_wrong_assertions", "WC+WA"),
    ("_anonymous_methods_and_vars", "RQ2 names+vars"),
    ("_anonymous_methods", "RQ2 names"),
]

CUT_NAMES = ("cut", "class_under_test", "class", "class_code", "class_content", "focal_class")
DOC_NAMES = ("docstring",)
MUT_NAMES = ("mut", "method_under_test", "method", "focal_method", "method_code")


def classify(stem: str):
    base = stem[len("inputs_"):] if stem.startswith("inputs_") else stem
    for suf, label in SUFFIXES:
        if base.endswith(suf):
            return base[: -len(suf)], label
    if base == "gitbug_java":
        return base, "RQ2 original"
    return base, "CC+CA"


def pick(header, names):
    low = {h.lower(): h for h in header}
    for n in names:
        if n in low:
            return low[n]
    return None


def main() -> int:
    root = sys.argv[1]
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    rows = []
    files = []
    for dp, _, fns in os.walk(root):
        if "__MACOSX" in dp:
            continue
        files += [os.path.join(dp, f) for f in fns if f.endswith(".csv") and not f.startswith("._")]
    for path in sorted(files):
        stem = os.path.basename(path)[:-4]
        repo, scen = classify(stem)
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            r = csv.reader(f)
            header = next(r, [])
            ci, di, mi = (pick(header, CUT_NAMES), pick(header, DOC_NAMES), pick(header, MUT_NAMES))
            idx = {h: i for i, h in enumerate(header)}
            n = full = 0
            for rec in r:
                n += 1
                if ci and di and mi:
                    vals = [rec[idx[c]].strip() if idx[c] < len(rec) else "" for c in (ci, di, mi)]
                    if all(v and v.lower() != "nan" for v in vals):
                        full += 1
        rows.append((repo, scen, n, full if (ci and di and mi) else -1, os.path.getsize(path), stem, "|".join(header),
                     f"{ci},{di},{mi}"))
    lines = ["repo\tscenario\trecords\trecords_with_cut_doc_mut\tbytes\tfile\theader\tcut_doc_mut_cols"]
    lines += ["\t".join(map(str, x)) for x in rows]
    text = "\n".join(lines) + "\n"
    if out:
        open(out, "w").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
