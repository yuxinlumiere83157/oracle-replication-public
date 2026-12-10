# Budget — classification task (RQ1/RQ2)

Status: **Implemented** (estimates; P4, 2026-11-13). No paid API was called. Re-run with
`make budget` (estimate step) after any change of sample, prompt or prices; every paid batch still needs
`ops/budget_check.py check` (workspace `oracle`, cap $115) and `record`.

## 1. Measured tokens per item (local run)

Per-item input/output tokens are recorded for every sample in `runs/<date>/<run>/samples.tsv`
(columns `input_tokens`, `output_tokens`, `reasoning_tokens`, `prompt_chars`) and summed in `run_manifest.json`.

Local anchor run `runs/2026-11-13/local-qwen2.5-coder-1.5b/` (Qwen2.5-Coder-1.5B-Instruct @ 2e1fd397…, 16 items × 3 PVs,
length-capped subset, D8):

| PV | prompts | input tokens (Qwen, incl. chat template) | output tokens | output per prompt |
|---|---|---|---|---|
| PV1 | 16 | 4,317 | 32 | 2 (one word + end token) |
| PV2 | 16 | 4,847 | 32 | 2 |
| PV3 | 16 | 23,477 | 32 | 2 |
| total | 48 | 32,641 | 96 | 2 |

The repeat run `runs/2026-11-13/local-203423/` (same seed, after commit) reproduced every answer and token count.
The mock run (`make smoke`) reports Inspect's mock token counts only; they are not used for budgeting.

## 2. Tokens for the full task (calibrated estimate)

Volume: the paper's design applied to our seeded sample (D3) = **88,524 items × 3 PVs = 265,572 prompts per model**
(RQ1 85,524 items; RQ2 3 × 1,000).

Calibration (`runs/2026-11-13/budget/calibration.tsv`): the first 50 items per scenario (CC+CA, WC+CA, CC+WA, WC+WA,
RQ2-original) in seeded rank order, no length cap, 250 items × 3 PVs tokenised with the pinned Qwen tokenizer and
tiktoken `o200k_base`. Characters per token: Qwen 4.26 (PV1) / 4.22 (PV2) / 4.94 (PV3); o200k 4.27 / 4.23 / 4.82.
Applied to the character counts of all 88,524 items (`sample_manifest.tsv.gz`, rendered prompt length per PV):

| | PV1 | PV2 | PV3 | total |
|---|---|---|---|---|
| input tokens (Qwen) | 18.4M | 24.3M | 309.3M | **352.0M** |
| mean per prompt, RQ1 (Qwen, + 45 chat-template tokens) | 251 | 316 | 3,442 | |
| mean per prompt, RQ2 | 296 | 400 | 6,291 | |

PV3 (full class under test) is 88% of all input tokens. Output: one word (2 tokens measured locally; budget assumes 5
for Claude) unless the model thinks.

Claude tokenizers are not available offline: Claude input = Qwen tokens × 1.0 (low) or × 1.3 (high; `ops/budget.yaml`
notes "+30% text possible"). The 20–50 item pilot must replace this with measured `input_tokens` (PLAN B3).

## 3. Full task cost per model (paper design, 265,572 prompts)

Prices: Claude from `ops/budget.yaml` (USD per M tokens; `prices_verified: false` — re-check the official pricing page
before any batch); Batches = 50% (`batch_discount`). Margins = +10% retry, +15% buffer (budget_check defaults).
Output = 5 tokens per prompt (no thinking). Source: `runs/2026-11-13/budget/estimate.md` (full table incl. thinking
variants of 256 and 1,024 tokens per prompt).

| model | in / out $/M | standard USD (low – high drift) | Message Batches USD | Batches + margins |
|---|---|---|---|---|
| claude-fable-5-2 | 8 / 40 | 2,869 – 3,713 | 1,434 – 1,857 | 1,814 – 2,349 |
| claude-opus-5-5 | 4 / 20 | 1,434 – 1,857 | 717 – 928 | 907 – 1,174 |
| claude-sonnet-5-5 | 2 / 10 | 717 – 928 | 359 – 464 | 454 – 587 |
| claude-haiku-5-5 | 0.10 / 0.50 | 36 – 46 | 18 – 23 | 23 – 29 |

With thinking the output term dominates quickly: e.g. Opus 5.5 with ~1,024 billed thinking tokens per prompt,
Batches, low drift: 3,423 USD.

Other models (o200k token counts, 5 output tokens; **prices are unverified assumptions** in
`scripts/estimate_budget.py:PRICE_ASSUMPTIONS`, not checked against current price pages in this task):

| model (paper's original family) | assumed in / out $/M | standard USD | 50% batch USD (only if the provider offers one) |
|---|---|---|---|
| gpt-4o-mini | 0.15 / 0.60 | 55 | 27 |
| gpt-3.5-turbo-0125 | 0.50 / 1.50 | 182 | 91 |
| deepseek-chat (V3) | 0.27 / 1.10 | 99 | 49 |
| codestral | 0.30 / 0.90 | 109 | 55 |
| local anchor (Qwen2.5-Coder-1.5B, this Mac) | — | 0 (electricity) | — |

The `deepseek-chat` row prices the paper's original model family for the paper-design estimate above; it is not the
comparator. The id `deepseek-chat` was retired by the provider on 2026-07-24. Since ORACLE-NONCL-PREP
(2026-11-16) the contemporary comparator sends `deepseek-flash`, planned at the provider's
documented peak price 0.30 / 1.20 per M tokens (off-peak 0.15 / 0.60; `oracle_cls/noncl.py` `PRICE_ASSUMED`); its batch
costs are $2.01 expected, $3.40 worst at full design size. This table was not re-run.

Local anchor throughput (measured, MPS bf16, Inspect "total time" per task): PV1 23 s, PV2 18 s, PV3 21 s for 16
prompts each (PV3 prompts up to 3.1k tokens), i.e. ≈1–1.5 s per prompt at these lengths. Prompts beyond ~30k tokens (largest PV3 classes, 104k chars) were not tested on this machine; a full
local run would need a length cut-off or chunking decision (P10 step 5: stratified subsample, ratio recorded).

**Conclusion:** the paper's full design does not fit the $115 `oracle` workspace for any Claude tier except Haiku 5.5;
the protocol uses a sub-sample (below).

## 4. Recommended design cost (protocol.md §5; B-LADDER)

Pilot (week 2): 50 RQ1 items (12–13 per scenario) × 3 PVs = 150 prompts per model for Opus 5.5, Haiku 5.5, Fable 5.2.
Main (week 3): 300 items per scenario × 3 PVs (same items in every PV) + 10% PV1 repeat = 3,720 prompts per model for
the four tiers. Batches, margins included (`estimate.md`, "Recommended designs"):

| billed output per prompt | pilot, 3 models | main, Fable | main, Opus | main, Sonnet | main, Haiku | **total** |
|---|---|---|---|---|---|---|
| 5 (no thinking), low – high drift | 1.6 – 2.0 | 25.0 – 32.3 | 12.5 – 16.2 | 6.2 – 8.1 | 0.3 – 0.4 | **45.6 – 59.0** |
| ~256 thinking | 3.0 – 3.5 | 48.6 – 55.9 | 24.3 – 28.0 | 12.2 – 14.0 | 0.6 – 0.7 | **88.6 – 102.1** |
| ~1,500 thinking (PLAN: Fable thinking always on, +1–2K) | 10.1 – 10.6 | 165.7 – 173.0 | 82.8 – 86.5 | 41.4 – 43.3 | 2.1 – 2.2 | 302.1 – 315.6 |

Reading: without thinking (or with minimal thinking) the full ladder fits the $115 cap with room for B-AUDIT
(≈$5–10) and X-LIT (≈$2–5). Fable 5.2 with always-on thinking of ~1.5K tokens does not: Fable alone would need
≈$166–173 for the main design. Plan (B-level, in protocol.md §5): run Haiku/Sonnet/Opus at the lowest available
effort and measure Fable's real thinking tokens in the pilot; then size Fable's main sample to the remaining cap via
`ops/budget_check.py` (its shrink order is Sonnet/Haiku, then Opus, Fable last — with these numbers Fable is the
only tier that cannot fit at 300/cell, so its cell size is the variable; e.g. at ~1.5K thinking:
$115 − pilot 10.6 − Opus/Sonnet/Haiku without thinking 24.7 − B-AUDIT 10 − X-LIT 5 ≈ $65, at ≈$0.144 per Fable item
(3 PVs + repeat share, high drift) ≈ 450 items ≈ 110 per scenario).

## 4a. P5 revision (paired design, fixed settings; no new prices or token measurements)
- Main design size is unchanged: 300 pairs = 1,200 items (300 per scenario) × 3 PVs + repeat; pilot 52 items.
- **Correction:** the "no thinking" rows above assumed Opus 5.5 can run without thinking; it cannot (thinking is always
  on, effort is the only control; protocol §6). Opus 5.5 main should be read from the "~256 thinking" row
  (≈ $24.3–28.0) until the pilot measures its thinking tokens at effort low; the "no thinking" total of $45.6–59.0 is
  therefore too low by about $12 (Opus 12.5–16.2 → 24.3–28.0), before Fable's measured thinking.
- Added, Haiku 5.5 only: +700 pairs (1,400 CA items × 3 PVs = 4,200 prompts) — about the size of Haiku's main run
  (≈ $0.3–0.4 at no thinking, Haiku 5.5 runs with thinking disabled); PV0 control (1,000 prompts, short) and 100
  GitBug-Java RQ2-original items × 3 PVs: well under $0.5 together at Haiku prices (estimate from the per-prompt means
  in §2, not recomputed by `make budget`).
- Fable 5.2 now runs at effort low (was: API default high); its billed thinking per prompt is still unknown and is the
  pilot's main measurement.

## 4b. P10 pilot plan (dry run, no model call; `make pilot-plan` → `runs/2026-11-13/pilot-plan/`)
Pilot stage (52 items; Opus 5.5 and Fable 5.2 PV1–PV3 = 156 requests each, Haiku 5.5 PV0–PV3 = 208), Batches, budget_check
margins (+10% retry, +15% buffer), prices from `ops/budget.yaml` (**unverified**). Input per request = rendered
characters / calibrated Qwen chars-per-token × 1.3 (≈ 1,272 tokens for PV1–PV3, ≈ 999 incl. PV0); billed output per
request = 5 (Haiku) or an assumed 2,000 (always-thinking tiers at effort low; PLAN: +1–2K).

| model | requests | expected USD | worst case USD (every request bills max_tokens) |
|---|---|---|---|
| claude-opus-5-5 | 156 | 4.45 | 16.67 (8,192 output) |
| claude-haiku-5-5 | 208 | 0.01 | 0.03 (256 output) |
| claude-fable-5-2 | 156 | 8.90 | 33.34 (8,192 output) |
| total | 520 | **13.36** (≤ task cap $25: ok) | **50.03** (> $25: budget_check proposes shrinking) |

`ops/budget_check.py check --dry-run` also lists the closed gates (date before 2026-11-20, three author prerequisites,
`prices_verified: false`), so no approval can be issued yet. The pilot therefore runs
Haiku and Opus first and re-checks Fable with Opus's measured thinking tokens. After the pilot, `make ladder-budget`
writes the measured-token budget for the four tiers to `results/budget.md`.

## 4c. Every paid batch (READY-ORACLE, 2026-11-14)
Every paid batch (pilot per tier, expansion per tier, effort sweep, RQ2
anonymisation, non-Claude comparator; B-GEN-PILOT later) is planned with expected and worst-case tokens (thinking explicit), cost
at the current prices and the allocation the planner would choose; each batch is one command, `make batch-<name>`.

## 5. Open points
- Claude prices and Haiku 5.5's listed $0.10/$0.50 come from `ops/budget.yaml` (unverified); re-check before the pilot.
- Claude token counts are Qwen-based estimates; the pilot replaces them with measured counts (`input_tokens`,
  `output_tokens`, `reasoning_tokens` per sample).
- Non-Claude contemporary model: no budget exists in the Claude workspace; it needs its own capped account (author
  action, PLAN P10 step 6). Not costed beyond the table above.
- Refusals in bio / frontier_llm / reasoning_extraction are billed; the pilot refusal rate feeds the margin.
