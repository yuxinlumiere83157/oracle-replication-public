"""Tests for the B-GEN-NEXT additions: rebuilt EvoSuite scaffolding, PIT-unsafe test emulation, PIT version table,
commit identification of git-only repositories (scripts/bgen/*, scripts/bgen_git_commit.py, scripts/b_audit_gen.py)."""
from __future__ import annotations

import csv
import importlib.util
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BGEN = ROOT / "scripts" / "bgen"
MUT_PREFIX = "org.pitest.mutationtest.engine.gregor.mutators."


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gitc = _load(ROOT / "scripts" / "bgen_git_commit.py", "bgen_git_commit")
gen = _load(ROOT / "scripts" / "b_audit_gen.py", "b_audit_gen_next")


def _py(*args, cwd=ROOT):
    return subprocess.run([sys.executable, "-I", *map(str, args)], cwd=cwd, capture_output=True, text=True)


# ---------- make_evosuite_tests.py --scaffolding ----------
def _inputs(tmp_path: Path) -> tuple[Path, Path]:
    src = tmp_path / "inputs.csv"
    with open(src, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["", "cut", "docstring", "mut", "tp", "assertion", "package_name", "test_class"])
        w.writerow([0, "class Foo {}", "doc", "int f()", "public void test0() throws Throwable {\n  Foo foo0 = new Foo();\n}",
                    "assertNotNull(foo0);", "pkg.a", "Foo_ESTest"])
        w.writerow([1, "class Foo {}", "doc", "int f()", "public void test1() throws Throwable {\n  int x = 1;\n}",
                    "assertEquals(1, x);", "pkg.a", "Foo_ESTest"])
    classes = tmp_path / "classes"
    (classes / "pkg" / "a").mkdir(parents=True)
    for n in ("Foo.class", "Foo$Inner.class", "Bar.class", "package-info.class"):
        (classes / "pkg" / "a" / n).write_bytes(b"")
    return src, classes


def test_scaffolding_follows_the_evosuite_template(tmp_path):
    src, classes = _inputs(tmp_path)
    out = tmp_path / "src" / "test" / "java"
    out.mkdir(parents=True)  # as in a project: bgen_rows.tsv goes to src/test/
    r = _py(BGEN / "make_evosuite_tests.py", src, out, classes, "--scaffolding")
    assert r.returncode == 0, r.stderr
    assert "rows_kept=2" in r.stdout and "scaffolding_classes=3" in r.stdout
    test = (out / "pkg" / "a" / "Foo_ESTest.java").read_text()
    assert "public class Foo_ESTest extends Foo_ESTest_scaffolding {" in test
    assert "separateClassLoader = false, useJEE = true)" in test and "resetStaticState = true" in test
    assert test.count("@Test(timeout = 4000)") == 2
    sc = (out / "pkg" / "a" / "Foo_ESTest_scaffolding.java").read_text()
    for s in ('RuntimeSettings.className = "pkg.a.Foo";', "Runtime.getInstance().resetRuntime();",
              "InstrumentingAgent.activate();", "Sandbox.SandboxMode.RECOMMENDED",
              'setProperty("user.timezone", "GMT")', "ClassResetter.getInstance().setClassLoader(Foo_ESTest_scaffolding",
              '"pkg.a.Foo$Inner"', '"pkg.a.Bar"'):
        assert s in sc, s
    assert "package-info" not in sc
    # without the flag: no scaffolding, no runner header (B-GEN's original rebuild is unchanged)
    out2 = tmp_path / "plain"
    assert _py(BGEN / "make_evosuite_tests.py", src, out2, classes).returncode == 0
    assert not (out2 / "pkg" / "a" / "Foo_ESTest_scaffolding.java").exists()
    assert "EvoRunner" not in (out2 / "pkg" / "a" / "Foo_ESTest.java").read_text()


def test_probe_and_preload_sources(tmp_path):
    proj = tmp_path / "p"
    (proj / "target" / "classes" / "pkg").mkdir(parents=True)
    (proj / "target" / "classes" / "pkg" / "A.class").write_bytes(b"")
    (proj / "target" / "classes" / "pkg" / "A$1.class").write_bytes(b"")
    (proj / "src" / "test" / "java" / "pkg").mkdir(parents=True)
    assert _py(BGEN / "preload_check.py", proj, "pkg").returncode == 0
    assert (proj / "bgen_preload_classes.txt").read_text().split() == ["pkg.A", "pkg.A$1"]
    pre = (proj / "src" / "test" / "java" / "pkg" / "AAAA_BgenPreload.java").read_text()
    assert "Class.forName(c, false," in pre and "_ESTest" not in pre  # never picked up by -Dtest=*_ESTest or PIT
    assert _py(BGEN / "scaffold_probe.py", proj, "pkg", "A_ESTest", "pkg.A", "pkg.A.go();").returncode == 0
    probe = (proj / "src" / "test" / "java" / "pkg" / "BgenProbe_ESTest.java").read_text()
    assert "extends A_ESTest_scaffolding" in probe and "pkg.A.go();" in probe and "assert" not in probe.lower()


def test_shell_scripts_parse():
    for sh in ("count_mutants.sh", "pit_versions.sh", "scaffold_safe.sh", "run_repo.sh", "run_pit.sh", "prepare_repo.sh"):
        assert subprocess.run(["bash", "-n", str(BGEN / sh)]).returncode == 0, sh


# ---------- bgen_git_commit.py ----------
def test_strip_comments_respects_literals():
    src = 'a = "http://x"; // c\n/* d */ b = \'/\'; c = "\\"//"; e'
    out = gitc.strip_comments(src)
    assert '"http://x"' in out and "// c" not in out and "/* d */" not in out and '"\\"//"' in out and "e" in out
    assert gitc.flat("int  x = 1; /** doc */\n int y;") == "intx=1;inty;"


def _git(repo: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env).stdout


def test_commit_candidates_from_cut_text(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    f = repo / "src" / "main" / "java" / "p" / "Foo.java"
    f.parent.mkdir(parents=True)
    versions = ["package p;\npublic class Foo {\n  int f() { return 1; }\n}\n",
                "package p;\n/** Foo. */\npublic class Foo {\n  /** f. */\n  int f() { return 2; }\n}\n",
                "package p;\n/** Foo, reworded. */\npublic class Foo {\n  /** f. */\n  int f() {\n    return 2;\n  }\n}\n"]
    for i, text in enumerate(versions):
        f.write_text(text)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", f"v{i}")
    src = tmp_path / "in.csv"
    with open(src, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["", "cut", "docstring", "mut", "tp", "assertion", "package_name", "test_class"])
        w.writerow([0, "public class Foo {\n\n  \n  int f() { return 2; }\n}\n", "d", "m", "t", "a", "p", "Foo_ESTest"])
    out = tmp_path / "c.tsv"
    r = _py(ROOT / "scripts" / "bgen_git_commit.py", src, repo, out)
    assert r.returncode == 0, r.stderr
    assert "candidates=2" in r.stdout and "groups=2" in r.stdout and "main_dir='src/main/java'" in r.stdout
    with open(out, newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    assert [r["classes_missing"] for r in rows] == ["0", "0", "1"]  # newest first; v0 has other code
    assert all(r["classes_ws_only"] == "1" for r in rows[:2])  # the cut text has its comments removed


# ---------- b_audit_gen.py: PIT version rows ----------
def _pv_run(d: Path, gen_counts: dict, detected: int):
    d.mkdir(parents=True)
    rows = []
    for m, n in gen_counts.items():
        rows += [["A.java", "pkg.A", MUT_PREFIX + m + "Mutator", "f", i, "SURVIVED", "none"] for i in range(n)]
    for r in rows[:detected]:
        r[5] = "KILLED"
    with open(d / "mutations.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)
    g = len(rows)
    (d / "compare.tsv").write_text(f"[x]\nSUMMARY\tx\tgenerated={g}\tper_mutator_generated_match=x\t"
                                   f"killed_strict={detected} (0%)\tdetected={detected} (0%)\tconsole_killed=0\n")


def test_pit_versions_group_and_pin(tmp_path):
    base = Counter({"Math": 3, "VoidMethodCall": 2})
    _pv_run(tmp_path / "x-pit1.4.11", {"Math": 3, "VoidMethodCall": 2, "Increments": 1}, 2)
    _pv_run(tmp_path / "x-pit1.10.0", {"Math": 2, "VoidMethodCall": 3}, 1)
    _pv_run(tmp_path / "x-pit1.15.8", dict(base), 1)
    _pv_run(tmp_path / "x-pit1.17.4", dict(base), 1)
    cells = {("f.csv", "EvoSuite", "PV1"): {"gen": base, "killed": Counter({"Math": 1})}}
    pv = gen.pit_versions(tmp_path, cells, list(cells))
    assert [v["version"] for v in pv] == ["1.4.11", "1.10.0", "1.15.8", "1.17.4"]  # release order, not string order
    assert [v["equal"] for v in pv] == [False, False, True, True]
    x = {"D": 1, "n_rows": 7}
    row = gen.pitversion_row(tmp_path, tmp_path, "pkg", "commons-dbutils-1.7", cells, list(cells), pv, x, "loc")
    assert row["recomputed"].startswith("1.15.8–1.17.4（测试的 4 个") and row["diff"] == "1.10.0 及更早不同"
    assert row["verdict"] == "不可重建" and "Increments 1 vs 0" in row["note"]
    with pytest.raises(gen.PremiseError):  # a matching version must detect what the reference run detects
        gen.pitversion_row(tmp_path, tmp_path, "pkg", "commons-dbutils-1.7", cells, list(cells), pv, {"D": 2, "n_rows": 7}, "l")
    with pytest.raises(gen.PremiseError):
        gen.pv_span([pv[0], pv[2]], pv)  # not consecutive


def test_gained_counts_new_detections_by_killer(tmp_path):
    def run(d, sts):
        d.mkdir()
        with open(d / "mutations.csv", "w", newline="") as f:
            csv.writer(f).writerows([["A.java", "pkg.A", MUT_PREFIX + "MathMutator", "f", i, s, k] for i, (s, k) in enumerate(sts)])
    run(tmp_path / "a", [("KILLED", "pkg.T_ESTest"), ("SURVIVED", "none"), ("NO_COVERAGE", "none")])
    run(tmp_path / "b", [("KILLED", "pkg.T_ESTest"), ("KILLED", "pkg.U_ESTest"), ("TIMED_OUT", "pkg.U_ESTest")])
    assert gen.gained(tmp_path / "a", tmp_path / "b") == Counter({("A", "U_ESTest"): 2})
    assert not gen.gained(tmp_path / "b", tmp_path / "a")
