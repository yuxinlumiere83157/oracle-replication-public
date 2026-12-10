"""B3 layer 1: one-page summary of what the authors' Zenodo package lets us recompute, table by table.

Writes results/sanity_check.md (byte-identical on every rerun: no dates, no absolute home paths).
It does NOT duplicate the P9 ledger; it reads it and adds two things:
  1. an independent rerun of the only recomputable tables (v2 Table 6 and v1 Table V, RQ4 mutation
     scores) from mutants_killed/, under both rounding conventions, cross-checked against the ledger;
  2. a per-table verdict (能 / 部分 / 不可重建), the ledger verdict counts split into "recomputed from the
     package" vs "paper-internal consistency", and the exact command that regenerates each number.
The WC+WA construction finding is reported from the P9 probe output (wa_probe.tsv). The generation-task layer-1
rows (GEN-*, B-GEN rebuild of 3/24 repositories; scripts/b_audit_gen.py) get their own section (§5).
LEDGER-REV (FR-LEDGER review): the ledger has a fourth verdict 说明 (no author claim tested), a 判定依据 column (one
rounding rule for every row) and a 根因 column; §1 reports the 不一致 rows by root cause and paper version, and §2 adds
the paired-exclusion sensitivity of Table 6 for the package entries whose Generated total is not the repository's
usual one (b_audit.rq4_sensitivity; a sensitivity check, not a correction).

Usage (one command: `make sanity`):
  .venv/bin/python -I scripts/sanity_check.py --ledger replication/discrepancy_ledger.csv \
      --paper runs/2026-11-13/b_audit/paper_values.json \
      --mutants ~/data/oracle-replication/23347378-extracted/mutants_killed/mutants_killed \
      --wa-probe runs/2026-11-13/b_audit/wa_probe.tsv --out results/sanity_check.md
Exit 0 on success; 1 if the rerun disagrees with the ledger's recomputed values (the report is still
written, with the disagreement listed); 2 on missing inputs.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import re
import statistics as st
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_audit():
    spec = importlib.util.spec_from_file_location("b_audit", ROOT / "scripts" / "b_audit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = _load_audit()  # reuse P9 helpers: mutation_scores, ms, rr_stats, half_up, MODELS, PVS, MK_FILES
SIDES = ("LLM", "EvoSuite")
STATS = ("平均", "最大", "最小", "中位数")
STAT_IDS = ("avg", "max", "min", "med")

# Ledger rows -> paper table. First match wins; every committed ledger row must land in exactly one bucket
# (tests/test_sanity_check.py checks this, so a new ledger row without a bucket fails the test).
BUCKETS: list[tuple[str, str]] = [
    ("T6", r"^(T6-|V1-TV-|V1-best-|HL-2\.96-|RQ4-|DATA-RQ4-)"),
    ("T7", r"^RQ1x-"),
    ("T1", r"^RQ1-"),
    ("T2", r"^(RQ2-|HL-15\.40$)"),
    ("T4", r"^(RQ3-T4-|RQ3-text-general-both$|RQ3-text-cconly$|RQ3-text-codestral$|HL-13\.29$)"),
    ("T5", r"^(RQ3-T5-|RQ3-finding6-|RQ3-text-T5-PV$|CONC-97\.34$|T5-GPT35-v1$)"),
    ("T3", r"^(RQ3-ratio-|RQ3-text-PV3-best$|RQ3-T3-|FIG5-)"),
    ("DATA", r"^(DATA-|LEAK-|HL-v1-18\.18$)"),
    ("GEN", r"^GEN-"),  # generation task (RQ4 PiTest), layer-1 rebuild of 3/24 repos (B-GEN); report §5
]

AUDIT_CMD = "make audit"
SANITY_CMD = "make sanity"
PROBE_CMD = ".venv/bin/python -I scripts/rq4_table6_check.py $(EXTRACTED)/mutants_killed/mutants_killed"

# Static description of each table. Verdicts here are about recomputation FROM THE PACKAGE (layer 1);
# every number printed in the report comes from the inputs, not from this dict.
TABLES = [
    dict(key="T1", name="表 1（RQ1 分类准确率，4 模型 × 3 PV × 4 情形 + Overall）", v1="v1 表 I（仅 GPT-3.5）",
         paper_key="T1", status="不可重建",
         why="复现包只有输入记录；无模型回答、无答案解码表、无所用抽样编号"),
    dict(key="T2", name="表 2（RQ2 GitBug-Java 匿名化，4 模型 × 3 PV × 3 变体）", v1="v1 表 II（仅 GPT-3.5）",
         paper_key="T2", status="不可重建",
         why="包内只有三个输入文件（每个都多于 1000 条），无模型回答、无解码表、无所用 1000 条的编号"),
    dict(key="T3", name="表 3（RQ3 Acc@1 编译率 / 通过率）+ 图 5 图注条数", v1="无对应（v1 表 III 是生成条数）",
         paper_key="T3", status="不可重建（图 5 条数：部分）",
         why="无生成的断言、编译与运行结果，也无 24 个仓库的构建环境；图 5 理论条数可按规则从输入计数"),
    dict(key="T4", name="表 4（生成 vs 分类）", v1="无对应",
         paper_key="T4", status="不可重建（表内交叉核对可做）",
         why="生成列 = 表 3 通过率、分类列 = 表 1 Overall（表内可核对）；“仅正确代码”列需要分类原始回答"),
    dict(key="T5", name="表 5（RQ3 Acc@5：全部断言平均准确率 / ≥1 条通过）", v1="v1 表 IV（仅 GPT-3.5）",
         paper_key="T5", status="不可重建",
         why="无生成断言与执行结果"),
    dict(key="T6", name="表 6（RQ4 平均变异分数，LLM vs EvoSuite）", v1="v1 表 V（GPT-3.5，平均/最大/最小/中位数）",
         paper_key="T6", status="能",
         why="mutants_killed/ 含每仓库每模型的 PiTest Generated_/Killed_ 计数"),
    dict(key="T7", name="表 7（§5.3 GPT-5-mini，CC+CA / WC+CA）", v1="无对应（v2 新增）",
         paper_key="T7", status="不可重建",
         why="GPT-5-mini 的结果与设置（推理强度、温度）都不在包内"),
]


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tilde(p: str) -> str:
    home = os.path.expanduser("~")
    p = os.path.abspath(p)
    return "~" + p[len(home):] if p.startswith(home + os.sep) else p


def rel(p: str) -> str:
    try:
        return str(Path(p).resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return tilde(p)


def bucket_of(row_id: str) -> str | None:
    for key, pat in BUCKETS:
        if re.search(pat, row_id):
            return key
    return None


CMP_CLASSES = ("包内重算", "外部来源", "论文内核对")
VERDICT_ORDER = ("一致", "不一致", "不可重建", "说明")


def cmp_class(row: dict) -> str:
    """包内重算: against a value recomputed from the package (layer 1 proper); 外部来源: against an external source
    (vendor cutoff pages); 论文内核对: text and tables of the paper against each other."""
    c = row["比较对象"]
    if "外部来源" in c:
        return "外部来源"
    return "包内重算" if ("重算" in c or "复现包" in c) else "论文内核对"


def is_recompute(row: dict) -> bool:
    """A ledger row that compares against a value recomputed from the package (layer 1 proper)."""
    return cmp_class(row) == "包内重算"


def paper_cells(paper: dict, key: str) -> int:
    v2 = paper["v2"]
    if key == "T5":
        return sum(len(x) for x in v2["T5_all"].values()) + sum(len(x) for x in v2["T5_acc5"].values())
    obj = v2[key]

    def count(o) -> int:
        if isinstance(o, dict):
            return sum(count(x) for x in o.values())
        if isinstance(o, list):
            return sum(count(x) for x in o)
        return 1
    return count(obj)


def mutants_digest(root: str) -> tuple[int, str]:
    """sha256 over (relative path, file sha256) of every model CSV the recomputation reads."""
    h = hashlib.sha256()
    n = 0
    names = set(A.MK_FILES)
    for dirpath, _dirs, files in sorted(os.walk(root)):
        for fn in sorted(files):
            if fn in names:
                p = Path(dirpath, fn)
                h.update(f"{p.relative_to(root)}\t{sha256_file(p)}\n".encode())
                n += 1
    return n, h.hexdigest()


def recompute_rq4(msd: dict, paper: dict) -> dict:
    """Both rounding conventions for v2 Table 6 and v1 Table V.

    A: mean (or max/min/median) of the unrounded per-repository MS, then rounded to 2 dp.
    B: each per-repository MS rounded half-up to 2 dp first, statistic in exact Decimal, then half-up.
    Also the paired-exclusion sensitivity of Table 6 (b_audit.rq4_sensitivity): pe = convention-A mean over the
    repositories where both sides of the (model, PV) cell have the repository's modal Generated total.
    """
    sen = A.rq4_sensitivity(msd)
    t6 = []
    for m in A.MODELS:
        reps = msd[m]
        for i, pv in enumerate(A.PVS):
            cell = sen["cells"][(m, i)]
            for j, side in enumerate(SIDES):
                vals = [A.ms(reps[r][(side, pv)]) for r in sorted(reps)]
                mean = st.mean(vals)
                b = A.half_up(A.rr_stats(vals)[0])
                t6.append(dict(model=m, pv=f"PV{i + 1}", side=side, paper=f"{paper['v2']['T6'][m][i][j]:.2f}",
                               a_raw=mean, a=f"{mean:.2f}", b=b, n=len(vals), pe=cell[side + "_pe"], pe_n=cell["n"],
                               ledger_id=f"T6-{m}-PV{i + 1}-{side}"))
    v1 = []
    g = msd["GPT-3.5-turbo"]
    for i, pv in enumerate(A.PVS):
        for side in SIDES:
            vals = [A.ms(g[r][(side, pv)]) for r in sorted(g)]
            exact = [st.mean(vals), max(vals), min(vals), st.median(vals)]
            rr = A.rr_stats(vals)
            for s in range(4):
                v1.append(dict(pv=f"PV{i + 1}", side=side, stat=STATS[s],
                               paper=f"{paper['v1']['TV'][str(i + 1)][side][s]:.2f}", a_raw=exact[s],
                               a=f"{exact[s]:.2f}", b=A.half_up(rr[s]), n=len(vals),
                               ledger_id=f"V1-TV-PV{i + 1}-{side}-{STAT_IDS[s]}"))
    return {"t6": t6, "v1": v1, "sen": sen}


def diff2(paper: str, ours: str) -> str:
    d = Decimal(paper) - Decimal(ours)
    return "0.00" if d == 0 else f"{d:+.2f}"


def ledger_crosscheck(cells: list[dict], ledger: dict[str, dict], sen: dict | None = None) -> list[str]:
    bad = []
    if sen is not None:
        row = ledger.get("DATA-RQ4-denominators")
        want = f"{len(sen['entries'])}/{sen['n_entries']}"
        if row is None:
            bad.append("DATA-RQ4-denominators: 账本无此行")
        elif row["差值"] != want:
            bad.append(f"DATA-RQ4-denominators: 账本 {row['差值']} ≠ 本次 {want}")
    for c in cells:
        row = ledger.get(c["ledger_id"])
        if row is None:
            bad.append(f"{c['ledger_id']}: 账本无此行")
        elif row["重算值"] != c["a"]:
            bad.append(f"{c['ledger_id']}: 账本 {row['重算值']} ≠ 本次 {c['a']}")
    return bad


def md_table(header: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(" --- " for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def build_report(ledger_rows: list[dict], paper: dict, rq4: dict, wa: dict[str, dict], meta: dict) -> str:
    ledger = {r["编号"]: r for r in ledger_rows}
    by_bucket: dict[str, list[dict]] = {}
    for r in ledger_rows:
        by_bucket.setdefault(bucket_of(r["编号"]) or "UNASSIGNED", []).append(r)
    t6, v1 = rq4["t6"], rq4["v1"]
    sen = rq4["sen"]
    n_t6a = sum(c["a"] == c["paper"] for c in t6)
    n_t6b = sum(c["b"] == c["paper"] for c in t6)
    n_v1a = sum(c["a"] == c["paper"] for c in v1)
    n_v1b = sum(c["b"] == c["paper"] for c in v1)
    max_t6a = max(abs(Decimal(c["paper"]) - Decimal(c["a"])) for c in t6)
    max_t6b = max(abs(Decimal(c["paper"]) - Decimal(c["b"])) for c in t6)
    xbad = meta["crosscheck"]
    unexpl_cells = [c for c in t6 if c["a"] != c["paper"] and c["b"] != c["paper"]]
    unexpl = [f"v2 表 6 {c['model']} {c['pv']} {c['side']}（论文 {c['paper']}，口径 A {c['a']} / B {c['b']}）"
              for c in unexpl_cells]
    unexpl += [f"v1 表 V {c['pv']} {c['side']} {c['stat']}（论文 {c['paper']}，口径 A {c['a']} / B {c['b']}）"
               for c in v1 if c["a"] != c["paper"] and c["b"] != c["paper"]]
    tot = Counter(r["判定"] for r in ledger_rows)
    bad_rows = [r for r in ledger_rows if r["判定"] == "不一致"]
    causes: dict[str, list[dict]] = {}
    for r in bad_rows:
        causes.setdefault(r["根因"], []).append(r)
    v1_causes = [k for k, rs in causes.items() if all(r["论文版本"] == "v1" for r in rs)]
    n_v1_rows = sum(len(causes[k]) for k in v1_causes)

    def counts(rows: list[dict], cls: str) -> str:
        sel = [r for r in rows if cmp_class(r) == cls]
        if not sel:
            return "—"
        c = Counter(r["判定"] for r in sel)
        return " / ".join(f"{k} {c[k]}" for k in VERDICT_ORDER if c[k])

    L: list[str] = []
    L += ["# 第一层复算汇总（sanity check）：论文原表能否用作者复现包重算", "",
          "状态：**已验证**（本文件由 `make sanity` 生成，`scripts/sanity_check.py`；重跑逐字节相同，勿手改）。",
          "论文：Konstantinou, Degiovanni & Papadakis, arXiv 2410.21136 v2（v1 只在有对应表时列出）。"
          "复现包：Zenodo 记录 23347378（只读）。本文件只把原文数字和**第一层复算**比；新模型的数字一律不在此处与原文比较。", "",
          "输入（sha256）：", ""]
    L += [f"- 差异账本 `{meta['ledger']}`：`{meta['ledger_sha']}`（{len(ledger_rows)} 行：一致 {tot['一致']}、"
          f"不一致 {tot['不一致']}、不可重建 {tot['不可重建']}、说明 {tot['说明']}；不一致的 {tot['不一致']} 行归为 "
          f"{len(causes)} 个根因，其中仅 v1（已被 v2 取代）{len(v1_causes)} 个根因 / {n_v1_rows} 行；由 P9 `{AUDIT_CMD}` 生成）",
          f"- 论文数字 `{meta['paper']}`：`{meta['paper_sha']}`（由 `scripts/b_audit_paper.py` 从论文 HTML 解析，非手抄）",
          f"- RQ4 计数 `{meta['mutants']}`：{meta['mutants_n']} 个模型 CSV，合并摘要 `{meta['mutants_sha']}`",
          f"- WA 构造探针 `{meta['wa']}`：`{meta['wa_sha']}`（由 P9 `make audit-probe` 生成）", ""]

    # ---------- 1. overview ----------
    L += ["## 1. 逐表总览", "",
          "“能否重算”只看能否**从复现包**重算该表的数字。账本按比较对象分三类计数：**包内重算**＝比较对象是从复现包重算出的值；"
          "**论文内核对**＝正文/表格之间互相核对（不需要数据，也不构成复现）；**外部来源**＝与论文和复现包以外的公开页面比较"
          "（模型截止日期）。判定有四种：一致 / 不一致 / 不可重建 / **说明**（记录下来的现象，不检验作者的任何说法，例如包内未用的"
          "文件、非论文口径的汇总、v1→v2 的修订、复现包计数的性质；不计入一致或不一致）。账本行按编号前缀归到各表，"
          "归类规则见 `scripts/sanity_check.py` 的 `BUCKETS`。", ""]
    rows = []
    for t in TABLES:
        br = by_bucket.get(t["key"], [])
        if t["key"] == "T6":
            res = (f"v2 表 6：口径 A {n_t6a}/24、口径 B {n_t6b}/24 两位小数相同；"
                   f"v1 表 V：口径 A {n_v1a}/24、口径 B {n_v1b}/24")
            cmd = f"`{SANITY_CMD}`（本文件 §2）；`{AUDIT_CMD}`（账本 T6-*、V1-TV-*）；`{PROBE_CMD}`"
        else:
            res = f"无重算值（论文 {paper_cells(paper, t['paper_key'])} 格）"
            cmd = f"`{AUDIT_CMD}`（账本中该表的论文内核对行）"
            if t["key"] == "T3":
                f5 = ledger.get("FIG5-21115")
                if f5:
                    res += f"；图 5 测试条数：论文 {f5['声明值']}，按推断规则计得 {f5['重算值']}（差 {f5['差值']}）"
                cmd += "；图 5 条数来自 `runs/2026-11-13/item_counts.tsv`（`.venv/bin/python -I scripts/count_items.py $(DATA)`）"
        rows.append([t["name"], t["v1"], f"**{t['status']}**", res, counts(br, "包内重算"), counts(br, "论文内核对"), cmd])
    L += md_table(["论文表", "v1 对应", "能否从复现包重算", "我们的值 vs 论文", "账本：包内重算", "账本：论文内核对",
                   "重建命令"], rows)
    other = by_bucket.get("DATA", [])
    L += ["", f"另有 {len(other)} 行账本记录不属于某张表（数据构造、污染截止日期、v1 引言 18.18%）："
          f"包内重算 {counts(other, '包内重算')}；外部来源 {counts(other, '外部来源')}；论文内核对 {counts(other, '论文内核对')}。", ""]
    gen = by_bucket.get("GEN", [])
    if gen:
        L += [f"生成任务第一层重建（B-GEN，账本 `GEN-*`）{len(gen)} 行：包内重算 {counts(gen, '包内重算')}"
              + (f"；论文内核对 {counts(gen, '论文内核对')}" if any(cmp_class(r) == "论文内核对" for r in gen) else "")
              + "（见 §5）。", ""]
    if "UNASSIGNED" in by_bucket:
        L += ["**未归类账本行**：" + "、".join(r["编号"] for r in by_bucket["UNASSIGNED"]), ""]

    # verdict rule (FR-LEDGER finding 4b/c/e): one rule, the basis of every row in 判定依据
    basis = Counter((r["判定依据"], r["判定"]) for r in ledger_rows if r["判定"] in ("一致", "不一致"))
    bnames = sorted({b for b, _ in basis}, key=lambda b: (-sum(basis[(b, v)] for v in ("一致", "不一致")), b))
    # REPORT12-REV (FR2-LEDGER note (a), FR-REPORT12 finding 6): the tolerance is an upper bound of the propagated
    # rounding error, not equal to it (exact for a difference of two 2-dp values; looser for the Table 3 ratios).
    L += ["**判定规则（统一）**：数字按论文精度（两位小数）比较；只有当比较值是对论文中已舍入的数做算术得到时才用容差，这种算术"
          "能带来的舍入误差不超过容差（容差取上界：两个两位小数之差 ±0.01；表 3 两个百分数之比 ±0.015），凡属此类的行一律适用；从复现包"
          "重算、且中间值（每仓库 MS）未发表的，不用容差，而是两种舍入口径都精确计算，只在口径 B 下相同的判“一致”并标"
          "“口径 B”（口径 B 是推断：它重现 v1 表 V 全部统计量）；口径或规则由我们推断的行（论文未写）两种判定都可能给出，"
          "一律标“推断口径”；逐项核对的定性句子，论文自己写明的例外不计。每行的依据在账本“判定依据”列。", ""]
    L += md_table(["判定依据", "一致", "不一致"], [[b, str(basis[(b, "一致")]), str(basis[(b, "不一致")])] for b in bnames])
    special = [r for r in ledger_rows if r["判定依据"].startswith(("容差 ±0.015", "口径 B", "推断口径"))
               or (r["判定依据"].startswith("容差") and r["声明值"] and r["表格值"] and r["声明值"] != r["表格值"]
                   and r["判定"] == "一致")]
    if special:
        L += ["", "其中判定依赖容差、口径 B 或推断口径的行：" + "；".join(
            f"`{r['编号']}`（{r['判定依据']}：声明/表格 {r['声明值'] or r['表格值']}，"
            f"{'推算' if r['表格值'] and r['声明值'] else '重算'} {r['重算值'] or r['表格值']}，判定 {r['判定']}）"
            for r in special) + "。若一律改按两位小数精确比较，其中声明值与比较值不同的行会变为“不一致”。"]
    L += ["", f"**不一致按根因**（一个沿用的段落或一个包内性质算一个根因；账本“根因”列）：{tot['不一致']} 行，"
          f"{len(causes)} 个根因；v2 {len(causes) - len(v1_causes)} 个根因 / {tot['不一致'] - n_v1_rows} 行，"
          f"仅 v1（v1 已被 v2 取代）{len(v1_causes)} 个根因 / {n_v1_rows} 行。", ""]
    L += md_table(["根因", "论文版本", "行数", "比较对象类", "账本行"],
                  [[k, "、".join(sorted({r["论文版本"] for r in rs})), str(len(rs)),
                    "、".join(sorted({cmp_class(r) for r in rs})), "、".join(f"`{r['编号']}`" for r in rs)]
                   for k, rs in sorted(causes.items())])
    sm = [r for r in ledger_rows if r["判定"] == "说明"]
    if sm:
        L += ["", "“说明”行（不检验作者的说法，不计入一致或不一致）：" + "、".join(f"`{r['编号']}`" for r in sm) + "。"]
    L += ["", "“不可重建”的具体原因（摘自账本备注）：", ""]
    for t in TABLES:
        if t["status"].startswith("不可重建"):
            L.append(f"- {t['key']}：{t['why']}。")
    L += ["- v1 表 I / II / IV（GPT-3.5 的 RQ1 / RQ2 / Acc@5）：同 v2 表 1 / 2 / 5，不可重建。"
          "v2 表 5、表 6 的 GPT-3.5 数字与 v1 表 IV、表 V 完全相同（账本 T5-GPT35-v1、T6-GPT35-v1，说明）；"
          "v2 表 1、表 2 的 GPT-3.5 数字与 v1 不同（账本 RQ1-GPT35-v1-v2，说明；§4.2 正文仍引 v1 数字见 RQ2-text-*）。"]
    v1t3 = paper["v1"].get("TIII", {})
    f5 = ledger.get("FIG5-21115")
    if v1t3 and f5:
        mx = max(v[1] for v in v1t3.values())
        mxa = max(v[0] for v in v1t3.values())
        L.append(f"- v1 表 III（GPT-3.5 生成的断言/测试条数）：不可重建（生成结果不在包内）。只能做上界检查："
                 f"最多 {mx:,} 个测试、{mxa:,} 条断言，不超过按规则计得的 {int(f5['重算值']):,} 个测试 × 5 = "
                 f"{5 * int(f5['重算值']):,} 条断言（合理性检查，不是复现）。")
    L.append("")

    # ---------- 2. RQ4 ----------
    cells = sen["cells"]
    aff = [k for k, c in cells.items() if c["affected"]]
    L += ["## 2. RQ4 表 6 复算（两种舍入口径）", "",
          "数据：`mutants_killed/<repo>/<repo>/{GPT-3.5-turbo,gpt4omini_acc5,codestral_acc5,deepseek_chat_acc5}.csv`。"
          "每个仓库 MS = ΣKilled / ΣGenerated（所有 PiTest 算子，按 LLM / EvoSuite 与 PV 分列），再对仓库取算术平均"
          f"（每格 {t6[0]['n']} 个仓库）。", "",
          "- **口径 A**（严格）：对未舍入的每仓库 MS 取平均，最后舍入到两位。",
          "- **口径 B**（先舍入）：每仓库 MS 先四舍五入到两位，再平均（精确十进制），最后四舍五入到两位。",
          "- **配对排除**（敏感性检查，不是更正）：某（模型, PV）格中任一侧的条目 Generated 总数不同于该仓库的众数时"
          "（见下文“复现包计数的性质”），两侧都去掉该仓库，再按口径 A 平均；括号内为剩下的仓库数。",
          "", f"结果：口径 A {n_t6a}/24 格与论文两位小数相同（最大绝对差 {max_t6a}）；"
          f"口径 B {n_t6b}/24 格相同（最大绝对差 {max_t6b}）。", ""]
    rows = []
    for c in t6:
        rows.append([c["model"], c["pv"], c["side"], c["paper"], f"{c['a_raw']:.4f}", c["a"], diff2(c["paper"], c["a"]),
                     "一致" if c["a"] == c["paper"] else "**不一致**", c["b"], diff2(c["paper"], c["b"]),
                     "一致" if c["b"] == c["paper"] else "**不一致**",
                     f"{c['pe']:.2f}（{c['pe_n']}）" if c["pe_n"] < c["n"] else "—"])
    L += md_table(["模型", "PV", "侧", "论文", "重算（未舍入）", "口径 A", "差 A（论文−我们）", "A 判定", "口径 B",
                   "差 B", "B 判定", "配对排除（n）"], rows)
    L += ["", "PV1 = MUT + TP；PV2 = Docstring + MUT + TP；PV3 = CUT + Docstring + MUT + TP。“—”＝该格两侧都没有非众数条目，"
          "配对排除不改变它。", ""]
    # package property (FR-LEDGER finding 1)
    ent = sen["entries"]
    reps = sorted({e["repo"] for e in ent})
    L += [f"**复现包计数的性质**（账本 `DATA-RQ4-denominators`，判定“说明”）：{sen['n_entries']} 个条目（模型 × 仓库 × 侧 × PV）中 "
          f"{len(ent)} 个的 Generated 总数不同于该仓库 24 个条目的众数，分布在 {len(reps)} 个仓库。这是包内现象，原因未知，"
          "论文未说明；这里不把它当作作者的错误，配对排除只用来看表 6 的比较对这些条目有多敏感。", ""]
    L += md_table(["仓库", "模型", "侧", "PV", "Generated", "众数", "倍数", "MS (%)"],
                  [[e["repo"], e["model"], e["side"], A.PV_SHORT[e["pv"]], f"{e['generated']:.0f}", f"{e['modal']:.0f}",
                    f"×{e['ratio']:.3f}", f"{e['ms']:.2f}"] for e in ent])
    shifts = {k: (cells[k]["LLM"] - cells[k]["EvoSuite"], cells[k]["LLM_pe"] - cells[k]["EvoSuite_pe"]) for k in aff}
    low = [k for k, c in cells.items() if not c["LLM_pe"] > c["EvoSuite_pe"]]
    shift_max = max((abs(d1 - d0) for d0, d1 in shifts.values()), default=0.0)
    if not aff:
        L += ["", "（没有非众数条目：配对排除不改变任何格。）", ""]
    else:
        L += ["", f"配对排除对 LLM − EvoSuite 差值的影响（{len(aff)}/12 格受影响；"
            + "、".join(sorted({m for m in A.MODELS if not any(cells[(m, i)]["affected"] for i in range(3))}))
            + " 无此类条目）：", ""]
        L += md_table(["模型", "PV", "论文口径（LLM / EvoSuite，差）", "配对排除（n：LLM / EvoSuite，差）", "差值变化"],
                      [[m, A.PV_SHORT[i], f"{cells[(m, i)]['LLM']:.2f} / {cells[(m, i)]['EvoSuite']:.2f}（{d0:+.2f}）",
                        f"n={cells[(m, i)]['n']}：{cells[(m, i)]['LLM_pe']:.2f} / {cells[(m, i)]['EvoSuite_pe']:.2f}（{d1:+.2f}）",
                        f"{d1 - d0:+.2f}"] for (m, i), (d0, d1) in shifts.items()])
        L += ["", f"差值变化最多 {shift_max:.2f} 个点，与差值本身同一量级；"
              "LLM ≤ EvoSuite 的格在配对排除后为 " + ("、".join(f"{m} {A.PV_SHORT[i]}" for m, i in low) or "无")
              + "（论文所述的唯一例外是 GPT-4o-mini PV1）。", ""]
    L += [f"v1 表 V（GPT-3.5，24 个统计量：平均/最大/最小/中位数）：口径 A {n_v1a}/24、口径 B {n_v1b}/24。"
          "口径 A 下不相同的格：", ""]
    rows = [[c["pv"], c["side"], c["stat"], c["paper"], f"{c['a_raw']:.4f}", c["a"], c["b"]]
            for c in v1 if c["a"] != c["paper"] or c["b"] != c["paper"]]
    L += md_table(["PV", "侧", "统计量", "论文", "重算（未舍入）", "口径 A", "口径 B"], rows) if rows else ["（无）"]
    L += ["", "账本一致性：本次重跑的口径 A 值与账本“重算值”列逐格比较（v2 表 6 的 T6-* 24 行 + v1 表 V 的 V1-TV-* 24 行），"
          "非众数条目数与账本 `DATA-RQ4-denominators` 比较："
          + ("全部相同。" if not xbad else f"**{len(xbad)} 处不同**：" + "；".join(xbad)), ""]
    notes = [("DATA-RQ4-denominators", "复现包计数的性质"),
             ("T6-DeepSeek-altfile", "包内另有 `deepseek_acc5.csv`"),
             ("RQ4-text-exception-table", "§4.4 “only one exception”，论文口径"),
             ("RQ4-text-exception-pooled", "合并口径（ΣKilled/ΣGenerated 跨仓库合并，非论文口径）"),
             ("HL-2.96-vs-T6", "引言“最多高 2.96%”对表 6"),
             ("HL-2.96-vs-recompute", "引言 2.96% 对重算"),
             ("V1-best-LLM-meanPV", "v1 §IV-D “best” 19.10 / 17.32")]
    L += ["相关账本行（P9 已核实，此处只引用；`DATA-RQ4-denominators` 的逐条目值见上表）：", ""]
    for rid, label in notes:
        r = ledger.get(rid)
        if r:
            val = r["差值"] if rid == "DATA-RQ4-denominators" else (r["重算值"] or r["表格值"])
            dif = "" if rid == "DATA-RQ4-denominators" or not r["差值"] else f"，差 {r['差值']}"
            L.append(f"- `{rid}`（{label}）：{r['判定']}；{r['比较对象']}；值 {val}" + dif
                     + (f"。{r['备注']}" if r["备注"] else "。"))
    L.append("")

    # ---------- 3. WC+WA ----------
    L += ["## 3. 数据效度说明：WC+WA 的构造", ""]
    tw = wa.get("TOTAL")
    wr = ledger.get("DATA-WCWA-construction")
    if tw and wr:
        n_c, n_w = int(tw["n_ccwa"]), int(tw["n_wcwa"])
        pairs, same_a, same_p = int(tw["pairs"]), int(tw["same_assertion_at_index"]), int(tw["same_prefix_at_index"])
        ub_c, ub_w = int(tw["unbound_ccwa"]), int(tw["unbound_wcwa"])
        chk = [r for k, r in wa.items() if k != "TOTAL" and int(r["wcwa_prefix_in_wcca"]) >= 0]
        found = sum(int(r["wcwa_prefix_in_wcca"]) for r in chk)
        npairs_chk = sum(int(r["pairs"]) for r in chk)
        L += [f"论文 §3.2 把“错误断言”定义为同一测试的另一个断言（账本 `DATA-WCWA-construction`，判定 **{wr['判定']}**）。"
              f"P9 探针（`make audit-probe`，{len(wa) - 1} 个仓库）在复现包中看到：", "",
              f"- WC+WA 第 k 条断言与 CC+WA 第 k 条断言相同：{same_a:,}/{pairs:,}；而测试前缀相同的只有 "
              f"{same_p:,}/{pairs:,}（{100 * same_p / pairs:.1f}%）。",
              f"- 可查的 {len(chk)} 个仓库中，WC+WA 的前缀能在同仓库 WC+CA 前缀中找到：{found:,}/{npairs_chk:,}。",
              f"- 断言引用了前缀中不存在的 EvoSuite 局部变量：WC+WA {ub_w:,}/{n_w:,}（{100 * ub_w / n_w:.1f}%），"
              f"CC+WA {ub_c:,}/{n_c:,}（{100 * ub_c / n_c:.1f}%）。", "",
              "含义：WC+WA 多数是“WC+CA 的前缀 + 另一个测试的错误断言”，模型**有可能**只凭变量名不匹配就判“错”"
              "（模型是否真的利用这一线索，第一层没有检验）。"
              "这不改变第一层结论（表 1 本来就不可重建），但表 1 WC+WA 列（如 DeepSeek V3 三个 PV 为 "
              + " / ".join(f"{row[3]:.2f}" for row in paper["v2"]["T1"]["DeepSeek V3"]) + "%）的高准确率"
              "可能部分来自这种错配——影响大小第一层无法量化（推断，未验证）。第三层运行按 docs/deviations.md D10 把 WC+WA 单列报告。", ""]
    else:
        L += ["（缺少 WA 探针 TOTAL 行或账本 DATA-WCWA-construction 行，未生成此节。）", ""]

    # ---------- 4. claims ----------
    gen = by_bucket.get("GEN", [])
    gen_mut = [r for r in gen if r["编号"].startswith("GEN-RQ4-mutants-")]
    n_gen_ok = sum(r["判定"] == "一致" for r in gen_mut)
    gen_commit = [r for r in gen if r["编号"].startswith("GEN-RQ4-commit-")]
    if gen_mut:
        pit_scope = (f"PiTest 计数本身是否正确——我们只在 {len(gen_mut)}/24 个仓库重建了构建并重跑 PiTest（§5）：变异体数"
                     f"逐算子相同 {n_gen_ok}/{len(gen_mut)}（众数格），EvoSuite 侧检出数因各模型测试子集未发表只能与范围比较；"
                     + (f"另有 {len(gen_commit)} 个 git-only 仓库只用占位测试核对了变异体数（逐算子相同 "
                        f"{sum(r['判定'] == '一致' for r in gen_commit)}/{len(gen_commit)}，用来识别源码提交），没有跑 EvoSuite 侧；"
                        if gen_commit else "")
                     + "LLM 断言没有重新生成。所以表 6 的复算只证明“从计数到表格”这一步，不证明 Killed 计数；")
    else:
        pit_scope = ("PiTest 计数本身是否正确——我们没有重新生成 LLM 断言、没有重跑 PiTest，也没有 24 个仓库的构建环境，"
                     "所以表 6 的复算只证明“从计数到表格”这一步，不证明计数；")
    unexpl_own = []
    for c in unexpl_cells:
        m, i = c["model"], int(c["pv"][2:]) - 1
        own = cells[(m, i)][c["side"] + "_own"]
        if own:
            unexpl_own.append(f"{m} {c['pv']} {c['side']} 的平均含 {len(own)} 个非众数仓库（"
                              + "、".join(e["repo"] for e in own) + "）")
    L += ["## 4. 第一层能说明什么、不能说明什么", "",
          f"**能说明**：RQ4 的汇总是可重复的——用作者发布的每仓库 PiTest 计数（包括下文 (5) 的非众数条目）和论文写的聚合方式"
          f"（每仓库 MS 再取平均），v2 表 6 的 24 格在两位小数上重现 {n_t6a}/24（先舍入口径 {n_t6b}/24，其余差 ≤ {max_t6b}），"
          f"v1 表 V 的 24 个统计量重现 {n_v1a}/24（先舍入口径 {n_v1b}/24）。所有差异都只在末位（0.01）；"
          + (f"其中 {len(unexpl)} 格在两种口径下都差 0.01（{'、'.join(unexpl)}），舍入口径解释不了，来源未查明。"
             if unexpl else "都可由“每仓库先舍入”解释。")
          + "这只说明表格数字由发布的计数得出，不说明两侧的比较建立在同一变异体总体上（见 (5)）。"
          "复现包的若干事实（24 个仓库、GitBug-Java 199 个缺陷 / 55 个项目）以及正文与表格之间的算术一致性也已逐条核对"
          "（见账本）；图 5 理论测试条数按推断规则计得的值与论文差 10，原因未查明。", "",
          "**不能说明**：(1) " + pit_scope + "(2) RQ1–RQ3 和表 7 的任何准确率——包内没有模型回答、"
          "解码表、抽样编号或生成结果，这些表在第一层是“不可重建”，论文内核对一致也不等于复现；"
          "(3) 模型本身的表现——原模型（DeepSeek V3 等的具体版本）不可访问（replication/layer2.md），新模型的结果只属于第三层，"
          "不能当作对原文数字的复现；(4) WC+WA 错配对表 1 的影响大小；"
          f"(5) 表 6 每格的两侧是否在同一变异体总体上比较——{len(ent)}/{sen['n_entries']} 个条目的 Generated 总数不同于其仓库众数"
          f"（{len(reps)} 个仓库，`DATA-RQ4-denominators`，原因未知、论文未说明）；两侧成对去掉这些仓库后（敏感性检查，不是更正）"
          f"{len(aff)}/12 个差值改变，最多 {shift_max:.2f} 个点，与差值本身同一量级，LLM ≤ EvoSuite 的格仍为 "
          + ("、".join(f"{m} {A.PV_SHORT[i]}" for m, i in low) or "无") + "。"
          + ("舍入口径解释不了的格中，" + "；".join(unexpl_own) + "，两者是否相关未检验。" if unexpl_own else ""), ""]

    # ---------- 5. generation task, layer 1 (B-GEN) ----------
    if gen:
        L += [f"## 5. 生成任务（RQ3/RQ4）：第一层重建（B-GEN，{len(gen_mut)}/24 个仓库）", "",
              "范围：复现包 v0.1 完整覆盖分类任务；生成任务只报告第一层可复现性结果（owner 决定 2026-11-14，"
              "本月不做 24 个仓库的完整生成运行）。B-GEN 在 JDK 8 容器里用 Apache 源码发布包和 PIT 1.17.4 重建了 "
              f"{len(gen_mut)} 个仓库，用复现包输入 CSV 里的 EvoSuite 测试跑 PiTest，与 `mutants_killed/` 的计数比较"
              "（`docs/generation_feasibility.md`，证据 `runs/2026-11-14/bgen/`）。账本行由 `make audit`"
              "（`scripts/b_audit_gen.py`）从这些证据生成，写成发现而非失败。"
              + ("B-GEN-NEXT（不调模型）在同样的镜像里加做了三项检查：按 EvoSuite 1.0.6 模板重建 scaffolding、在同一测试集上扫描"
                 "Java 8 发布线的 PIT 版本、用 cut 文本和变异体数识别 git-only 仓库的提交。"
                 if any(r["编号"].startswith(("GEN-RQ4-pitversion-", "GEN-RQ4-commit-")) for r in gen) else "")
              + (f"git-only 仓库的提交识别（B-GEN-NEXT 与 B-GEN-NEXT2）共 {len(gen_commit)} 个："
                 + "、".join(r["声明内容"].split("：", 1)[0] for r in gen_commit) + "。" if len(gen_commit) > 1 else ""), ""]
        rows = []
        for r in gen:
            rows.append([f"`{r['编号']}`", r["声明内容"].split("：", 1)[0], r["判定"], r["声明值"], r["重算值"], r["差值"]])
        L += md_table(["账本行", "仓库", "判定", "复现包", "我们（B-GEN）", "差"], rows)
        pitv = [r for r in gen if r["编号"].startswith("GEN-RQ4-pitversion-")]
        tested = [r for r in gen if "假设检验" in r["备注"]]
        commit = [r for r in gen if r["编号"].startswith("GEN-RQ4-commit-") and r["判定"] == "一致"]
        L += ["", f"- **变异体数**：{n_gen_ok}/{len(gen_mut)} 个仓库逐算子与复现包相同（判定“一致”）。"
              f"在这 {n_gen_ok} 个仓库" + ("（及 git-only 仓库 " + "、".join(r["声明内容"].split("：", 1)[0] for r in commit) + "）"
                                       if commit else "") + "的众数格上，变异范围（全部主类）和算子组"
              "（DEFAULTS）与包相符；复现包中 Generated 不同于众数的条目（`DATA-RQ4-denominators`）不在此列，不能推广到整个包。"
              + ("作者的 PIT 版本：" + "；".join(f"{r['声明内容'].split('：', 1)[0]} 上按逐算子变异体数与 {r['重算值']}一致"
                                              f"（`{r['编号']}`；前提是作者的字节码与我们 JDK 8 镜像编译的相同）" for r in pitv)
                 + "。" if pitv else "作者的 PIT 版本仍未知。"),
              "- **EvoSuite 侧检出数**：判定为“不可重建”——每个模型的 EvoSuite 侧是该模型自己的测试子集（论文 §4.4 与表 6 "
              "图注写明了这一设计），子集成员未发表，所以只能与 4 个模型 × 3 个 PV 的范围比较，不能逐格复现。"
              "各仓库的位置（在范围内 / 低于最小值 / 被两种行选择夹住）"
              + ("、dbutils 差距原因的假设（hypothesis）及其检验结果见下条和账本备注。" if tested else
                 "、dbutils 差距的假设性原因（hypothesis，未验证）见账本备注。")]
        for r in gen:
            note = r["备注"]
            i = note.find("假设检验")
            if i < 0:
                i = note.find("最可能原因")
            j = note.find("依据：", i)
            if i >= 0 and j > i:
                L.append(f"- **{r['声明内容'].split('：', 1)[0]} 的差距**：{note[i:j].rstrip('。')}"
                         f"（依据见账本 `{r['编号']}` 备注）。")
        for r in gen:
            if r["编号"].startswith("GEN-RQ4-commit-"):
                L.append(f"- **{r['声明内容'].split('：', 1)[0]} 的版本**（复现包未给）：{r['重算值']}，判定“{r['判定']}”"
                         f"（`{r['编号']}`；只识别提交，段内不再细分，EvoSuite 侧未跑）。")
        L += [
              f"- **不覆盖**：LLM 侧（包内无生成的断言）、表 3–5（无编译与运行结果）、其余 {24 - len(gen_mut)} 个仓库的 EvoSuite 侧。", ""]
    return "\n".join(L).rstrip("\n") + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--paper", required=True)
    ap.add_argument("--mutants", required=True)
    ap.add_argument("--wa-probe", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    for p in (a.ledger, a.paper, a.mutants, a.wa_probe):
        if not os.path.exists(p):
            print(f"missing input: {p}", file=sys.stderr)
            return 2
    with open(a.ledger, newline="", encoding="utf-8") as f:
        ledger_rows = list(csv.DictReader(f))
    paper = json.load(open(a.paper, encoding="utf-8"))
    with open(a.wa_probe, newline="", encoding="utf-8") as f:
        wa = {r["repo"]: r for r in csv.DictReader(f, delimiter="\t")}
    msd = A.mutation_scores(a.mutants, A.MK_FILES)
    rq4 = recompute_rq4(msd, paper)
    ledger = {r["编号"]: r for r in ledger_rows}
    xbad = ledger_crosscheck(rq4["t6"] + rq4["v1"], ledger, rq4["sen"])
    n_files, digest = mutants_digest(a.mutants)
    meta = dict(ledger=rel(a.ledger), ledger_sha=sha256_file(Path(a.ledger)), paper=rel(a.paper),
                paper_sha=sha256_file(Path(a.paper)), mutants=rel(a.mutants), mutants_n=n_files, mutants_sha=digest,
                wa=rel(a.wa_probe), wa_sha=sha256_file(Path(a.wa_probe)), crosscheck=xbad)
    text = build_report(ledger_rows, paper, rq4, wa, meta)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    Path(a.out).write_text(text, encoding="utf-8")
    t6 = rq4["t6"]
    print(f"wrote {a.out}: Table 6 A {sum(c['a'] == c['paper'] for c in t6)}/24, "
          f"B {sum(c['b'] == c['paper'] for c in t6)}/24; ledger cross-check mismatches: {len(xbad)}")
    for b in xbad:
        print("  " + b, file=sys.stderr)
    return 1 if xbad else 0


if __name__ == "__main__":
    sys.exit(main())
