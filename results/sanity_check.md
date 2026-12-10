# 第一层复算汇总（sanity check）：论文原表能否用作者复现包重算

状态：**已验证**（本文件由 `make sanity` 生成，`scripts/sanity_check.py`；重跑逐字节相同，勿手改）。
论文：Konstantinou, Degiovanni & Papadakis, arXiv 2410.21136 v2（v1 只在有对应表时列出）。复现包：Zenodo 记录 23347378（只读）。本文件只把原文数字和**第一层复算**比；新模型的数字一律不在此处与原文比较。

输入（sha256）：

- 差异账本 `replication/discrepancy_ledger.csv`：`d791b42a641f2157da6513a9842e6f299cf5e4e78ae2d3c33549ad0315e3733e`（145 行：一致 100、不一致 17、不可重建 22、说明 6；不一致的 17 行归为 8 个根因，其中仅 v1（已被 v2 取代）2 个根因 / 3 行；由 P9 `make audit` 生成）
- 论文数字 `runs/2026-11-14/b_audit_ledger_rev/paper_values.json`：`dbf290cecce5e7ac1b4848dc8a78f290e3a301b5ea702ea9a43cc8729cf31152`（由 `scripts/b_audit_paper.py` 从论文 HTML 解析，非手抄）
- RQ4 计数 `~/data/oracle-replication/23347378-extracted/mutants_killed/mutants_killed`：96 个模型 CSV，合并摘要 `b1b6e4a9a4d57f2ee432a76172b6549e7a129646be36fffd8a53d07e25ba8821`
- WA 构造探针 `runs/2026-11-13/b_audit/wa_probe.tsv`：`c391bd3b2a0e3114e51bb9ae81b000cc2df4f4fccb90a069008c6f26b7d39673`（由 P9 `make audit-probe` 生成）

## 1. 逐表总览

“能否重算”只看能否**从复现包**重算该表的数字。账本按比较对象分三类计数：**包内重算**＝比较对象是从复现包重算出的值；**论文内核对**＝正文/表格之间互相核对（不需要数据，也不构成复现）；**外部来源**＝与论文和复现包以外的公开页面比较（模型截止日期）。判定有四种：一致 / 不一致 / 不可重建 / **说明**（记录下来的现象，不检验作者的任何说法，例如包内未用的文件、非论文口径的汇总、v1→v2 的修订、复现包计数的性质；不计入一致或不一致）。账本行按编号前缀归到各表，归类规则见 `scripts/sanity_check.py` 的 `BUCKETS`。

| 论文表 | v1 对应 | 能否从复现包重算 | 我们的值 vs 论文 | 账本：包内重算 | 账本：论文内核对 | 重建命令 |
| --- | --- | --- | --- | --- | --- | --- |
| 表 1（RQ1 分类准确率，4 模型 × 3 PV × 4 情形 + Overall） | v1 表 I（仅 GPT-3.5） | **不可重建** | 无重算值（论文 60 格） | 不可重建 4 | 一致 6 / 不可重建 1 / 说明 1 | `make audit`（账本中该表的论文内核对行） |
| 表 2（RQ2 GitBug-Java 匿名化，4 模型 × 3 PV × 3 变体） | v1 表 II（仅 GPT-3.5） | **不可重建** | 无重算值（论文 36 格） | 不可重建 5 | 一致 12 / 不一致 10 | `make audit`（账本中该表的论文内核对行） |
| 表 3（RQ3 Acc@1 编译率 / 通过率）+ 图 5 图注条数 | 无对应（v1 表 III 是生成条数） | **不可重建（图 5 条数：部分）** | 无重算值（论文 24 格）；图 5 测试条数：论文 21115，按推断规则计得 21125（差 -10） | 不一致 1 / 不可重建 1 | 一致 6 | `make audit`（账本中该表的论文内核对行）；图 5 条数来自 `runs/2026-11-13/item_counts.tsv`（`.venv/bin/python -I scripts/count_items.py $(DATA)`） |
| 表 4（生成 vs 分类） | 无对应 | **不可重建（表内交叉核对可做）** | 无重算值（论文 36 格） | — | 一致 4 / 不一致 1 / 不可重建 2 | `make audit`（账本中该表的论文内核对行） |
| 表 5（RQ3 Acc@5：全部断言平均准确率 / ≥1 条通过） | v1 表 IV（仅 GPT-3.5） | **不可重建** | 无重算值（论文 24 格） | 不可重建 1 | 一致 6 / 说明 1 | `make audit`（账本中该表的论文内核对行） |
| 表 6（RQ4 平均变异分数，LLM vs EvoSuite） | v1 表 V（GPT-3.5，平均/最大/最小/中位数） | **能** | v2 表 6：口径 A 21/24、口径 B 23/24 两位小数相同；v1 表 V：口径 A 21/24、口径 B 24/24 | 一致 51 / 不一致 3 / 说明 3 | 不一致 1 / 说明 1 | `make sanity`（本文件 §2）；`make audit`（账本 T6-*、V1-TV-*）；`.venv/bin/python -I scripts/rq4_table6_check.py $(EXTRACTED)/mutants_killed/mutants_killed` |
| 表 7（§5.3 GPT-5-mini，CC+CA / WC+CA） | 无对应（v2 新增） | **不可重建** | 无重算值（论文 6 格） | 不可重建 1 | 一致 3 | `make audit`（账本中该表的论文内核对行） |

另有 8 行账本记录不属于某张表（数据构造、污染截止日期、v1 引言 18.18%）：包内重算 一致 2 / 不一致 1 / 不可重建 2；外部来源 一致 1 / 不可重建 1；论文内核对 一致 1。

生成任务第一层重建（B-GEN，账本 `GEN-*`）12 行：包内重算 一致 8 / 不可重建 4（见 §5）。

**判定规则（统一）**：数字按论文精度（两位小数）比较；只有当比较值是对论文中已舍入的数做算术得到时才用容差，这种算术能带来的舍入误差不超过容差（容差取上界：两个两位小数之差 ±0.01；表 3 两个百分数之比 ±0.015），凡属此类的行一律适用；从复现包重算、且中间值（每仓库 MS）未发表的，不用容差，而是两种舍入口径都精确计算，只在口径 B 下相同的判“一致”并标“口径 B”（口径 B 是推断：它重现 v1 表 V 全部统计量）；口径或规则由我们推断的行（论文未写）两种判定都可能给出，一律标“推断口径”；逐项核对的定性句子，论文自己写明的例外不计。每行的依据在账本“判定依据”列。

| 判定依据 | 一致 | 不一致 |
| --- | --- | --- |
| 精确（两位小数） | 50 | 3 |
| 容差 ±0.01（两个已舍入值之差） | 16 | 8 |
| 逐项比较 | 7 | 3 |
| 精确（逐算子计数） | 8 | 0 |
| 口径 B（推断：每仓库 MS 先舍入到两位） | 5 | 0 |
| 容差 ±0.015（两个已舍入百分数之比） | 4 | 0 |
| 推断口径 | 3 | 1 |
| 逐项比较（论文自述的例外不计） | 2 | 2 |
| 精确（计数） | 3 | 0 |
| 仅比较截止日期（是否见过无法验证） | 1 | 0 |
| 推断口径；容差 ±0.01（两个已舍入值之差） | 1 | 0 |

其中判定依赖容差、口径 B 或推断口径的行：`T6-GPT-3.5-turbo-PV2-EvoSuite`（口径 B（推断：每仓库 MS 先舍入到两位）：声明/表格 17.29，重算 17.28，判定 一致）；`T6-Codestral-PV3-LLM`（口径 B（推断：每仓库 MS 先舍入到两位）：声明/表格 20.62，重算 20.61，判定 一致）；`V1-TV-PV1-EvoSuite-med`（口径 B（推断：每仓库 MS 先舍入到两位）：声明/表格 13.03，重算 13.02，判定 一致）；`V1-TV-PV2-EvoSuite-avg`（口径 B（推断：每仓库 MS 先舍入到两位）：声明/表格 17.29，重算 17.28，判定 一致）；`V1-TV-PV3-EvoSuite-med`（口径 B（推断：每仓库 MS 先舍入到两位）：声明/表格 13.55，重算 13.54，判定 一致）；`V1-best-LLM-meanPV`（推断口径：声明/表格 19.10，重算 19.10，判定 一致）；`V1-best-EvoSuite-meanPV`（推断口径：声明/表格 17.32，重算 17.32，判定 一致）；`HL-2.96-vs-recompute`（推断口径：声明/表格 2.96，重算 2.96，判定 一致）；`HL-v1-18.18`（推断口径；容差 ±0.01（两个已舍入值之差）：声明/表格 18.18，推算 18.18，判定 一致）；`RQ1-v1-drop-PV1`（容差 ±0.01（两个已舍入值之差）：声明/表格 8.82，推算 8.83，判定 一致）；`RQ3-ratio-GPT-4o-mini`（容差 ±0.015（两个已舍入百分数之比）：声明/表格 1.74 / 2.49 / 2.69，推算 1.75 / 2.49 / 2.69，判定 一致）；`RQ3-ratio-DeepSeek V3`（容差 ±0.015（两个已舍入百分数之比）：声明/表格 1.92 / 2.92 / ≈1（正文“nearly equal”），推算 1.92 / 2.92 / 1.00，判定 一致）；`RQ3-ratio-Codestral`（容差 ±0.015（两个已舍入百分数之比）：声明/表格 2.58 / 2.81 / 4.79，推算 2.59 / 2.81 / 4.78，判定 一致）；`RQ3-ratio-GPT-3.5-turbo`（容差 ±0.015（两个已舍入百分数之比）：声明/表格 0.93 / 1.16 / 1.78，推算 0.93 / 1.16 / 1.78，判定 一致）；`FIG5-21115`（推断口径：声明/表格 21115，重算 21125，判定 不一致）。若一律改按两位小数精确比较，其中声明值与比较值不同的行会变为“不一致”。

**不一致按根因**（一个沿用的段落或一个包内性质算一个根因；账本“根因”列）：17 行，8 个根因；v2 6 个根因 / 14 行，仅 v1（v1 已被 v2 取代）2 个根因 / 3 行。

| 根因 | 论文版本 | 行数 | 比较对象类 | 账本行 |
| --- | --- | --- | --- | --- |
| R1：v2 §4.2 RQ2 段落沿用 v1（GPT-3.5 单模型）的数字和句子，未随 v2 表 2 更新 | v2 | 9 | 论文内核对 | `RQ2-text-namesvars-PV1-vs-v2`、`RQ2-text-names-PV1-vs-v2`、`RQ2-text-namesvars-PV2-vs-v2`、`RQ2-text-names-PV2-vs-v2`、`RQ2-text-namesvars-PV3-vs-v2`、`RQ2-text-names-PV3-vs-v2`、`RQ2-text-original-highest`、`RQ2-text-monotone`、`RQ2-text-PV2-best` |
| R2：v2 §1 “最多高 2.96%” 不是表 6 的值（与 v1 同句同数；口径论文未写） | v2 | 1 | 论文内核对 | `HL-2.96-vs-T6` |
| R3：v2 §4.3 “all general-purpose models” 不适用于 GPT-3.5 PV1、PV2（表 4） | v2 | 1 | 论文内核对 | `RQ3-text-general-both` |
| R4：表 6 Codestral PV2 EvoSuite 末位差 0.01，两种舍入口径都解释不了 | v2 | 1 | 包内重算 | `T6-Codestral-PV2-EvoSuite` |
| R5：图 5 图注 21,115 与按推断规则计得的条数差 10 | v2 | 1 | 包内重算 | `FIG5-21115` |
| R6：WC+WA 记录的构造与 §3.2 “同一测试的另一个断言”的定义不符 | v2 | 1 | 包内重算 | `DATA-WCWA-construction` |
| V1-a：仅 v1（已被 v2 取代）：§IV-D “best mutation score” 的数字等于三个 PV 的平均 | v1 | 2 | 包内重算 | `V1-best-LLM-asstated`、`V1-best-EvoSuite-asstated` |
| V1-b：仅 v1（已被 v2 取代）：RQ2 结论 “up to 6,20%” 是“仅测试名” PV1 的下降 | v1 | 1 | 论文内核对 | `RQ2-v1-conclusion` |

“说明”行（不检验作者的说法，不计入一致或不一致）：`DATA-RQ4-denominators`、`T6-DeepSeek-altfile`、`RQ1-GPT35-v1-v2`、`T5-GPT35-v1`、`RQ4-text-exception-pooled`、`T6-GPT35-v1`。

“不可重建”的具体原因（摘自账本备注）：

- T1：复现包只有输入记录；无模型回答、无答案解码表、无所用抽样编号。
- T2：包内只有三个输入文件（每个都多于 1000 条），无模型回答、无解码表、无所用 1000 条的编号。
- T3：无生成的断言、编译与运行结果，也无 24 个仓库的构建环境；图 5 理论条数可按规则从输入计数。
- T4：生成列 = 表 3 通过率、分类列 = 表 1 Overall（表内可核对）；“仅正确代码”列需要分类原始回答。
- T5：无生成断言与执行结果。
- T7：GPT-5-mini 的结果与设置（推理强度、温度）都不在包内。
- v1 表 I / II / IV（GPT-3.5 的 RQ1 / RQ2 / Acc@5）：同 v2 表 1 / 2 / 5，不可重建。v2 表 5、表 6 的 GPT-3.5 数字与 v1 表 IV、表 V 完全相同（账本 T5-GPT35-v1、T6-GPT35-v1，说明）；v2 表 1、表 2 的 GPT-3.5 数字与 v1 不同（账本 RQ1-GPT35-v1-v2，说明；§4.2 正文仍引 v1 数字见 RQ2-text-*）。
- v1 表 III（GPT-3.5 生成的断言/测试条数）：不可重建（生成结果不在包内）。只能做上界检查：最多 20,482 个测试、102,236 条断言，不超过按规则计得的 21,125 个测试 × 5 = 105,625 条断言（合理性检查，不是复现）。

## 2. RQ4 表 6 复算（两种舍入口径）

数据：`mutants_killed/<repo>/<repo>/{GPT-3.5-turbo,gpt4omini_acc5,codestral_acc5,deepseek_chat_acc5}.csv`。每个仓库 MS = ΣKilled / ΣGenerated（所有 PiTest 算子，按 LLM / EvoSuite 与 PV 分列），再对仓库取算术平均（每格 24 个仓库）。

- **口径 A**（严格）：对未舍入的每仓库 MS 取平均，最后舍入到两位。
- **口径 B**（先舍入）：每仓库 MS 先四舍五入到两位，再平均（精确十进制），最后四舍五入到两位。
- **配对排除**（敏感性检查，不是更正）：某（模型, PV）格中任一侧的条目 Generated 总数不同于该仓库的众数时（见下文“复现包计数的性质”），两侧都去掉该仓库，再按口径 A 平均；括号内为剩下的仓库数。

结果：口径 A 21/24 格与论文两位小数相同（最大绝对差 0.01）；口径 B 23/24 格相同（最大绝对差 0.01）。

| 模型 | PV | 侧 | 论文 | 重算（未舍入） | 口径 A | 差 A（论文−我们） | A 判定 | 口径 B | 差 B | B 判定 | 配对排除（n） |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek V3 | PV1 | LLM | 18.70 | 18.7023 | 18.70 | 0.00 | 一致 | 18.70 | 0.00 | 一致 | 18.68（23） |
| DeepSeek V3 | PV1 | EvoSuite | 18.36 | 18.3573 | 18.36 | 0.00 | 一致 | 18.36 | 0.00 | 一致 | 17.82（23） |
| DeepSeek V3 | PV2 | LLM | 18.55 | 18.5477 | 18.55 | 0.00 | 一致 | 18.55 | 0.00 | 一致 | 20.06（21） |
| DeepSeek V3 | PV2 | EvoSuite | 18.43 | 18.4294 | 18.43 | 0.00 | 一致 | 18.43 | 0.00 | 一致 | 19.42（21） |
| DeepSeek V3 | PV3 | LLM | 19.57 | 19.5741 | 19.57 | 0.00 | 一致 | 19.57 | 0.00 | 一致 | 21.88（20） |
| DeepSeek V3 | PV3 | EvoSuite | 18.75 | 18.7489 | 18.75 | 0.00 | 一致 | 18.75 | 0.00 | 一致 | 20.58（20） |
| GPT-3.5-turbo | PV1 | LLM | 19.92 | 19.9151 | 19.92 | 0.00 | 一致 | 19.92 | 0.00 | 一致 | — |
| GPT-3.5-turbo | PV1 | EvoSuite | 17.56 | 17.5574 | 17.56 | 0.00 | 一致 | 17.56 | 0.00 | 一致 | — |
| GPT-3.5-turbo | PV2 | LLM | 18.01 | 18.0093 | 18.01 | 0.00 | 一致 | 18.01 | 0.00 | 一致 | — |
| GPT-3.5-turbo | PV2 | EvoSuite | 17.29 | 17.2849 | 17.28 | +0.01 | **不一致** | 17.29 | 0.00 | 一致 | — |
| GPT-3.5-turbo | PV3 | LLM | 19.37 | 19.3731 | 19.37 | 0.00 | 一致 | 19.37 | 0.00 | 一致 | — |
| GPT-3.5-turbo | PV3 | EvoSuite | 17.11 | 17.1110 | 17.11 | 0.00 | 一致 | 17.11 | 0.00 | 一致 | — |
| GPT-4o-mini | PV1 | LLM | 18.76 | 18.7643 | 18.76 | 0.00 | 一致 | 18.76 | 0.00 | 一致 | 18.07（22） |
| GPT-4o-mini | PV1 | EvoSuite | 19.84 | 19.8398 | 19.84 | 0.00 | 一致 | 19.84 | 0.00 | 一致 | 18.26（22） |
| GPT-4o-mini | PV2 | LLM | 18.76 | 18.7613 | 18.76 | 0.00 | 一致 | 18.76 | 0.00 | 一致 | 17.60（22） |
| GPT-4o-mini | PV2 | EvoSuite | 18.74 | 18.7365 | 18.74 | 0.00 | 一致 | 18.74 | 0.00 | 一致 | 17.57（22） |
| GPT-4o-mini | PV3 | LLM | 19.77 | 19.7710 | 19.77 | 0.00 | 一致 | 19.77 | 0.00 | 一致 | 19.72（23） |
| GPT-4o-mini | PV3 | EvoSuite | 19.16 | 19.1608 | 19.16 | 0.00 | 一致 | 19.16 | 0.00 | 一致 | 18.08（23） |
| Codestral | PV1 | LLM | 20.58 | 20.5803 | 20.58 | 0.00 | 一致 | 20.58 | 0.00 | 一致 | 21.03（22） |
| Codestral | PV1 | EvoSuite | 19.61 | 19.6133 | 19.61 | 0.00 | 一致 | 19.61 | 0.00 | 一致 | 18.88（22） |
| Codestral | PV2 | LLM | 19.82 | 19.8160 | 19.82 | 0.00 | 一致 | 19.82 | 0.00 | 一致 | 20.08（22） |
| Codestral | PV2 | EvoSuite | 18.69 | 18.6837 | 18.68 | +0.01 | **不一致** | 18.68 | +0.01 | **不一致** | 17.89（22） |
| Codestral | PV3 | LLM | 20.62 | 20.6144 | 20.61 | +0.01 | **不一致** | 20.62 | 0.00 | 一致 | 19.50（22） |
| Codestral | PV3 | EvoSuite | 19.51 | 19.5068 | 19.51 | 0.00 | 一致 | 19.51 | 0.00 | 一致 | 17.74（22） |

PV1 = MUT + TP；PV2 = Docstring + MUT + TP；PV3 = CUT + Docstring + MUT + TP。“—”＝该格两侧都没有非众数条目，配对排除不改变它。

**复现包计数的性质**（账本 `DATA-RQ4-denominators`，判定“说明”）：576 个条目（模型 × 仓库 × 侧 × PV）中 19 个的 Generated 总数不同于该仓库 24 个条目的众数，分布在 7 个仓库。这是包内现象，原因未知，论文未说明；这里不把它当作作者的错误，配对排除只用来看表 6 的比较对这些条目有多敏感。

| 仓库 | 模型 | 侧 | PV | Generated | 众数 | 倍数 | MS (%) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| commons-imaging-1.0-alpha3-src | DeepSeek V3 | LLM | PV2 | 24034 | 12017 | ×2.000 | 0.66 |
| commons-imaging-1.0-alpha3-src | DeepSeek V3 | LLM | PV3 | 24034 | 12017 | ×2.000 | 0.99 |
| commons-jexl3-3.2.1-src | DeepSeek V3 | LLM | PV2 | 19954 | 9977 | ×2.000 | 2.34 |
| commons-jexl3-3.2.1-src | DeepSeek V3 | LLM | PV3 | 19954 | 9977 | ×2.000 | 2.63 |
| commons-lang3-3.12.0-src | Codestral | EvoSuite | PV1 | 26494 | 13247 | ×2.000 | 11.29 |
| commons-lang3-3.12.0-src | Codestral | EvoSuite | PV2 | 26494 | 13247 | ×2.000 | 10.90 |
| commons-net-3.8.0 | DeepSeek V3 | EvoSuite | PV3 | 11340 | 5670 | ×2.000 | 6.48 |
| commons-validator-1.7 | GPT-4o-mini | EvoSuite | PV2 | 4180 | 2090 | ×2.000 | 19.21 |
| commons-validator-1.7 | Codestral | LLM | PV3 | 4180 | 2090 | ×2.000 | 42.32 |
| commons-weaver-2.0-src | DeepSeek V3 | EvoSuite | PV1 | 2143 | 1066 | ×2.010 | 30.75 |
| commons-weaver-2.0-src | DeepSeek V3 | EvoSuite | PV2 | 2143 | 1066 | ×2.010 | 32.01 |
| commons-weaver-2.0-src | DeepSeek V3 | EvoSuite | PV3 | 1784 | 1066 | ×1.674 | 29.09 |
| commons-weaver-2.0-src | GPT-4o-mini | EvoSuite | PV1 | 359 | 1066 | ×0.337 | 44.01 |
| commons-weaver-2.0-src | GPT-4o-mini | EvoSuite | PV2 | 359 | 1066 | ×0.337 | 44.01 |
| commons-weaver-2.0-src | GPT-4o-mini | EvoSuite | PV3 | 359 | 1066 | ×0.337 | 44.01 |
| commons-weaver-2.0-src | Codestral | EvoSuite | PV1 | 359 | 1066 | ×0.337 | 44.01 |
| commons-weaver-2.0-src | Codestral | EvoSuite | PV2 | 359 | 1066 | ×0.337 | 44.01 |
| commons-weaver-2.0-src | Codestral | EvoSuite | PV3 | 359 | 1066 | ×0.337 | 43.73 |
| jsoup | GPT-4o-mini | LLM | PV1 | 11026 | 5513 | ×2.000 | 32.72 |

配对排除对 LLM − EvoSuite 差值的影响（9/12 格受影响；GPT-3.5-turbo 无此类条目）：

| 模型 | PV | 论文口径（LLM / EvoSuite，差） | 配对排除（n：LLM / EvoSuite，差） | 差值变化 |
| --- | --- | --- | --- | --- |
| DeepSeek V3 | PV1 | 18.70 / 18.36（+0.35） | n=23：18.68 / 17.82（+0.86） | +0.51 |
| DeepSeek V3 | PV2 | 18.55 / 18.43（+0.12） | n=21：20.06 / 19.42（+0.65） | +0.53 |
| DeepSeek V3 | PV3 | 19.57 / 18.75（+0.83） | n=20：21.88 / 20.58（+1.31） | +0.48 |
| GPT-4o-mini | PV1 | 18.76 / 19.84（-1.08） | n=22：18.07 / 18.26（-0.18） | +0.89 |
| GPT-4o-mini | PV2 | 18.76 / 18.74（+0.02） | n=22：17.60 / 17.57（+0.03） | +0.01 |
| GPT-4o-mini | PV3 | 19.77 / 19.16（+0.61） | n=23：19.72 / 18.08（+1.64） | +1.03 |
| Codestral | PV1 | 20.58 / 19.61（+0.97） | n=22：21.03 / 18.88（+2.15） | +1.18 |
| Codestral | PV2 | 19.82 / 18.68（+1.13） | n=22：20.08 / 17.89（+2.19） | +1.06 |
| Codestral | PV3 | 20.61 / 19.51（+1.11） | n=22：19.50 / 17.74（+1.76） | +0.65 |

差值变化最多 1.18 个点，与差值本身同一量级；LLM ≤ EvoSuite 的格在配对排除后为 GPT-4o-mini PV1（论文所述的唯一例外是 GPT-4o-mini PV1）。

v1 表 V（GPT-3.5，24 个统计量：平均/最大/最小/中位数）：口径 A 21/24、口径 B 24/24。口径 A 下不相同的格：

| PV | 侧 | 统计量 | 论文 | 重算（未舍入） | 口径 A | 口径 B |
| --- | --- | --- | --- | --- | --- | --- |
| PV1 | EvoSuite | 中位数 | 13.03 | 13.0237 | 13.02 | 13.03 |
| PV2 | EvoSuite | 平均 | 17.29 | 17.2849 | 17.28 | 17.29 |
| PV3 | EvoSuite | 中位数 | 13.55 | 13.5435 | 13.54 | 13.55 |

账本一致性：本次重跑的口径 A 值与账本“重算值”列逐格比较（v2 表 6 的 T6-* 24 行 + v1 表 V 的 V1-TV-* 24 行），非众数条目数与账本 `DATA-RQ4-denominators` 比较：全部相同。

相关账本行（P9 已核实，此处只引用；`DATA-RQ4-denominators` 的逐条目值见上表）：

- `DATA-RQ4-denominators`（复现包计数的性质）：说明；复现包内部（每个条目的 ΣGenerated vs 本仓库 24 个条目的众数）；值 19/576。包内现象，原因未知；论文未说明，不据此认定作者有误。10 个条目恰为众数的 2 倍，其中 9 个的 MS 与同模型同侧最近的众数条目相差 ≤ 1.03 个点（推断：可能是两次运行相加，未验证）；例外 commons-validator-1.7 GPT-4o-mini EvoSuite PV2（差 14.57）。LLM 侧与 EvoSuite 侧总数既不相同也不成 2 倍、即同一比较的两侧不在同一变异体总体上的（仓库, 模型）：commons-weaver-2.0-src DeepSeek V3（LLM 1066，EvoSuite 1784/2143）；commons-weaver-2.0-src GPT-4o-mini（LLM 1066，EvoSuite 359）；commons-weaver-2.0-src Codestral（LLM 1066，EvoSuite 359）。对表 6 的影响（配对排除）：9/12 个（模型, PV）格受影响（GPT-3.5-turbo 无此类条目），LLM−EvoSuite 差值变化最多 1.18 个点；LLM ≤ EvoSuite 的格：GPT-4o-mini PV1（-0.18）。逐格数值见 T6-* 备注与 results/sanity_check.md §2
- `T6-DeepSeek-altfile`（包内另有 `deepseek_acc5.csv`）：说明；表格 vs 重算（替代文件）；值 19.64，差 -0.07。不检验作者的说法（论文未用此文件）：表 6 用的是 deepseek_chat_acc5.csv；deepseek_acc5.csv（仅 2 个仓库、仅 PV3 LLM 列）未进表，包内无说明
- `RQ4-text-exception-table`（§4.4 “only one exception”，论文口径）：一致；声明 vs 表 6 与重算（每仓库平均口径）；值 LLM ≤ EvoSuite：GPT-4o-mini PV1。表 6 的 12 格中 9 格含 Generated 不同于仓库众数的条目（DATA-RQ4-denominators；包内现象，原因未知）。敏感性检查（非更正）：两侧成对去掉这些仓库后，LLM ≤ EvoSuite 的格：GPT-4o-mini PV1（18.07 vs 18.26，n=22），与论文所述的唯一例外相同
- `RQ4-text-exception-pooled`（合并口径（ΣKilled/ΣGenerated 跨仓库合并，非论文口径））：说明；重算（合并口径，两种仓库集合）；非论文口径；值 全部仓库：LLM ≤ EvoSuite DeepSeek V3 PV2（13.75 vs 16.32，-2.57）、DeepSeek V3 PV3（14.86 vs 16.21，-1.35）、GPT-3.5-turbo PV2（15.82 vs 15.86，-0.04）；配对排除后：LLM ≤ EvoSuite DeepSeek V3 PV2（19.17 vs 19.35，-0.18）、GPT-3.5-turbo PV2（15.82 vs 15.86，-0.04）。不检验作者的说法：论文写的是“Average mutation score”（每仓库平均），见 RQ4-text-exception-table。合并口径下的大差距（DeepSeek V3 PV2 -2.57、DeepSeek V3 PV3 -1.35）主要来自分母：DeepSeek V3 PV2 的 commons-imaging-1.0-alpha3-src LLM（Generated ×2.000，MS 0.66%）、commons-jexl3-3.2.1-src LLM（Generated ×2.000，MS 2.34%）、commons-weaver-2.0-src EvoSuite（Generated ×2.010，MS 32.01%）；DeepSeek V3 PV3 的 commons-imaging-1.0-alpha3-src LLM（Generated ×2.000，MS 0.99%）、commons-jexl3-3.2.1-src LLM（Generated ×2.000，MS 2.63%）、commons-net-3.8.0 EvoSuite（Generated ×2.000，MS 6.48%）、commons-weaver-2.0-src EvoSuite（Generated ×1.674，MS 29.09%），合并时这些仓库的权重随 Generated 改变。DeepSeek V3 PV2 合并时 LLM 侧 ΣGenerated 143676、EvoSuite 侧 122759；DeepSeek V3 PV3 合并时 LLM 侧 ΣGenerated 143676、EvoSuite 侧 128070（非众数条目，DATA-RQ4-denominators）；成对去掉这些仓库后为 DeepSeek V3 PV2 -0.18、DeepSeek V3 PV3 +0.81。剩下的较弱说法：合并口径下有 2 格在 0 附近或略低于 0（DeepSeek V3 PV2 -0.18、GPT-3.5-turbo PV2 -0.04）
- `HL-2.96-vs-T6`（引言“最多高 2.96%”对表 6）：不一致；声明 vs 表 6（LLM−EvoSuite 平均值的最大差）；值 2.36，差 0.60。最大差 2.36 在 GPT-3.5-turbo PV1；v2 摘要含 0 个百分数（arXiv 列表页摘要同样无百分数，2026-11-13 核对），2.96 出现在 §1 引言 PDF 第 2 页；v1 §I 同句为“2,96%”
- `HL-2.96-vs-recompute`（引言 2.96% 对重算）：一致；声明 vs 重算（推断口径：GPT-3.5，每仓库取 3 个 PV 中最高 MS，LLM 平均 − EvoSuite 平均）；值 2.96，差 0.00。口径为推断，论文未写；对应 v1 图 4 的“每仓库不分 PV 取最好”。同口径下 v2 其他模型：DeepSeek V3 +0.96，GPT-4o-mini -0.03，Codestral +2.26。即 2.96 是沿用 v1 的 GPT-3.5 数字，v2 表 6 中无此值
- `V1-best-LLM-meanPV`（v1 §IV-D “best” 19.10 / 17.32）：一致；声明 vs 重算（推断口径：每仓库 3 个 PV 取平均，再平均）；值 19.10，差 0.00。口径为推断：数字等于三个 PV 的平均而非“best”；仅 v1，v2 已删去这句

## 3. 数据效度说明：WC+WA 的构造

论文 §3.2 把“错误断言”定义为同一测试的另一个断言（账本 `DATA-WCWA-construction`，判定 **不一致**）。P9 探针（`make audit-probe`，24 个仓库）在复现包中看到：

- WC+WA 第 k 条断言与 CC+WA 第 k 条断言相同：38,671/38,671；而测试前缀相同的只有 203/38,671（0.5%）。
- 可查的 20 个仓库中，WC+WA 的前缀能在同仓库 WC+CA 前缀中找到：30,414/30,414。
- 断言引用了前缀中不存在的 EvoSuite 局部变量：WC+WA 25,776/38,671（66.7%），CC+WA 433/40,703（1.1%）。

含义：WC+WA 多数是“WC+CA 的前缀 + 另一个测试的错误断言”，模型**有可能**只凭变量名不匹配就判“错”（模型是否真的利用这一线索，第一层没有检验）。这不改变第一层结论（表 1 本来就不可重建），但表 1 WC+WA 列（如 DeepSeek V3 三个 PV 为 96.53 / 95.09 / 96.10%）的高准确率可能部分来自这种错配——影响大小第一层无法量化（推断，未验证）。第三层运行按 docs/deviations.md D10 把 WC+WA 单列报告。

## 4. 第一层能说明什么、不能说明什么

**能说明**：RQ4 的汇总是可重复的——用作者发布的每仓库 PiTest 计数（包括下文 (5) 的非众数条目）和论文写的聚合方式（每仓库 MS 再取平均），v2 表 6 的 24 格在两位小数上重现 21/24（先舍入口径 23/24，其余差 ≤ 0.01），v1 表 V 的 24 个统计量重现 21/24（先舍入口径 24/24）。所有差异都只在末位（0.01）；其中 1 格在两种口径下都差 0.01（v2 表 6 Codestral PV2 EvoSuite（论文 18.69，口径 A 18.68 / B 18.68）），舍入口径解释不了，来源未查明。这只说明表格数字由发布的计数得出，不说明两侧的比较建立在同一变异体总体上（见 (5)）。复现包的若干事实（24 个仓库、GitBug-Java 199 个缺陷 / 55 个项目）以及正文与表格之间的算术一致性也已逐条核对（见账本）；图 5 理论测试条数按推断规则计得的值与论文差 10，原因未查明。

**不能说明**：(1) PiTest 计数本身是否正确——我们只在 3/24 个仓库重建了构建并重跑 PiTest（§5）：变异体数逐算子相同 3/3（众数格），EvoSuite 侧检出数因各模型测试子集未发表只能与范围比较；另有 5 个 git-only 仓库只用占位测试核对了变异体数（逐算子相同 5/5，用来识别源码提交），没有跑 EvoSuite 侧；LLM 断言没有重新生成。所以表 6 的复算只证明“从计数到表格”这一步，不证明 Killed 计数；(2) RQ1–RQ3 和表 7 的任何准确率——包内没有模型回答、解码表、抽样编号或生成结果，这些表在第一层是“不可重建”，论文内核对一致也不等于复现；(3) 模型本身的表现——原模型（DeepSeek V3 等的具体版本）不可访问（replication/layer2.md），新模型的结果只属于第三层，不能当作对原文数字的复现；(4) WC+WA 错配对表 1 的影响大小；(5) 表 6 每格的两侧是否在同一变异体总体上比较——19/576 个条目的 Generated 总数不同于其仓库众数（7 个仓库，`DATA-RQ4-denominators`，原因未知、论文未说明）；两侧成对去掉这些仓库后（敏感性检查，不是更正）9/12 个差值改变，最多 1.18 个点，与差值本身同一量级，LLM ≤ EvoSuite 的格仍为 GPT-4o-mini PV1。舍入口径解释不了的格中，Codestral PV2 EvoSuite 的平均含 2 个非众数仓库（commons-lang3-3.12.0-src、commons-weaver-2.0-src），两者是否相关未检验。

## 5. 生成任务（RQ3/RQ4）：第一层重建（B-GEN，3/24 个仓库）

范围：复现包 v0.1 完整覆盖分类任务；生成任务只报告第一层可复现性结果（owner 决定 2026-11-14，本月不做 24 个仓库的完整生成运行）。B-GEN 在 JDK 8 容器里用 Apache 源码发布包和 PIT 1.17.4 重建了 3 个仓库，用复现包输入 CSV 里的 EvoSuite 测试跑 PiTest，与 `mutants_killed/` 的计数比较（`docs/generation_feasibility.md`，证据 `runs/2026-11-14/bgen/`）。账本行由 `make audit`（`scripts/b_audit_gen.py`）从这些证据生成，写成发现而非失败。B-GEN-NEXT（不调模型）在同样的镜像里加做了三项检查：按 EvoSuite 1.0.6 模板重建 scaffolding、在同一测试集上扫描Java 8 发布线的 PIT 版本、用 cut 文本和变异体数识别 git-only 仓库的提交。git-only 仓库的提交识别（B-GEN-NEXT 与 B-GEN-NEXT2）共 5 个：http-request、scribejava、JSON-java、spark、jsoup。

| 账本行 | 仓库 | 判定 | 复现包 | 我们（B-GEN） | 差 |
| --- | --- | --- | --- | --- | --- |
| `GEN-RQ4-mutants-dbutils` | commons-dbutils-1.7 | 一致 | 784（9 个算子） | 784（9 个算子，逐算子相同 9/9） | 0 |
| `GEN-RQ4-mutants-validator` | commons-validator-1.7 | 一致 | 2090（10 个算子） | 2090（10 个算子，逐算子相同 10/10） | 0 |
| `GEN-RQ4-mutants-pool2` | commons-pool2-2.11.1 | 一致 | 1505（10 个算子） | 1505（10 个算子，逐算子相同 10/10） | 0 |
| `GEN-RQ4-killed-dbutils` | commons-dbutils-1.7 | 不可重建 | 21.81–33.04（171–259 / 784） | 21.05（165 / 784） | −6 个变异体（低于最小值 171）；scaffolding 后 −3 |
| `GEN-RQ4-killed-validator` | commons-validator-1.7 | 不可重建 | 31.20–35.02（652–732 / 2090） | 32.73（684 / 2090） | 在范围内 |
| `GEN-RQ4-killed-pool2` | commons-pool2-2.11.1 | 不可重建 | 10.70–12.23（161–184 / 1505） | 6.31–19.73（95–297 / 1505；前 1000 行 – 种子随机 1000 行） | 包内范围在两种行选择之间 |
| `GEN-RQ4-pitversion-dbutils` | commons-dbutils-1.7 | 不可重建 | 未写 | 1.14.2–1.17.4（测试的 19 个 Java 8 版本中 6 个逐算子与包相同） | 1.14.1 及更早不同 |
| `GEN-RQ4-commit-http-request` | http-request | 一致 | 466（10 个算子） | 466（逐算子相同 10/10；提交 e08bd8d…2d62a3e） | 0 |
| `GEN-RQ4-commit-scribejava` | scribejava | 一致 | 860（9 个算子） | 860（逐算子相同 9/9；提交 e107718…d30eb24） | 0 |
| `GEN-RQ4-commit-JSON-java` | JSON-java | 一致 | 1581（10 个算子） | 1581（逐算子相同 10/10；提交 346fb26…a2d3d3c） | 0 |
| `GEN-RQ4-commit-spark` | spark | 一致 | 1726（10 个算子） | 1726（逐算子相同 10/10；提交 a68b2ab…701e010） | 0 |
| `GEN-RQ4-commit-jsoup` | jsoup | 一致 | 5513（10 个算子） | 5513（逐算子相同 10/10；提交 4ea768d…b129bc9） | 0 |

- **变异体数**：3/3 个仓库逐算子与复现包相同（判定“一致”）。在这 3 个仓库（及 git-only 仓库 http-request、scribejava、JSON-java、spark、jsoup）的众数格上，变异范围（全部主类）和算子组（DEFAULTS）与包相符；复现包中 Generated 不同于众数的条目（`DATA-RQ4-denominators`）不在此列，不能推广到整个包。作者的 PIT 版本：commons-dbutils-1.7 上按逐算子变异体数与 1.14.2–1.17.4（测试的 19 个 Java 8 版本中 6 个逐算子与包相同）一致（`GEN-RQ4-pitversion-dbutils`；前提是作者的字节码与我们 JDK 8 镜像编译的相同）。
- **EvoSuite 侧检出数**：判定为“不可重建”——每个模型的 EvoSuite 侧是该模型自己的测试子集（论文 §4.4 与表 6 图注写明了这一设计），子集成员未发表，所以只能与 4 个模型 × 3 个 PV 的范围比较，不能逐格复现。各仓库的位置（在范围内 / 低于最小值 / 被两种行选择夹住）、dbutils 差距原因的假设（hypothesis）及其检验结果见下条和账本备注。
- **commons-dbutils-1.7 的差距**：假设检验（B-GEN-NEXT，不调模型）：未获支持——已测的环境变体（按 EvoSuite 1.0.6 模板近似重建的 scaffolding、separateClassLoader = false、JDK 8）和 Java 8 发布线的 PIT 都补不上差距；这不排除执行环境这一类原因（未测的变体列在本备注末尾的“未排除的候选”中）（依据见账本 `GEN-RQ4-killed-dbutils` 备注）。
- **http-request 的版本**（复现包未给）：466（逐算子相同 10/10；提交 e08bd8d…2d62a3e），判定“一致”（`GEN-RQ4-commit-http-request`；只识别提交，段内不再细分，EvoSuite 侧未跑）。
- **scribejava 的版本**（复现包未给）：860（逐算子相同 9/9；提交 e107718…d30eb24），判定“一致”（`GEN-RQ4-commit-scribejava`；只识别提交，段内不再细分，EvoSuite 侧未跑）。
- **JSON-java 的版本**（复现包未给）：1581（逐算子相同 10/10；提交 346fb26…a2d3d3c），判定“一致”（`GEN-RQ4-commit-JSON-java`；只识别提交，段内不再细分，EvoSuite 侧未跑）。
- **spark 的版本**（复现包未给）：1726（逐算子相同 10/10；提交 a68b2ab…701e010），判定“一致”（`GEN-RQ4-commit-spark`；只识别提交，段内不再细分，EvoSuite 侧未跑）。
- **jsoup 的版本**（复现包未给）：5513（逐算子相同 10/10；提交 4ea768d…b129bc9），判定“一致”（`GEN-RQ4-commit-jsoup`；只识别提交，段内不再细分，EvoSuite 侧未跑）。
- **不覆盖**：LLM 侧（包内无生成的断言）、表 3–5（无编译与运行结果）、其余 21 个仓库的 EvoSuite 侧。
