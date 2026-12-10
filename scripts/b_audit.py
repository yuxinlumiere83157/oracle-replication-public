"""B-AUDIT (P9): build the discrepancy ledger for arXiv 2410.21136 v2 (with v1 where relevant).

Every row compares a published number or sentence with (a) the paper's own tables and/or (b) a value we
recompute from the Zenodo package (record 23347378, read-only). Published numbers come from
scripts/b_audit_paper.py (parsed from the local HTML copies, not typed by hand); recomputation uses
mutants_killed/ (RQ4), the item counts of P1 (runs/2026-11-13/item_counts.tsv), the WA probe
(scripts/b_audit_wa_probe.py) and gitbug_classes/. Section 12 adds the generation-task layer-1 rows (GEN-*) from
the committed B-GEN evidence (runs/2026-11-14/bgen/) via the sibling scripts/b_audit_gen.py.

Verdicts (判定): 一致 / 不一致 / 不可重建 / 说明.
  - 一致 / 不一致: a published number or sentence (an author claim) checked against the paper's tables or a value
    recomputed from the package, at the paper's precision (two decimals), under ONE rounding rule (LEDGER-REV,
    FR-LEDGER finding 4), stated per row in 判定依据:
      精确（两位小数）  the compared value is computed from unrounded data or read off a table: equal at 2 dp;
      容差 ±0.01 / ±0.015  the compared value is arithmetic on published, already-rounded cells (a difference of
                    two cells: ±0.01; the RQ3 ratios of two rounded percentages: ±0.015); the tolerance is the
                    largest rounding error that arithmetic can carry, applied to every such row;
      口径 B         a package recomputation whose rounded intermediates are not published (per-repository MS):
                    both conventions are computed exactly (A: unrounded; B: each repository rounded to 2 dp
                    first); equal under B counts as 一致 with this basis (B is inferred: it reproduces all of v1
                    Table V);
      推断口径        the measure or rule is our inference (the paper does not state it); such rows may give either
                    verdict, always with this basis;
      逐项比较        a qualitative sentence checked row by row; an exception the paper states itself is not counted.
    Every 不一致 row carries a root cause (根因); one carried-over paragraph is one cause (ROOT_CAUSES).
  - 不可重建: the package (or public sources) do not hold what is needed to check the claim (e.g. no model
    responses; whether a model saw a dataset).
  - 说明: a recorded observation that does not test an author claim (an unused package file, a non-paper
    aggregation, a v1->v2 revision, a property of the package's counts).

Usage (one command: `make audit`):
  .venv/bin/python -I scripts/b_audit.py --paper runs/<date>/b_audit/paper_values.json \
      --mutants <...>/mutants_killed/mutants_killed --gitbug <...>/gitbug_classes/gitbug_classes \
      --counts runs/2026-11-13/item_counts.tsv --wa-probe runs/<date>/b_audit/wa_probe.tsv \
      [--bgen runs/2026-11-14/bgen] --ledger replication/discrepancy_ledger.csv --outdir runs/<date>/b_audit
"""
from __future__ import annotations

import argparse
import csv
import glob
import importlib.util
import itertools
import json
import os
import statistics as st
import sys
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ["DeepSeek V3", "GPT-3.5-turbo", "GPT-4o-mini", "Codestral"]
GENERAL = ["DeepSeek V3", "GPT-3.5-turbo", "GPT-4o-mini"]  # paper: general-purpose vs code model Codestral
PVS = ["MUT + TP", "Docstring + MUT + TP", "CUT + Docstring + MUT + TP"]
PV_SHORT = ["PV1", "PV2", "PV3"]
MK_FILES = {"GPT-3.5-turbo.csv": "GPT-3.5-turbo", "gpt4omini_acc5.csv": "GPT-4o-mini",
            "codestral_acc5.csv": "Codestral", "deepseek_chat_acc5.csv": "DeepSeek V3"}
COLS = ["编号", "论文版本", "论文位置", "声明内容", "声明值", "表格值", "重算值", "差值", "比较对象", "判定",
        "判定依据", "根因", "方法", "数据来源", "备注"]
VERDICTS = ("一致", "不一致", "不可重建", "说明")
SIDES = ("LLM", "EvoSuite")
TOL_DIFF = 0.01  # a difference of two cells rounded to 2 dp carries at most ±0.01
BASIS_EXACT = "精确（两位小数）"
BASIS_COUNT = "精确（计数）"
BASIS_TOL = "容差 ±0.01（两个已舍入值之差）"
BASIS_RATIO = "容差 ±0.015（两个已舍入百分数之比）"
BASIS_B = "口径 B（推断：每仓库 MS 先舍入到两位）"
BASIS_INF = "推断口径"
BASIS_ITEM = "逐项比较"
BASIS_ITEM_STATED = "逐项比较（论文自述的例外不计）"
BASIS_CUTOFF = "仅比较截止日期（是否见过无法验证）"
BASIS_NONE = "—"

# Root causes of the 不一致 rows (FR-LEDGER finding 4d): one carried-over paragraph or one package property is ONE
# cause, however many rows it produces. Every 不一致 row must match exactly one pattern and every cause must match
# at least one 不一致 row, otherwise the generator stops (a stale grouping is never written).
ROOT_CAUSES = [
    ("R1", "v2 §4.2 RQ2 段落沿用 v1（GPT-3.5 单模型）的数字和句子，未随 v2 表 2 更新",
     r"^(RQ2-text-(namesvars|names)-PV\d-vs-v2|RQ2-text-(original-highest|monotone|PV2-best))$"),
    ("R2", "v2 §1 “最多高 2.96%” 不是表 6 的值（与 v1 同句同数；口径论文未写）", r"^HL-2\.96-vs-T6$"),
    ("R3", "v2 §4.3 “all general-purpose models” 不适用于 GPT-3.5 PV1、PV2（表 4）", r"^RQ3-text-general-both$"),
    ("R4", "表 6 Codestral PV2 EvoSuite 末位差 0.01，两种舍入口径都解释不了", r"^T6-Codestral-PV2-EvoSuite$"),
    ("R5", "图 5 图注 21,115 与按推断规则计得的条数差 10", r"^FIG5-21115$"),
    ("R6", "WC+WA 记录的构造与 §3.2 “同一测试的另一个断言”的定义不符", r"^DATA-WCWA-construction$"),
    ("V1-a", "仅 v1（已被 v2 取代）：§IV-D “best mutation score” 的数字等于三个 PV 的平均", r"^V1-best-.*-asstated$"),
    ("V1-b", "仅 v1（已被 v2 取代）：RQ2 结论 “up to 6,20%” 是“仅测试名” PV1 的下降", r"^RQ2-v1-conclusion$"),
]

# Official training / knowledge cutoffs checked on 2026-11-13 (see replication/contamination_split.md).
CUTOFF = {
    "GPT-3.5-turbo": ("2021-09-01", "developers.openai.com/api/docs/models/gpt-3.5-turbo"),
    "GPT-4o-mini": ("2023-10-01", "developers.openai.com/api/docs/models/gpt-4o-mini"),
    "GPT-5-mini": ("2024-05-31", "developers.openai.com/api/docs/models/gpt-5-mini"),
    "DeepSeek V3": ("未核实", "HF model card / api-docs.deepseek.com/updates: no cutoff stated"),
    "Codestral": ("未核实", "HF Codestral-22B-v0.1 card / docs.mistral.ai models: no cutoff stated"),
}


def r2(x: float) -> float:
    return round(x + 0.0, 2)


def f2(x) -> str:
    if isinstance(x, float) and abs(x) < 0.005:
        x = 0.0
    return "" if x is None or x == "" else (f"{x:.2f}" if isinstance(x, float) else str(x))


def half_up(x) -> str:
    """Round half-up to 2 dp (what a spreadsheet does); x may be a Decimal or float."""
    d = x if isinstance(x, Decimal) else Decimal(repr(x))
    return str(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def dec2(v: float) -> Decimal:
    """Per-repository value rounded half-up to 2 dp, kept exact as Decimal."""
    return Decimal(repr(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def rr_stats(vals: list[float]) -> list[Decimal]:
    """mean, max, min, median of per-repo values first rounded to 2 dp (exact Decimal arithmetic)."""
    d = sorted(dec2(v) for v in vals)
    n = len(d)
    med = d[n // 2] if n % 2 else (d[n // 2 - 1] + d[n // 2]) / 2
    return [sum(d) / n, d[-1], d[0], med]


def same2(a: float, b: float) -> bool:
    return abs(r2(a) - r2(b)) < 1e-9


def within(declared: float, derived: float, tol: float = TOL_DIFF) -> bool:
    """Uniform rule for values derived from already-rounded cells: equal within the propagated rounding error."""
    return abs(r2(declared) - r2(derived)) <= tol + 1e-9


class Ledger:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, **kw) -> None:
        row = {c: "" for c in COLS}
        keymap = {"id": "编号", "ver": "论文版本", "loc": "论文位置", "claim": "声明内容", "declared": "声明值",
                  "table": "表格值", "recomputed": "重算值", "diff": "差值", "cmp": "比较对象", "verdict": "判定",
                  "basis": "判定依据", "method": "方法", "source": "数据来源", "note": "备注"}
        for k, v in kw.items():
            row[keymap[k]] = f2(v)
        assert row["判定"] in VERDICTS, row
        if row["判定"] in ("不可重建", "说明"):
            row["判定依据"] = row["判定依据"] or BASIS_NONE
        assert row["判定依据"], f"{row['编号']}: 一致/不一致 needs a 判定依据"
        assert row["编号"] not in {r["编号"] for r in self.rows}, row["编号"]
        self.rows.append(row)

    def assign_root_causes(self) -> dict[str, list[str]]:
        """Fill 根因 for every 不一致 row from ROOT_CAUSES; stop on an unassigned row or an unused cause."""
        import re
        used: dict[str, list[str]] = {cid: [] for cid, _, _ in ROOT_CAUSES}
        for row in self.rows:
            if row["判定"] != "不一致":
                continue
            hit = [(cid, label) for cid, label, pat in ROOT_CAUSES if re.search(pat, row["编号"])]
            if len(hit) != 1:
                raise SystemExit(f"root cause: {row['编号']} matches {len(hit)} causes (need exactly 1)")
            row["根因"] = f"{hit[0][0]}：{hit[0][1]}"
            used[hit[0][0]].append(row["编号"])
        stale = [cid for cid, ids in used.items() if not ids]
        if stale:
            raise SystemExit(f"root cause(s) with no 不一致 row (stale grouping): {stale}")
        return used


def modal_generated(msd: dict) -> dict[str, float]:
    """repo -> the most common ΣGenerated over its 4 models x 2 sides x 3 PVs (the repository's usual population)."""
    out = {}
    for r in sorted(msd[MODELS[0]]):
        c = Counter(msd[m][r][(s, pv)][1] for m in MODELS for s in SIDES for pv in PVS).most_common()
        if len(c) > 1 and c[0][1] == c[1][1]:
            raise SystemExit(f"{r}: no unique modal Generated total {c}")
        out[r] = c[0][0]
    return out


def nonmodal_entries(msd: dict, modal: dict) -> list[dict]:
    """Entries (repo, model, side, PV) whose ΣGenerated differs from the repository's modal total."""
    out = []
    for r in sorted(modal):
        for m in MODELS:
            for s in SIDES:
                for i, pv in enumerate(PVS):
                    k, g = msd[m][r][(s, pv)]
                    if g != modal[r]:
                        out.append(dict(repo=r, model=m, side=s, pv=i, killed=k, generated=g, modal=modal[r],
                                        ratio=g / modal[r], ms=100 * k / g))
    return out


def paired_keep(msd: dict, modal: dict, m: str, pv: str) -> list[str]:
    """Repositories kept for a (model, PV) cell under paired exclusion: both sides on the modal population."""
    return [r for r in sorted(msd[m]) if msd[m][r][("LLM", pv)][1] == modal[r] and msd[m][r][("EvoSuite", pv)][1] == modal[r]]


def rq4_sensitivity(msd: dict) -> dict:
    """Paired-exclusion sensitivity of Table 6 (FR-LEDGER finding 1; a sensitivity check, not a correction)."""
    modal = modal_generated(msd)
    ent = nonmodal_entries(msd, modal)
    cells = {}
    for m in MODELS:
        reps = msd[m]
        for i, pv in enumerate(PVS):
            keep = paired_keep(msd, modal, m, pv)
            c = dict(keep=keep, n=len(keep), affected=len(keep) < len(reps))
            for s in SIDES:
                c[s] = st.mean(ms(reps[r][(s, pv)]) for r in reps)
                c[s + "_pe"] = st.mean(ms(reps[r][(s, pv)]) for r in keep)
                c[s + "_pool"] = 100 * sum(reps[r][(s, pv)][0] for r in reps) / sum(reps[r][(s, pv)][1] for r in reps)
                c[s + "_pool_pe"] = 100 * sum(reps[r][(s, pv)][0] for r in keep) / sum(reps[r][(s, pv)][1] for r in keep)
                c[s + "_own"] = [e for e in ent if e["model"] == m and e["pv"] == i and e["side"] == s]
            cells[(m, i)] = c
    return dict(modal=modal, entries=ent, cells=cells, n_entries=len(MODELS) * len(modal) * len(SIDES) * len(PVS))


def entry_name(e: dict, repo: bool = True) -> str:
    return (f"{e['repo']} " if repo else "") + f"{e['model']} {e['side']} {PV_SHORT[e['pv']]}"


def load_mk(path: str) -> tuple[dict, dict]:
    g: dict[str, float] = defaultdict(float)
    k: dict[str, float] = defaultdict(float)
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            for c, v in row.items():
                if c.startswith("Generated_"):
                    g[c[len("Generated_"):]] += float(v or 0)
                elif c.startswith("Killed_"):
                    k[c[len("Killed_"):]] += float(v or 0)
    return g, k


def mutation_scores(root: str, fname_map: dict[str, str]) -> dict:
    """model -> repo -> (side, pv) -> (killed, generated)."""
    out: dict = defaultdict(dict)
    for p in sorted(glob.glob(os.path.join(root, "*", "*", "*.csv"))):
        fn = os.path.basename(p)
        if fn not in fname_map:
            continue
        g, k = load_mk(p)
        out[fname_map[fn]][p.split(os.sep)[-3]] = {(key.split(" (")[0], key.split(" (", 1)[1][:-1]): (k[key], g[key])
                                                  for key in g}
    return out


def ms(kg: tuple[float, float]) -> float:
    return 100 * kg[0] / kg[1]


def p1_transcription() -> dict:
    spec = importlib.util.spec_from_file_location("ptc", ROOT / "scripts" / "paper_table_checks.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.__dict__


def gen_module():
    """Sibling generator for the generation-task (B-GEN) rows: scripts/b_audit_gen.py."""
    spec = importlib.util.spec_from_file_location("b_audit_gen", ROOT / "scripts" / "b_audit_gen.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", required=True)
    ap.add_argument("--mutants", required=True)
    ap.add_argument("--gitbug", required=True)
    ap.add_argument("--counts", required=True)
    ap.add_argument("--wa-probe", required=True)
    ap.add_argument("--bgen", default="runs/2026-11-14/bgen",
                    help="committed B-GEN evidence (generation-task layer 1; relative to the repo root)")
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    P = json.load(open(a.paper, encoding="utf-8"))
    v2, v1, Q, pg = P["v2"], P["v1"], P["quotes"], P["pages"]
    log: list[str] = []
    L = Ledger()

    def loc2(sec: str, key: str) -> str:
        return f"v2 {sec}, PDF p.{pg['v2'].get(key) or '?'}"

    def loc1(sec: str, key: str) -> str:
        return f"v1 {sec}, PDF p.{pg['v1'].get(key) or '?'}"

    # ---------- 0. QA: parsed tables vs P1 hand transcription ----------
    ptc = p1_transcription()
    mism = 0
    name_fix = {"GPT-3.5-Turbo": "GPT-3.5-turbo"}
    for m, rows in ptc["T1"].items():
        mism += sum(not same2(x, y) for r, s in zip(rows, v2["T1"][m]) for x, y in zip(r, s))
    for m, rows in ptc["T4"].items():
        mism += sum(not same2(x, y) for r, s in zip(rows, v2["T4"][m]) for x, y in zip(r, s))
    for m, rows in ptc["T6"].items():
        mism += sum(not same2(x, y) for r, s in zip(rows, v2["T6"][name_fix.get(m, m)]) for x, y in zip(r, s))
    mism += sum(not same2(x, y) for r, s in zip(ptc["T2_GPT35"], v2["T2"]["GPT-3.5-turbo"]) for x, y in zip(r, s))
    log.append(f"QA parsed-HTML vs P1 hand transcription (T1, T2 GPT-3.5, T4, T6): mismatching cells = {mism}")

    # ---------- 1. Table 6 (RQ4) recomputation: layer 1 ----------
    MSD = mutation_scores(a.mutants, MK_FILES)
    g35 = MSD["GPT-3.5-turbo"]
    # v1 Table V under convention B (each repository rounded first): the evidence that B is the authors' path
    n_v1var_pre = sum(half_up(xr) == f"{v1['TV'][str(i + 1)][side][s_]:.2f}"
                      for i, pv in enumerate(PVS) for side in SIDES
                      for s_, xr in enumerate(rr_stats([ms(g35[r][(side, pv)]) for r in g35])))
    n_v1_cells = len(PVS) * len(SIDES) * 4
    SEN = rq4_sensitivity(MSD)  # FR-LEDGER finding 1: non-modal Generated totals, paired exclusion
    t6rec = {}
    lines = ["model\tPV\tside\tpaper\trecomputed_mean_of_repo_MS\trecomputed_unrounded\tvariant_repoMS_rounded2dp_then_mean_halfup\t"
             "pooled_MS\tn_repos\tpaired_exclusion_mean\tpaired_exclusion_n\tpaired_exclusion_pooled_MS"]
    for m in MODELS:
        reps = MSD[m]
        for i, pv in enumerate(PVS):
            cell = SEN["cells"][(m, i)]
            for j, side in enumerate(SIDES):
                vals = [ms(reps[r][(side, pv)]) for r in reps]
                mean = st.mean(vals)
                mean_rr = rr_stats(vals)[0]
                pooled = 100 * sum(reps[r][(side, pv)][0] for r in reps) / sum(reps[r][(side, pv)][1] for r in reps)
                t6rec[(m, i, side)] = (mean, pooled, len(vals), mean_rr)
                paper = v2["T6"][m][i][j]
                lines.append(f"{m}\t{pv}\t{side}\t{paper:.2f}\t{mean:.2f}\t{mean:.6f}\t{half_up(mean_rr)}\t{pooled:.2f}\t{len(vals)}"
                             f"\t{cell[side + '_pe']:.6f}\t{cell['n']}\t{cell[side + '_pool_pe']:.6f}")
                ok_a = same2(mean, paper)
                ok_b = half_up(mean_rr) == f"{paper:.2f}"
                notes = []
                if not ok_a:
                    notes.append(f"口径 A（未舍入的每仓库 MS 取平均）{mean:.4f} → {r2(mean):.2f}，差在末位；口径 B（每仓库 MS 先四舍五入到两位）"
                                 f"{mean_rr:.4f} → {half_up(mean_rr)}，"
                                 + (f"与论文相同，按口径 B 判一致（口径为推断：v1 表 V 在口径 B 下 {n_v1var_pre}/{n_v1_cells} 相同）"
                                    if ok_b else "仍不同，两种舍入口径都解释不了，来源未查明"))
                if cell["affected"]:
                    own = cell[side + "_own"]
                    other = cell[("EvoSuite" if side == "LLM" else "LLM") + "_own"]
                    desc = "；".join(f"{'本侧' if e in own else '另一侧'} {e['repo']} {e['side']} Generated "
                                    f"{e['generated']:.0f}（众数 {e['modal']:.0f}）" for e in own + other)
                    d_pub = cell["LLM"] - cell["EvoSuite"]
                    d_pe = cell["LLM_pe"] - cell["EvoSuite_pe"]
                    notes.append(f"本格（{m} {PV_SHORT[i]}）有条目的 Generated 总数不同于该仓库众数：{desc}"
                                 "（DATA-RQ4-denominators；包内现象，原因未知，论文未说明）。"
                                 f"敏感性检查（非更正）：两侧成对去掉这些仓库后 n={cell['n']}，本侧 {cell[side + '_pe']:.2f}，"
                                 f"LLM−EvoSuite 由 {d_pub:+.2f} 变为 {d_pe:+.2f}")
                L.add(id=f"T6-{m}-{PV_SHORT[i]}-{side}", ver="v2", loc=loc2("表 6（RQ4）", "T6"),
                      claim=f"{m} {pv} {side} 平均变异分数 (%)", table=paper, recomputed=r2(mean),
                      diff=r2(paper - mean), cmp="表格 vs 重算", verdict="一致" if ok_a or ok_b else "不一致",
                      basis=BASIS_B if (ok_b and not ok_a) else BASIS_EXACT,
                      method="每个仓库 MS=ΣKilled/ΣGenerated（所有 PiTest 算子），再对 24 个仓库取算术平均",
                      source="mutants_killed/<repo>/<repo>/" + {v: k for k, v in MK_FILES.items()}[m], note="。".join(notes))
    Path(a.outdir, "table6_recompute.tsv").write_text("\n".join(lines) + "\n")
    n_exact = sum(same2(t6rec[(m, i, side)][0], v2["T6"][m][i][j])
                  for m in MODELS for i in range(3) for j, side in enumerate(SIDES))
    n_var = sum(half_up(t6rec[(m, i, side)][3]) == f"{v2['T6'][m][i][j]:.2f}"
                for m in MODELS for i in range(3) for j, side in enumerate(SIDES))
    log.append(f"Table 6: {n_exact}/24 cells equal at 2 dp (mean of unrounded per-repo MS); "
               f"variant 'round each repo MS half-up to 2 dp, average, round half-up': {n_var}/24")

    # package property behind finding 1: entries whose Generated total is not the repository's usual one
    ent, modal = SEN["entries"], SEN["modal"]
    ent_lines = ["repo\tmodel\tside\tPV\tkilled\tgenerated\tmodal_generated\tratio\tMS\tsame_model_side_modal_PVs_MS"]
    sib_gap = {}
    for e in ent:
        sib = [ms(MSD[e["model"]][e["repo"]][(e["side"], PVS[k])]) for k in range(3)
               if k != e["pv"] and MSD[e["model"]][e["repo"]][(e["side"], PVS[k])][1] == modal[e["repo"]]]
        if sib:
            sib_gap[entry_name(e)] = min(abs(e["ms"] - x) for x in sib)
        ent_lines.append(f"{e['repo']}\t{e['model']}\t{e['side']}\t{PV_SHORT[e['pv']]}\t{e['killed']:.0f}\t{e['generated']:.0f}\t"
                         f"{e['modal']:.0f}\t{e['ratio']:.3f}\t{e['ms']:.2f}\t" + "/".join(f"{x:.2f}" for x in sib))
    Path(a.outdir, "rq4_denominators.tsv").write_text("\n".join(ent_lines) + "\n")
    by_repo: dict[str, list[dict]] = defaultdict(list)
    for e in ent:
        by_repo[e["repo"]].append(e)
    doubled = [e for e in ent if e["generated"] == 2 * e["modal"]]
    dbl_cmp = {entry_name(e): sib_gap[entry_name(e)] for e in doubled if entry_name(e) in sib_gap}
    far = {k: v for k, v in dbl_cmp.items() if v > 5}
    near_max = max(v for k, v in dbl_cmp.items() if k not in far)
    aff = [(m, i) for (m, i), c in SEN["cells"].items() if c["affected"]]
    unaff_models = sorted({m for m in MODELS if not any(c["affected"] for (mm, _), c in SEN["cells"].items() if mm == m)})
    shift = {k: abs((SEN["cells"][k]["LLM_pe"] - SEN["cells"][k]["EvoSuite_pe"]) - (SEN["cells"][k]["LLM"] - SEN["cells"][k]["EvoSuite"]))
             for k in aff}
    low_pe = [f"{m} {PV_SHORT[i]}（{c['LLM_pe'] - c['EvoSuite_pe']:+.2f}）" for (m, i), c in SEN["cells"].items()
              if not c["LLM_pe"] > c["EvoSuite_pe"]]
    mixed = []  # (repo, model): no PV where the two sides have equal totals or totals in a 2:1 ratio
    for r, es in by_repo.items():
        for m in MODELS:
            pops = {s: sorted({MSD[m][r][(s, pv)][1] for pv in PVS}) for s in SIDES}
            if any(e["model"] == m for e in es) and not any(x == y or x == 2 * y or y == 2 * x
                                                            for x in pops["LLM"] for y in pops["EvoSuite"]):
                mixed.append(f"{r} {m}（LLM {'/'.join(f'{x:.0f}' for x in pops['LLM'])}，"
                             f"EvoSuite {'/'.join(f'{x:.0f}' for x in pops['EvoSuite'])}）")
    rec = "；".join(f"{r}：" + "、".join(entry_name(e, repo=False) + f" = {e['generated']:.0f}（×{e['ratio']:.3f}）" for e in es)
                   + f"（众数 {modal[r]:.0f}）" for r, es in by_repo.items())
    L.add(id="DATA-RQ4-denominators", ver="v2", loc=loc2("表 6（RQ4）所用 PiTest 计数（复现包 mutants_killed）", "T6"),
          claim="同一仓库内各条目（模型 × LLM/EvoSuite × PV）的变异体总数 ΣGenerated",
          declared="论文未说明", recomputed=f"{SEN['n_entries']} 个条目中 {len(ent)} 个不同于本仓库众数（{len(by_repo)} 个仓库）：{rec}",
          diff=f"{len(ent)}/{SEN['n_entries']}", cmp="复现包内部（每个条目的 ΣGenerated vs 本仓库 24 个条目的众数）",
          verdict="说明",
          method=("每个条目 ΣGenerated（全部算子）与本仓库 4 模型 × 2 侧 × 3 PV 的众数比较；配对排除 = 某（模型, PV）格任一侧为非众数"
                  "条目时两侧都去掉该仓库，再按论文方式（每仓库 MS 取平均）重算。配对排除是敏感性检查，不是更正"),
          source=("mutants_killed/<repo>/<repo>/{GPT-3.5-turbo,gpt4omini_acc5,codestral_acc5,deepseek_chat_acc5}.csv；"
                  "逐条目见 results/sanity_check.md §2 与 `make audit` 输出目录中的 rq4_denominators.tsv"),
          note=(f"包内现象，原因未知；论文未说明，不据此认定作者有误。{len(doubled)} 个条目恰为众数的 2 倍，其中 "
                f"{len(dbl_cmp) - len(far)} 个的 MS 与同模型同侧最近的众数条目相差 ≤ {near_max:.2f} 个点（推断：可能是两次运行"
                "相加，未验证）" + ("；例外 " + "、".join(f"{k}（差 {v:.2f}）" for k, v in far.items()) if far else "")
                + "。LLM 侧与 EvoSuite 侧总数既不相同也不成 2 倍、即同一比较的两侧不在同一变异体总体上的（仓库, 模型）：" + "；".join(mixed)
                + f"。对表 6 的影响（配对排除）：{len(aff)}/12 个（模型, PV）格受影响（" + "、".join(unaff_models)
                + f" 无此类条目），LLM−EvoSuite 差值变化最多 {max(shift.values()):.2f} 个点；LLM ≤ EvoSuite 的格："
                + ("、".join(low_pe) or "无") + "。逐格数值见 T6-* 备注与 results/sanity_check.md §2"))
    log.append(f"RQ4 denominators: {len(ent)}/{SEN['n_entries']} entries non-modal in {len(by_repo)} repos; "
               f"paired exclusion affects {len(aff)}/12 cells, max |Δ diff| {max(shift.values()):.4f}; "
               f"LLM<=EvoSuite under paired exclusion: {low_pe}")

    # alternative DeepSeek files present in two repos
    alt = mutation_scores(a.mutants, {"deepseek_acc5.csv": "alt"}).get("alt", {})
    if alt:
        reps = {r: dict(v) for r, v in MSD["DeepSeek V3"].items()}
        for r, d in alt.items():
            reps[r].update(d)
        mean_alt = st.mean(ms(reps[r][("LLM", PVS[2])]) for r in reps)
        L.add(id="T6-DeepSeek-altfile", ver="v2", loc=loc2("表 6（RQ4）", "T6"),
              claim="DeepSeek V3 PV3 LLM 平均变异分数（换用 deepseek_acc5.csv）", table=v2["T6"]["DeepSeek V3"][2][0],
              recomputed=r2(mean_alt), diff=r2(v2["T6"]["DeepSeek V3"][2][0] - mean_alt),
              cmp="表格 vs 重算（替代文件）", verdict="说明",
              method="同上，但在有 deepseek_acc5.csv 的仓库用它替换 deepseek_chat_acc5.csv 的 PV3 LLM 列",
              source="mutants_killed/{" + ",".join(sorted(alt)) + "}/deepseek_acc5.csv",
              note=("不检验作者的说法（论文未用此文件）：表 6 用的是 deepseek_chat_acc5.csv；deepseek_acc5.csv（仅 2 个仓库、"
                    "仅 PV3 LLM 列）未进表，包内无说明"))

    # ---------- 2. v1 Table V (GPT-3.5) and v1 'best' sentence ----------
    stat_names = ["平均", "最大", "最小", "中位数"]
    for i, pv in enumerate(PVS):
        for side in SIDES:
            vals = [ms(g35[r][(side, pv)]) for r in g35]
            rec = [st.mean(vals), max(vals), min(vals), st.median(vals)]
            rec_rr = rr_stats(vals)
            for s, (name, x) in enumerate(zip(stat_names, rec)):
                paper = v1["TV"][str(i + 1)][side][s]
                ok_a = same2(x, paper)
                ok_b = half_up(rec_rr[s]) == f"{paper:.2f}"
                L.add(id=f"V1-TV-{PV_SHORT[i]}-{side}-{['avg','max','min','med'][s]}", ver="v1",
                      loc=loc1("TABLE V（RQ4）", "TV"), claim=f"GPT-3.5 {pv} {side} 变异分数{name} (%)", table=paper,
                      recomputed=r2(x), diff=r2(paper - x), cmp="表格 vs 重算", verdict="一致" if ok_a or ok_b else "不一致",
                      basis=BASIS_B if (ok_b and not ok_a) else BASIS_EXACT,
                      method=f"24 个仓库的每仓库 MS 取{name}", source="mutants_killed/*/GPT-3.5-turbo.csv",
                      note="" if ok_a else (f"口径 A {x:.4f} → {r2(x):.2f}，差在末位；口径 B（每仓库先舍入到两位）{rec_rr[s]:.4f}，"
                                            f"四舍五入为 {half_up(rec_rr[s])}"
                                            + ("，与论文相同，按口径 B 判一致（口径为推断）" if ok_b else "，仍不同")))
    n_v1 = n_v1var = 0
    for i, pv in enumerate(PVS):
        for side in ("LLM", "EvoSuite"):
            vals = [ms(g35[r][(side, pv)]) for r in g35]
            exact = [st.mean(vals), max(vals), min(vals), st.median(vals)]
            for s_, (x, xr) in enumerate(zip(exact, rr_stats(vals))):
                paper = v1["TV"][str(i + 1)][side][s_]
                n_v1 += same2(x, paper)
                n_v1var += half_up(xr) == f"{paper:.2f}"
    log.append(f"v1 Table V (GPT-3.5): {n_v1}/24 cells equal at 2 dp; per-repo-rounded variant: {n_v1var}/24")
    best_l = st.mean(max(ms(g35[r][("LLM", pv)]) for pv in PVS) for r in g35)
    best_e = st.mean(max(ms(g35[r][("EvoSuite", pv)]) for pv in PVS) for r in g35)
    mean_l = st.mean(st.mean(ms(g35[r][("LLM", pv)]) for pv in PVS) for r in g35)
    mean_e = st.mean(st.mean(ms(g35[r][("EvoSuite", pv)]) for pv in PVS) for r in g35)
    for side, decl, best, meanpv in (("LLM", 19.10, best_l, mean_l), ("EvoSuite", 17.32, best_e, mean_e)):
        L.add(id=f"V1-best-{side}-asstated", ver="v1", loc=loc1("§IV-D 正文", "s_rq4_best"),
              claim=f"\"best mutation score\" 跨仓库平均（{side}）", declared=decl, recomputed=r2(best),
              diff=r2(decl - best), cmp="声明 vs 重算（按字面：每仓库取 3 个 PV 中最高，再平均）",
              verdict="一致" if same2(decl, best) else "不一致", basis=BASIS_EXACT, method="mean_repo(max_PV MS)",
              source="mutants_killed/*/GPT-3.5-turbo.csv", note=f"仅 v1（v2 已删去这句）。原句：{Q['v1_rq4_best']}")
        L.add(id=f"V1-best-{side}-meanPV", ver="v1", loc=loc1("§IV-D 正文", "s_rq4_best"),
              claim=f"同一数字按另一口径（{side}）", declared=decl, recomputed=r2(meanpv), diff=r2(decl - meanpv),
              cmp="声明 vs 重算（推断口径：每仓库 3 个 PV 取平均，再平均）",
              verdict="一致" if same2(decl, meanpv) else "不一致", basis=BASIS_INF, method="mean_repo(mean_PV MS)",
              source="mutants_killed/*/GPT-3.5-turbo.csv",
              note="口径为推断：数字等于三个 PV 的平均而非“best”；仅 v1，v2 已删去这句")

    # ---------- 3. Headline claims (v2 §1) ----------
    t6_diffs = {(m, i): v2["T6"][m][i][0] - v2["T6"][m][i][1] for m in MODELS for i in range(3)}
    mx = max(t6_diffs.values())
    mx_at = [f"{m} {PV_SHORT[i]}" for (m, i), d in t6_diffs.items() if same2(d, mx)]
    abs_pct = Q["v2_abstract"].count("%")
    log.append(f"v2 abstract: {abs_pct} '%' signs")
    L.add(id="HL-2.96-vs-T6", ver="v2", loc=loc2("§1 引言（摘要无此数字）", "intro_claims"),
          claim="LLM 断言带来的变异分数“最多高 2.96%”", declared=2.96, table=r2(mx), diff=r2(2.96 - mx),
          cmp="声明 vs 表 6（LLM−EvoSuite 平均值的最大差）", verdict="一致" if within(2.96, mx) else "不一致",
          basis=BASIS_TOL, method="表 6 每格 LLM−EvoSuite，取最大", source="论文表 6",
          note=(f"最大差 {mx:.2f} 在 {', '.join(mx_at)}；v2 摘要含 {abs_pct} 个百分数（arXiv 列表页摘要同样无百分数，2026-11-13 核对），2.96 出现在 §1 引言 "
                "PDF 第 2 页；v1 §I 同句为“2,96%”"))
    per_model_best = {}
    for m in MODELS:
        reps = MSD[m]
        bl = st.mean(max(ms(reps[r][("LLM", pv)]) for pv in PVS) for r in reps)
        be = st.mean(max(ms(reps[r][("EvoSuite", pv)]) for pv in PVS) for r in reps)
        per_model_best[m] = bl - be
    L.add(id="HL-2.96-vs-recompute", ver="v2", loc=loc2("§1 引言", "intro_claims"),
          claim="同上“2.96%”", declared=2.96, recomputed=r2(per_model_best["GPT-3.5-turbo"]),
          diff=r2(2.96 - per_model_best["GPT-3.5-turbo"]),
          cmp="声明 vs 重算（推断口径：GPT-3.5，每仓库取 3 个 PV 中最高 MS，LLM 平均 − EvoSuite 平均）",
          verdict="一致" if same2(2.96, per_model_best["GPT-3.5-turbo"]) else "不一致", basis=BASIS_INF,
          method=f"mean_repo(max_PV LLM MS) {best_l:.2f} − mean_repo(max_PV EvoSuite MS) {best_e:.2f}",
          source="mutants_killed/*/GPT-3.5-turbo.csv",
          note=("口径为推断，论文未写；对应 v1 图 4 的“每仓库不分 PV 取最好”。同口径下 v2 其他模型："
                + "，".join(f"{m} {per_model_best[m]:+.2f}" for m in MODELS if m != "GPT-3.5-turbo")
                + "。即 2.96 是沿用 v1 的 GPT-3.5 数字，v2 表 6 中无此值"))
    # 13.29: search the published tables for any same-model derivation
    T1, T4, T3, T5a, T5k = v2["T1"], v2["T4"], v2["T3"], v2["T5_all"], v2["T5_acc5"]
    gen = {"T3 pass": {m: [r[1] for r in T3[m]] for m in MODELS}, "T3 comp": {m: [r[0] for r in T3[m]] for m in MODELS},
           "T5 all": T5a, "T5 acc5": T5k}
    cls = {n: {m: [r[c] for r in T1[m]] for m in MODELS} for c, n in enumerate(["CC+CA", "WC+CA", "CC+WA", "WC+WA", "Overall"])}
    cls["T4 CC-only"] = {m: [r[2] for r in T4[m]] for m in MODELS}
    hits = []
    for (gn, G), (cn, C) in itertools.product(gen.items(), cls.items()):
        for m in MODELS:
            for i, j in itertools.product(range(3), range(3)):
                rel_tol = 100 * (0.005 / C[m][j] + 0.005 * G[m][i] / C[m][j] ** 2)  # propagated rounding error of a ratio
                for kind, v, tol in (("diff", G[m][i] - C[m][j], TOL_DIFF), ("rel%", 100 * (G[m][i] / C[m][j] - 1), rel_tol)):
                    if abs(v - 13.29) <= tol + 1e-9:
                        hits.append(f"{gn}[{m},{PV_SHORT[i]}] vs {cn}[{m},{PV_SHORT[j]}] {kind}={v:.3f}")
            v = st.mean(G[m]) - st.mean(C[m])
            if abs(v - 13.29) <= TOL_DIFF + 1e-9:
                hits.append(f"mean over PV {gn} − {cn} [{m}] = {v:.3f}")
        for i in range(3):
            v = st.mean(G[m][i] for m in MODELS) - st.mean(C[m][i] for m in MODELS)
            if abs(v - 13.29) <= TOL_DIFF + 1e-9:
                hits.append(f"mean over models {gn} − {cn} [{PV_SHORT[i]}] = {v:.3f}")
    log.append("13.29 search (same model, gen tables T3/T5 vs cls tables T1/T4, per cell, PV mean, model mean, "
               f"absolute and relative): {len(hits)} hits" + ("".join("\n  " + h for h in hits)))
    d_all = {(m, i): T4[m][i][0] - T4[m][i][1] for m in MODELS for i in range(3)}
    d_cc = {(m, i): T4[m][i][0] - T4[m][i][2] for m in MODELS for i in range(3)}
    L.add(id="HL-13.29", ver="v2", loc=loc2("§1 引言", "intro_claims"),
          claim="生成比分类“平均最多高 13.29%”", declared=13.29,
          table=f"{max(d_all.values()):.2f} / {max(d_cc.values()):.2f}", cmp="声明 vs 表 4（生成−分类，Overall / 仅正确代码）",
          verdict="不可重建",
          method="在表 1/3/4/5 中按同一模型穷举：逐格差、按 PV 平均、按模型平均、绝对差和相对差",
          source="论文表 1、3、4、5", note=(f"无任何组合得到 13.29（命中 {len(hits)} 个）；表 4 最大差 "
                                          f"{max(d_all.values()):.2f}（vs Overall）、{max(d_cc.values()):.2f}（vs 仅正确代码）；"
                                          "分类原始输出不在复现包内，无法从数据重算"))
    v1_1818 = v1["TIV"]["Prompt variation 1"][0] - v1["TI"]["CC + CA"][0]
    L.add(id="HL-v1-18.18", ver="v1", loc=loc1("§I 引言", "intro_claims"), claim="v1：生成比分类“平均最多高 18,18%”",
          declared=18.18, table=r2(v1_1818), diff=r2(18.18 - v1_1818),
          cmp="声明 vs 表（推断口径：v1 表 IV PV1 平均准确率 − v1 表 I CC+CA PV1）",
          verdict="一致" if within(18.18, v1_1818) else "不一致", basis=f"{BASIS_INF}；{BASIS_TOL}",
          method="58.95 − 40.77", source="v1 表 I、表 IV",
          note=("口径为推断；用同一口径代入 v2 数字（GPT-3.5 PV1：表 5 58.95 − 表 1 "
                f"{T1['GPT-3.5-turbo'][0][0]:.2f}）得 {T5a['GPT-3.5-turbo'][0] - T1['GPT-3.5-turbo'][0][0]:.2f}，不是 13.29"))
    drops = {(m, i): v2["T2"][m][i][0] - v2["T2"][m][i][2] for m in MODELS for i in range(3)}
    L.add(id="HL-15.40", ver="v2", loc=loc2("§1 引言", "intro_claims"), claim="开发者命名比 EvoSuite 式命名“最多高 15.40%”",
          declared=15.40, table=r2(max(drops.values())), diff=r2(15.40 - max(drops.values())),
          cmp="声明 vs 表 2（原始 − 测试名+变量名匿名，取最大）",
          verdict="一致" if within(15.40, max(drops.values())) else "不一致", basis=BASIS_TOL, method="表 2 每行原始列减第三列",
          source="论文表 2", note="最大值来自 GPT-4o-mini PV3；表 2 本身不可重建（见 RQ2-cells-*）")

    # ---------- 4. RQ2 (Table 2, §4.2) ----------
    T2 = v2["T2"]
    g = T2["GPT-3.5-turbo"]
    v1o, v1n, v1nv = v1["TII"]["Original"], v1["TII"]["Test names"], v1["TII"]["Test and variable names"]
    decl_nv, decl_n = [16.10, 9.80, 2.70], [6.20, 5.90, -0.60]
    any_model_nv = [m for m in MODELS if all(within(decl_nv[i], T2[m][i][0] - T2[m][i][2]) for i in range(3))]
    for i in range(3):
        t = g[i][0] - g[i][2]
        L.add(id=f"RQ2-text-namesvars-{PV_SHORT[i]}-vs-v2", ver="v2", loc=loc2("§4.2 正文", "s42"),
              claim=f"原始→测试名+变量名匿名，{PV_SHORT[i]} 准确率下降", declared=decl_nv[i], table=r2(t),
              diff=r2(decl_nv[i] - t), cmp="声明 vs v2 表 2（GPT-3.5 行；正文未点名模型）",
              verdict="一致" if within(decl_nv[i], t) else "不一致", basis=BASIS_TOL, method="表 2 原始 − 第三列",
              source="论文 v2 表 2", note=("v2 表 2 中没有任何模型三档下降同时等于 16.10/9.80/2.70" if not any_model_nv
                                         else f"与 {any_model_nv} 一致"))
        tv1 = v1o[i] - v1nv[i]
        L.add(id=f"RQ2-text-namesvars-{PV_SHORT[i]}-vs-v1", ver="v2", loc=loc2("§4.2 正文", "s42"),
              claim=f"同上，与 v1 表 II 比", declared=decl_nv[i], table=r2(tv1), diff=r2(decl_nv[i] - tv1),
              cmp="声明 vs v1 表 II（GPT-3.5）", verdict="一致" if within(decl_nv[i], tv1) else "不一致", basis=BASIS_TOL,
              method="v1 表 II 原始 − 测试名和变量名", source="论文 v1 表 II",
              note="v2 正文数字与 v1 逐字相同（含小数逗号），说明这段未随 v2 表 2 更新")
        tn = g[i][0] - g[i][1]
        L.add(id=f"RQ2-text-names-{PV_SHORT[i]}-vs-v2", ver="v2", loc=loc2("§4.2 正文", "s42_names"),
              claim=f"原始→仅测试名匿名，{PV_SHORT[i]} 准确率下降（负数=上升）", declared=decl_n[i], table=r2(tn),
              diff=r2(decl_n[i] - tn), cmp="声明 vs v2 表 2（GPT-3.5 行）",
              verdict="一致" if within(decl_n[i], tn) else "不一致", basis=BASIS_TOL, method="表 2 原始 − 第二列",
              source="论文 v2 表 2",
              note=("v2 正文数字等于 v1 表 II 的 GPT-3.5 下降（见 -vs-v1 行），这段未随 v2 表 2 更新"
                    if within(decl_n[i], v1o[i] - v1n[i]) and not within(decl_n[i], tn) else ""))
        tn1 = v1o[i] - v1n[i]
        L.add(id=f"RQ2-text-names-{PV_SHORT[i]}-vs-v1", ver="v2", loc=loc2("§4.2 正文", "s42_names"),
              claim="同上，与 v1 表 II 比", declared=decl_n[i], table=r2(tn1), diff=r2(decl_n[i] - tn1),
              cmp="声明 vs v1 表 II（GPT-3.5）", verdict="一致" if within(decl_n[i], tn1) else "不一致", basis=BASIS_TOL,
              method="v1 表 II 原始 − 测试名", source="论文 v1 表 II")
    # The next sentence of the same paragraph (no model named) states the PV3 exception for the test-name-only variant:
    # "the results dropped except when the third prompt variation was used" (FR-LEDGER finding 3, applied uniformly).
    pv3_stated = "except when the third prompt variation was used" in Q["v2_rq2_drop_names"]
    stated_pv3 = {(m, 2) for m in MODELS if pv3_stated and T2[m][2][1] > T2[m][2][0]}
    stated_txt = ("论文同段下一句（未点名模型）已说明 PV3 的例外（“the results dropped except when the third prompt variation "
                  "was used”）：")
    exc = [(m, i) for m in MODELS for i in range(3) if T2[m][i][0] < max(T2[m][i][1], T2[m][i][2])]
    exc_cov = [(m, i) for m, i in exc if (m, i) in stated_pv3 and T2[m][i][0] >= T2[m][i][2]]
    exc_open = [x for x in exc if x not in exc_cov]
    L.add(id="RQ2-text-original-highest", ver="v2", loc=loc2("§4.2 正文", "s42"), claim=Q["v2_rq2_highest"],
          table=f"{12 - len(exc)}/12", cmp="声明 vs v2 表 2（每个模型×PV，原始列是否最高）",
          verdict="一致" if not exc_open else "不一致", basis=BASIS_ITEM_STATED, method="逐行比较", source="论文 v2 表 2",
          note=("例外：" + "；".join(f"{m} {PV_SHORT[i]}（{T2[m][i][0]:.2f} vs {max(T2[m][i][1], T2[m][i][2]):.2f}）" for m, i in exc)
                + ("。" + stated_txt + "、".join(f"{m} {PV_SHORT[i]}" for m, i in exc_cov) + " 是“仅测试名”列在 PV3 高于原始列，"
                   "属于这一自述例外，不计" if exc_cov else "")
                + ("；未被说明的例外：" + "、".join(f"{m} {PV_SHORT[i]}" for m, i in exc_open) if exc_open else "")))
    exc2 = [(m, i) for m in MODELS for i in range(3) if not (T2[m][i][2] < T2[m][i][1] < T2[m][i][0])]
    exc2_cov = [(m, i) for m, i in exc2 if (m, i) in stated_pv3 and T2[m][i][2] < T2[m][i][1]]
    exc2_open = [x for x in exc2 if x not in exc2_cov]
    L.add(id="RQ2-text-monotone", ver="v2", loc=loc2("§4.2 正文", "s42"), claim=Q["v2_rq2_more_mod"],
          table=f"{12 - len(exc2)}/12", cmp="声明 vs v2 表 2（原始 > 测试名 > 测试名+变量名）",
          verdict="一致" if not exc2_open else "不一致", basis=BASIS_ITEM_STATED, method="逐行比较", source="论文 v2 表 2",
          note=(("不单调的行：" + "；".join(f"{m} {PV_SHORT[i]}" for m, i in exc2) + f"；第三列低于原始列的行 "
                 f"{sum(T2[m][i][2] < T2[m][i][0] for m in MODELS for i in range(3))}/12"
                 + ("。" + stated_txt + "、".join(f"{m} {PV_SHORT[i]}" for m, i in exc2_cov)
                    + " 只在“原始→仅测试名”一步上升，属于这一自述例外，不计" if exc2_cov else "")
                 + ("；未被说明的例外：" + "、".join(f"{m} {PV_SHORT[i]}" for m, i in exc2_open) if exc2_open else ""))
                if exc2 else ""))
    exc3 = []
    for m in MODELS:
        for c, cn in enumerate(["原始", "测试名", "测试名+变量名"]):
            col = [T2[m][i][c] for i in range(3)]
            if max(col) != col[1]:
                exc3.append(f"{m}/{cn} 最高为 {PV_SHORT[col.index(max(col))]}")
    L.add(id="RQ2-text-PV2-best", ver="v2", loc=loc2("§4.2 正文", "s42"), claim=Q["v2_rq2_pv2_best"],
          table=f"{12 - len(exc3)}/12", cmp="声明 vs v2 表 2（每个模型×列，PV2 是否最高）",
          verdict="一致" if not exc3 else "不一致", basis=BASIS_ITEM, method="逐列比较", source="论文 v2 表 2",
          note="例外：" + "；".join(exc3))
    bad = [f"{m} {PV_SHORT[i]}" for m in MODELS for i in range(3)
           if v2["T2_paren"][m][i] is None or not within(v2["T2_paren"][m][i], -(T2[m][i][0] - T2[m][i][2]))]
    L.add(id="RQ2-table-parentheses", ver="v2", loc=loc2("表 2", "T2"), claim="表 2 第三列括号内的差值",
          table=f"{12 - len(bad)}/12", cmp="表内：括号值 vs 第三列 − 原始列", verdict="一致" if not bad else "不一致",
          basis=BASIS_TOL, method="逐格计算", source="论文 v2 表 2", note="；".join(bad))
    f3 = {"GPT-3.5-turbo": 15.30, "GPT-4o-mini": 15.40, "DeepSeek V3": 10.20, "Codestral": 6.60}
    for m, d in f3.items():
        t = max(drops[(m, i)] for i in range(3))
        L.add(id=f"RQ2-finding3-{m}", ver="v2", loc=loc2("Finding 3", "finding3"),
              claim=f"{m} 匿名后“最多下降”", declared=d, table=r2(t), diff=r2(d - t), cmp="声明 vs v2 表 2",
              verdict="一致" if within(d, t) else "不一致", basis=BASIS_TOL, method="max_PV(原始 − 测试名+变量名)",
              source="论文 v2 表 2")
    v1max = max(v1o[i] - v1nv[i] for i in range(3))
    L.add(id="RQ2-v1-conclusion", ver="v1", loc=loc1("Conclusion RQ2", "s_rq2_concl"), claim="v1 结论：匿名后“最多下降 6,20%”",
          declared=6.20, table=r2(v1max), diff=r2(6.20 - v1max), cmp="声明 vs v1 表 II（原始 − 测试名和变量名，取最大）",
          verdict="一致" if within(6.20, v1max) else "不一致", basis=BASIS_TOL, method="max_PV", source="论文 v1 表 II",
          note="仅 v1（已被 v2 取代）。6,20 是“仅测试名”PV1 的下降；v2 Finding 3 已改为按第三列取最大")
    for m in MODELS:
        L.add(id=f"RQ2-cells-{m}", ver="v2", loc=loc2("表 2", "T2"), claim=f"{m} 表 2 九个准确率",
              table=" / ".join(" ".join(f"{x:.2f}" for x in r) for r in T2[m]), cmp="表格 vs 重算",
              verdict="不可重建", method="—", source="复现包",
              note="复现包只有 GitBug-Java 三个输入文件，无模型回答、无解码表、无所用 1000 条的编号")
    counts = {}
    with open(a.counts) as f:
        for r in csv.DictReader(f, delimiter="\t"):
            counts[(r["repo"], r["scenario"])] = (int(r["records"]), int(r["records_with_cut_doc_mut"]))
    gbk = [(k, v) for k, v in counts.items() if k[0].startswith("gitbug")]
    L.add(id="RQ2-sample-1000", ver="v2", loc=loc2("§4.2 正文", "s42"), claim="RQ2 分析了 1000 个测试前缀",
          declared=1000, recomputed="; ".join(f"{k[1]}: {v[0]} 条（CUT/doc/MUT 齐全 {v[1]}）" for k, v in gbk),
          cmp="声明 vs 复现包", verdict="不可重建", method="P1 计数（scripts/count_items.py）",
          source="input_datasets/inputs_gitbug_java*.csv", note="包内每个变体都多于 1000 条，抽到哪 1000 条无记录")

    # ---------- 5. RQ1 (Table 1, §4.1) ----------
    for m in MODELS:
        L.add(id=f"RQ1-cells-{m}", ver="v2", loc=loc2("表 1", "T1"), claim=f"{m} 表 1 十五个准确率",
              table=" / ".join(" ".join(f"{x:.2f}" for x in r) for r in T1[m]), cmp="表格 vs 重算", verdict="不可重建",
              method="—", source="复现包", note="复现包无 RQ1 模型回答、解码表和抽样编号（docs/feasibility.md）")
    od = [T1[m][i][4] - st.mean(T1[m][i][:4]) for m in MODELS for i in range(3)]
    L.add(id="RQ1-overall-aggregation", ver="v2", loc=loc2("表 1 Overall 列", "T1"), claim="Overall = 四种情形的合并准确率（式 1）",
          table=f"Overall − 四列简单平均 ∈ [{min(od):+.2f}, {max(od):+.2f}]", cmp="表内：Overall vs 四列平均",
          verdict="不可重建", method="12 行逐行计算", source="论文 v2 表 1",
          note="12 行全部低于简单平均，符合按不等样本量合并；各情形条数未发表，无法精确复核")
    f1 = [f"{m} {PV_SHORT[i]}" for m in MODELS for i in range(3) if not T1[m][i][0] > T1[m][i][1]]
    L.add(id="RQ1-finding1", ver="v2", loc=loc2("§4.1 / Finding 1", "finding1"), claim="错误代码下正确断言的准确率下降（CC+CA > WC+CA）",
          table=f"{12 - len(f1)}/12", cmp="声明 vs 表 1（表内）", verdict="一致" if not f1 else "不一致",
          basis=BASIS_ITEM, method="逐行比较", source="论文 v2 表 1", note="；".join(f1) or "仅表内一致性；数字本身不可重建")
    cases = ["CC+CA", "WC+CA", "CC+WA", "WC+WA"]
    f2x = [(m, i) for m in MODELS for i in range(3) if max(T1[m][i][:4]) != T1[m][i][3]]
    # FR-LEDGER finding 3: two sentences later the same paragraph names Codestral as the only exception
    cod_stated = "Codestral" in Q["v2_rq1_codestral_exception"]
    f2_open = [(m, i) for m, i in f2x if not (cod_stated and m == "Codestral")]
    L.add(id="RQ1-text-WCWA-highest", ver="v2", loc=loc2("§4.1 正文 / Finding 2", "s41_wcwa"), claim=Q["v2_rq1_wcwa_highest"],
          table=f"{12 - len(f2x)}/12", cmp="声明 vs 表 1（WC+WA 是否为该行最高）", verdict="一致" if not f2_open else "不一致",
          basis=BASIS_ITEM_STATED, method="逐行比较", source="论文 v2 表 1",
          note=("例外：" + "；".join(f"{m} {PV_SHORT[i]}（{cases[T1[m][i][:4].index(max(T1[m][i][:4]))]} 最高，"
                                    f"{max(T1[m][i][:4]):.2f} vs WC+WA {T1[m][i][3]:.2f}）" for m, i in f2x)
                + ("。论文同段两句之后已说明 Codestral 为例外（“" + Q["v2_rq1_codestral_exception"]
                   + "”，并说 Codestral 在 CC+CA 下表现更好），所以不计" if cod_stated and len(f2_open) < len(f2x) else "")
                + ("；未被说明的例外：" + "、".join(f"{m} {PV_SHORT[i]}" for m, i in f2_open) if f2_open else "")))
    lp = [m for m in MODELS if max(r[4] for r in T1[m]) != T1[m][2][4]]
    L.add(id="RQ1-text-PV3-overall", ver="v2", loc=loc2("§4.1 正文", "s41_lastpv"), claim=Q["v2_rq1_lastpv"],
          table=f"{4 - len(lp)}/4", cmp="声明 vs 表 1 Overall 列", verdict="一致" if not lp else "不一致",
          basis=BASIS_ITEM, method="每个模型比较三个 PV", source="论文 v2 表 1", note="；".join(lp))
    v1d = [v1["TI"]["CC + CA"][i] - v1["TI"]["WC + CA"][i] for i in range(3)]
    for i, d in enumerate([8.82, 9.46, 8.38]):
        L.add(id=f"RQ1-v1-drop-{PV_SHORT[i]}", ver="v1", loc=loc1("§IV-A 正文", "s_rq1_drop"),
              claim=f"v1：CC+CA→WC+CA 下降（{PV_SHORT[i]}）", declared=d, table=r2(v1d[i]), diff=r2(d - v1d[i]),
              cmp="声明 vs v1 表 I", verdict="一致" if within(d, v1d[i]) else "不一致", basis=BASIS_TOL,
              method="CC+CA − WC+CA", source="论文 v1 表 I",
              note="" if same2(d, v1d[i]) else (f"末位差 {d - v1d[i]:+.2f}：表算值是两个已舍入值之差，舍入误差最多 ±0.01，"
                                                "按统一的容差规则判一致"))
    g1 = [T1["GPT-3.5-turbo"][i][c] - v1["TI"][k][i] for i in range(3)
          for c, k in enumerate(["CC + CA", "WC + CA", "CC + WA", "WC + WA"])]
    L.add(id="RQ1-GPT35-v1-v2", ver="v2", loc=loc2("表 1 GPT-3.5 行", "T1"), claim="GPT-3.5 表 1 十二个准确率（v2 vs v1 表 I）",
          table=f"差值 ∈ [{min(g1):+.2f}, {max(g1):+.2f}]，12 格中 {sum(abs(x) > 0.004 for x in g1)} 格不同",
          cmp="v2 表格 vs v1 表格", verdict="说明", method="逐格相减",
          source="论文 v1 表 I、v2 表 1",
          note=("不检验作者的说法：v1→v2 的修订本身不算差异。"
                + ("12 格全部改变" if all(abs(x) > 0.004 for x in g1) else f"{sum(abs(x) > 0.004 for x in g1)} 格改变")
                + "；v2 未说明 GPT-3.5 分类是否重跑（问题保留）；v1 未写温度，v2 写 0.1；GPT-3.5 的 RQ3/RQ4 则与 v1 完全相同"
                  "（见 T5-/T6-GPT35-v1）"))

    # ---------- 6. Table 3 / Table 4 (RQ3) ----------
    decl_ratio = {"GPT-4o-mini": [1.74, 2.49, 2.69], "DeepSeek V3": [1.92, 2.92, None], "Codestral": [2.58, 2.81, 4.79],
                  "GPT-3.5-turbo": [0.93, 1.16, 1.78]}
    for m, rs in decl_ratio.items():
        comp = [(T3[m][i][0] - T3[m][i][1]) / (100 - T3[m][i][0]) for i in range(3)]
        okv = [d is None or abs(d - c) <= 0.015 for d, c in zip(rs, comp)]
        L.add(id=f"RQ3-ratio-{m}", ver="v2", loc=loc2("§4.3 正文", "s43_ratios"),
              claim=f"{m}：未通过 / 未编译 的倍数（PV1–3）",
              declared=" / ".join("≈1（正文“nearly equal”）" if d is None else f"{d:.2f}" for d in rs),
              table=" / ".join(f"{c:.2f}" for c in comp), cmp="声明 vs 表 3（(编译率−通过率)/(100−编译率)）",
              verdict="一致" if all(okv) else "不一致", basis=BASIS_RATIO,
              method="由表 3 的两个百分数推算，容许 ±0.015（输入已舍入）",
              source="论文 v2 表 3")
    pv3 = [m for m in MODELS if T3[m][2][1] != max(r[1] for r in T3[m])]
    cmpx = [m for m in MODELS if T3[m][2][0] != max(r[0] for r in T3[m])]
    L.add(id="RQ3-text-PV3-best", ver="v2", loc=loc2("§4.3 正文", "s43_ratios"), claim=Q["v2_rq3_pv3best"],
          table=f"通过率 PV3 最高：{4 - len(pv3)}/4；编译率 PV3 非最高：{', '.join(cmpx) or '无'}",
          cmp="声明 vs 表 3", verdict="一致" if not pv3 and cmpx == ["DeepSeek V3"] else "不一致",
          basis=BASIS_ITEM_STATED, method="逐列比较", source="论文 v2 表 3",
          note="论文同句已说明 DeepSeek V3 为例外（PV2 编译率略高）" if cmpx == ["DeepSeek V3"] else "")
    L.add(id="RQ3-T3-cells", ver="v2", loc=loc2("表 3", "T3"), claim="表 3 编译率 / 通过率（24 格）",
          table="见论文", cmp="表格 vs 重算", verdict="不可重建", method="—", source="复现包",
          note="复现包无生成的断言、编译与运行结果，也无 24 个仓库的构建环境")
    eq_cls = [f"{m} {PV_SHORT[i]}" for m in MODELS for i in range(3) if not same2(T4[m][i][1], T1[m][i][4])]
    L.add(id="RQ3-T4-cls-eq-T1", ver="v2", loc=loc2("表 4", "T4"), claim="表 4“Classification accuracy”= 表 1 Overall",
          table=f"{12 - len(eq_cls)}/12", cmp="表内交叉核对", verdict="一致" if not eq_cls else "不一致",
          basis=BASIS_EXACT, method="逐格比较", source="论文 v2 表 1、表 4", note="；".join(eq_cls))
    eq_gen = [f"{m} {PV_SHORT[i]}" for m in MODELS for i in range(3) if not same2(T4[m][i][0], T3[m][i][1])]
    L.add(id="RQ3-T4-gen-eq-T3", ver="v2", loc=loc2("表 4", "T4"), claim="表 4“Generation accuracy”= 表 3 通过率",
          table=f"{12 - len(eq_gen)}/12", cmp="表内交叉核对", verdict="一致" if not eq_gen else "不一致",
          basis=BASIS_EXACT, method="逐格比较", source="论文 v2 表 3、表 4", note="；".join(eq_gen))
    ccd = [T4[m][i][2] - (T1[m][i][0] + T1[m][i][2]) / 2 for m in MODELS for i in range(3)]
    L.add(id="RQ3-T4-cconly", ver="v2", loc=loc2("表 4", "T4"), claim="表 4“Correct-code only”分类准确率",
          table=f"与表 1 (CC+CA + CC+WA)/2 之差 ∈ [{min(ccd):+.2f}, {max(ccd):+.2f}]", cmp="表内：vs 两列简单平均",
          verdict="不可重建", method="12 行逐行计算", source="论文 v2 表 1、表 4",
          note="差值小且两向都有，符合按条数合并；条数未发表、原始回答不在包内")
    both = [f"{m} {PV_SHORT[i]}（{T4[m][i][0]:.2f} < {T4[m][i][1]:.2f}）" for m in GENERAL for i in range(3)
            if not T4[m][i][0] > T4[m][i][1]]
    both += [f"{m} {PV_SHORT[i]} 仅正确代码" for m in GENERAL for i in range(3) if not T4[m][i][0] > T4[m][i][2]]
    L.add(id="RQ3-text-general-both", ver="v2", loc=loc2("§4.3 正文", "s43_both"), claim=Q["v2_t4_both"],
          table=f"{18 - len(both)}/18", cmp="声明 vs 表 4（3 个通用模型 × 3 PV × 2 种比较）",
          verdict="一致" if not both else "不一致", basis=BASIS_ITEM, method="生成 > 分类？逐格比较", source="论文 v2 表 4",
          note="例外（生成低于 Overall 分类）：" + "；".join(both) + "。Finding 5 的“all models”同样不适用于这些格")
    cc_only = [f"{m} {PV_SHORT[i]}" for m in MODELS for i in range(3) if not T4[m][i][0] > T4[m][i][2]]
    L.add(id="RQ3-text-cconly", ver="v2", loc=loc2("§4.3 正文", "s43_both"), claim=Q["v2_t4_cconly"],
          table=f"{12 - len(cc_only)}/12", cmp="声明 vs 表 4", verdict="一致" if not cc_only else "不一致",
          basis=BASIS_ITEM, method="生成 > 仅正确代码分类", source="论文 v2 表 4", note="；".join(cc_only))
    cod = [i for i in range(3) if not T4["Codestral"][i][1] > T4["Codestral"][i][0]]
    L.add(id="RQ3-text-codestral", ver="v2", loc=loc2("§4.3 正文", "s43_both"),
          claim="Codestral 在分类（Overall）上略高于生成", table=f"{3 - len(cod)}/3", cmp="声明 vs 表 4",
          verdict="一致" if not cod else "不一致", basis=BASIS_ITEM, method="逐 PV 比较", source="论文 v2 表 4")

    # ---------- 7. Table 5 / Figure 5 ----------
    L.add(id="RQ3-T5-cells", ver="v2", loc=loc2("表 5", "T5"), claim="表 5 全部断言准确率与 Acc@5（24 格）", table="见论文",
          cmp="表格 vs 重算", verdict="不可重建", method="—", source="复现包", note="复现包无生成断言与执行结果")
    for m, d in zip(["GPT-3.5-turbo", "GPT-4o-mini", "Codestral", "DeepSeek V3"], [93.76, 97.34, 94.49, 92.86]):
        L.add(id=f"RQ3-finding6-{m}", ver="v2", loc=loc2("Finding 6", "finding6"), claim=f"{m} Acc@5“最多”",
              declared=d, table=max(T5k[m]), diff=r2(d - max(T5k[m])), cmp="声明 vs 表 5",
              verdict="一致" if same2(d, max(T5k[m])) else "不一致", basis=BASIS_EXACT, method="max_PV", source="论文 v2 表 5")
    t5pv = {"all PV3": [m for m in MODELS if T5a[m].index(max(T5a[m])) != 2],
            "Acc@5 GPT-3.5 PV1": T5k["GPT-3.5-turbo"].index(max(T5k["GPT-3.5-turbo"])) != 0,
            "Acc@5 Codestral PV2": T5k["Codestral"].index(max(T5k["Codestral"])) != 1,
            "Acc@5 4o-mini/DeepSeek PV3": [m for m in ("GPT-4o-mini", "DeepSeek V3") if T5k[m].index(max(T5k[m])) != 2]}
    L.add(id="RQ3-text-T5-PV", ver="v2", loc=loc2("§4.3 正文", "T5"), claim=Q["v2_t5_pv"],
          table="; ".join(f"{k}: {'是' if not v else '否'}" for k, v in t5pv.items()), cmp="声明 vs 表 5",
          verdict="一致" if not any(t5pv.values()) else "不一致", basis=BASIS_ITEM, method="逐列比较", source="论文 v2 表 5")
    conc = max(max(v) for v in T5k.values())
    L.add(id="CONC-97.34", ver="v2", loc="v2 §8 结论", claim="至少一个有效断言“最多 97.34%”", declared=97.34, table=conc,
          diff=r2(97.34 - conc), cmp="声明 vs 表 5", verdict="一致" if same2(97.34, conc) else "不一致",
          basis=BASIS_EXACT, method="max", source="论文 v2 表 5")
    g5 = [T5a["GPT-3.5-turbo"][i] - v1["TIV"][f"Prompt variation {i + 1}"][0] for i in range(3)]
    g5 += [T5k["GPT-3.5-turbo"][i] - v1["TIV"][f"P{i + 1}: \\geq 1 true assertion"][0] for i in range(3)]
    L.add(id="T5-GPT35-v1", ver="v2", loc=loc2("表 5 GPT-3.5 列", "T5"), claim="GPT-3.5 RQ3（全部断言准确率 + Acc@5，6 个数）",
          table=" ".join(f"{x:.2f}" for x in T5a["GPT-3.5-turbo"] + T5k["GPT-3.5-turbo"]),
          recomputed="v1 表 IV 平均列：" + " ".join(f"{v1['TIV'][k][0]:.2f}" for k in list(v1["TIV"])),
          diff=f"最大绝对差 {max(abs(x) for x in g5):.2f}", cmp="v2 表格 vs v1 表格",
          verdict="说明", method="逐格相减", source="论文 v1 表 IV、v2 表 5",
          note=("不检验作者的说法（v1→v2 版本对照）。"
                + ("v2 GPT-3.5 的 RQ3 数字与 v1 完全相同（未随温度 0.1 等新设置重跑的迹象，或重跑结果恰同；论文未说明）"
                   if all(abs(x) < 0.005 for x in g5) else "v2 GPT-3.5 的 RQ3 数字与 v1 不同")))
    cap = sum(min(1000, v[1]) for (repo, sc), v in counts.items()
              if sc == "CC+CA" and repo not in ("async_http_client", "gitbug_java"))
    L.add(id="FIG5-21115", ver="v2", loc=loc2("图 5 图注", "fig5"), claim="最大测试数 21,115（= 每仓库最多 1000 条 CC+CA 前缀）",
          declared=21115, recomputed=cap, diff=21115 - cap, cmp="声明 vs 重算（推断口径）", verdict="一致" if cap == 21115 else "不一致",
          basis=BASIS_INF,
          method="24 个仓库 CC+CA 中 cut/docstring/mut 均非空的记录数，各取 min(1000, n) 再求和",
          source="runs/2026-11-13/item_counts.tsv（P1 scripts/count_items.py）",
          note="差 10 条，原因未查明：在 6 个不足 1000 条的仓库中试过“tp/断言为空”“tp+断言重复”“docstring 过短”，都不是 10")
    L.add(id="FIG5-105575", ver="v2", loc=loc2("图 5 图注", "fig5"), claim="最大断言数 105,575", declared=105575,
          table=5 * 21115, diff=105575 - 5 * 21115, cmp="表内：5 × 21,115", verdict="一致" if 105575 == 5 * 21115 else "不一致",
          basis=BASIS_COUNT,
          method="算术", source="论文 v2 图 5 图注")

    # ---------- 8. RQ4 text ----------
    lower_t = [f"{m} {PV_SHORT[i]}" for m in MODELS for i in range(3) if not v2["T6"][m][i][0] > v2["T6"][m][i][1]]
    lower_r = [f"{m} {PV_SHORT[i]}" for m in MODELS for i in range(3) if not t6rec[(m, i, "LLM")][0] > t6rec[(m, i, "EvoSuite")][0]]
    cells = SEN["cells"]
    lower_pe = [f"{m} {PV_SHORT[i]}（{c['LLM_pe']:.2f} vs {c['EvoSuite_pe']:.2f}，n={c['n']}）"
                for (m, i), c in cells.items() if not c["LLM_pe"] > c["EvoSuite_pe"]]
    L.add(id="RQ4-text-exception-table", ver="v2", loc=loc2("§4.4 正文", "s44"), claim=Q["v2_rq4_exception"],
          table="LLM ≤ EvoSuite：" + ("、".join(lower_t) or "无"), recomputed="LLM ≤ EvoSuite：" + ("、".join(lower_r) or "无"),
          cmp="声明 vs 表 6 与重算（每仓库平均口径）",
          verdict="一致" if lower_t == ["GPT-4o-mini PV1"] and lower_r == ["GPT-4o-mini PV1"] else "不一致",
          basis=BASIS_ITEM, method="12 格比较", source="论文表 6；mutants_killed",
          note=(f"表 6 的 12 格中 {sum(c['affected'] for c in cells.values())} 格含 Generated 不同于仓库众数的条目"
                "（DATA-RQ4-denominators；包内现象，原因未知）。敏感性检查（非更正）：两侧成对去掉这些仓库后，LLM ≤ EvoSuite 的格："
                + ("、".join(lower_pe) or "无") + "，与论文所述的唯一例外相同" * (len(lower_pe) == 1 and lower_pe[0].startswith("GPT-4o-mini PV1"))))
    # FR-LEDGER finding 2: the pooled aggregation is not the paper's measure, and most of its gap comes from the
    # non-modal denominators; both variants are reported and the row is a 说明 (no author claim is tested).
    pool = {k: (c["LLM_pool"] - c["EvoSuite_pool"], c["LLM_pool_pe"] - c["EvoSuite_pool_pe"]) for k, c in cells.items()}
    lower_p = [k for k, (d, _) in pool.items() if not d > 0]
    lower_ppe = [k for k, (_, d) in pool.items() if not d > 0]
    nm = lambda k: f"{k[0]} {PV_SHORT[k[1]]}"  # noqa: E731
    big = [k for k in lower_p if cells[k]["affected"]]
    L.add(id="RQ4-text-exception-pooled", ver="v2", loc=loc2("§4.4 正文", "s44"),
          claim="同上，换用合并口径（ΣKilled/ΣGenerated 跨仓库合并；不是论文的口径）",
          recomputed=("全部仓库：LLM ≤ EvoSuite " + ("、".join(f"{nm(k)}（{cells[k]['LLM_pool']:.2f} vs "
                                                          f"{cells[k]['EvoSuite_pool']:.2f}，{pool[k][0]:+.2f}）" for k in lower_p) or "无")
                      + "；配对排除后：LLM ≤ EvoSuite " + ("、".join(f"{nm(k)}（{cells[k]['LLM_pool_pe']:.2f} vs "
                                                               f"{cells[k]['EvoSuite_pool_pe']:.2f}，{pool[k][1]:+.2f}）" for k in lower_ppe) or "无")),
          cmp="重算（合并口径，两种仓库集合）；非论文口径", verdict="说明",
          method=("每格把仓库的 Killed 与 Generated 分别求和后算一个 MS；配对排除同 DATA-RQ4-denominators"
                  "（某格任一侧为非众数条目的仓库两侧都去掉）"),
          source="mutants_killed",
          note=("不检验作者的说法：论文写的是“Average mutation score”（每仓库平均），见 RQ4-text-exception-table。"
                + ("合并口径下的大差距（" + "、".join(f"{nm(k)} {pool[k][0]:+.2f}" for k in big) + "）主要来自分母："
                   + "；".join(nm(k) + " 的 " + "、".join(f"{e['repo']} {e['side']}（Generated ×{e['ratio']:.3f}，MS {e['ms']:.2f}%）"
                                                         for e in cells[k]["LLM_own"] + cells[k]["EvoSuite_own"]) for k in big)
                   + "，合并时这些仓库的权重随 Generated 改变。"
                   + "；".join(f"{nm(k)} 合并时 LLM 侧 ΣGenerated {sum(MSD[k[0]][r][('LLM', PVS[k[1]])][1] for r in MSD[k[0]]):.0f}、"
                               f"EvoSuite 侧 {sum(MSD[k[0]][r][('EvoSuite', PVS[k[1]])][1] for r in MSD[k[0]]):.0f}" for k in big)
                   + "（非众数条目，DATA-RQ4-denominators）；成对去掉这些仓库后为 "
                   + "、".join(f"{nm(k)} {pool[k][1]:+.2f}" for k in big) + "。" if big else "")
                + "剩下的较弱说法：合并口径下有 " + str(len(lower_ppe)) + " 格在 0 附近或略低于 0（"
                + "、".join(f"{nm(k)} {pool[k][1]:+.2f}" for k in lower_ppe) + "）"))
    g6 = [v2["T6"]["GPT-3.5-turbo"][i][j] - v1["TV"][str(i + 1)][s][0] for i in range(3) for j, s in enumerate(("LLM", "EvoSuite"))]
    L.add(id="T6-GPT35-v1", ver="v2", loc=loc2("表 6 GPT-3.5 行", "T6"), claim="GPT-3.5 RQ4（6 个平均变异分数）",
          table=" ".join(f"{v2['T6']['GPT-3.5-turbo'][i][j]:.2f}" for i in range(3) for j in range(2)),
          recomputed="v1 表 V 平均列：" + " ".join(f"{v1['TV'][str(i + 1)][s][0]:.2f}" for i in range(3) for s in ("LLM", "EvoSuite")),
          diff=f"最大绝对差 {max(abs(x) for x in g6):.2f}", cmp="v2 表格 vs v1 表格",
          verdict="说明", method="逐格相减", source="论文 v1 表 V、v2 表 6",
          note=("不检验作者的说法（v1→v2 版本对照）。"
                + ("完全相同" if all(abs(x) < 0.005 for x in g6) else "不同")
                + "；复现包 GPT-3.5-turbo.csv（无 _acc5 后缀，命名与其他模型不同）同时复现 v1 表 V 全部 24 格统计量（见 V1-TV-*）"))

    # ---------- 9. §5.3 / Table 7 ----------
    T7 = v2["T7"]
    d7 = [r[0] - r[1] for r in T7]
    L.add(id="RQ1x-T7-cells", ver="v2", loc=loc2("表 7", "T7"), claim="GPT-5-mini CC+CA / WC+CA（6 格）",
          table=" / ".join(f"{a:.2f} {b:.2f}" for a, b in T7), cmp="表格 vs 重算", verdict="不可重建", method="—",
          source="复现包", note="GPT-5-mini 结果和设置（推理强度、温度）都不在包内、正文未写")
    L.add(id="RQ1x-53-range", ver="v2", loc=loc2("§5.3 正文", "s53"), claim="错误代码下准确率下降 18.65%–27.06%",
          declared="18.65–27.06", table=f"{min(d7):.2f}–{max(d7):.2f}", cmp="声明 vs 表 7",
          verdict="一致" if within(18.65, min(d7)) and within(27.06, max(d7)) else "不一致", basis=BASIS_TOL,
          method="CC+CA − WC+CA",
          source="论文 v2 表 7", note="PV1 为 19.07；最小值 18.65 在 PV2")
    L.add(id="RQ1x-53-92.45", ver="v2", loc=loc2("§5.3 正文", "s53"), claim="正确代码最高 92.45%（含 CUT）", declared=92.45,
          table=max(r[0] for r in T7), diff=r2(92.45 - max(r[0] for r in T7)), cmp="声明 vs 表 7",
          verdict="一致" if same2(92.45, max(r[0] for r in T7)) else "不一致", basis=BASIS_EXACT, method="max",
          source="论文 v2 表 7")
    L.add(id="RQ1x-53-PV3-largest", ver="v2", loc=loc2("§5.3 正文", "s53"), claim="PV3 下降最大", table=f"PV{d7.index(max(d7)) + 1}",
          cmp="声明 vs 表 7", verdict="一致" if d7.index(max(d7)) == 2 else "不一致", basis=BASIS_ITEM, method="argmax",
          source="论文 v2 表 7")

    # ---------- 10. Data construction and package ----------
    wa = {}
    with open(a.wa_probe) as f:
        for r in csv.DictReader(f, delimiter="\t"):
            wa[r["repo"]] = r
    tot = wa.pop("TOTAL")
    pairs, sa, sp = int(tot["pairs"]), int(tot["same_assertion_at_index"]), int(tot["same_prefix_at_index"])
    ub_cc, ub_wc = int(tot["unbound_ccwa"]), int(tot["unbound_wcwa"])
    n_cc, n_wc = int(tot["n_ccwa"]), int(tot["n_wcwa"])
    chk = [r for r in wa.values() if int(r["wcwa_prefix_in_wcca"]) >= 0]
    in_wcca = sum(int(r["wcwa_prefix_in_wcca"]) for r in chk)
    n_chk = sum(int(r["n_wcwa"]) for r in chk)
    L.add(id="DATA-WCWA-construction", ver="v2", loc=loc2("§3.2 定义“Wrong assertion”", "def_wa"),
          claim=Q["v2_def_wa"][:160] + "…",
          recomputed=(f"WC+WA 第 k 条断言 = CC+WA 第 k 条断言：{sa}/{pairs}；测试前缀相同：{sp}/{pairs} "
                      f"({100 * sp / pairs:.1f}%)；WC+WA 前缀可在同仓库 WC+CA 前缀中找到：{in_wcca}/{n_chk}（{len(chk)} 个仓库可查）"),
          cmp="声明 vs 复现包", verdict="不一致", basis=BASIS_ITEM,
          method="scripts/b_audit_wa_probe.py 逐条比较（stdlib csv，独立于 P4 的 wa_alignment_check.py）",
          source="input_datasets/inputs_<repo>_{correct_code_wrong_assertions,wrong_code_wrong_assertions,wrong_code_correct_assertions}.csv",
          note=(f"断言用到的 EvoSuite 式局部变量（如 string0）不在本条前缀中：WC+WA {ub_wc}/{n_wc}（{100 * ub_wc / n_wc:.1f}%） vs "
                f"CC+WA {ub_cc}/{n_cc}（{100 * ub_cc / n_cc:.1f}%）。即 WC+WA 多数是“WC+CA 的前缀 + 另一测试的错误断言”，"
                "不是“同一测试的另一个断言”；与 P4 结果（38,671/38,671；203）一致。论文 §3.4.3 未描述 WC+WA 的配对方式；"
                "表 1 WC+WA 列的高准确率可能部分来自这种可轻易拒绝的错配（推断，未验证）"))
    L.add(id="DATA-WA-from-RQ3", ver="v2", loc=loc2("§3.4.3", "s343_wa"), claim=Q["v2_343_wa"], cmp="声明 vs 复现包",
          verdict="不可重建", method="—", source="复现包", note="RQ3 生成的断言与执行结果不在包内，无法核对 WA 来源")
    rq1_repos = sorted({k[0] for k in counts if k[1] == "CC+CA" and k[0] not in ("gitbug_java",)})
    full4 = [r for r in rq1_repos if all((r, s) in counts and counts[(r, s)][0] > 0
                                         for s in ("CC+CA", "WC+CA", "CC+WA", "WC+WA"))]
    L.add(id="DATA-24-repos", ver="v2", loc=loc2("§3.4.3", "s343_wa"), claim="去掉 Async-http-client 后剩 24 个仓库", declared=24,
          recomputed=len(full4), diff=24 - len(full4), cmp="声明 vs 复现包", verdict="一致" if len(full4) == 24 else "不一致",
          basis=BASIS_COUNT,
          method="四种情形文件都有记录的仓库数", source="runs/2026-11-13/item_counts.tsv",
          note=f"包内 RQ1 仓库共 {len(rq1_repos)} 个；async_http_client 缺 WC+WA、WC+CA 为空")
    dirs = [d for d in os.listdir(a.gitbug) if os.path.isdir(os.path.join(a.gitbug, d))]
    projects = {d.rsplit("-", 1)[0] for d in dirs}
    L.add(id="DATA-gitbug-199-55", ver="v2", loc=loc2("§3.4.2", "s342"), claim="GitBug-Java：55 个仓库中的 199 个缺陷",
          declared="199 / 55", recomputed=f"{len(dirs)} / {len(projects)}", cmp="声明 vs 复现包",
          verdict="一致" if (len(dirs), len(projects)) == (199, 55) else "不一致", basis=BASIS_COUNT,
          method="gitbug_classes/ 下目录数；目录名去掉末尾 -<commit> 得项目", source="gitbug_classes.zip")
    L.add(id="DATA-temperature", ver="v2", loc=loc2("§3.5", "s35"), claim=Q["v2_35_temp"], cmp="声明 vs 复现包",
          verdict="不可重建", method="—", source="复现包",
          note="包内无运行配置或日志；v1 未写温度，而 GPT-3.5 的 RQ3/RQ4 数字与 v1 完全相同，无法确认这部分是否在 0.1 下运行")

    # ---------- 11. Leakage claims vs official cutoffs (external sources) ----------
    # FR-LEDGER finding 6: the §6.3 sentence concerns the GitBug-Java experiment (RQ2, Table 2); only the models run
    # there are compared (GPT-5-mini, Table 7, repeats RQ1 on the 24 repositories). A cutoff that does not support
    # "not seen" is not evidence of "seen": partly unsupported + partly unpublished = 不可重建, not 不一致.
    gb_models = [m for m in MODELS if m in v2["T2"]]
    gb_year = "2023"
    premise_q = "commits occurred in 2023" in Q["v2_342_gitbug"] and "as indicated" in Q["v2_342_gitbug"]
    assert premise_q, "LEAK: §3.4.2 quote no longer states 2023 commits / 'as indicated'"
    supp = [m for m in gb_models if CUTOFF[m][0][:4].isdigit() and CUTOFF[m][0] < f"{gb_year}-01-01"]
    unsupp = [m for m in gb_models if CUTOFF[m][0][:4].isdigit() and CUTOFF[m][0] >= f"{gb_year}-01-01"]
    unpub = [m for m in gb_models if not CUTOFF[m][0][:4].isdigit()]
    L.add(id="LEAK-342-GPT35", ver="v2", loc=loc2("§3.4.2", "s342"),
          claim="GitBug-Java（2023 年提交）没有被 GPT-3.5 Turbo 见过（论文用 “as indicated” 引出此句）",
          declared="2023 年数据晚于截止日期",
          recomputed=f"GPT-3.5-turbo 官方知识截止 {CUTOFF['GPT-3.5-turbo'][0]}", cmp="声明 vs 外部来源（官方截止日期）",
          verdict="一致" if "GPT-3.5-turbo" in supp else "不可重建", basis=BASIS_CUTOFF, method="截止日期早于 2023-01-01",
          source=CUTOFF["GPT-3.5-turbo"][1],
          note=("截止日期与声明相符；是否见过无法验证。论文未写快照名；官方页面列出的 gpt-3.5-turbo 快照（0125、1106）"
                "截止日期相同"))
    L.add(id="LEAK-63-all", ver="v2", loc=loc2("§6.3", "s63"), claim=Q["v2_63_leak"][:170] + "…",
          recomputed="; ".join(f"{m} {CUTOFF[m][0]}" for m in gb_models),
          cmp="声明 vs 外部来源（官方截止日期）", verdict="不可重建",
          method=("比较 GitBug-Java 时间（2023 年提交；arXiv 2402.02961 v1 2024-02-05）与在 GitBug-Java 上运行过的模型"
                  "（RQ2，表 2）的官方截止日期"),
          source="; ".join(CUTOFF[m][1] for m in gb_models if CUTOFF[m][0][:4].isdigit()),
          note=(f"只列在 GitBug-Java 上运行过的 {len(gb_models)} 个模型（RQ2，表 2）；GPT-5-mini（表 7）只在 24 个仓库上重复 RQ1，"
                "与本句无关，不列入。截止日期支持“未见过”：" + ("、".join(supp) or "无")
                + "；不支持：" + ("、".join(f"{m}（{CUTOFF[m][0]}，晚于 2023 年大部分时间）" for m in unsupp) or "无")
                + "；官方未公布：" + ("、".join(unpub) or "无")
                + "。即部分不受截止日期支持、部分无法核对；截止日期晚于数据也不证明见过，实际是否见过无法验证，"
                  "所以判“不可重建”，不判“不一致”"))

    # ---------- 12. Generation task, layer 1 (B-GEN rebuild of 3/24 repos; findings, not failures) ----------
    bgen = Path(a.bgen) if os.path.isabs(a.bgen) else ROOT / a.bgen
    gen_rows, gen_log = gen_module().build(str(bgen), a.mutants, loc2("§4.4 / 表 6（RQ4）所用 PiTest 计数（复现包 mutants_killed）", "T6"),
                                           quotes=Q, n_nonmodal=(len(ent), SEN["n_entries"]))
    for kw in gen_rows:
        L.add(**kw)
    log += gen_log

    # ---------- root causes of the 不一致 rows (FR-LEDGER finding 4d) ----------
    causes = L.assign_root_causes()
    for cid, ids in causes.items():
        log.append(f"root cause {cid}: {len(ids)} rows — {', '.join(ids)}")

    # ---------- write ----------
    os.makedirs(os.path.dirname(a.ledger) or ".", exist_ok=True)
    with open(a.ledger, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(L.rows)
    cnt = defaultdict(int)
    for r in L.rows:
        cnt[r["判定"]] += 1
    log.append(f"ledger rows: {len(L.rows)} — " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items())))
    log.append("GPT-3.5 best-per-repo means: LLM %.4f EvoSuite %.4f diff %.4f; mean-over-PV: %.4f %.4f" %
               (best_l, best_e, best_l - best_e, mean_l, mean_e))
    log.append("best-per-repo diff by model: " + ", ".join(f"{m} {v:+.4f}" for m, v in per_model_best.items()))
    Path(a.outdir, "derivations.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    print("\n".join(log))
    return 1 if mism else 0


if __name__ == "__main__":
    sys.exit(main())
