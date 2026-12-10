"""B-GEN: inspect a CC+CA input CSV (EvoSuite prefixes + assertions) for test-harness reconstruction.

Prints row count, rows passing the CUT/docstring/MUT filter, distinct package_name / test_class,
how many prefixes reference EvoSuite runtime APIs (scaffolding, EvoRunner, verifyException,
mock classes), and one example row (prefix + assertion, truncated).

Usage: .venv/bin/python -I scripts/bgen_inspect_inputs.py <inputs_<repo>.csv> [--example N]
"""
import collections
import csv
import re
import sys

csv.field_size_limit(sys.maxsize)
EVO = {
    "verifyException": re.compile(r"\bverifyException\s*\("),
    "evosuite_pkg": re.compile(r"org\.evosuite"),
    "Mock*": re.compile(r"\bMock[A-Z]\w+"),
    "fail(": re.compile(r"\bfail\s*\("),
    "@Test(timeout": re.compile(r"@Test\s*\(\s*timeout"),
}


def main() -> int:
    path = sys.argv[1]
    ex = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[2] == "--example" else 0
    n = filt = 0
    tc = collections.Counter()
    pk = collections.Counter()
    hits = collections.Counter()
    example = None
    with open(path, newline="") as f:
        r = csv.DictReader(f)
        cols = r.fieldnames
        for i, row in enumerate(r):
            n += 1
            if row.get("cut") and row.get("docstring") and row.get("mut"):
                filt += 1
            tc[row.get("test_class", "")] += 1
            pk[row.get("package_name", "")] += 1
            tp = row.get("tp", "")
            for k, rx in EVO.items():
                if rx.search(tp):
                    hits[k] += 1
            if i == ex:
                example = row
    print(f"file\t{path}\ncolumns\t{cols}\nrows\t{n}\nrows_cut_doc_mut\t{filt}")
    print(f"distinct_test_class\t{len(tc)}\ndistinct_package\t{len(pk)}")
    print("top_test_class\t" + "; ".join(f"{k}={v}" for k, v in tc.most_common(8)))
    print("packages\t" + "; ".join(f"{k}={v}" for k, v in pk.most_common(12)))
    print("prefix_feature_rows\t" + "; ".join(f"{k}={v}" for k, v in hits.items()))
    if example:
        print("--- example row", ex, "test_class", example.get("test_class"), "package", example.get("package_name"))
        print("TP:", example.get("tp", "")[:1500])
        print("ASSERTION:", example.get("assertion", "")[:400])
        print("MUT (first 300 chars):", example.get("mut", "")[:300])
    return 0


if __name__ == "__main__":
    sys.exit(main())
