"""B-GEN: rebuild JUnit4 test classes from a CC+CA input CSV (EvoSuite prefix + EvoSuite assertion).

Each CSV row becomes one test method:  @Test(timeout = 4000) public void r<idx>_<orig>() throws Throwable {
<prefix body> <assertion> }  in class <test_class> (package <package_name>), file
<out>/<package path>/<test_class>.java. The package does not ship imports or EvoSuite scaffolding, so every
file gets the same import block: JUnit + EvoSuite-shaded Mockito statics, EvoSuite runtime mocks, a few JDK packages and every
package of the project's main classes (wildcards). Methods that do not compile are removed later by
fix_compile.py (counted, never silently).

Row filter (default, paper §3.4.3 / Figure 5): non-empty cut, docstring and mut, first 1000 rows in file order
(the paper's sampling is unpublished; for the repos used here the filtered count is <= 1000 so the cap is moot).
--all-rows: keep every row.  --seed N: seeded random 1000 of the filtered rows instead of the first 1000.
--evorunner: annotate classes with @RunWith(EvoRunner) + EvoRunnerParameters (mock JVM non-determinism,
VFS, VNET, static reset; separateClassLoader=false so PIT can see the classes).
--scaffolding (B-GEN-NEXT): --evorunner plus, per test class, a <test_class>_scaffolding.java that follows EvoSuite
1.0.6's scaffolding template (org.evosuite.junit.writer.Scaffolding): RuntimeSettings, sandbox (RECOMMENDED),
system properties (file.encoding UTF-8, headless, user.country US, user.language en, user.timezone GMT), class
initialisation and static-state reset of every main class, Runtime.resetRuntime() before each test (fixed clock
1392409281320 = Fri Feb 14 2014 20:21:21 GMT, default time zone GMT, Locale.ENGLISH, seeded Random, VFS/VNET reset)
and the instrumenting agent active while a test runs. The package ships no scaffolding, so this is a rebuild of
EvoSuite's template, not the authors' files; the class list (EvoSuite lists the classes seen during generation)
is approximated by all main classes, and separateClassLoader stays false (with EvoSuite's own class loader the
tests would not see PIT's mutants).

Usage: python -I make_evosuite_tests.py <inputs_csv> <out_test_root> <main_classes_dir> [--all-rows | --seed N]
       [--evorunner | --scaffolding]
Writes <out_test_root>/../bgen_rows.tsv (idx, test_class, method) and prints counts.
"""
import collections
import csv
import os
import random
import re
import sys

csv.field_size_limit(sys.maxsize)
# wildcard JDK packages; anything else is resolved by fix_compile.py with explicit imports
JDK = ["java.io", "java.util", "java.util.regex"]
EVO = ["org.evosuite.runtime", "org.evosuite.runtime.mock.java.io", "org.evosuite.runtime.mock.java.lang",
       "org.evosuite.runtime.mock.java.net", "org.evosuite.runtime.mock.java.util", "org.evosuite.runtime.mock.java.time"]
SIG = re.compile(r"public\s+void\s+(\w+)\s*\(\s*\)\s*(throws\s+[\w.,\s]+)?\{", re.S)


EVORUNNER = ("@org.junit.runner.RunWith(org.evosuite.runtime.EvoRunner.class) "
             "@org.evosuite.runtime.EvoRunnerParameters(mockJVMNonDeterminism = true, useVFS = true, "
             "useVNET = true, resetStaticState = true, separateClassLoader = false{jee})\n")
SCAFFOLDING = """package {pkg};

/* B-GEN-NEXT: scaffolding rebuilt from EvoSuite 1.0.6's template (the replication package ships none).
 * Differences from EvoSuite's output: the class list below is every main class of the project (EvoSuite lists
 * the classes seen during generation); the system properties are a fixed set; separateClassLoader = false. */
@org.evosuite.runtime.annotation.EvoSuiteClassExclude
public class {cls}_scaffolding {{

  @org.junit.Rule
  public org.evosuite.runtime.vnet.NonFunctionalRequirementRule nfr = new org.evosuite.runtime.vnet.NonFunctionalRequirementRule();

  private static final java.util.Properties defaultProperties = (java.util.Properties) java.lang.System.getProperties().clone();

  private org.evosuite.runtime.thread.ThreadStopper threadStopper = new org.evosuite.runtime.thread.ThreadStopper(org.evosuite.runtime.thread.KillSwitchHandler.getInstance(), 3000);

  @org.junit.BeforeClass
  public static void initEvoSuiteFramework() {{
    org.evosuite.runtime.RuntimeSettings.className = "{cut}";
    org.evosuite.runtime.GuiSupport.initialize();
    org.evosuite.runtime.RuntimeSettings.maxNumberOfThreads = 100;
    org.evosuite.runtime.RuntimeSettings.maxNumberOfIterationsPerLoop = 10000;
    org.evosuite.runtime.RuntimeSettings.mockSystemIn = true;
    org.evosuite.runtime.RuntimeSettings.sandboxMode = org.evosuite.runtime.sandbox.Sandbox.SandboxMode.RECOMMENDED;
    org.evosuite.runtime.sandbox.Sandbox.initializeSecurityManagerForSUT();
    org.evosuite.runtime.classhandling.JDKClassResetter.init();
    setSystemProperties();
    initializeClasses();
    org.evosuite.runtime.Runtime.getInstance().resetRuntime();
  }}

  @org.junit.AfterClass
  public static void clearEvoSuiteFramework() {{
    org.evosuite.runtime.sandbox.Sandbox.resetDefaultSecurityManager();
    java.lang.System.setProperties((java.util.Properties) defaultProperties.clone());
  }}

  @org.junit.Before
  public void initTestCase() {{
    threadStopper.storeCurrentThreads();
    threadStopper.startRecordingTime();
    org.evosuite.runtime.jvm.ShutdownHookHandler.getInstance().initHandler();
    org.evosuite.runtime.sandbox.Sandbox.goingToExecuteSUTCode();
    setSystemProperties();
    org.evosuite.runtime.GuiSupport.setHeadless();
    org.evosuite.runtime.Runtime.getInstance().resetRuntime();
    org.evosuite.runtime.agent.InstrumentingAgent.activate();
  }}

  @org.junit.After
  public void doneWithTestCase() {{
    threadStopper.killAndJoinClientThreads();
    org.evosuite.runtime.jvm.ShutdownHookHandler.getInstance().safeExecuteAddedHooks();
    org.evosuite.runtime.classhandling.JDKClassResetter.reset();
    resetClasses();
    org.evosuite.runtime.sandbox.Sandbox.doneWithExecutingSUTCode();
    org.evosuite.runtime.agent.InstrumentingAgent.deactivate();
    org.evosuite.runtime.GuiSupport.restoreHeadlessMode();
  }}

  public static void setSystemProperties() {{
    java.lang.System.setProperties((java.util.Properties) defaultProperties.clone());
    java.lang.System.setProperty("file.encoding", "UTF-8");
    java.lang.System.setProperty("java.awt.headless", "true");
    java.lang.System.setProperty("user.country", "US");
    java.lang.System.setProperty("user.language", "en");
    java.lang.System.setProperty("user.timezone", "GMT");
  }}

  private static void initializeClasses() {{
    org.evosuite.runtime.classhandling.ClassStateSupport.initializeClasses({cls}_scaffolding.class.getClassLoader(),
{classes}
    );
  }}

  private static void resetClasses() {{
    org.evosuite.runtime.classhandling.ClassResetter.getInstance().setClassLoader({cls}_scaffolding.class.getClassLoader());

    org.evosuite.runtime.classhandling.ClassStateSupport.resetClasses(
{classes}
    );
  }}
}}
"""


def main_classes(classes_dir):
    """Binary names of every main class (inner classes included, package-info excluded), sorted."""
    out = []
    for root, _, files in os.walk(classes_dir):
        for f in files:
            if f.endswith(".class") and f != "package-info.class":
                rel = os.path.relpath(os.path.join(root, f), classes_dir)
                out.append(rel[:-6].replace(os.sep, "."))
    return sorted(out)


def scaffolding_source(pkg, cls, classes):
    """EvoSuite-1.0.6-style scaffolding for test class <pkg>.<cls> (cls ends in _ESTest)."""
    cut = f"{pkg}.{cls[:-len('_ESTest')]}" if cls.endswith("_ESTest") else f"{pkg}.{cls}"
    lst = ",\n".join(f'      "{c}"' for c in classes)
    return SCAFFOLDING.format(pkg=pkg, cls=cls, cut=cut, classes=lst)


def main_packages(classes_dir):
    pk = set()
    for root, _, files in os.walk(classes_dir):
        if any(f.endswith(".class") for f in files):
            rel = os.path.relpath(root, classes_dir)
            if rel != ".":
                pk.add(rel.replace(os.sep, "."))
    return sorted(pk)


def main() -> int:
    src, out, classes = sys.argv[1:4]
    all_rows = "--all-rows" in sys.argv
    scaffolding = "--scaffolding" in sys.argv
    evorunner = "--evorunner" in sys.argv or scaffolding
    pkgs = main_packages(classes)
    all_classes = main_classes(classes) if scaffolding else []
    imports = ["import org.junit.Test;", "import static org.junit.Assert.*;", "import static org.evosuite.shaded.org.mockito.Mockito.*;"]
    imports += [f"import {p}.*;" for p in JDK + EVO + pkgs]
    by_class = collections.defaultdict(list)
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else None
    chosen = None
    if seed is not None and not all_rows:  # seeded random 1000 of the filtered rows (kept in file order)
        with open(src, newline="") as f:
            ok = [i for i, row in enumerate(csv.DictReader(f)) if row["cut"] and row["docstring"] and row["mut"]]
        chosen = set(ok) if len(ok) <= 1000 else set(random.Random(seed).sample(ok, 1000))
    n = kept = bad = 0
    with open(src, newline="") as f:
        for row in csv.DictReader(f):
            n += 1
            if chosen is not None and (n - 1) not in chosen:
                continue
            if not all_rows and not (row["cut"] and row["docstring"] and row["mut"]):
                continue
            if not all_rows and kept >= 1000:
                continue
            tp = row["tp"].rstrip()
            m = SIG.search(tp)
            if not m or not tp.endswith("}"):
                bad += 1
                continue
            body = tp[m.end():-1]
            idx = row.get("idx") or row.get("") or str(n - 1)  # index column name differs between files
            name = f"r{idx}_{m.group(1)}"
            meth = (f"  @Test(timeout = 4000)\n  public void {name}() throws Throwable {{\n{body}\n"
                    f"      {row['assertion'].strip()}\n  }}\n")
            by_class[(row["package_name"], row["test_class"])].append((idx, name, meth))
            kept += 1
    rows_tsv = os.path.join(os.path.dirname(out.rstrip("/")), "bgen_rows.tsv")
    with open(rows_tsv, "w") as rt:
        rt.write("idx\tpackage\ttest_class\tmethod\n")
        for (pkg, cls), ms in sorted(by_class.items()):
            d = os.path.join(out, *pkg.split("."))
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, cls + ".java"), "w") as jf:
                hdr, ext = "", ""
                if evorunner:  # EvoSuite's own runner header (scaffolding classes are not in the package)
                    hdr = EVORUNNER.format(jee=", useJEE = true" if scaffolding else "")
                if scaffolding:  # rebuilt EvoSuite scaffolding, one file per test class (as EvoSuite writes it)
                    ext = f" extends {cls}_scaffolding"
                    with open(os.path.join(d, cls + "_scaffolding.java"), "w") as sf:
                        sf.write(scaffolding_source(pkg, cls, all_classes))
                jf.write(f"package {pkg};\n\n" + "\n".join(imports) + f"\n\n{hdr}public class {cls}{ext} {{\n\n")
                for idx, name, meth in ms:
                    jf.write(meth + "\n")
                    rt.write(f"{idx}\t{pkg}\t{cls}\t{name}\n")
                jf.write("}\n")
    print(f"rows_in_csv={n} rows_kept={kept} rows_unparsable={bad} test_classes={len(by_class)} "
          f"main_packages={len(pkgs)} scaffolding_classes={len(all_classes)} rows_tsv={rows_tsv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
