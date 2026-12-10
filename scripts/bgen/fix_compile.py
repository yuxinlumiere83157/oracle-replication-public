"""B-GEN: make the rebuilt EvoSuite test classes compile; resolve imports, drop (and log) what still fails.

The replication package ships EvoSuite test prefixes without imports or scaffolding, so imports are rebuilt:
 1. patch pom.xml: add test dep org.evosuite:evosuite-standalone-runtime:1.0.6 (ViolatedAssumptionAnswer,
    shaded Mockito, Mock* JDK replacements used by the prefixes); for JUnit 5 projects also junit:junit:4.13.2
    and org.junit.vintage:junit-vintage-engine (version = the pom's junit.version) so surefire runs JUnit 4.
 2. mvn compile + dependency:build-classpath (test scope) -> bgen_cp.txt; build a class index from the JDK
    rt.jar, the classpath jars and target/classes.
 3. loop (max 20 rounds) javac -Xmaxerrs 100000 on the generated files only:
    - "cannot find symbol ... class X": add an explicit import for X if the index has it (preference: project
      packages, java.*, javax.*, org.evosuite.runtime.*, others; internal packages never);
    - "reference to X is ambiguous": add an explicit import for the preferred candidate;
    - "incompatible types: a.X cannot be converted to b.X" (same simple name): import b.X explicitly;
    - any other error: remove the enclosing test method (logged in bgen_dropped.tsv).
Writes <project>/bgen_dropped.tsv and <project>/bgen_imports.tsv and prints a summary.

Usage: python -I fix_compile.py <project_dir> <generated_test_root_rel> <log_dir> [project_pkg_prefix]
       python -I fix_compile.py <project_dir> --pom-only   (step 1 only; used by count_mutants.sh)
"""
import os
import re
import subprocess
import sys
import zipfile

IMG = os.environ.get("BGEN_IMAGE", "maven:3.9-eclipse-temurin-8")
M2 = os.path.expanduser(os.environ.get("BGEN_M2", "~/data/oracle-replication/bgen/m2"))
MARK = "  @Test(timeout = 4000)\n"
DEPS = {"evosuite-standalone-runtime": ("org.evosuite", "1.0.6")}
BAD_PKG = re.compile(r"^(sun|com\.sun|jdk|com\.oracle|org\.evosuite\.shaded|javax\.swing|java\.awt|org\.omg|"
                     r"org\.apache\.maven|org\.codehaus)")


def docker(project, name, cmd, log):
    full = ["docker", "run", "--rm", "--name", f"oracle-bgen-{name}", "-v", f"{project}:/w", "-v", f"{M2}:/root/.m2",
            "-w", "/w", IMG, "sh", "-c", cmd]
    with open(log, "a") as lf:
        lf.write("$ " + cmd + "\n")
        lf.flush()
        p = subprocess.run(full, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        lf.write(p.stdout)
    return p.returncode, p.stdout


def patch_pom(project):
    path = os.path.join(project, "pom.xml")
    pom = open(path).read()
    if "bgen-added" in pom:
        return
    add = ""
    deps = dict(DEPS)
    if "<artifactId>junit</artifactId>" not in pom:  # JUnit 5 project: the rebuilt tests are JUnit 4
        deps["junit"] = ("junit", "4.13.2")
        if "junit-jupiter" in pom and "junit-vintage-engine" not in pom:
            ver = re.search(r"<junit.version>([^<]+)</junit.version>", pom)
            deps["junit-vintage-engine"] = ("org.junit.vintage", ver.group(1) if ver else "5.8.2")
    for art, (grp, ver) in deps.items():
        if f"<artifactId>{art}</artifactId>" not in pom:
            add += (f"    <dependency><!-- bgen-added --><groupId>{grp}</groupId><artifactId>{art}</artifactId>"
                    f"<version>{ver}</version><scope>test</scope></dependency>\n")
    idx = None
    for m in re.finditer(r"</dependencies>", pom):
        before = pom[:m.start()]
        if before.rfind("<dependencyManagement>") > before.rfind("</dependencyManagement>"):
            continue
        if before.rfind("<plugin>") > before.rfind("</plugin>"):
            continue
        idx = m.start()
    if idx is None:
        raise SystemExit("no project <dependencies> block in pom.xml")
    open(path, "w").write(pom[:idx] + add + pom[idx:])


def class_index(project, log):
    idx = {}

    def add(name):
        if not name.endswith(".class") or "$" in name or name.endswith("package-info.class"):
            return
        fq = name[:-6].replace("/", ".")
        pkg, _, simple = fq.rpartition(".")
        if pkg and not BAD_PKG.match(pkg):
            idx.setdefault(simple, set()).add(fq)

    rc, out = docker(project, "rtjar", "jar tf $JAVA_HOME/jre/lib/rt.jar", os.devnull)
    for line in out.splitlines():
        add(line.strip())
    for jar in open(os.path.join(project, "bgen_cp.txt")).read().strip().split(":"):
        host = jar.replace("/root/.m2", M2)
        if host.endswith(".jar") and os.path.exists(host):
            with zipfile.ZipFile(host) as z:
                for n in z.namelist():
                    add(n)
    tc = os.path.join(project, "target", "classes")
    for r, _, fs in os.walk(tc):
        for f in fs:
            add(os.path.relpath(os.path.join(r, f), tc))
    return idx


def rank(fq, proj_prefix):
    pkg = fq.rpartition(".")[0]
    if proj_prefix and pkg.startswith(proj_prefix):
        return (0, fq)
    for i, p in enumerate(("java.lang", "java.util", "java.io", "java.sql", "java.net", "java.math", "java.text",
                           "java.", "javax.sql", "javax.", "org.evosuite.runtime")):
        if pkg.startswith(p):
            return (1 + i, fq)
    return (20, fq)


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[2] == "--pom-only":
        patch_pom(os.path.abspath(sys.argv[1]))
        return 0
    project, gen_rel, logdir = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
    proj_prefix = sys.argv[4] if len(sys.argv) > 4 else ""
    log = os.path.join(logdir, os.path.basename(project) + "_compile.log")
    patch_pom(project)
    rc, _ = docker(project, "cp", "mvn -B -q -Drat.skip=true -Danimal.sniffer.skip=true -Djacoco.skip=true "
                   "-Dmaven.test.skip=true compile dependency:build-classpath -Dmdep.outputFile=bgen_cp.txt "
                   "-Dmdep.includeScope=test", log)
    if rc != 0:
        print(f"classpath step failed rc={rc}, see {log}")
        return rc
    index = class_index(project, log)
    gen_root = os.path.join(project, gen_rel)
    # test classes plus the rebuilt scaffolding (make_evosuite_tests.py --scaffolding); an error inside a scaffolding
    # file is outside any test method and stops the script (exit 3) instead of being "fixed"
    files = sorted(os.path.relpath(os.path.join(r, f), project) for r, _, fs in os.walk(gen_root) for f in fs
                   if f.endswith("_ESTest.java") or f.endswith("_ESTest_scaffolding.java"))
    with open(os.path.join(project, "bgen_files.txt"), "w") as fl:
        fl.write("\n".join(files) + "\n")
    dropped, imported = [], []
    for rnd in range(1, 21):
        rc, out = docker(project, "javac", "mkdir -p /tmp/o && javac -nowarn -encoding UTF-8 -Xmaxerrs 100000 "
                         "-d /tmp/o -cp target/classes:$(cat bgen_cp.txt) @bgen_files.txt", log)
        if rc == 0:
            break
        lines = out.splitlines()
        errs = {}
        for i, ln in enumerate(lines):
            m = re.match(r"^(\S+\.java):(\d+): error: (.*)$", ln)
            if not m:
                continue
            f = os.path.relpath(m.group(1), "/w") if m.group(1).startswith("/w") else m.group(1)
            ctx = "\n".join(lines[i + 1:i + 6])
            errs.setdefault(f, []).append((int(m.group(2)), m.group(3), ctx))
        if not errs:
            print(f"javac failed without parsable errors (rc={rc}), see {log}")
            return 2
        for f, el in errs.items():
            path = os.path.join(project, f)
            text = open(path).read()
            new_imports, kill_lines = set(), []
            have = set(re.findall(r"^import ([\w.]+);$", text, re.M))
            have_simple = {h.rpartition(".")[2] for h in have}
            for ln, msg, ctx in el:
                cands = []
                if msg.startswith("cannot find symbol"):
                    s = re.search(r"symbol:\s+class (\w+)", ctx)
                    if s and s.group(1) in index:
                        cands = sorted(index[s.group(1)], key=lambda q: rank(q, proj_prefix))
                elif msg.startswith("incompatible types:"):
                    c = re.search(r"incompatible types: ([\w.]+) cannot be converted to ([\w.]+)", msg)
                    if c and c.group(1).rpartition(".")[2] == c.group(2).rpartition(".")[2]:
                        q = c.group(2)  # same simple name: the wildcard picked the wrong class, import the target
                        if q not in have:
                            have_simple.discard(q.rpartition(".")[2])
                        cands = [q]
                elif msg.startswith("reference to") and "ambiguous" in msg:
                    b = re.search(r"both \w+ ([\w.]+) in ([\w.]+) and \w+ ([\w.]+) in ([\w.]+) match", ctx)
                    if b:
                        cands = sorted({b.group(1), b.group(3)}, key=lambda q: rank(q, proj_prefix))
                pick = cands[0] if cands else None
                if pick and pick not in have and pick.rpartition(".")[2] not in have_simple:
                    new_imports.add(pick)
                    have_simple.add(pick.rpartition(".")[2])
                elif pick and pick in new_imports:
                    pass  # same class already being imported this round
                else:
                    kill_lines.append((ln, msg))  # unresolvable, or import present but still failing
            if new_imports:
                imported += [(rnd, f, q) for q in sorted(new_imports)]
                for q in new_imports:  # an explicit import replaces an earlier one with the same simple name
                    text = re.sub(r"^import (?!static)[\w.]+\." + re.escape(q.rpartition(".")[2]) + r";\n", "",
                                  text, flags=re.M)
                text = text.replace("\nimport org.junit.Test;",
                                    "".join(f"\nimport {q};" for q in sorted(new_imports)) + "\nimport org.junit.Test;", 1)
                open(path, "w").write(text)
                continue  # line numbers shifted: re-compile before dropping anything in this file
            head, *blocks = text.split(MARK)
            tail = ""
            if blocks:
                last = blocks[-1]
                cut = last.rstrip().rfind("}")
                blocks[-1], tail = last[:cut], last[cut:]
            starts, line = [], head.count("\n") + 1
            for b in blocks:
                starts.append(line)
                line += (MARK + b).count("\n")
            kill = {}
            for ln, msg in kill_lines:
                for i in range(len(blocks) - 1, -1, -1):
                    if ln >= starts[i]:
                        kill.setdefault(i, msg)
                        break
                else:
                    print(f"error outside any method in {f}:{ln}: {msg}")
                    return 3
            for i, msg in sorted(kill.items()):
                dropped.append((rnd, f, re.search(r"public void (\w+)\(", blocks[i]).group(1), msg))
            keep = [b for i, b in enumerate(blocks) if i not in kill]
            open(path, "w").write(head + "".join(MARK + b for b in keep) + tail)
    else:
        print("still not compiling after 20 rounds")
        return 4
    with open(os.path.join(project, "bgen_dropped.tsv"), "w") as dt:
        dt.write("round\tfile\tmethod\terror\n")
        for r in dropped:
            dt.write("\t".join(map(str, r)) + "\n")
    with open(os.path.join(project, "bgen_imports.tsv"), "w") as it:
        it.write("round\tfile\timport\n")
        for r in imported:
            it.write("\t".join(map(str, r)) + "\n")
    total = sum(open(os.path.join(project, f)).read().count(MARK) for f in files)
    print(f"compiled: methods_kept={total} methods_dropped={len(dropped)} imports_added={len(imported)} "
          f"rounds={rnd} log={log}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
