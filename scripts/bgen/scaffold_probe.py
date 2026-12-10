"""B-GEN-NEXT: check that the rebuilt EvoSuite scaffolding is active, under surefire and under PIT.

Writes <project>/src/test/java/<pkg>/BgenProbe_ESTest.java: same EvoRunner header as the rebuilt tests,
extends <pkg>.<scaffold_of>_scaffolding, one test that exercises <sut_call> (so PIT also runs it against mutants)
and prints one line per execution, prefixed BGEN_PROBE, to stdout (surefire report / PIT log; the EvoSuite
sandbox blocks file writes from test code):
  jvm (main class of the JVM: surefire booter, PIT coverage minion or PIT mutation minion),
  sut_instrumented (the SUT class implements org.evosuite.runtime.instrumentation.InstrumentedClass, i.e. the
  EvoSuite agent transformed it), static_reset (the SUT class has EvoSuite's __STATIC_RESET method),
  mock_time (org.evosuite.runtime.System.currentTimeMillis(); 1392409281320 when the runtime is reset),
  tz (TimeZone default), locale (Locale default).
The probe asserts nothing, so it never breaks the green suite.

Usage: python -I scaffold_probe.py <project_dir> <pkg> <scaffold_of (test class name, e.g. QueryRunner_ESTest)>
       <sut_class (binary name)> <sut_call (one Java statement)>
"""
import os
import sys

SRC = """package {pkg};

@org.junit.runner.RunWith(org.evosuite.runtime.EvoRunner.class) @org.evosuite.runtime.EvoRunnerParameters(mockJVMNonDeterminism = true, useVFS = true, useVNET = true, resetStaticState = true, separateClassLoader = false, useJEE = true)
public class BgenProbe_ESTest extends {scaffold_of}_scaffolding {{

  @org.junit.Test(timeout = 4000)
  public void probe() throws Throwable {{
    try {{
      {sut_call}
    }} catch (Throwable t) {{
      // the probe only needs the SUT class loaded and executed
    }}
    Class<?> sut = Class.forName("{sut_class}");
    boolean reset = false;
    for (java.lang.reflect.Method m : sut.getDeclaredMethods()) {{
      reset |= m.getName().equals("__STATIC_RESET");
    }}
    String jvm = String.valueOf(java.lang.System.getProperty("sun.java.command")).split(" ")[0];
    String line = jvm + "\\t" + org.evosuite.runtime.instrumentation.InstrumentedClass.class.isAssignableFrom(sut)
        + "\\t" + reset + "\\t" + org.evosuite.runtime.System.currentTimeMillis()
        + "\\t" + java.util.TimeZone.getDefault().getID() + "\\t" + java.util.Locale.getDefault() + "\\n";
    java.lang.System.out.println("BGEN_PROBE\\t" + line.trim());  // the EvoSuite sandbox blocks file writes
  }}
}}
"""


def main() -> int:
    project, pkg, scaffold_of, sut_class, sut_call = sys.argv[1:6]
    d = os.path.join(project, "src", "test", "java", *pkg.split("."))
    with open(os.path.join(d, "BgenProbe_ESTest.java"), "w") as f:
        f.write(SRC.format(pkg=pkg, scaffold_of=scaffold_of, sut_class=sut_class, sut_call=sut_call))
    print(os.path.join(d, "BgenProbe_ESTest.java"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
