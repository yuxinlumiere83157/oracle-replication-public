"""B-GEN-NEXT: emulate PIT's class loading for a suite with the rebuilt EvoSuite scaffolding.

PIT inserts each mutant by loading the mutated class (Class.forName(name, false, loader)) and redefining it before
the tests run, i.e. outside EvoSuite's instrumentation window. The scaffolding probe (scaffold_probe.py) shows the
consequence: in PIT's mutation minion the mutated class is not EvoSuite-instrumented (no InstrumentedClass marker,
no __STATIC_RESET), while in surefire and in PIT's coverage minion it is. A test that only passes with an
instrumented class would then fail for every mutant of that class it runs against, and PIT would count each of
those mutants as killed.

This script writes <project>/src/test/java/<pkg path>/AAAA_BgenPreload.java, a plain JUnit 4 test that loads every
main class without initialising it (as PIT's HotSwap does). Its name does not end in _ESTest, so the normal
surefire runs (-Dtest=*_ESTest) and PIT (targetTests=<pkg>.*_ESTest) never pick it up. Run surefire once with
  -Dtest='AAAA_BgenPreload,*_ESTest' -Dsurefire.runOrder=alphabetical
so it runs first in the same JVM; every test that then fails is "PIT-unsafe". drop_failing.py <project> preload
removes them (logged in bgen_failing.tsv), giving the conservative "scaffold-safe" suite.

Usage: python -I preload_check.py <project_dir> <pkg>
"""
import os
import sys

SRC = """package {pkg};

/* B-GEN-NEXT: load every main class before EvoSuite's agent is attached (emulates PIT's mutant insertion). */
public class AAAA_BgenPreload {{

  @org.junit.Test
  public void preload() throws Exception {{
    java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader("bgen_preload_classes.txt"));
    int n = 0;
    for (String c = r.readLine(); c != null; c = r.readLine()) {{
      if (!c.isEmpty()) {{
        Class.forName(c, false, AAAA_BgenPreload.class.getClassLoader());
        n++;
      }}
    }}
    r.close();
    java.lang.System.out.println("BGEN_PRELOAD\\tclasses=" + n);
  }}
}}
"""


def main() -> int:
    project, pkg = sys.argv[1], sys.argv[2]
    classes_dir = os.path.join(project, "target", "classes")
    names = []
    for root, _, files in os.walk(classes_dir):
        for f in files:
            if f.endswith(".class") and f != "package-info.class":
                names.append(os.path.relpath(os.path.join(root, f), classes_dir)[:-6].replace(os.sep, "."))
    with open(os.path.join(project, "bgen_preload_classes.txt"), "w") as fh:
        fh.write("\n".join(sorted(names)) + "\n")
    d = os.path.join(project, "src", "test", "java", *pkg.split("."))
    with open(os.path.join(d, "AAAA_BgenPreload.java"), "w") as fh:
        fh.write(SRC.format(pkg=pkg))
    print(f"preload classes={len(names)} test={os.path.join(d, 'AAAA_BgenPreload.java')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
