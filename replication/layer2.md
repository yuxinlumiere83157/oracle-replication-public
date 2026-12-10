# 第二层（原模型复跑）：DeepSeek V3 权重和推理配置能否锁定

状态：**已验证**（案头调查；P9 初稿 2026-11-13，LAYER2 扩展 2026-11-14；LEDGER-REV 2026-11-14 按 FR-LEDGER 审查第 7 条改了两处措辞：温度换算只限 V3-0324 期间、2026-03 成稿时间标为推断）。
完成证据：本文件 + `runs/2026-11-14/layer2/hf_revisions.tsv`（`scripts/layer2_hf_revisions.py` 生成，`--check` 重抓核对 exit 0）+ `runs/2026-11-14/layer2/web_sources.tsv`（44 个来源的 URL、访问时间、字节数、sha256）。
范围：只做案头调查。没有注册或登录账号，没有申请密钥，没有付款，没有调用任何模型提供方的 API（包括列模型的接口），没有联系任何人。网页内容只当数据读。
访问日期：本文所有来源均于 **2026-11-14（NZDT；即 UTC 2026-11-13 12:31–12:50）** 读取，逐条时间见 `web_sources.tsv`；正文用 [W..]、[H..]、[P..] 指向第 8 节的来源表（每条带 URL 和访问日期）。引文每个来源最多一句、不超过 15 个词。

## 0. 结论

**原模型不可访问**（质量门槛 H4：第二层不跑，不做预算预检）。

- 可以锁定的东西是有的：DeepSeek 在 Hugging Face 上的开放权重可以按 commit 固定，且每个仓库发布以来权重文件没有变过（第 3 节，`hf_revisions.tsv`）。例如 `deepseek-ai/DeepSeek-V3@dd31960ee457249502f7c6a652a30ff78e9fc792`（发布）与当前 `e815299b0bcbac849fa540c768ef21845365c9eb` 的 163 个权重分片完全相同。
- 但没有任何证据能把其中某一个和论文的运行对上：论文没写端点、模型 ID、日期；文件名暗示的 `deepseek-chat` 在 2024-12-26 至 2026-07-24 间先后指向 7 个不同模型，且该名称已于 2026-07-24 停用；第三方托管方的 V3 ID 都已退役、被重定向，或不公布权重版本和推理配置；DeepSeek 自己的服务引擎是内部改造的 vLLM 分支；V3-0324 期间 API 会换算温度（原始 V3 期间是否换算未知；第 4 节）。
- 因此结论只能是“原模型不可访问”，而不是“可锁定”。第三层不受影响；若用任何 DeepSeek 模型，一律标 contemporary model。

## 1. 论文用的是哪个 DeepSeek V3（证据）

| 证据 | 内容 | 来源 |
| --- | --- | --- |
| 论文 v2 §3.5 | 只写模型名 “DeepSeek V3”，引用 V3 技术报告 arXiv 2412.19437，温度 0.1，每条记录独立会话；称 “whereas DeepSeek V3 is open source”。没有端点、模型 ID、运行日期、权重版本、系统提示或最大输出长度 | [P1] PDF 第 10 页 |
| 论文 v2 参考文献 | Codestral、GPT-4o mini 网页的访问日期写作 “Accessed: 2026-03”；据此**推断** v2 成稿约在 2026-03（只有两条参考文献，不是运行日期）；没有给出 DeepSeek 运行日期 | [P1] PDF 第 24 页 |
| 复现包 | `mutants_killed/` 中的文件名为 `deepseek_chat_acc5.csv`（24 个仓库）和 `deepseek_acc5.csv`（2 个仓库）；文件内无日期、无模型 ID；zip 条目时间全为 2026-10-14（打包时间）；没有原始回答，因此也没有 API 返回的 `system_fingerprint` | [P2]、本仓库 `docs/data_manifest.md`；本次在解压目录 grep 日期与 “deepseek” 字样确认 |
| 文件名含义（**推断**） | “deepseek_chat” 与 DeepSeek 官方 API 的模型名 `deepseek-chat` 相符 [W01]；也与 OpenRouter 的 slug `deepseek/deepseek-chat`（页面标题 “DeepSeek V3”，Released Dec 26, 2024）相符 [W28]。两者都不能排除 | [W01]、[W28] |
| 同一作者组的另一篇论文 | arXiv 2601.09695（v1 2026-01-14，v2 2026-07-29 [W44]）同样只写 “DeepSeek V3”，温度 “the LLM’s temperature is set to 0.1”，也没有模型 ID、访问途径或日期 | [W37] 第 4 页、[W38] |
| 第一作者公开工具 | YATE 的 README（该句于 2026-10-14 提交加入）说：“This has already been tested for mistral, deepseek, together.ai and deepinfra”。说明作者的工具链可走 DeepSeek 官方 API，也可走 Together、DeepInfra；不能据此判断本文用的是哪条路。第一作者 GitHub 账号的公开仓库列表中没有本文的实验代码 | [W40]、[W39] |

结论：论文所用版本**无法确定**。唯一的下界是 2024-12-26（`deepseek-chat` 指向 V3 [W01]；HF 发布 commit 时间 2024-12-26T11:17Z [H01]）。上界：v2 提交 2026-10-05 [P1]；若走官方 `deepseek-chat`，运行必须早于 2026-07-24 15:59 UTC（此后该名称不可用 [W04]）。

## 2. 官方 `deepseek-chat` 指向过哪些模型

来源：DeepSeek API 更新页 [W01]（V3 条目原文：“You can invoke DeepSeek-V3 by specifying model='deepseek-chat'”）、各版本新闻页 [W02]–[W06]。

| 起始日期 | `deepseek-chat` 指向 | 对应开放权重（HF） |
| --- | --- | --- |
| 2024-12-26 | DeepSeek-V3 | `deepseek-ai/DeepSeek-V3` |
| 2025-03-24 | DeepSeek-V3-0324 | `deepseek-ai/DeepSeek-V3-0324` |
| 2025-08-21 | DeepSeek-V3.1 非思考模式 | `deepseek-ai/DeepSeek-V3.1` |
| 2025-09-22 | DeepSeek-V3.1-Terminus 非思考模式 | `deepseek-ai/DeepSeek-V3.1-Terminus` |
| 2025-09-29 | DeepSeek-V3.2-Exp 非思考模式 | `deepseek-ai/DeepSeek-V3.2-Exp` |
| 2025-12-01 | DeepSeek-V3.2 非思考模式 | `deepseek-ai/DeepSeek-V3.2` |
| 2026-04-24 | deepseek-v4-flash 非思考模式（过渡期） | `deepseek-ai/DeepSeek-V4-Flash` |
| 2026-07-24 15:59 UTC | **停用**：V4 公告称两个旧名称 “will be fully retired and inaccessible after Jul 24th, 2026, 15:59 (UTC Time)” | — |

- 在 2024-12-26 至 v2 参考文献访问时间（2026-03，作为成稿时间是**推断**，见第 1 节）之间，`deepseek-chat` 对应过 6 个模型；到停用为止共 7 个。更新页只在正文里写版本名，从未提供 `deepseek-chat-0324` 这类带日期的模型 ID [W01]。
- 2025-03-24 条目说函数调用 “fixing issues from previous V3 versions”（复数）[W01]。页面在 2024-12-26 与 2025-03-24 之间没有别的 `deepseek-chat` 条目；是否有未公告的服务端更新，公开文档无法判断。
- 现在的 API 文档只列 `deepseek-flash`（服务 DeepSeek-V4.1-Flash-1017）和 `deepseek-v4-pro`（DeepSeek-V4-Pro-0813）[W07]；对话接口的 `model` 参数也只接受这两个值 [W09]。

## 3. 可锁定的开放权重（HF revision）

由 `scripts/layer2_hf_revisions.py` 通过 Hugging Face 公开 API（不登录）生成：取每个仓库 `main` 的提交历史 [H01]，找出权重分片首次完整（索引中的全部分片都在）的提交，作为“发布 revision”；比较它与当前 head 的分片集合（路径 + LFS sha256 + 大小）。全部结果和原始提交列表在 `runs/2026-11-14/layer2/`。`--check` 重新抓取后与 TSV 逐字节相同（exit 0）。

| HF 仓库 | 发布 revision（时间 UTC） | 当前 head（时间 UTC） | 分片 | 权重是否变过 | 发布后改过的文件 | generation_config.json |
| --- | --- | --- | --- | --- | --- | --- |
| deepseek-ai/DeepSeek-V3 | `dd31960ee457249502f7c6a652a30ff78e9fc792`（2024-12-26 11:17） | `e815299b0bcbac849fa540c768ef21845365c9eb`（2025-03-27） | 163，688,586,727,753 B | 否 | README、README_WEIGHTS、config.json（只删去训练用键 `aux_loss_alpha`、`pretraining_tp`、`seq_aux`）、建模代码、`inference/fp8_cast_bf16.py` | 无 |
| deepseek-ai/DeepSeek-V3-0324 | `500c51d54664c2d53011337cb84b5b353855bced`（2025-03-25 06:58） | `e9b33add76883f293d6bf61f6bd89b497e80e335`（2025-03-27） | 163，688,586,727,753 B | 否 | config.json（同样只删去上述三个训练用键）、建模代码 | 无 |
| deepseek-ai/DeepSeek-V3.1 | `6599f8e755113ef5dcf38bb8eb70364a591f7376`（2025-08-21） | `c0781d039fb7a1ba2abc4add0bdc293e92d2b8db`（2025-09-05） | 163 | 否 | README、config.json（新增 `"scale_fmt": "ue8m0"`，影响推理） | temperature 0.6, top_p 0.95 |
| deepseek-ai/DeepSeek-V3.1-Terminus | `407a1291c8e08fcb9dfd5715639c4b4487a5f079`（2025-09-22） | `19510d6dc61f79dbd925bd51ee8a9081c509a4b6`（2025-09-29） | 163 | 否 | README、`inference/kernel.py` | temperature 0.6, top_p 0.95 |
| deepseek-ai/DeepSeek-V3.2-Exp | `3f13c8c725f71bc1384fb2ddd90aea7f04b12852`（2025-09-29） | `194c67e12b1b0d6df0ef373ddcf215bc84027409`（2025-11-18） | 163 | 否 | README、`inference/model.py`（2025-11-17 “fix indexer rope”） | temperature 0.6, top_p 0.95 |
| deepseek-ai/DeepSeek-V3.2 | `c69397ecfd1fd142e90e3fbad51f4c7e40b9f3d3`（2025-12-01） | `a7e62ac04ecb2c0a54d736dc46601c5606cf10a6`（2025-12-01） | 163 | 否 | README | temperature 1.0, top_p 0.95 |

- V3 与 V3-0324 的分片清单哈希不同（`hf_revisions.tsv` 的 `shard_manifest_sha256` 列），两者是不同的权重；两者 head 的 `config.json` 只差 `transformers_version` 一项（4.33.1 vs 4.46.3）[W14][W16]，即结构相同，单看配置区分不了。基座模型 `DeepSeek-V3-Base` 是另一个仓库，不是对话模型，未列入。
- 两个 V3 仓库都公开、不需申请（`gated: false`）[W42][W43]；V3-0324 标 MIT 许可 [W43]。V3 模型卡称 “we only provide FP8 weights” [W11]，即公开的是 FP8 权重，约 689 GB。
- 这些 revision 证明的是“权重可以被精确固定”，不证明 API 当时服务的就是这些字节：DeepSeek 的 V3 发布公告只写 “Fully open-source models & papers” [W02]，V3-0324 公告写 “API usage remains unchanged” 并附 HF 链接 [W03]；没有任何页面说 API 与开放权重逐字节一致。

## 4. 即使假定是某个版本，推理配置能否复原

| 配置项 | 公开文档写了什么 | 能否复原 |
| --- | --- | --- |
| API 温度换算 | V3-0324 模型卡：API 温度在 0–1 之间时，模型温度 = 0.3 × API 温度；原文 “Thus, if you call V3 via API, temperature 1.0 equals to the model temperature 0.3.” [W12] | 论文的 0.1 在 V3-0324 期间相当于模型温度 0.03；原始 V3 的模型卡没写换算 [W11]，2024-12-26 至 2025-03-24 期间是否已有换算**未知** |
| 服务引擎 | 在线服务 “served on H800 GPUs with precision consistent with training”（矩阵乘 FP8、MLA BF16）[W20]；引擎 “Our engine is based on an early fork of vLLM”，未整体开源 [W21] | 精度可大致对齐，但引擎、批处理、核函数不可复原 |
| 系统提示 | V3-0324 模型卡说网页/App 用带日期的系统提示 [W12]；API 是否注入系统提示，文档未说 | 不确定 |
| 默认采样参数 | V3、V3-0324 仓库没有 `generation_config.json`（第 3 节）；V3.1 及以后的仓库有，但 V3.1 和 V3.2-Exp 发布后还改过推理相关文件 | V3/V3-0324 只能按论文的温度设，top_p、最大长度论文未写 |
| 后端指纹 | 对话接口返回 `system_fingerprint`：“This fingerprint represents the backend configuration that the model runs with.” [W09] | 复现包没有原始回答，拿不到 |
| 自托管 | 约 689 GB FP8 权重、671B MoE；本机为 16 GB 内存的 Apple M5（P4 记录） | 不可行；租用多卡节点需账号付费（C 级） |

## 5. 第三方托管：有没有固定快照 + 推理配置

只读公开文档，未注册、未调用。“能否与论文挂钩”一列的前提是：论文没说用了哪家（第 1 节）。

| 托管方 / 标识 | 关于锁定的说明（原文最多一句） | 日期 | 现在不注册能否用 | 能否与论文挂钩 |
| --- | --- | --- | --- | --- |
| Together AI serverless `deepseek-ai/DeepSeek-V3`、`deepseek-ai/DeepSeek-V3-0324` | 生命周期政策把同系列升级当作重定向，例子是 “Same architecture family (e.g., DeepSeek-V3 → DeepSeek-V3-0324).”；3 天通知后原 ID 自动改指新版本，旧版只能自建专用端点 [W22] | 两个 ID 现均重定向到 `DeepSeek-V3.1`；V3.1 于 2026-05-14 撤出 serverless；V3、V3-0324 的微调 2026-07-29 下线 [W22]；serverless 列表现只剩 V4 系列 [W41] | 否（专用端点需账号付费） | 否：ID 本身可被改指；页面不写 HF revision 或推理配置 |
| Fireworks `accounts/fireworks/models/deepseek-v3`、`.../deepseek-v3-0324` | 两个 ID 分开；“On-demand deployments allow you to use DeepSeek V3 on dedicated GPUs” [W23]；0324 页写 “Updated checkpoint.” [W24]；页面链接 HF 仓库，但不写 revision 和精度；Serverless 一栏为 Not Supported | 创建于 2024-12-30 [W23]、2025-03-24 [W24] | 否（按需部署需账号付费） | 否：无 revision，无推理配置 |
| DeepInfra `deepseek-ai/DeepSeek-V3` | 页面精度标签为 fp4（与 DeepSeek 发布的 FP8 不同）、需登录使用 [W25]；`DeepSeek-V3-0324` 页面返回 404 [W26]；其政策是弃用后 “Requests forwarded to a recommended replacement” [W27] | 2026-11-14 仍列出 V3 | 否 | 否：量化不同，ID 可被转发 |
| OpenRouter `deepseek/deepseek-chat`（“DeepSeek V3”，Released Dec 26, 2024） | 聚合路由：“OpenRouter routes your request to one of them”，当前提供方为 StreamLake、DeepInfra [W28] | — | 否（需账号） | 否：提供方和量化随路由变化 |
| Azure AI Foundry `DeepSeek-V3` / `DeepSeek-V3-0324`（version 1）/ `DeepSeek-V3.1`（version 1） | 有版本号与退役表 | V3 于 2025-08-31 退役，替代为 V3-0324 [W29]；V3-0324 与 V3.1 于 2026-07-13 退役 [W30] | 否（已退役） | 否 |
| GitHub Models `DeepSeek-V3` | V3-0324 于 2025-04-08 上线 [W31]；V3 弃用公告 “Please transition to DeepSeek-V3-0324” [W32] | V3 于 2025-04-11 弃用 | 否 | 否 |
| Amazon Bedrock `deepseek.v3-v1:0`（bedrock-runtime）/ `deepseek.v3.1`（bedrock-mantle） | 只有 DeepSeek-V3.1：上线 Aug 21, 2025，现为 Legacy，EOL 2027-03-30 [W33][W34]；该卡的相邻卡片是 V3.2 和 R1，未见 V3 或 V3-0324 的卡片 [W33] | — | 否（需 AWS 账号） | 否：不是 V3/V3-0324 |
| Google（原 Vertex AI，现 Gemini Enterprise Agent Platform） | 托管 DeepSeek 只列 `deepseek-v4.1-flash-maas` [W35]；V3 只能自部署 | — | 否 | 否 |
| Baseten Model APIs（V3-0324） | 弃用后 “the model ID(s) will become inactive and return an error for all requests” [W36] | 2026-04-17 公告，May 1 下线 | 否 | 否 |
| HF Inference Providers 映射 | V3 → DeepInfra（live）、Novita（error）；V3-0324 → DeepInfra（live）、Featherless（live）、Novita（error）；映射字段里没有 revision [W18][W19] | — | 否（需 HF 账号与令牌） | 否；且 DeepInfra 的 V3-0324 页面已 404 [W26]，与 “live” 不一致 |
| NVIDIA NIM | 未深入：2026-11-14 一次网页检索只见 V3.1-Terminus、V3.2-Exp 的 NGC 容器，未见 V3/V3-0324；NGC 详情需登录。**未核实** | — | — | — |

小结：没有任何一家公开记录“某个 V3 模型 ID 对应哪个 HF revision + 哪套推理配置”；还在服务的要么量化不同（DeepInfra fp4），要么是路由（OpenRouter），要么只能付费自建（Together 专用端点、Fireworks 按需部署）；其余都已退役或重定向。

## 6. 公开文档能核实什么、不能核实什么

| 问题 | 能否核实 | 依据 |
| --- | --- | --- |
| `deepseek-chat` 各时期指向哪个模型 | 能（按官方更新页的日期） | [W01]–[W04] |
| 各开放权重的精确 revision、发布后权重是否改过 | 能（已核实，未改过） | [H01]、`hf_revisions.tsv` |
| API 服务的权重与 HF 权重逐字节相同 | 不能（无任何文档声明） | [W02][W03][W11] |
| API 的推理引擎、温度换算、系统提示 | 部分（精度和 V3-0324 期间的温度换算有文档，引擎不公开） | [W12][W20][W21] |
| 论文的运行日期、端点、模型 ID | 不能（论文、复现包、作者公开仓库都没有） | [P1][P2][W39] |
| 论文走的是官方 API 还是第三方 | 不能（文件名只是推断，作者工具支持多家） | [W28][W40] |
| 现在还能否调用论文时期的服务 | 不能（官方名称已停用，第三方多已退役或重定向） | [W04][W22][W29][W30][W32] |

## 7. 影响与什么情况下结论会变

- H4：第二层（DeepSeek V3 原模型复跑）不跑，不做预算预检；第三层照常，DeepSeek 若出现一律标 contemporary model，不与表 1 逐格比较。
- 结论会变的唯一途径是作者提供运行日期、端点和模型字符串（最好附原始回答或 `system_fingerprint`）。问题已在 `outreach/erratum_draft.md` 中起草（未发送，发送属 C 级）。即使拿到答案，例如“2025-01 用官方 `deepseek-chat`”，能做的也只是“同一开放权重 `DeepSeek-V3@dd31960…`、不同服务栈”的近似复跑，需单独标注、不能称为原模型复现（**想法**；报告口径属 B 级，届时再定）。
- 不做的事（**想法**，未实施）：用论文汇总数字反推是哪个版本。复现包只有 RQ4 的汇总计数，没有逐条回答，无法做行为指纹比对；用付费调用去比对也拿不到已停用的服务。

## 8. 来源（全部于 2026-11-14 NZDT / 2026-11-13 UTC 访问；sha256 与本地副本见 `runs/2026-11-14/layer2/web_sources.tsv`，副本在仓库外 `~/data/oracle-replication/layer2_web/2026-11-14/`）

论文与复现包：
- [P1] arXiv 2410.21136v2：https://arxiv.org/abs/2410.21136v2（本地副本 `~/data/oracle-replication/paper/2410.21136v2.pdf`，P1 于 2026-11-13 下载，本次重读第 10、24 页）
- [P2] Zenodo 记录 23347378：https://doi.org/10.5281/zenodo.23347378（本地 `~/data/oracle-replication/23347378/`，见 `docs/data_manifest.md`）

Hugging Face 公开 API（由脚本读取，结果在 `runs/2026-11-14/layer2/`）：
- [H01] 提交历史：`https://huggingface.co/api/models/deepseek-ai/<repo>/commits/main`；文件树：`https://huggingface.co/api/models/deepseek-ai/<repo>/tree/<rev>?recursive=true`；原始文件：`https://huggingface.co/deepseek-ai/<repo>/raw/<rev>/<path>`（repo 为第 3 节六个仓库）

网页（编号与 `web_sources.tsv` 一致）：
- [W01] https://api-docs.deepseek.com/updates
- [W02] https://api-docs.deepseek.com/news/news1226
- [W03] https://api-docs.deepseek.com/news/news250325
- [W04] https://api-docs.deepseek.com/news/news260424
- [W05] https://api-docs.deepseek.com/news/news260910
- [W06] https://api-docs.deepseek.com/news/news261017
- [W07] https://api-docs.deepseek.com/quick_start/pricing
- [W08] https://api-docs.deepseek.com/quick_start/parameter_settings（已读，正文未引用）
- [W09] https://api-docs.deepseek.com/api/create-chat-completion
- [W10] https://api-docs.deepseek.com/api/list-models（已读，正文未引用）
- [W11] https://huggingface.co/deepseek-ai/DeepSeek-V3/raw/e815299b0bcbac849fa540c768ef21845365c9eb/README.md
- [W12] https://huggingface.co/deepseek-ai/DeepSeek-V3-0324/raw/e9b33add76883f293d6bf61f6bd89b497e80e335/README.md
- [W13]–[W16] 两个 V3 仓库在发布与 head revision 的 `config.json`（URL 见 TSV）
- [W17] https://huggingface.co/api/models?author=deepseek-ai&limit=200&full=false
- [W18] https://huggingface.co/api/models/deepseek-ai/DeepSeek-V3?expand[]=inferenceProviderMapping&expand[]=createdAt&expand[]=lastModified&expand[]=sha
- [W19] https://huggingface.co/api/models/deepseek-ai/DeepSeek-V3-0324?expand[]=inferenceProviderMapping&expand[]=createdAt&expand[]=lastModified&expand[]=sha
- [W20] https://raw.githubusercontent.com/deepseek-ai/open-infra-index/HEAD/202502OpenSourceWeek/day_6_one_more_thing_deepseekV3R1_inference_system_overview.md（文件提交于 2025-03-01）
- [W21] https://raw.githubusercontent.com/deepseek-ai/open-infra-index/HEAD/OpenSourcing_DeepSeek_Inference_Engine/README.md（最后提交 2025-04-14）
- [W22] https://docs.together.ai/docs/deprecations.md
- [W23] https://fireworks.ai/models/fireworks/deepseek-v3
- [W24] https://fireworks.ai/models/fireworks/deepseek-v3-0324
- [W25] https://deepinfra.com/deepseek-ai/DeepSeek-V3
- [W26] https://deepinfra.com/deepseek-ai/DeepSeek-V3-0324（返回 HTTP 404）
- [W27] https://deepinfra.com/blog/model-deprecation-llm-apps
- [W28] https://openrouter.ai/deepseek/deepseek-chat
- [W29] https://learn.microsoft.com/en-us/azure/foundry/openai/concepts/retired-models
- [W30] https://learn.microsoft.com/en-us/azure/foundry/openai/concepts/model-retirement-schedule
- [W31] https://github.blog/changelog/2025-04-08-deepseek-v3-0324-is-now-generally-available-in-github-models/
- [W32] https://github.blog/changelog/2025-04-11-deepseek-v3-is-now-deprecated-in-github-models/
- [W33] https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-deepseek-deepseek-v3-1.html
- [W34] https://docs.aws.amazon.com/bedrock/latest/userguide/model-lifecycle-legacy.html
- [W35] https://cloud.google.com/vertex-ai/generative-ai/docs/maas/deepseek（跳转到 https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/maas/deepseek）
- [W36] https://www.baseten.co/resources/changelog/model-api-deprecation-notice-deepseek-v3-0324-glm-46/
- [W37] https://arxiv.org/pdf/2601.09695v1
- [W38] https://arxiv.org/pdf/2601.09695v2
- [W39] https://api.github.com/users/michaelkonstantinou/repos?per_page=100
- [W40] https://raw.githubusercontent.com/michaelkonstantinou/yate-java/HEAD/README.md
- [W41] https://docs.together.ai/docs/serverless-models.md
- [W42] https://huggingface.co/api/models/deepseek-ai/DeepSeek-V3
- [W43] https://huggingface.co/api/models/deepseek-ai/DeepSeek-V3-0324
- [W44] https://arxiv.org/abs/2601.09695

## 9. 其他原模型（P9 顺带记录，未深入，未重新核实）

- GPT-3.5-turbo：OpenAI 页面列出 gpt-3.5-turbo-0125、-1106；论文未写快照。
- GPT-4o-mini：唯一快照 gpt-4o-mini-2024-07-18，页面标 Deprecated。
- GPT-5-mini：gpt-5-mini-2025-08-07，页面标 Deprecated；论文未写推理强度。
- Codestral：Mistral 模型页显示 codestral-2405 已于 2025-06-16 退役、codestral-2501 于 2025-11-30 退役；Codestral-22B-v0.1 权重在 HF（MNPL-0.1 许可）。论文参考文献引的是 “Codestral 22B Model” 的第三方页面 [P1]，仍未写所用 API 版本。
- 这些只是可访问性记录（P9，2026-11-13 读取）；是否对它们做第二层不在本任务范围。

## 10. GPT-4o-mini: 计划中的第二层复跑，快照为推断（LAYER2-RUN-PREP，2026-11-17）

状态：计划（代码与 mock 测试已实施、已验证；没有任何提交，没有任何结果）。上面第 0 节对 DeepSeek V3 的结论不变。
更新（LAYER2-GATE-FIX，2026-11-19，未看到任何第二层结果）：运行已由作者按本次运行自己的闸门（2026-11-18）启动，于 2026-11-19 完成（`reports/layer2_run_2026-11-18.md`，只有结构计数，不与论文比较）；分析尚未运行，没有计算任何解码闸门、格或比较。分析规则（代码里已有的规则，逐条注明文件与行号）与作者的命令顺序见 `replication/layer2_analysis_rules.md`：由作者本人依次运行 `make layer2-gate` → `make layer2-audit-sheet`（有待审字符串时）→ 按 `protocol.md` §9 “H2(a) labelling rule” 填 `audit` 列 → `make layer2-audit-apply` 并提交 `oracle_cls/decode_map_d2.tsv` → `make layer2-gate` → `make layer2-report`，每条带 `L2_RUN=runs/2026-11-18/layer2-gpt4omini`。
更新（REPL-STALE-STATUS，2026-11-24；取代本节状态行中的“没有任何提交，没有任何结果”和上一条更新中的“分析尚未运行，没有计算任何解码闸门、格或比较”，两句原样保留；本条不写任何付费运行的数字）：分析已经运行，已结束。顺序如下：作者本人在盲审表上对待审的解码字符串做了标记；随后按作者 2026-11-20 09:59 NZ 的说明（取代上一条中“由作者本人运行”的安排），apply（把作者的标记读回 `oracle_cls/decode_map_d2.tsv`，该表以提交 `72a16e2` 提交，2026-11-20 10:07 NZDT）、闸门与完整报告三步依次被运行（2026-11-20 10:08 NZDT）。运行的批次已全部结算，没有在途或待结算的批次。结果的文字写在 `REPORT.md` §3.1 与 §5 第 6 项；报告文件在运行目录 `runs/2026-11-18/layer2-gpt4omini/`（未提交）。仍待：提交运行目录的小文件与一份 `run_manifest.json`（`replication/layer2_analysis_rules.md` §13，G11 未完成部分）。

- 作者决定（2026-11-17 ~21:00）：论文没有写 GPT-4o-mini 的快照；`gpt-4o-mini-2024-07-18` 是 OpenAI 公开模型列表上唯一的快照，本仓库把它当作论文所用的版本。这是我们从公开模型列表做出的推断，不是作者的陈述。每一行、每份报告都标 **layer 2 (snapshot by inference)**。
- author note（2026-11-17 ~22:35）：本次运行上限 US$45；论文完整设计登记为一个计划，先核心、后尾部（WC+WA 的 PV3）；尾部只看预算闸门（按实测花费）是否通过；闸门会拒绝时停下报告给作者，不自动丢弃任何格；输出上限 32 token 作为偏差记录，报告给出止于上限的比例，超过 1% 写在开头，看到输出后不改上限；每份报告写明记录是本仓库按种子抽的样本，不是论文未公开的记录；按最低用量等级计划批次，先主比较，再一致性判据的格，再其余；2026-11-20 之前、作者预付并写入密钥之前不提交。
- 依据：内部备忘及其审查；协议 `protocol.md` §2、§3.3、§9 H4；偏差 D21；代码 `oracle_cls/layer2.py`、`oracle_cls/layer2_client.py`、`scripts/layer2_run.py`、`scripts/layer2_analyse.py`；本地精确 token 计数与费用表 `runs/2026-11-17/LAYER2-RUN-PREP/prep/`。
- 原模型的服务配置（推理栈）仍无法锁定，也无法与论文运行时比较；这是方法差异，写在每份报告里。
