"""B-GEN-LEDGER: generation-task (RQ4 PiTest) layer-1 rows for the discrepancy ledger.

Called by scripts/b_audit.py (`make audit`); never edit replication/discrepancy_ledger.csv by hand.
Inputs (read-only):
  - the committed B-GEN evidence, runs/2026-11-14/bgen/<run>/{mutations.csv,rows.tsv,dropped.tsv,failing.tsv,
    compare.tsv} (our PIT 1.17.4 reruns, JDK 8, DEFAULTS mutators, all main classes; docs/generation_feasibility.md);
  - the package's per-mutator PiTest counts, mutants_killed/<repo>/<repo>/<model file>.csv (Zenodo 23347378).

Rows are written as findings (owner decision 2026-11-14 ~01:15, item 2):
  - GEN-RQ4-mutants-<repo>: the mutant population per mutator, ours vs the package (一致 when every mutator
    matches; package cells whose Generated is exactly twice ours for every mutator are a package artefact and
    are listed, not counted as a mismatch);
  - GEN-RQ4-killed-<repo>: the EvoSuite-side killed count. Verdict 不可重建 by construction: each model's
    EvoSuite side is that model's own, unpublished subset of tests, so the exact per-model counts cannot be
    recomputed. The note says where our rebuilt suite falls relative to the package range (min-max over the
    4 model files x 3 PVs, cells with doubled Generated excluded).
  - GEN-RQ4-pitversion-dbutils (B-GEN-NEXT): the PIT version narrowed by the per-mutator population;
  - GEN-RQ4-commit-<repo> (B-GEN-NEXT: http-request; B-GEN-NEXT2: scribejava, JSON-java, spark, jsoup): the source
    commit of a git-only repository, narrowed by the CSV cut text (scripts/bgen_git_commit.py) and checked per
    main-tree group by the PIT mutant population with a placeholder test (runs/<date>/bgen/git/, GIT_REPOS); failed
    builds are listed with their diagnosis (BUILD_FAILURES), never counted as results.
The premises of every sentence in the notes are asserted from the data; if new evidence breaks one, the
generator stops with an error instead of writing a stale sentence.
LEDGER-REV (FR-LEDGER finding 5): hypotheses stay hypotheses -- a tested variant that does not close a gap is
"未获支持", never "refuted" for a whole class of causes; "same population" is scoped to the modal cells of the rebuilt
repositories (the package has other populations, DATA-RQ4-denominators); the per-model EvoSuite subset is cited from
the paper (§4.4, Table 6 caption), not presented as our inference.
"""
from __future__ import annotations

import csv
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["GPT-3.5-turbo.csv", "gpt4omini_acc5.csv", "codestral_acc5.csv", "deepseek_chat_acc5.csv"]
PV_ID = {"MUT + TP": "PV1", "Docstring + MUT + TP": "PV2", "CUT + Docstring + MUT + TP": "PV3"}
DETECTED = {"KILLED", "TIMED_OUT", "MEMORY_ERROR", "RUN_ERROR"}  # same definition as scripts/bgen/compare_pit.py

# repo label, package directory under mutants_killed/, B-GEN runs (key -> run directory)
REPOS = [
    ("commons-dbutils-1.7", "commons-dbutils-1.7",
     {"filtered": "dbutils", "all": "dbutils-all",
      # B-GEN-NEXT: rebuilt EvoSuite scaffolding, and the same minus PIT-unsafe tests (scripts/bgen/preload_check.py)
      "scaffold": "dbutils-scaffold", "all_scaffold": "dbutils-all-scaffold",
      "scaffold_safe": "dbutils-scaffold-safe", "all_scaffold_safe": "dbutils-all-scaffold-safe"}),
    ("commons-validator-1.7", "commons-validator-1.7",
     {"first1000": "validator-filtered", "seed0": "validator-seed0", "all": "validator-all",
      "evorunner": "validator-evorunner", "scaffold": "validator-scaffold", "scaffold_safe": "validator-scaffold-safe"}),
    ("commons-pool2-2.11.1", "commons-pool2-2.11.1-src", {"first1000": "pool2-first", "seed0": "pool2-seed0"}),
]
SHORT = {"commons-dbutils-1.7": "dbutils", "commons-validator-1.7": "validator", "commons-pool2-2.11.1": "pool2"}
METHOD_KILLED = ("detected = KILLED + TIMED_OUT + MEMORY_ERROR + RUN_ERROR（PIT mutations.csv）；MS = detected / generated；"
                 "包范围 = 4 个模型文件 × 3 个 PV 的 EvoSuite 侧 ΣKilled/ΣGenerated 的最小–最大（排除 Generated 翻倍的格）")
METHOD_MUTANTS = ("B-GEN：Apache 源码发布包（校验和已核）+ maven:3.9-eclipse-temurin-8 + PIT 1.17.4，DEFAULTS 算子组、变异全部主类；"
                  "逐算子比较 mutations.csv 行数与包内每个格（模型文件 × LLM/EvoSuite × PV）的 Generated_ 列")
CMP_MUTANTS = "复现包（mutants_killed）vs 第一层重建（B-GEN 重跑 PiTest）"
CMP_KILLED = "复现包（EvoSuite 侧 4 模型 × 3 PV 的范围）vs 第一层重建（B-GEN 重跑 PiTest）"
BASIS_COUNT = "精确（逐算子计数）"
# Short fragments of the paper (<= 15 words each) that state the per-model test subset; checked against the parsed text.
SUBSET_Q = ("test cases for which the LLM generated at least one assertion that passes", "v2_s44_subset")
CAPTION_Q = ("the same test cases were created with their respective Evosuite oracles", "v2_t6_caption")


class PremiseError(RuntimeError):
    """A sentence of a ledger note no longer follows from the data."""


def premise(ok: bool, what: str) -> None:
    if not ok:
        raise PremiseError(f"B-GEN ledger note premise failed: {what}")


def rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(p)


def pct(k: int, g: int) -> str:
    return f"{100 * k / g:.2f}"


def short_mut(name: str) -> str:
    return name.rsplit(".", 1)[-1].removesuffix("Mutator")


def read_run(run_dir: Path) -> dict:
    """Our side of one B-GEN run, from the committed evidence files."""
    gen, strict, det = Counter(), Counter(), Counter()
    status = Counter()
    with open(run_dir / "mutations.csv", newline="") as f:
        for row in csv.reader(f):
            m, st = short_mut(row[2]), row[5]
            gen[m] += 1
            status[st] += 1
            strict[m] += st == "KILLED"
            det[m] += st in DETECTED
    with open(run_dir / "rows.tsv", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    with open(run_dir / "dropped.tsv", newline="") as f:
        dropped = {(r["file"], r["method"]) for r in csv.DictReader(f, delimiter="\t")}
    with open(run_dir / "failing.tsv", newline="") as f:  # no header: round, class, method, kind, message
        failing = {(r[1], r[2]) for r in csv.reader(f, delimiter="\t") if r}
    n_rows = len(rows)
    out = dict(gen=gen, strict=strict, det=det, status=status, G=sum(gen.values()), S=sum(strict.values()),
               D=sum(det.values()), nonviable=status["NON_VIABLE"], n_rows=n_rows,
               compiled=n_rows - len(dropped), green=n_rows - len(dropped) - len(failing),
               classes=sorted({r["test_class"] for r in rows}), name=run_dir.name)
    # consistency with the B-GEN summary line (compare.tsv, written by scripts/bgen/compare_pit.py)
    summ = [ln for ln in (run_dir / "compare.tsv").read_text().splitlines() if ln.startswith("SUMMARY")]
    premise(len(summ) == 1, f"{run_dir.name}: one SUMMARY line in compare.tsv")
    m = re.search(r"generated=(\d+).*killed_strict=(\d+) .*detected=(\d+) ", summ[0])
    premise(m is not None and tuple(map(int, m.groups())) == (out["G"], out["S"], out["D"]),
            f"{run_dir.name}: mutations.csv totals equal compare.tsv SUMMARY")
    return out


def read_mutants(run_dir: Path) -> dict:
    """Per mutant (file, class, mutator, method, line) of one run: sorted statuses and the first killing test class.

    PIT 1.17.4's CSV names only the killing test class, so attribution below is per test class."""
    out: dict = {}
    with open(run_dir / "mutations.csv", newline="") as f:
        for row in csv.reader(f):
            out.setdefault((row[0], row[1], short_mut(row[2]), row[3], row[4]), []).append(
                (row[5], row[6] if len(row) > 6 else ""))
    return out


def gained(a: Path, b: Path) -> Counter:
    """Detected mutants of run b that run a does not detect: Counter of (mutated class, killing test class)."""
    A, B = read_mutants(a), read_mutants(b)
    gain: Counter = Counter()
    for k, sts in B.items():
        na = sum(s in DETECTED for s, _ in A.get(k, []))
        nb = sum(s in DETECTED for s, _ in sts)
        if nb > na:
            killer = next(t for s, t in sts if s in DETECTED)
            gain[(k[1].rsplit(".", 1)[-1], killer.rsplit(".", 1)[-1])] += nb - na
    return gain


def preload_dropped(run_dir: Path) -> list[tuple[str, str, str]]:
    """Tests removed as PIT-unsafe (failing.tsv round 'preload'): (class, method, message)."""
    with open(run_dir / "failing.tsv", newline="") as f:
        return [(r[1], r[2], r[4]) for r in csv.reader(f, delimiter="\t") if r and r[0] == "preload"]


def loop_failures(run_dir: Path) -> dict:
    """Tests removed by the green loop of a run (any round except 'preload'): (class, method) -> message."""
    with open(run_dir / "failing.tsv", newline="") as f:
        return {(r[1], r[2]): r[4] for r in csv.reader(f, delimiter="\t") if r and r[0] != "preload"}


def read_package(repo_dir: Path) -> dict:
    """(file, side, PV) -> {'gen': Counter per mutator, 'killed': Counter per mutator}."""
    cells: dict = {}
    for fn in FILES:
        with open(repo_dir / fn, newline="") as f:
            for row in csv.DictReader(f):
                mut = short_mut(row["Mutator"])
                for col, v in row.items():
                    kind, _, rest = col.partition("_")
                    if kind not in ("Generated", "Killed"):
                        continue
                    side, pv = rest.split(" (", 1)
                    c = cells.setdefault((fn, side, PV_ID[pv[:-1]]), {"gen": Counter(), "killed": Counter()})
                    c["gen" if kind == "Generated" else "killed"][mut] += int(float(v or 0))
    premise(len(cells) == len(FILES) * 2 * 3, f"{repo_dir.name}: 24 package cells")
    return cells


def classify_cells(cells: dict, base: Counter) -> dict:
    out = {"equal": [], "doubled": [], "other": []}
    for key in sorted(cells):
        g = cells[key]["gen"]
        if set(g) == set(base) and all(g[m] == base[m] for m in base):
            out["equal"].append(key)
        elif set(g) == set(base) and all(g[m] == 2 * base[m] for m in base):
            out["doubled"].append(key)
        else:
            out["other"].append(key)
    return out


def cell_name(key: tuple) -> str:
    fn, side, pv = key
    return f"{fn} {side} {pv}"


def evo_range(cells: dict, equal: list) -> dict:
    ev = [(sum(cells[k]["killed"].values()), sum(cells[k]["gen"].values()), k) for k in equal if k[1] == "EvoSuite"]
    lo, hi = min(ev), max(ev)
    per_mut_min = {m: min(cells[k]["killed"][m] for _, _, k in ev) for m in cells[ev[0][2]]["gen"]}
    return dict(lo=lo, hi=hi, n=len(ev), per_mut_min=per_mut_min)


def rng_text(r: dict) -> str:
    return f"{pct(r['lo'][0], r['lo'][1])}–{pct(r['hi'][0], r['hi'][1])}（{r['lo'][0]}–{r['hi'][0]} / {r['lo'][1]}）"


def run_text(x: dict) -> str:
    return f"{pct(x['D'], x['G'])}%（{x['D']}/{x['G']}）"


def val_text(x: dict) -> str:
    """Value for the 重算值 column (the claim column already says %)."""
    return f"{pct(x['D'], x['G'])}（{x['D']} / {x['G']}）"


def sp(label: str) -> str:
    """No space after a full-width closing parenthesis."""
    return label if label.endswith("）") else label + " "


def validator_scaffold_text(bdir: Path, runs: dict, R: dict, x: dict, lo_k: int, hi_k: int) -> str:
    """B-GEN-NEXT sentence for the validator row: rebuilt scaffolding, and the PIT-unsafe tests behind most of its gain."""
    sc, sf = R["scaffold"], R["scaffold_safe"]
    base_fail = loop_failures(bdir / runs["first1000"])
    sc_fail = loop_failures(bdir / runs["scaffold"])
    fixed = {k: base_fail[k] for k in base_fail if k not in sc_fail}
    unsafe = {(c, m) for c, m, _ in preload_dropped(bdir / runs["scaffold_safe"])}
    premise(set(sc_fail) < set(base_fail) and bool(fixed), "validator scaffolding: a strict subset of the failures remains")
    premise(unsafe == set(fixed), "validator: the PIT-unsafe tests are exactly the tests the scaffolding fixed")
    premise(all("DomainValidator" in c for c, _ in sc_fail), "validator scaffolding: the remaining failures are DomainValidator")
    clock = sum("Feb 14" in msg for msg in fixed.values())
    cal = sum("MockGregorianCalendar" in msg for msg in fixed.values())
    premise(clock + cal == len(fixed), "validator: the fixed tests are fixed-clock or MockGregorianCalendar tests")
    g = gained(bdir / runs["first1000"], bdir / runs["scaffold"])
    gs = gained(bdir / runs["first1000"], bdir / runs["scaffold_safe"])
    premise(sum(g.values()) == sc["D"] - x["D"] and sum(gs.values()) == sf["D"] - x["D"]
            and not gained(bdir / runs["scaffold"], bdir / runs["first1000"]),
            "validator scaffolding: increases are exactly the newly detected mutants (none lost)")
    unsafe_cls = {c.rsplit(".", 1)[-1] for c, _ in unsafe}
    by_unsafe = Counter({k: n for k, n in g.items() if k[1] in unsafe_cls})
    premise(sum(by_unsafe.values()) == sum(g.values()) - sum(gs.values()),
            "validator: the scaffolding gain beyond the safe run is attributed to the unsafe tests' classes")
    premise(lo_k <= sf["D"] <= sc["D"] <= hi_k, "validator scaffolding runs inside the range")
    mut_cls = "、".join(sorted({c for c, _ in by_unsafe}))
    return (f"scaffolding 等价设置（B-GEN-NEXT，EvoSuite 1.0.6 模板重建）：surefire 下原先在原程序上失败的 {len(base_fail)} 个测试中"
            f" {len(fixed)} 个通过（固定时钟 {clock}、MockGregorianCalendar {cal}），{len(sc_fail)} 个 DomainValidator 静态状态测试仍失败；"
            f"PIT 下 detected {run_text(sc)}（+{sc['D'] - x['D']}），其中 {sum(by_unsafe.values())} 个由这 {len(fixed)} 个新通过测试所在的"
            f"测试类击杀，被击杀的变异体都在 {mut_cls} 上——PIT 插入变异体时绕开 EvoSuite 插桩（scaffold_probe.tsv），这 {len(fixed)} 个测试"
            f"在这样加载的未变异代码上也失败（preload_check.py），属虚假击杀；去掉它们后 {run_text(sf)}（+{sf['D'] - x['D']}）。"
            "两者都在范围内。")


def vkey(v: str) -> tuple:
    return tuple(int(p) for p in v.split("."))


def pit_versions(pdir: Path, cells: dict, equal: list) -> list[dict]:
    """B-GEN-NEXT PIT version sweep on one suite: one dict per version (release order), population vs the package."""
    base = cells[equal[0]]["gen"]
    out = []
    for d in sorted(pdir.iterdir()):
        m = re.search(r"-pit(\d+(?:\.\d+)+)$", d.name)
        if not m or not (d / "mutations.csv").exists():
            continue
        gen, det, strict = Counter(), Counter(), Counter()
        with open(d / "mutations.csv", newline="") as f:
            for row in csv.reader(f):
                mu = short_mut(row[2])
                gen[mu] += 1
                det[mu] += row[5] in DETECTED
                strict[mu] += row[5] == "KILLED"
        summ = [ln for ln in (d / "compare.tsv").read_text().splitlines() if ln.startswith("SUMMARY")]
        mm = re.search(r"generated=(\d+).*killed_strict=(\d+) .*detected=(\d+) ", summ[0]) if len(summ) == 1 else None
        G, S, D = sum(gen.values()), sum(strict.values()), sum(det.values())
        premise(mm is not None and tuple(map(int, mm.groups())) == (G, S, D), f"{d.name}: mutations.csv equals compare.tsv")
        out.append(dict(version=m.group(1), key=vkey(m.group(1)), gen=gen, G=G, S=S, D=D, det=det,
                        equal=set(gen) == set(base) and all(gen[k] == base[k] for k in base)))
    premise(len(out) >= 2, f"{pdir}: at least two PIT versions")
    return sorted(out, key=lambda v: v["key"])


def pv_span(sub: list[dict], allv: list[dict] | None = None) -> str:
    """'a–b' for a run of consecutive tested versions (asserted consecutive when allv is given)."""
    if allv is not None:
        idx = [allv.index(v) for v in sub]
        premise(idx == list(range(idx[0], idx[0] + len(idx))), "versions form one consecutive run of the tested list")
    return sub[0]["version"] if len(sub) == 1 else f"{sub[0]['version']}–{sub[-1]['version']}"


def pitversion_row(bdir: Path, mroot: Path, pkg: str, repo: str, cells: dict, equal: list, pv: list[dict],
                   x: dict, loc: str) -> dict:
    base = cells[equal[0]]["gen"]
    groups: list[list[dict]] = []
    for v in pv:  # consecutive versions with the same population
        if groups and groups[-1][-1]["gen"] == v["gen"]:
            groups[-1].append(v)
        else:
            groups.append([v])
    match = [v for v in pv if v["equal"]]
    premise(bool(match), "pitver: some version reproduces the package population")
    span = pv_span(match, pv)
    first_match = pv.index(match[0])
    premise(first_match > 0 and match[-1] is pv[-1], "pitver: the matching versions are the newest tested ones")
    before = pv[first_match - 1]
    parts = []
    for grp in groups:
        g = grp[0]["gen"]
        diff = "；".join(f"{m} {g.get(m, 0)} vs {base.get(m, 0)}" for m in sorted(set(g) | set(base)) if g.get(m, 0) != base.get(m, 0))
        ds = sorted({v["D"] for v in grp})
        parts.append(f"{pv_span(grp)}（{len(grp)} 个）：{grp[0]['G']} 个，" + ("逐算子与包相同" if not diff else f"与包不同（{diff}）")
                     + f"，detected {'/'.join(map(str, ds))}")
    d_match = sorted({v["D"] for v in match})
    premise(d_match == [x["D"]], "pitver: the matching versions detect what 1.17.4 detects")
    note = ("发现：作者的 PiTest 版本论文和复现包都没写；变异体总体（逐算子 Generated）随版本变化，可用来收窄。"
            f"同一测试集（过滤后 {x['n_rows']} 行，全部通过）在 {len(pv)} 个 Java 8 版的 PIT 下各跑一次，按版本分组："
            + "；".join(parts) + "。"
            f"逐算子与复现包相同的只有 {span}（测试过的 {len(match)} 个版本），{before['version']} 及更早都不同。"
            f"检出数与版本无关：变异体总体相同的版本 detected 都是 {x['D']}，"
            "所以 PIT 版本解释不了 dbutils 低于包内最小值的差距（GEN-RQ4-killed-dbutils）。"
            "未测：1.18.0 起的版本（类文件 55，需要 Java 11，不在固定的 JDK 8 镜像内）和已测版本之间的补丁版本。"
            f"结论：作者的 PIT 与 {span} 的变异体总体一致，与 {before['version']} 及更早不一致；是否为 1.18 以后的版本未知。"
            "前提：作者编译出的字节码与我们固定的 JDK 8 镜像相同；换用别的编译器或 JDK 可能改变变异体数"
            f"（{before['version']} 与包相比逐算子共差 "
            f"{sum(abs(before['gen'].get(k, 0) - base.get(k, 0)) for k in set(before['gen']) | set(base))} 个变异体），"
            "所以这是“一致”，不是“确定版本”")
    return dict(id=f"GEN-RQ4-pitversion-{SHORT[repo]}", ver="v2", loc=loc,
                claim=f"{repo}：作者所用 PiTest 版本（论文与复现包未写），按逐算子变异体数收窄",
                declared="未写", recomputed=f"{span}（测试的 {len(pv)} 个 Java 8 版本中 {len(match)} 个逐算子与包相同）",
                diff=f"{before['version']} 及更早不同", cmp="复现包（mutants_killed 逐算子 Generated）vs 同一测试集在不同 PIT 版本下重跑",
                verdict="不可重建",
                method=(f"B-GEN-NEXT：{repo} 过滤后 {x['n_rows']} 行的同一测试集，maven:3.9-eclipse-temurin-8，"
                        f"targetClasses=org.apache.commons.dbutils.*、默认算子，每个版本一次 PIT（scripts/bgen/pit_versions.sh）；"
                        "逐算子比较 mutations.csv 与包内 Generated，记录 detected"),
                source=f"{rel(bdir)}/pitver/{{dbutils-pit<版本>/mutations.csv,summary.tsv}}；mutants_killed/{pkg}/{pkg}/*.csv",
                note=note)


# B-GEN-NEXT / B-GEN-NEXT2 check 3: git-only repositories whose commit is narrowed by cut text + PIT mutant counts.
# (package repository = clone name, run-directory prefix under <bgen>/git/, how the module was built)
GIT_REPOS = [
    ("http-request", "httpreq-", "lib/ 模块单独构建（根目录没有 reactor POM）"),
    ("scribejava", "scribejava-", "scribejava-core 模块，mvn -pl scribejava-core -am（同级模块 scribejava-java8 一起构建），"
                                  "-Djava.release=（POM 的 java.release 为 7，JDK 8 的 javac 不支持 --release）；"
                                  "maven-compiler-plugin 3.8.1 的提交另加 -Dmaven.compiler.source/target=1.7（3.10.1 的默认即 1.7），"
                                  "字节码都是 Java 7 级"),
    ("JSON-java", "jsonjava-", "根目录 POM"),
    ("spark", "spark-", "根目录 POM"),
    ("jsoup", "jsoup-", "根目录 POM"),
]
# Build failures in the committed pit_tail.txt / errors.txt of a run directory, with their diagnosis.
BUILD_FAILURES = [
    (r"Non-resolvable parent POM", "只挂载了模块目录，父 POM 不可见"),
    (r"Could not resolve dependencies.*scribejava-java8", "同级模块 scribejava-java8 没有构建（未加 -am）"),
    (r"not supported in -source 1\.6", "清空 java.release 后 maven-compiler-plugin 3.8.1 默认 -source 1.6，菱形语法等不能编译"
                                       "（加 -Dmaven.compiler.source/target=1.7 后，*-am17 构建成功）"),
    (r"class file version 55\.0", "该提交的 checkstyle 依赖要求 Java 11，JDK 8 下插件加载即失败（-Dcheckstyle.skip 不起作用）；"
                                  "它与已构建的 12c6b05 主源码树相同，没有重试"),
]


def _when(d: str) -> datetime:
    return datetime.fromisoformat(d.replace("Z", "+00:00"))  # offsets differ per commit


def git_runs(gdir: Path, prefix: str, shas: list[str]) -> list[dict]:
    """PIT runs of one git-only repository (committed run directories): population, or the diagnosed build failure."""
    out = []
    for d in sorted(gdir.glob(prefix + "*")):
        if not d.is_dir():
            continue
        tail = (d / "pit_tail.txt").read_text()
        m = re.search(r"^commit=(\w+)", tail, re.M)
        premise(m is not None, f"{d.name}: pit_tail.txt names the commit")
        full = [s for s in shas if s.startswith(m.group(1))]
        premise(len(full) == 1, f"{d.name}: commit {m.group(1)} resolves to exactly one commit of the clone")
        r = dict(name=d.name, sha=full[0], ok=(d / "mutations.csv").exists())
        if r["ok"]:
            premise("BGEN_EXIT=0" in tail, f"{d.name}: a run with mutations.csv exited 0")
            gen, keys, lines = Counter(), Counter(), Counter()
            with open(d / "mutations.csv", newline="") as f:
                for row in csv.reader(f):
                    gen[short_mut(row[2])] += 1
                    keys[(row[1], short_mut(row[2]), row[3])] += 1
                    lines[(row[1], short_mut(row[2]), row[3], row[4])] += 1
            r.update(gen=gen, keys=keys, lines=lines, G=sum(gen.values()))
        else:
            premise("BGEN_EXIT=1" in tail, f"{d.name}: a run without mutations.csv failed")
            text = tail + ((d / "errors.txt").read_text() if (d / "errors.txt").exists() else "")
            hits = [label for pat, label in BUILD_FAILURES if re.search(pat, text, re.S)]
            premise(len(hits) == 1, f"{d.name}: the build failure has exactly one known diagnosis")
            r["fail"] = hits[0]
        out.append(r)
    return out


def mut_diff(gen: Counter, base: Counter) -> str:
    return "；".join(f"{m} {gen.get(m, 0)} vs {base.get(m, 0)}" for m in sorted(set(base) | set(gen))
                    if gen.get(m, 0) != base.get(m, 0))


def commit_row(bdir: Path, mroot: Path, loc: str, repo: str, prefix: str, build: str) -> dict:
    """One ledger row per git-only repository: candidate commits from cut text, confirmed per main-tree group by PIT."""
    gdir = bdir / "git"
    with open(gdir / f"{repo}_commits.tsv", newline="") as f:
        commits = list(csv.DictReader(f, delimiter="\t"))
    by_sha = {r["sha"]: r for r in commits}
    cand = sorted((r for r in commits if r["classes_missing"] == "0"), key=lambda r: _when(r["date"]))
    premise(bool(cand), f"{repo}: some commit matches every class")
    cand_sha = {r["sha"] for r in cand}
    head = re.search(rf"^repo={re.escape(repo)}\turl=(\S+)\thead=(\w+)\thead_date=(\S+)", (gdir / "clones.txt").read_text(), re.M)
    premise(head is not None, f"clones.txt has the {repo} HEAD")
    url, head_sha, head_date = head.groups()
    tags = []
    if (gdir / f"{repo}_tags.tsv").exists():
        with open(gdir / f"{repo}_tags.tsv", newline="") as f:
            tags = list(csv.DictReader(f, delimiter="\t"))
    n_cls = sum(int(cand[0].get(k) or 0) for k in ("classes_verbatim", "classes_ws_only", "classes_imports_ignored"))
    n_imp = max(int(r.get("classes_imports_ignored") or 0) for r in cand)
    runs = git_runs(gdir, prefix, [r["sha"] for r in commits])
    ok_runs = [r for r in runs if r["ok"]]
    failed = [r for r in runs if not r["ok"]]
    cells = read_package(mroot / repo / repo)
    pops = Counter(tuple(sorted(c["gen"].items())) for c in cells.values())
    base = Counter(dict(pops.most_common(1)[0][0]))
    cls = classify_cells(cells, base)
    premise(not cls["other"] and bool(cls["equal"]), f"{repo}: package cells are the modal population or its doubling")
    for r in ok_runs:
        r["equal"] = r["gen"] == base
        r["cand"] = r["sha"] in cand_sha
    groups: dict = {}
    for r in cand:
        groups.setdefault(r["main_tree"], []).append(r)
    gstat = []
    for tree, cs in groups.items():
        rs = [r for r in ok_runs if r["cand"] and by_sha[r["sha"]]["main_tree"] == tree]
        eq = {r["equal"] for r in rs}
        premise(len(eq) <= 1, f"{repo}: the PIT runs of one main tree agree")
        premise(len({tuple(sorted(r["gen"].items())) for r in rs}) <= 1, f"{repo}: one main tree, one population")
        gstat.append(dict(commits=cs, runs=rs, status="未跑" if not rs else ("相同" if True in eq else "不同")))
    conf = [i for i, g in enumerate(gstat) if g["status"] == "相同"]
    premise(bool(conf), f"{repo}: some candidate group reproduces the package population")
    premise(all(gstat[i]["status"] != "不同" for i in range(conf[0], conf[-1] + 1)),
            f"{repo}: the groups that reproduce the population are contiguous")
    conf_sha = {c["sha"] for i in conf for c in gstat[i]["commits"]}
    excl_sha = {c["sha"] for g in gstat if g["status"] == "不同" for c in g["commits"]}
    first = gstat[conf[0]]["commits"][0]
    last_grp = gstat[conf[-1]]["commits"]
    end = by_sha[head_sha] if head_sha in {c["sha"] for c in last_grp} else last_grp[-1]
    later = [c for c in last_grp if _when(c["date"]) > _when(end["date"])]
    in_tags = [t for t in tags if t["sha"] in conf_sha]
    ex_tags = [t for t in tags if t["sha"] in excl_sha]
    equal_runs = {r["sha"] for r in ok_runs if r["equal"]}
    rep = (in_tags[0]["sha"], f"发布 {in_tags[0]['tag']}（{in_tags[0]['sha'][:7]}）") if len(in_tags) == 1 else (
        (head_sha, f"master 最新提交 {head_sha[:7]}") if head_sha in conf_sha else (end["sha"], f"提交 {end['sha'][:7]}"))
    premise(rep[0] in equal_runs, f"{repo}: PIT ran on the representative commit and reproduced the population")
    k = len(base)
    gtxt = []
    for i, g in enumerate(gstat, 1):
        cs = g["commits"]
        span = (f"第 {i} 组 {cs[0]['sha'][:7]}（1 个提交，{cs[0]['date'][:10]}）" if len(cs) == 1 else
                f"第 {i} 组 {cs[0]['sha'][:7]}…{cs[-1]['sha'][:7]}（{len(cs)} 个提交，{cs[0]['date'][:10]}"
                + (f"–{cs[-1]['date'][:10]}）" if cs[-1]["date"][:10] != cs[0]["date"][:10] else "）"))
        if g["status"] == "未跑":
            gtxt.append(span + "未跑")
        elif g["status"] == "相同":
            gtxt.append(span + "：" + "、".join(r["sha"][:7] for r in g["runs"]) + f" 生成 {g['runs'][0]['G']} 个，逐算子与包相同")
        else:
            r0 = g["runs"][0]
            gtxt.append(span + "：" + "、".join(r["sha"][:7] for r in g["runs"]) + f" 生成 {r0['G']} 个（{mut_diff(r0['gen'], base)}），与包不同")
    ref_runs = sorted((r for r in ok_runs if r["equal"] and r["cand"]), key=lambda r: _when(by_sha[r["sha"]]["date"]))
    ntxt = []
    for r in sorted((r for r in ok_runs if not r["cand"]), key=lambda r: _when(by_sha[r["sha"]]["date"])):
        c = by_sha[r["sha"]]
        side = "之前" if _when(c["date"]) < _when(cand[0]["date"]) else ("之后" if _when(c["date"]) > _when(cand[-1]["date"]) else "之间")
        s = (f"候选段{side}的非候选提交 {r['sha'][:7]}（{c['date'][:10]}，cut 文本有 {c['classes_missing']} 个类不符："
             f"{c['missing_classes']}）")
        if r["equal"]:  # compare with the nearest candidate run that reproduces the package
            ref = ref_runs[0] if side == "之前" else ref_runs[-1]
            same_keys = r["keys"] == ref["keys"]
            same_lines = r["lines"] == ref["lines"]
            s += (f"也生成 {r['G']} 个、逐算子与包相同"
                  + (f"（逐类、算子、方法也与 {ref['sha'][:7]} 相同，" + ("连行号也相同）" if same_lines else "只差行号）")
                     if same_keys else "")
                  + "，变异体数区分不了它，排除它的是 cut 文本")
        else:
            s += f"生成 {r['G']} 个（{mut_diff(r['gen'], base)}）"
        ntxt.append(s)
    note = (f"发现：复现包没有给 {repo} 的版本。输入 CSV 测 {n_cls} 个类，cut 文本去掉了注释"
            + (f"、package 行和单类型 import（{n_imp} 个类的 cut 文本以保留下来的通配 import 开头，忽略 import 语句后才相符）"
               if n_imp else "")
            + f"；与 {url} 全部 {len(commits)} 个提交（所有分支）逐个比对（scripts/bgen_git_commit.py），{len(cand)} 个提交的全部类相符，"
            f"按主源码目录树分 {len(gstat)} 组。复现包的变异体总体：{sum(base.values())} 个（{k} 个算子），包内 24 格中 "
            f"{len(cls['equal'])} 格逐算子如此" + (f"，另 {len(cls['doubled'])} 格恰为其 2 倍（DATA-RQ4-denominators）" if cls["doubled"] else "")
            + f"。PIT 1.17.4（DEFAULTS，全部主类，占位测试；scripts/bgen/count_mutants.sh；{build}）："
            + "；".join(gtxt) + "。"
            + ("相邻的非候选提交：" + "；".join(ntxt) + "。" if ntxt else "")
            + (f"与包一致的段内的发布标签：{'、'.join(t['tag'] + '（' + t['sha'][:7] + '）' for t in in_tags)}"
               + (f"；与包不同的组内：{'、'.join(t['tag'] + '（' + t['sha'][:7] + '）' for t in ex_tags)}" if ex_tags else "") + "。"
               if in_tags else "")
            + f"结论：复现包的变异体数与 {first['sha'][:7]}（{first['date'][:10]}）到 {end['sha'][:7]}（{end['date'][:10]}）这一段"
            f"已测的 {len(conf)} 组提交一致"
            + (f"（另有 {len(later)} 个晚于 {end['sha'][:7]} 的其他分支提交，主源码树与之相同）" if later else "")
            + ("，与" + "、".join(f"第 {i} 组" for i, g in enumerate(gstat, 1) if g["status"] == "不同") + "不一致" if excl_sha else "")
            + (f"（master 最新提交 {head_sha[:7]} 在不一致的组内）" if head_sha in excl_sha else
               "" if head_sha in cand_sha else f"（master 最新提交 {head_sha[:7]}，{head_date[:10]}，cut 文本不符）")
            + f"；本数据在段内不能再区分，可用{rep[1]}代表。"
            "未测：" + ("、".join(f"第 {i} 组" for i, g in enumerate(gstat, 1) if g["status"] == "未跑") + "；" if any(
                g["status"] == "未跑" for g in gstat) else "")
            + "段内其余提交（与已测提交主源码树相同）；其他 JDK 或编译器（字节码不同可能改变变异体数）；"
            "PIT 1.17.4 以外的版本（变异体总体随版本变化，见 GEN-RQ4-pitversion-dbutils）。"
            "EvoSuite 侧检出数没有跑（本检查只识别提交）"
            + (f"。另有 {len(failed)} 次构建失败，不计入结果：" + "；".join(
                "、".join(r["name"] for r in failed if r["fail"] == lab) + f"：{lab}"
                for lab in dict.fromkeys(r["fail"] for r in failed)) if failed else ""))
    return dict(id=f"GEN-RQ4-commit-{repo}", ver="v2", loc=loc, basis=BASIS_COUNT,
                claim=f"{repo}：源码版本（复现包未给）与 PiTest 生成的变异体数（逐算子）",
                declared=f"{sum(base.values())}（{k} 个算子）",
                recomputed=f"{ref_runs[0]['G']}（逐算子相同 {k}/{k}；提交 {first['sha'][:7]}…{end['sha'][:7]}）",
                diff="0", cmp="复现包（mutants_killed）vs 第一层重建（git 提交 + PiTest）", verdict="一致",
                method=("B-GEN-NEXT/B-GEN-NEXT2：输入 CSV 的 cut 文本（去注释、去空白；第三级再忽略 import/package 语句）与 git 全部提交"
                        "比对得到候选提交，按主源码目录树分组；候选组与候选段前后的非候选提交各跑 PIT 1.17.4（DEFAULTS，全部主类，"
                        "占位测试），逐算子比较变异体数"),
                source=(f"{rel(bdir)}/git/{{clones.txt,{repo}_commits.tsv,{repo}_tags.tsv,"
                        + ",".join(r["name"] for r in ok_runs) + "/mutations.csv}；"
                        + (f"构建失败：{{{','.join(r['name'] for r in failed)}}}/pit_tail.txt（及 errors.txt，若有）；"
                           if failed else "")
                        + f"mutants_killed/{repo}/{repo}/*.csv"),
                note=note)


def build(bgen_dir: str, mutants_root: str, loc: str, quotes: dict | None = None,
          n_nonmodal: tuple[int, int] | None = None) -> tuple[list[dict], list[str]]:
    """Ledger rows (keyword dicts for b_audit.Ledger.add) and log lines for derivations.txt.

    quotes: the parsed paper sentences (paper_values.json "quotes"); when given, the killed rows cite the paper's
    own statement of the per-model subset. n_nonmodal: (non-modal entries, all entries) of the package's counts."""
    bdir, mroot = Path(bgen_dir), Path(mutants_root)
    subset_text = ""
    if quotes is not None:
        for frag, key in (SUBSET_Q, CAPTION_Q):
            premise(frag in quotes.get(key, ""), f"paper quote {key} contains: {frag}")
            premise(len(frag.split()) <= 15, f"quote fragment at most 15 words: {frag}")
        subset_text = (f"这一子集是论文写明的设计，不是我们的推断：§4.4 说每个 PV、每个仓库只用 LLM 至少生成一条通过断言的测试"
                       f"（“{SUBSET_Q[0]}”），表 6 图注说 EvoSuite 侧是同一批测试配各自的 EvoSuite 断言（“{CAPTION_Q[0]}”）；"
                       "未发表的只是子集的成员。")
    rows_mut, rows_kill, rows_extra, log = [], [], [], []
    for repo, pkg, runs in REPOS:
        short = SHORT[repo]
        R = {k: read_run(bdir / d) for k, d in runs.items()}
        cells = read_package(mroot / pkg / pkg)
        first = next(iter(R.values()))
        base = first["gen"]
        same_runs = all(x["gen"] == base for x in R.values())
        cls = classify_cells(cells, base)
        ok = same_runs and not cls["other"] and bool(cls["equal"])
        per_mut = "；".join(f"{m} {base[m]}" for m in sorted(base))
        note = (f"逐算子（我们 = 包）：{per_mut}。包内 24 格（4 个模型文件 × LLM/EvoSuite × 3 PV）中 {len(cls['equal'])} 格逐算子相同")
        if cls["doubled"]:
            note += (f"；另 {len(cls['doubled'])} 格的 Generated 恰为逐算子 2 倍（"
                     + "、".join(f"{cell_name(k)} = {sum(cells[k]['gen'].values())}" for k in cls["doubled"])
                     + "），属包内现象（推断：两次运行相加），不计为不一致；这 2 倍格也不进击杀范围")
        if cls["other"]:
            note += "；不相同的格：" + "、".join(cell_name(k) for k in cls["other"])
        note += (f"。本仓库 {len(R)} 次 B-GEN 运行（{', '.join(x['name'] for x in R.values())}）的变异体数{'都相同' if same_runs else '不全相同'}。"
                 "说明在本仓库的众数格上，变异范围（全部主类）和算子组（DEFAULTS）与包相符；"
                 + (f"复现包另有 {n_nonmodal[0]}/{n_nonmodal[1]} 个条目的 Generated 不同于其仓库众数（DATA-RQ4-denominators），"
                    "这一结论不推广到它们。" if n_nonmodal else "")
                 + "作者的 PIT 版本未写（B-GEN-NEXT 在 dbutils 上按逐算子变异体数收窄，见 GEN-RQ4-pitversion-dbutils）")
        nd = cls["equal"] + cls["other"]  # cells that are not exact doublings
        pkg_tot = sorted({sum(cells[k]["gen"].values()) for k in nd})
        n_eq = sum(all(cells[k]["gen"][m] == base[m] for k in nd) for m in base)
        rows_mut.append(dict(
            id=f"GEN-RQ4-mutants-{short}", ver="v2", loc=loc, claim=f"{repo}：PiTest 生成的变异体数（逐算子）", basis=BASIS_COUNT,
            declared=f"{'/'.join(map(str, pkg_tot))}（{len(base)} 个算子）",
            recomputed=f"{first['G']}（{len(base)} 个算子，逐算子相同 {n_eq}/{len(base)}）",
            diff=str(first["G"] - pkg_tot[0]) if len(pkg_tot) == 1 else "", cmp=CMP_MUTANTS,
            verdict="一致" if ok else "不一致", method=METHOD_MUTANTS,
            source=f"{rel(bdir)}/{{{','.join(runs.values())}}}/mutations.csv；mutants_killed/{pkg}/{pkg}/*.csv",
            note=note))
        rg = evo_range(cells, cls["equal"])
        lo_k, hi_k = rg["lo"][0], rg["hi"][0]
        common = (f"发现：EvoSuite 侧击杀数无法逐格精确复现——每个模型的 EvoSuite 侧是该模型 Acc@5 运行保留的测试子集，"
                  f"包内未发表（{repo} 的 {rg['n']} 个 EvoSuite 格击杀数从 {lo_k} 到 {hi_k} 不等，而这些格的 Generated 相同）。"
                  + subset_text)
        for x in R.values():
            log.append(f"B-GEN {repo} {x['name']}: rows {x['n_rows']} -> compiled {x['compiled']} -> green {x['green']}; "
                       f"generated {x['G']} (per-mutator equal to package: {x['gen'] == base}); killed {x['S']}, "
                       f"detected {x['D']} ({pct(x['D'], x['G'])}%), console {x['D'] + x['nonviable']}; "
                       f"package EvoSuite range {lo_k}-{hi_k}")
        log.append(f"B-GEN {repo}: package cells equal {len(cls['equal'])}, doubled {len(cls['doubled'])}, "
                   f"other {len(cls['other'])}; EvoSuite range {rng_text(rg)} over {rg['n']} cells")
        src = f"{rel(bdir)}/{{{','.join(runs.values())}}}/{{mutations.csv,rows.tsv,dropped.tsv,failing.tsv}}；mutants_killed/{pkg}/{pkg}/*.csv"
        kw = dict(ver="v2", loc=loc, claim=f"{repo}：EvoSuite 侧检出的变异体数 / 变异分数 (%)", declared=rng_text(rg),
                  cmp=CMP_KILLED, verdict="不可重建", method=METHOD_KILLED, source=src)

        if short == "validator":
            x = R["first1000"]
            inside = [(n, v) for n, v in (("严格 KILLED", x["S"]), ("detected", x["D"]),
                                           ("PIT 控制台口径（含 NON_VIABLE）", x["D"] + x["nonviable"]))]
            premise(all(lo_k <= v <= hi_k for _, v in inside), "validator first-1000: all three counts inside the range")
            others = [("种子随机 1000 行（seed 0）", R["seed0"]), (f"全部 {R['all']['n_rows']} 行", R["all"])]
            premise(all(v["D"] > hi_k for _, v in others), "validator seed0 / all rows above the range")
            premise(R["evorunner"]["D"] == x["D"], "validator EvoRunner header changes nothing")
            dbl = [k for k in cls["doubled"] if k[1] == "EvoSuite"]
            note = (common + f"我们的重建（CUT/docstring/MUT 过滤后按文件顺序前 {x['n_rows']} 行 → 编译 {x['compiled']} → "
                    f"原程序上通过 {x['green']}）detected {run_text(x)}，在包内范围之内（距最小值 +{x['D'] - lo_k}，距最大值 "
                    f"−{hi_k - x['D']}）；" + "、".join(f"{sp(n)}{v}（{pct(v, x['G'])}%）" for n, v in inside[::2])
                    + "也在范围内。其他行选择：" + "；".join(f"{sp(label)}{run_text(v)}" for label, v in others)
                    + f"，都高于范围；加 EvoRunner 头 {run_text(R['evorunner'])}（不变）。"
                    + validator_scaffold_text(bdir, runs, R, x, lo_k, hi_k)
                    + (f"范围已排除 Generated 翻倍的 EvoSuite 格：" + "、".join(
                        f"{cell_name(k)} {sum(cells[k]['killed'].values())}/{sum(cells[k]['gen'].values())} = "
                        f"{pct(sum(cells[k]['killed'].values()), sum(cells[k]['gen'].values()))}%" for k in dbl) + "。" if dbl else "")
                    + "在范围内不等于逐模型复现；validator 对“前 1000 行”读法的支持可能部分是巧合（pool2 与之矛盾）")
            rows_kill.append(dict(id=f"GEN-RQ4-killed-{short}", recomputed=val_text(x), diff="在范围内",
                                  note=note, **kw))
        elif short == "dbutils":
            x, a = R["filtered"], R["all"]
            gap = lo_k - x["D"]
            premise(gap > 0 and x["S"] < lo_k and x["D"] + x["nonviable"] < lo_k, "dbutils filtered rows below the minimum")
            premise(x["n_rows"] < 1000 and x["green"] == x["n_rows"], "dbutils: all filtered rows (<1000) kept, none dropped")
            premise(lo_k <= a["D"] <= hi_k, "dbutils all rows inside the range")
            premise(hi_k > a["D"], "dbutils package maximum above what every CSV row detects in our harness")
            low = sorted(m for m, v in rg["per_mut_min"].items() if a["det"][m] < v)
            premise(bool(low), "dbutils: some mutator below the package per-mutator minimum even with all rows")
            lo_cell = cell_name(rg["lo"][2])
            hi_cell = cell_name(rg["hi"][2])
            # B-GEN-NEXT: the hypothesis tested (rebuilt scaffolding; PIT-unsafe tests removed; PIT version sweep)
            sc, asc, sf, asf = R["scaffold"], R["all_scaffold"], R["scaffold_safe"], R["all_scaffold_safe"]
            premise(sc["green"] == sc["n_rows"] == x["n_rows"] and asc["green"] == asc["n_rows"] == a["n_rows"],
                    "dbutils scaffolding runs: every row compiled and green")
            premise(x["D"] < sc["D"] < lo_k, "dbutils scaffolding: detected rises but stays below the minimum")
            premise(asc["D"] < hi_k, "dbutils scaffolding, all rows: still below the package maximum")
            premise(all(asc["det"][m] < rg["per_mut_min"][m] and asc["det"][m] == a["det"][m] for m in low),
                    "dbutils scaffolding: the low mutators are unchanged and still below the package minimum")
            premise(sf["D"] == sc["D"] and asf["D"] == asc["D"] and sf["green"] == sc["green"]
                    and asf["green"] == asc["green"] and not preload_dropped(bdir / runs["scaffold_safe"])
                    and not preload_dropped(bdir / runs["all_scaffold_safe"]),
                    "dbutils: no PIT-unsafe test, the safe runs equal the scaffolding runs")
            g = gained(bdir / runs["filtered"], bdir / runs["scaffold"])
            premise(sum(g.values()) == sc["D"] - x["D"] and not gained(bdir / runs["scaffold"], bdir / runs["filtered"]),
                    "dbutils scaffolding: the increase is exactly the newly detected mutants (none lost)")
            pv = pit_versions(bdir / "pitver", cells, cls["equal"])
            same = [v for v in pv if v["D"] == x["D"]]
            premise(all(v["D"] == x["D"] for v in pv if v["equal"]) and len(same) >= 2,
                    "dbutils: every PIT version with the package's population detects the same count as 1.17.4")
            gtxt = "、".join(f"{c}（击杀测试类 {t}）{n} 个" for (c, t), n in sorted(g.items()))
            note = (common + f"我们的重建用 CUT/docstring/MUT 过滤后的全部 {x['n_rows']} 行（不足 1000，没有抽样问题），"
                    f"{x['green']}/{x['n_rows']} 个测试全部编译并在原程序上通过（dropped.tsv、failing.tsv 无记录），"
                    f"detected {run_text(x)}，比包内最小值 {lo_k}（{lo_cell}）少 {gap} 个变异体；严格 KILLED {x['S']}、"
                    f"控制台口径 {x['D'] + x['nonviable']} 同样低于最小值。"
                    "B-GEN-LEDGER 的假设（hypothesis）：差距来自测试执行环境而非行选择——复现包没有 EvoSuite scaffolding 及其运行时设置。"
                    "假设检验（B-GEN-NEXT，不调模型）：未获支持——已测的环境变体（按 EvoSuite 1.0.6 模板近似重建的 scaffolding、"
                    "separateClassLoader = false、JDK 8）和 Java 8 发布线的 PIT 都补不上差距；这不排除执行环境这一类原因（未测的变体列在本备注末尾的“未排除的候选”中）。"
                    f"依据：(1) 重建 scaffolding（固定时钟、GMT、Locale.ENGLISH、沙箱、静态状态重置、插桩代理；"
                    f"scripts/bgen/make_evosuite_tests.py --scaffolding）后，同样 {sc['n_rows']} 行全部通过，detected {run_text(sc)}，"
                    f"只多 {sc['D'] - x['D']} 个（{gtxt}），仍比最小值少 {lo_k - sc['D']}；全部 {asc['n_rows']} 行 {run_text(asc)}，"
                    f"仍低于包内最大值 {hi_k}（{hi_cell}）；"
                    + "、".join(f"{m}（{asc['det'][m]} vs 包内最小 {rg['per_mut_min'][m]}）" for m in low)
                    + "不变。(2) 这些增量不是 PIT 的假击杀：PIT 插入变异体时绕开 EvoSuite 插桩（scaffold_probe.tsv），模拟这种加载方式"
                    f"（scripts/bgen/preload_check.py）后没有 dbutils 测试失败，去掉不安全测试的两次运行结果不变（{sf['D']}、{asf['D']}）。"
                    f"(3) 同一测试集在 {len(pv)} 个 Java 8 版的 PIT 下重跑，{pv_span(same, pv)} 的 detected 都是 {x['D']}，"
                    "包括与包内变异体总体相同的全部版本（GEN-RQ4-pitversion-dbutils）。因此原依据仍成立：若每个模型的 EvoSuite 侧是 CSV 行的子集，"
                    f"任何格都不应超过 CSV 全部 {a['n_rows']} 行的检出数（{a['D']}；scaffolding 后 {asc['D']}），但包内最大值是 {hi_k}；"
                    f"行选择能单独补上与最小值的差距（全部 {a['n_rows']} 行 {run_text(a)}，在范围内），但解释不了这一点。"
                    "未排除的候选：作者的 EvoSuite 测试含有 CSV 行之外的内容（例如未按断言拆分的原始测试）；作者用了 1.18 以后的 PIT"
                    "（需要 Java 11，未测）；包内的格不是单次运行的结果；未测的执行环境变体——separateClassLoader = true、"
                    "EvoSuite 当时生成的原始 scaffolding（我们的类列表和系统属性集是近似）、其他 JDK")
            rows_kill.append(dict(id=f"GEN-RQ4-killed-{short}", recomputed=val_text(x),
                                  diff=f"−{gap} 个变异体（低于最小值 {lo_k}）；scaffolding 后 −{lo_k - sc['D']}", note=note, **kw))
            rows_extra.append(pitversion_row(bdir, mroot, pkg, repo, cells, cls["equal"], pv, x, loc))
            log += [f"B-GEN-NEXT pitver {v['version']}: generated {v['G']} per-mutator equal {v['equal']}; detected {v['D']}"
                    for v in pv]
        else:  # pool2
            f1, s0 = R["first1000"], R["seed0"]
            premise(f1["D"] < lo_k and s0["D"] > hi_k, "pool2: the package range lies between the two row selections")
            premise(len(f1["classes"]) == 1, "pool2 first 1000 rows come from one test class")
            note = (common + f"本仓库的结果由行选择决定：过滤后按文件顺序前 {f1['n_rows']} 行全部来自 {f1['classes'][0]}"
                    f"（CSV 按测试类分组），detected {run_text(f1)}，低于范围；种子随机 {s0['n_rows']} 行（seed 0，"
                    f"{len(s0['classes'])} 个测试类，编译 {s0['compiled']} → 通过 {s0['green']}）detected {run_text(s0)}，高于范围。"
                    f"包内范围 {rng_text(rg)}落在两种行选择之间，因此本仓库报告为由两种行选择界定的区间"
                    f" [{pct(f1['D'], f1['G'])}, {pct(s0['D'], s0['G'])}]，不报单值。作者的行选择未发表；"
                    "pool2 与 validator 支持的“前 1000 行”读法矛盾（docs/generation_feasibility.md §2 第 3 点）")
            rows_kill.append(dict(
                id=f"GEN-RQ4-killed-{short}",
                recomputed=f"{pct(f1['D'], f1['G'])}–{pct(s0['D'], s0['G'])}（{f1['D']}–{s0['D']} / {f1['G']}；前 1000 行 – 种子随机 1000 行）",
                diff="包内范围在两种行选择之间", note=note, **kw))
    n_ok = sum(r["verdict"] == "一致" for r in rows_mut)
    log.append(f"B-GEN mutant population: {n_ok}/{len(rows_mut)} repos equal for every mutator; "
               f"killed rows: {len(rows_kill)} (不可重建 by construction; position vs package range in the note)")
    for repo, prefix, how in GIT_REPOS:
        if not (bdir / "git" / f"{repo}_commits.tsv").exists():
            continue
        commit = commit_row(bdir, mroot, loc, repo, prefix, how)
        rows_extra.append(commit)
        log.append(f"B-GEN-NEXT git: {commit['id']} {commit['verdict']} {commit['recomputed']}")
    return rows_mut + rows_kill + rows_extra, log


def default_bgen_dir() -> str:
    return os.path.join("runs", "2026-11-14", "bgen")
