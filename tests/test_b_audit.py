"""Tests for the B-AUDIT scripts (P9) and the generation-task ledger rows (B-GEN-LEDGER).

All but the last are data-free; the last reruns the ledger generator and is skipped without the Zenodo extraction."""
from __future__ import annotations

import csv
import importlib.util
import subprocess
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


paper = _load("b_audit_paper")
audit = _load("b_audit")


def test_number_parsing():
    assert paper.num("43.02%") == 43.02
    assert paper.num("40,77%") == 40.77
    assert paper.num("47.10% (-15.40)") == 47.10
    assert paper.paren("47.10% (-15.40)") == -15.40
    assert paper.paren("44.00%") is None


def test_table_parsing_from_html(tmp_path):
    html = """<html><body><figure><figcaption>Table 6. ACC@5: Average mutation score</figcaption>
    <table><tr><th>Model</th><th>Prompt Variation</th><th>A</th><th>B</th></tr>
    <tr><td>GPT-3.5-Turbo</td><td>MUT + TP</td><td>19.92%</td><td>17.56%</td></tr>
    <tr><td>Docstring + MUT + TP</td><td>18.01%</td><td>17.29%</td></tr></table></figure></body></html>"""
    p = tmp_path / "x.html"
    p.write_text(html, encoding="utf-8")
    tables, text = paper.parse(p)
    t = paper.find_table(tables, "Table 6.")
    rows = paper.model_pv_rows(t["rows"], 2)
    assert rows == {"GPT-3.5-turbo": [["19.92%", "17.56%"], ["18.01%", "17.29%"]]}
    assert "Average mutation score" in text


def test_rounding_helpers():
    assert audit.half_up(Decimal("13.025")) == "13.03"
    assert audit.half_up(17.2849) == "17.28"
    # median of an even number of per-repo values, rounded first: (13.02 + 13.03) / 2 = 13.025 -> 13.03
    assert audit.half_up(audit.rr_stats([13.0201, 13.0299])[3]) == "13.03"
    assert audit.same2(19.915057, 19.92) and not audit.same2(17.2849, 17.29)
    assert audit.f2(-0.001) == "0.00"


def test_committed_ledger_schema():
    path = ROOT / "replication" / "discrepancy_ledger.csv"
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        assert rows and list(rows[0].keys()) == audit.COLS
    ids = [r["编号"] for r in rows]
    assert len(ids) == len(set(ids))
    assert {r["判定"] for r in rows} <= set(audit.VERDICTS)
    for must in ("HL-2.96-vs-T6", "HL-2.96-vs-recompute", "HL-13.29", "RQ2-text-namesvars-PV1-vs-v2",
                 "RQ2-text-namesvars-PV1-vs-v1", "T5-GPT35-v1", "T6-GPT35-v1", "DATA-WCWA-construction",
                 "LEAK-63-all", "DATA-RQ4-denominators"):
        assert must in ids, must
    t6 = [r for r in rows if r["编号"].startswith("T6-") and r["编号"].count("-PV") == 1]
    assert len(t6) == 24
    for r in rows:
        assert r["论文位置"].startswith(("v1 ", "v2 ")), r["编号"]
        assert r["判定依据"], r["编号"]  # LEDGER-REV: every row states the rule it was judged under
        assert bool(r["根因"]) == (r["判定"] == "不一致"), r["编号"]  # root cause on exactly the 不一致 rows


def test_committed_ledger_review_fixes():
    """LEDGER-REV: the FR-LEDGER findings as they show in the committed ledger."""
    with open(ROOT / "replication" / "discrepancy_ledger.csv", newline="", encoding="utf-8") as f:
        rows = {r["编号"]: r for r in csv.DictReader(f)}
    # High 1: neutral data row on the package's non-modal Generated totals; notes on the affected Table 6 rows
    d = rows["DATA-RQ4-denominators"]
    assert d["判定"] == "说明" and d["差值"] == "19/576" and "原因未知" in d["备注"] and "不据此认定作者有误" in d["备注"]
    assert "错误" not in d["备注"].replace("不据此认定作者有误", "")
    noted = [k for k, r in rows.items() if k.startswith("T6-") and "DATA-RQ4-denominators" in r["备注"]]
    assert len(noted) == 18 and not any(k.startswith("T6-GPT-3.5-turbo-") for k in noted)  # 9 cells x 2 sides
    assert "GPT-4o-mini PV1（18.07 vs 18.26，n=22）" in rows["RQ4-text-exception-table"]["备注"]
    # High 2: pooled aggregation is a 说明, re-derived under paired exclusion
    p = rows["RQ4-text-exception-pooled"]
    assert p["判定"] == "说明" and "配对排除后" in p["重算值"] and "-0.18" in p["重算值"] and "-0.04" in p["重算值"]
    assert "结论对汇总方式敏感" not in p["备注"] and "主要来自分母" in p["备注"]
    # High 3: the paper states the Codestral exception itself
    w = rows["RQ1-text-WCWA-highest"]
    assert w["判定"] == "一致" and "Codestral" in w["备注"] and w["判定依据"] == audit.BASIS_ITEM_STATED
    # Medium 4: 说明 class, uniform tolerance, root causes, v1-only causes marked
    for k in ("T6-DeepSeek-altfile", "RQ1-GPT35-v1-v2", "T5-GPT35-v1", "T6-GPT35-v1"):
        assert rows[k]["判定"] == "说明", k
    assert rows["RQ1-v1-drop-PV1"]["判定"] == "一致" and rows["RQ1-v1-drop-PV1"]["判定依据"] == audit.BASIS_TOL
    assert rows["T6-GPT-3.5-turbo-PV2-EvoSuite"]["判定"] == "一致" and rows["T6-GPT-3.5-turbo-PV2-EvoSuite"]["判定依据"] == audit.BASIS_B
    assert rows["T6-Codestral-PV2-EvoSuite"]["判定"] == "不一致"  # neither rounding convention explains it
    assert rows["FIG5-21115"]["判定依据"] == rows["HL-2.96-vs-recompute"]["判定依据"] == audit.BASIS_INF
    bad = [r for r in rows.values() if r["判定"] == "不一致"]
    causes = {r["根因"].split("：", 1)[0] for r in bad}
    assert len(bad) == 17 and len(causes) == 8
    assert {r["根因"].split("：", 1)[0] for r in bad if r["论文版本"] == "v1"} == {"V1-a", "V1-b"}
    assert all("仅 v1" in r["根因"] for r in bad if r["论文版本"] == "v1")
    assert len({r["根因"] for r in bad if r["编号"].startswith("RQ2-text-")}) == 1  # one carried-over paragraph
    # the stated PV3 exception of §4.2 is credited; the DeepSeek V3 exceptions stand
    o = rows["RQ2-text-original-highest"]
    assert o["判定"] == "不一致" and "未被说明的例外：DeepSeek V3 PV1、DeepSeek V3 PV2" in o["备注"]
    # Medium 6: leakage vs cutoffs; only the GitBug-Java models; external-source comparison
    lk = rows["LEAK-63-all"]
    assert lk["判定"] == "不可重建" and "GPT-5-mini" not in lk["重算值"] and "外部来源" in lk["比较对象"]
    g = rows["LEAK-342-GPT35"]
    assert g["判定"] == "一致" and "是否见过无法验证" in g["备注"] and "外部来源" in g["比较对象"]


def test_within_and_root_causes():
    assert audit.within(8.82, 8.83) and not audit.within(8.82, 8.84) and audit.within(1.74, 1.7461, 0.015)
    L = audit.Ledger()
    L.add(id="RQ3-text-general-both", ver="v2", loc="v2 x", verdict="不一致", basis=audit.BASIS_ITEM)
    with pytest.raises(SystemExit):  # every other cause is unused -> stale grouping is refused
        L.assign_root_causes()
    L2 = audit.Ledger()
    L2.add(id="NEW-row", ver="v2", loc="v2 x", verdict="不一致", basis=audit.BASIS_ITEM)
    with pytest.raises(SystemExit):  # a 不一致 row without a cause is refused
        L2.assign_root_causes()
    with pytest.raises(AssertionError):  # 一致/不一致 need a basis
        audit.Ledger().add(id="x", ver="v2", loc="v2 x", verdict="一致")
    L3 = audit.Ledger()
    L3.add(id="y", ver="v2", loc="v2 x", verdict="说明")
    assert L3.rows[0]["判定依据"] == audit.BASIS_NONE


def test_rq4_sensitivity_paired_exclusion():
    """A doubled Generated total on one side drops that repository from BOTH sides of that (model, PV) cell only."""
    def cell(k, g):
        return (float(k), float(g))
    msd = {}
    for m in audit.MODELS:
        msd[m] = {}
        for r, (k, g) in (("r1", (10, 100)), ("r2", (30, 100)), ("r3", (50, 100))):
            msd[m][r] = {(s, pv): cell(k, g) for s in audit.SIDES for pv in audit.PVS}
    msd["Codestral"]["r2"][("EvoSuite", audit.PVS[0])] = cell(80, 200)  # non-modal (x2), EvoSuite side, PV1
    sen = audit.rq4_sensitivity(msd)
    assert sen["modal"] == {"r1": 100, "r2": 100, "r3": 100} and sen["n_entries"] == 4 * 3 * 2 * 3
    assert [(e["repo"], e["model"], e["side"], e["pv"], e["ratio"]) for e in sen["entries"]] == [("r2", "Codestral", "EvoSuite", 0, 2.0)]
    c = sen["cells"][("Codestral", 0)]
    assert c["affected"] and c["keep"] == ["r1", "r3"] and c["n"] == 2
    assert c["LLM_pe"] == 30 and c["EvoSuite_pe"] == 30  # (10 + 50) / 2 on both sides
    assert abs(c["EvoSuite"] - 100 / 3) < 1e-9 and c["LLM"] == 30  # as published: (10 + 40 + 50) / 3 and (10 + 30 + 50) / 3
    assert abs(c["EvoSuite_pool"] - 100 * 140 / 400) < 1e-9 and c["EvoSuite_pool_pe"] == 30
    assert not sen["cells"][("Codestral", 1)]["affected"] and not sen["cells"][("GPT-4o-mini", 0)]["affected"]
    assert sen["cells"][("Codestral", 0)]["EvoSuite_own"] and not sen["cells"][("Codestral", 0)]["LLM_own"]


# ---------- B-GEN-LEDGER: generation-task layer-1 rows (scripts/b_audit_gen.py) ----------
gen = _load("b_audit_gen")
MUTANTS = Path.home() / "data/oracle-replication/23347378-extracted/mutants_killed/mutants_killed"
GITBUG = Path.home() / "data/oracle-replication/23347378-extracted/gitbug_classes/gitbug_classes"
MUT_PREFIX = "org.pitest.mutationtest.engine.gregor.mutators."
# LEDGER-REV: paper_values.json with the three extra quotes (Codestral exception, §4.4 subset, Table 6 caption)
PAPER_JSON = ROOT / "runs/2026-11-14/b_audit_ledger_rev/paper_values.json"


def _write_run(d: Path, statuses: dict[str, list[str]], rows: int, dropped: int = 0, failing: int = 0,
               summary: tuple[int, int, int] | None = None) -> None:
    d.mkdir(parents=True)
    with open(d / "mutations.csv", "w", newline="") as f:
        w = csv.writer(f)
        for m, sts in statuses.items():
            for i, st in enumerate(sts):
                w.writerow(["A.java", "pkg.A", MUT_PREFIX + m + "Mutator", "f", i, st, "none"])
    with open(d / "rows.tsv", "w") as f:
        f.write("idx\tpackage\ttest_class\tmethod\n")
        for i in range(rows):
            f.write(f"{i}\tpkg\tA_ESTest\tr{i}_test{i}\n")
    with open(d / "dropped.tsv", "w") as f:
        f.write("round\tfile\tmethod\terror\n")
        for i in range(dropped):
            f.write(f"2\tA_ESTest.java\tr{i}_test{i}\tcannot find symbol\n")
    with open(d / "failing.tsv", "w") as f:
        for i in range(failing):  # the same failure listed twice (two rounds) counts once
            f.write(f"round1\tpkg.A_ESTest\tr{100 + i}_t\tfailure\tx\nround2\tpkg.A_ESTest\tr{100 + i}_t\tfailure\tx\n")
    g = sum(len(v) for v in statuses.values())
    s = sum(st == "KILLED" for v in statuses.values() for st in v)
    det = sum(st in gen.DETECTED for v in statuses.values() for st in v)
    g, s, det = summary or (g, s, det)
    (d / "compare.tsv").write_text(f"[x]\nSUMMARY\tx\tgenerated={g}\tper_mutator_generated_match=True\t"
                                   f"killed_strict={s} (0%)\tdetected={det} (0%)\tconsole_killed=0\n")


def test_gen_read_run_counts_and_summary_crosscheck(tmp_path):
    sts = {"Math": ["KILLED", "SURVIVED", "TIMED_OUT"], "VoidMethodCall": ["NO_COVERAGE", "NON_VIABLE"]}
    _write_run(tmp_path / "ok", sts, rows=10, dropped=2, failing=1)
    x = gen.read_run(tmp_path / "ok")
    assert (x["G"], x["S"], x["D"], x["nonviable"]) == (5, 1, 2, 1)
    assert x["gen"] == {"Math": 3, "VoidMethodCall": 2} and x["det"]["Math"] == 2
    assert (x["n_rows"], x["compiled"], x["green"]) == (10, 8, 7)
    _write_run(tmp_path / "bad", sts, rows=10, summary=(5, 1, 3))  # compare.tsv disagrees with mutations.csv
    with pytest.raises(gen.PremiseError):
        gen.read_run(tmp_path / "bad")


def test_gen_cells_doubled_are_listed_and_excluded_from_the_range():
    base = Counter({"Math": 10, "VoidMethodCall": 5})

    def cell(g, k):
        return {"gen": Counter(g), "killed": Counter(k)}
    cells = {("f1.csv", "EvoSuite", "PV1"): cell(base, {"Math": 3, "VoidMethodCall": 1}),
             ("f1.csv", "EvoSuite", "PV2"): cell({"Math": 20, "VoidMethodCall": 10}, {"Math": 9, "VoidMethodCall": 9}),
             ("f1.csv", "LLM", "PV1"): cell(base, {"Math": 9, "VoidMethodCall": 5}),
             ("f2.csv", "EvoSuite", "PV1"): cell(base, {"Math": 5, "VoidMethodCall": 0}),
             ("f2.csv", "LLM", "PV1"): cell({"Math": 10, "VoidMethodCall": 4}, {})}
    cls = gen.classify_cells(cells, base)
    assert cls["doubled"] == [("f1.csv", "EvoSuite", "PV2")]
    assert cls["other"] == [("f2.csv", "LLM", "PV1")] and len(cls["equal"]) == 3
    rg = gen.evo_range(cells, cls["equal"])  # LLM cells and the doubled cell never enter the EvoSuite range
    assert (rg["lo"][0], rg["hi"][0], rg["n"]) == (4, 5, 2)
    assert rg["per_mut_min"] == {"Math": 3, "VoidMethodCall": 0}
    assert gen.rng_text(rg) == "26.67–33.33（4–5 / 15）"
    with pytest.raises(gen.PremiseError):
        gen.premise(False, "x")


def test_committed_ledger_generation_rows():
    with open(ROOT / "replication" / "discrepancy_ledger.csv", newline="", encoding="utf-8") as f:
        rows = {r["编号"]: r for r in csv.DictReader(f) if r["编号"].startswith("GEN-")}
    assert sorted(rows) == sorted([f"GEN-RQ4-{k}-{r}" for k in ("mutants", "killed") for r in ("dbutils", "validator", "pool2")]
                                  + ["GEN-RQ4-pitversion-dbutils"]
                                  + [f"GEN-RQ4-commit-{r}" for r in ("http-request", "scribejava", "JSON-java", "spark", "jsoup")])
    for r in ("dbutils", "validator", "pool2"):
        assert rows[f"GEN-RQ4-mutants-{r}"]["判定"] == "一致"
        assert rows[f"GEN-RQ4-killed-{r}"]["判定"] == "不可重建"  # a finding (subsets unpublished), not a failure
        assert "发现" in rows[f"GEN-RQ4-killed-{r}"]["备注"]
    assert rows["GEN-RQ4-mutants-validator"]["重算值"].startswith("2090") and "2 倍" in rows["GEN-RQ4-mutants-validator"]["备注"]
    assert rows["GEN-RQ4-killed-validator"]["差值"] == "在范围内"
    d = rows["GEN-RQ4-killed-dbutils"]
    assert d["差值"].startswith("−6 ") and "scaffolding 后 −3" in d["差值"]
    # B-GEN-NEXT tested the B-GEN-LEDGER hypothesis; LEDGER-REV: "not supported by the tested variants", never "refuted"
    assert "hypothesis" in d["备注"] and "假设检验" in d["备注"] and "未获支持" in d["备注"]
    assert "refuted" not in d["备注"] and "否定" not in d["备注"] and "separateClassLoader = true" in d["备注"]
    assert "未验证" not in d["备注"] and "dbutils-scaffold-safe" in d["数据来源"]
    for r in ("dbutils", "validator", "pool2"):  # the per-model subset is cited from the paper, not inferred
        assert "论文写明的设计" in rows[f"GEN-RQ4-killed-{r}"]["备注"]
        assert "众数格上" in rows[f"GEN-RQ4-mutants-{r}"]["备注"] and "已确定" not in rows[f"GEN-RQ4-mutants-{r}"]["备注"]
    v = rows["GEN-RQ4-killed-validator"]
    assert "虚假击杀" in v["备注"] and "validator-scaffold-safe" in v["数据来源"]
    assert "两种行选择之间" in rows["GEN-RQ4-killed-pool2"]["差值"]
    pv = rows["GEN-RQ4-pitversion-dbutils"]
    assert pv["判定"] == "不可重建" and pv["重算值"].startswith("1.14.2–1.17.4") and pv["差值"] == "1.14.1 及更早不同"
    assert "不是“确定版本”" in pv["备注"] and "字节码" in pv["备注"]
    c = rows["GEN-RQ4-commit-http-request"]
    assert c["判定"] == "一致" and c["重算值"].startswith("466（逐算子相同 10/10") and "2d62a3e" in c["重算值"]
    assert "465" in c["备注"] and "scribejava" not in c["备注"] and "http-request-6.0（405c3fe）" in c["备注"]
    # B-GEN-NEXT2: scribejava with -am, then JSON-java, spark, jsoup (bound: up to 3 more repositories)
    want = {"scribejava": ("860（逐算子相同 9/9；提交 e107718…d30eb24）", "scribejava-8.3.1（b6fd742）"),
            "JSON-java": ("1581（逐算子相同 10/10；提交 346fb26…a2d3d3c）", "20220924（8439039）"),
            "spark": ("1726（逐算子相同 10/10；提交 a68b2ab…701e010）", "2.9.3（48a94f1）"),
            "jsoup": ("5513（逐算子相同 10/10；提交 4ea768d…b129bc9）", "jsoup-1.15.3（c596417）")}
    for repo, (val, tag) in want.items():
        r = rows[f"GEN-RQ4-commit-{repo}"]
        assert r["判定"] == "一致" and r["重算值"] == val and f"可用发布 {tag}代表" in r["备注"], repo
        assert r["判定依据"] == "精确（逐算子计数）" and "未测" in r["备注"] and "refuted" not in r["备注"], repo
    s = rows["GEN-RQ4-commit-scribejava"]["备注"]
    assert "与第 5 组不一致（master 最新提交 8970e8e 在不一致的组内）" in s and "865 个" in s
    assert "另有 8 次构建失败，不计入结果" in s and "只差行号" in s
    assert "忽略 import 语句后才相符" in rows["GEN-RQ4-commit-spark"]["备注"]
    assert "也生成 5513 个" in rows["GEN-RQ4-commit-jsoup"]["备注"]  # a neighbour the counts cannot separate


@pytest.mark.skipif(not MUTANTS.is_dir() or not GITBUG.is_dir(), reason="Zenodo extraction not present")
def test_committed_ledger_rebuilds_byte_identically(tmp_path):
    """The ledger is generated, never hand-edited: `make audit`'s b_audit.py step reproduces it byte for byte."""
    out = tmp_path / "ledger.csv"
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "b_audit.py"),
                        "--paper", str(PAPER_JSON), "--mutants", str(MUTANTS),
                        "--gitbug", str(GITBUG), "--counts", str(ROOT / "runs/2026-11-13/item_counts.tsv"),
                        "--wa-probe", str(ROOT / "runs/2026-11-13/b_audit/wa_probe.tsv"), "--bgen", "runs/2026-11-14/bgen",
                        "--ledger", str(out), "--outdir", str(tmp_path)], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert out.read_bytes() == (ROOT / "replication" / "discrepancy_ledger.csv").read_bytes()
