"""B-GEN: remove rebuilt EvoSuite test methods that fail/error on the original program (PIT needs a green suite).

Reads <project>/target/surefire-reports/TEST-*_ESTest.xml, removes every failing/erroring method from its
_ESTest.java (methods start with the marker line used by make_evosuite_tests.py) and appends
round/class/method/kind/message to <project>/bgen_failing.tsv.

Usage: python -I drop_failing.py <project_dir> <round_label>
Prints: tests, failing, removed. Exit 0 if nothing failed, 1 if methods were removed (re-run tests).
"""
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

MARK = "  @Test(timeout = 4000)\n"


def main() -> int:
    project, label = sys.argv[1], sys.argv[2]
    bad, total = {}, 0
    for rep in glob.glob(os.path.join(project, "target", "surefire-reports", "TEST-*_ESTest.xml")):
        root = ET.parse(rep).getroot()
        for tc in root.iter("testcase"):
            total += 1
            for kind in ("failure", "error"):
                e = tc.find(kind)
                if e is not None:
                    msg = (e.get("type") or "") + ": " + (e.get("message") or "")
                    bad.setdefault(tc.get("classname"), []).append((tc.get("name"), kind, msg[:200].replace("\t", " ").replace("\n", " ")))
    removed = 0
    with open(os.path.join(project, "bgen_failing.tsv"), "a") as out:
        for cls, items in sorted(bad.items()):
            path = os.path.join(project, "src", "test", "java", *cls.split(".")) + ".java"
            text = open(path).read()
            head, *blocks = text.split(MARK)
            last = blocks[-1]
            cut = last.rstrip().rfind("}")
            blocks[-1], tail = last[:cut], last[cut:]
            names = {n for n, _, _ in items}
            keep = []
            for b in blocks:
                m = re.search(r"public void (\w+)\(", b)
                if m and m.group(1) in names:
                    removed += 1
                else:
                    keep.append(b)
            open(path, "w").write(head + "".join(MARK + b for b in keep) + tail)
            for n, kind, msg in items:
                out.write(f"{label}\t{cls}\t{n}\t{kind}\t{msg}\n")
    print(f"tests={total} failing={sum(len(v) for v in bad.values())} removed={removed}")
    return 1 if removed else 0


if __name__ == "__main__":
    sys.exit(main())
