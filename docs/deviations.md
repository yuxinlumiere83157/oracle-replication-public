# Deviations and implementation choices — classification task (RQ1/RQ2)

Status: **Implemented** (P4, 2026-11-13; P5 revision 2026-11-13 adds D4a, D13–D15 and marks D4, D7, D11 as superseded or updated after a review; P10 2026-11-13 adds D16–D17; READY-ORACLE 2026-11-14 adds D18; D19 FRESH-PROBE-PREP; ORACLE-NONCL-PREP 2026-11-16 adds D20 and marks the id part of D18 item 4 superseded). Each entry: what the paper says (arXiv 2410.21136 v2), what we do, why, and
what it can change. "Choice" = the paper is silent and we had to decide (A-level, reason given); "Deviation" = we
knowingly differ from what the paper states. Code references are to `oracle_cls/`. Update this file, never rewrite
history: superseded entries are marked, not deleted.

Update (REPL-WRITEUPS, 2026-12-01; the status above is kept as written): LAYER2-RUN-PREP (2026-11-17) added D21
and PAID-H2 (2026-12-01) added D22. D21 had no row in the table below; REPL-WRITEUPS added it. D21's status line is
updated in its own section. No entry was changed or removed.

Update (PAID-PERMODEL, 2026-12-01): D24 added (row and section); D23 is unchanged.

Update (P9-CAP-15, 2026-12-02): D25 added (row and section); D18 item 3 carries a dated marker; no other entry changed.

Update (SONNET-NM-ORACLE, 2026-12-02): D24 gains a dated note (Sonnet 5.5 not measured)
and its table row a dated marker; no other entry changed.

Update (B1-TASKCAP, 2026-12-02): D26 added (row and section); D18 item 1 carries a dated marker; no other entry
changed.

Update (X-FORMAT-BUILD, 2026-12-03): D29 added (row and section); no other entry changed.
Update (X3-BUILD, 2026-12-07): dated amendment to D29 (items 4, 6, 7, 10; the X3 stage); no other entry changed.
Update (B1-REVERT, 2026-12-07): D26 gains a dated end note (the switch ended; task caps bind again) and its table row
and D18 item 1 marker a dated marker; no other entry changed.

| ID | Topic | Type | Short |
|---|---|---|---|
| D1 | Prompt rendering | Choice | Figure 3a slots in order, blank-line separated, no slot names, no system message |
| D2 | Instruction text | Faithful | verbatim v2 Figure 3a |
| D3 | Record filter and ≤1000 sampling | Choice | per repo × scenario, seeded hash rank; RQ2 variants sampled independently |
| D4 | Answer decoding | Choice | rule set `d1` + per-run unique-answer audit table |
| D5 | Aggregation | Choice | report pooled and per-repository mean; paper's "Overall" not reproducible exactly |
| D6 | Sampling settings | Deviation (model-dependent) | temperature 0.1 where settable; Claude: not settable / thinking; HF: generation_config defaults |
| D7 | Output length | Choice | max_tokens = 16 |
| D8 | Local smoke subset | Deviation | 16 items, PV3 prompt ≤ 16,000 chars (length-biased) |
| D9 | Models | Deviation | original models not run here; local anchor is Qwen2.5-Coder-1.5B-Instruct |
| D10 | WC+WA construction | Data observation | WC+WA = CC+WA assertions re-paired with unrelated test prefixes |
| D11 | Refusals and unparsed answers | Choice | separate counts, three denominators |
| D12 | Chat template of the local model | Deviation (local only) | Qwen template injects its default system message |
| D4a | Answer decoding d2 (P5) | Choice | whole answer must be one known word; everything else waits for a blind human audit table; gate H2 |
| D13 | Fixed per-model settings (P5) | Choice | effort low for all Claude tiers; thinking off where allowed; max_tokens 256 / 8,192; temperature not sent |
| D14 | Paired design (P5) | Choice | CC+CA/WC+CA pairs by test, one mutant per test, identical-MUT mutants excluded; stratified disjoint stages |
| D15 | PV0 no-code control (P5) | Added variation | test prefix + instruction + assertion; not in any verdict |
| D16 | Claude request parameters as sent (P10) | Deviation (model-dependent) | temperature 0.1 not settable on Claude 5.x; effort `low` + thinking setting per tier instead; Batches; no fallbacks |
| D17 | Local anchor on the main paired stage (P10) | Choice | full main stage (1,200 items × PV0–PV3), no subsample needed; sizing measured first |
| D18 | Paid-batch sizing, effort sweep, RQ2 re-run and comparator settings (READY-ORACLE) | Choice | budget-driven sizes in whole units (PLAN shrink order); effort sweep on Haiku 5.5; RQ2 on the package's variants; comparator thinking off |
| D19 | Post-cutoff fresh-sample probe (FRESH-PROBE-PREP, FRESH-PROBE-EXEC, FRESH-REV) | Added stratum | fix commits dated ≥ 2026-07-01, execution-checked, with a matched pre-cutoff control; descriptive only |
| D20 | Non-Claude comparator id, version record and request check (ORACLE-NONCL-PREP) | Choice | sends `deepseek-flash` (placeholder `deepseek-chat` retired 2026-07-24, never sent); documented version read before / after each sub-run, C3 "crossing versions" rule; per-response system_fingerprint; request checked; "temperature 0.1 sent" |
| D21 | Layer-2 rerun of GPT-4o-mini (LAYER2-RUN-PREP) | Deviation and choices | `gpt-4o-mini-2024-07-18` sent (snapshot by inference); output cap 32 tokens; no seed; no system message, temperature 0.1 sent; Batch serving; framing tokens measured on wave 0; §3.3 bands applied to RQ2 as an extension; seeded records (D3); one plan under the author's US$45 cap |
| D22 | Decode audit of the pilot and layer-3 runs by models (PAID-H2) | Deviation (auditor) | blind two-model audit in place of the human audit while the author is away; rows labelled; strict reading reported beside it; author audit replaces it |
| D23 | Appended answer-format line, template `cls-v2` (PAID-FORMAT) | Deviation (prompt, layer 3 only) | `cls-v1` plus one final line naming the two answer words; decoder, settings and gate unchanged; layer 2 keeps `cls-v1` |
| D24 | Per-model pilot gate; Fable 5.2 not measured; Sonnet 5.5 piloted (PAID-PERMODEL) | Deviation (panel and gate reading, layer 3 only) | each model proceeds on its own cls-v2 pilot gate; Fable has no main-stage run; Sonnet gets its own pilot; no limit, template, setting or allocation rule changed (dated note 2026-12-02: Sonnet 5.5 not measured after its own pilot failed H2) |
| D25 | P9-step5 task cap US$10 → US$15 for the RQ2 re-run (P9-CAP-15; author note 2026-12-02 03:26 NZDT) | Deviation (budget, RQ2 only) | the registered RQ2 size is kept instead of shrinking it after the canary measured longer outputs than planned; decided before any RQ2 result was read; workspace cap US$115 unchanged |
| D26 | Task caps not binding while the oracle workspace has money left (B1-TASKCAP; author standing authorisation 2026-12-02 13:49 NZDT item 1) | Deviation (budget, oracle layer 3) | `TASK_CAPS_BIND = False`: the limit is the workspace money left after the hold-backs; cap values, hold-backs, allocation and shrink rule, bound check, canary, registered sizes and `ops/budget_check.py` unchanged; dated end 11 Dec 2026 NZ (author authorisation); rests on the fresh-opus canary's cost only; no fresh-probe result read for it; *ended 2026-12-07 (B1-REVERT): caps bind again* |
| D27 | RQ2 re-run completed to the registered 400 records per variant in a second submission (B2; author standing authorisation 2026-12-02 13:49 NZDT) | Deviation (execution, RQ2 only) | records 102–400 per variant sent as batch `rq2-anon-rest` and read with the k = 101 run of 2026-12-02 as one sample; same frozen file (hash pinned), model, settings, template; both parts re-scored under one decoder and audit table; k = 101 reported beside it |
| D28 | U1: protocol §3.4 paid-tier unpaired run on Haiku 5.5, and its comparator (U1-BUILD; dated 2026-12-02) | Deviation (execution and analysis reading, §3.4 secondary analysis only) | the paid-tier arm of §3.4, skipped for budget so far, runs on Haiku 5.5 (cls-v2) over every CC+CA and WC+CA record of the frozen ≤1000 manifest (129,321 requests, all or nothing, 31 sub-runs); comparator named: Haiku's registered paired Δ by §3.1 on the §5.2 pair set (1,000 pairs, cls-v2); the difference is one descriptive subtraction with no interval; descriptive, no statement |
| D29 | X-FORMAT: exploratory supplement for Sonnet 5.5 and Fable 5.2 (X-FORMAT-BUILD; dated 2026-12-03; X3 amendment 2026-12-07) | Work outside the protocol (exploratory, layer 3 only) | template `cls-x1` (cls-v1 rendering + a final-line instruction), rule `x1`, Sonnet cap 1,024 for X runs, X1 / X2 / extension sized under the DD-127 ceiling, X-gate (never H2), dates 8 / 9 Dec NZ; nothing registered changes; departs from two §9 sentences that stay in force |
| D31 | Registered X-FORMAT confirmation sample for Fable 5.2 under `cls-x1` (XC-BUILD; dated 2026-12-08) | Registered follow-up with an adjusted answer format (layer 3, Fable 5.2 only) | 288 pairs never sent to Fable in any X run (floor 110), fixed hash order, pinned; template, rule, scorer, settings of the X runs; canary then tranches with W(step) ≤ R − 2.00, cumulative stop at P_F, last day 14 Dec NZ; analysed alone by the registered estimator, interval and layer-3 statement rule; D24 unchanged, X discovery stays exploratory, no pooling |

## D1 Prompt rendering — Choice
Paper: Figure 3a lists slots `[Class Under Test]` (PV3 only), `[Method Under Test]` ("If applicable, the docstring is
prepended"), `[Test Prefix]`, `[Instruction]`, `[Assertion]`; §3.5: "each dataset record was executed in an independent
session". Separators, whether the bracketed slot names were printed, and any system message are not given (P1:
`docs/feasibility.md`, missing item 4).
Ours (`prompt.py`, template `cls-v1`, `prompts/classification_cls-v1.md`): one user message; slots in the figure's
order; one blank line between slots; docstring and MUT joined by a newline; slot names not printed (the figure's slot
contents are descriptions, e.g. "Complete class under test (included only in Prompt Variation 3)"); no system message;
one fresh conversation per prompt.
Why: closest literal reading of the figure; no added text that the paper does not show.
Impact: unknown; formatting can shift accuracy by a few points. Any alternative rendering must be a new template
version run on all compared models.

## D2 Instruction text — Faithful
"You are a professional who writes Java test methods. Given the previous data, is the following assertion correct?
Answer with only one word" — verbatim v2 Figure 3a (v1 §III-B ends with a period; we follow v2).
Note for Claude runs: the prompt asks for no reasoning output, so no `reasoning_extraction` risk from field names.
Dated note 2026-12-01 (D23): the instruction text stays verbatim in every template, so D2 stays "Faithful". For
layer 3 it is no longer the last text the model reads: template `cls-v2` appends one answer-format line after the
assertion, recorded as its own deviation D23. Layer 2 keeps `cls-v1`.

## D3 Record filter and ≤1000 sampling — Choice
Paper (§3.4.3): records missing any of cut / docstring / mut excluded for all PVs; "a maximum limit of using only 1000
records from each case"; all PVs use the same records; async_http_client dropped. No IDs, seed or script published.
Ours (`data.py`, `scripts/build_sample.py`):
- filter: cut, docstring, mut non-empty and not "nan"; additionally tp and assertion non-empty (removed 0 records:
  filtered counts equal P1's counts, e.g. CC+CA 303,412);
- cap: ≤1000 **per repository × scenario** (P1 A-level reading: gives 21,125 CC+CA items vs the paper's 21,115
  generation tests, Figure 5);
- selection: rank every filtered record by sha256("p4-2026-11-13|<repo>|<scenario>|<ordinal>") and keep the 1000
  smallest; `ordinal` = 0-based record position in its CSV. Order-independent and re-runnable;
- RQ2 (GitBug-Java): 1000 per variant (original / anonymous names / names+vars), each sampled independently, because
  the three files have different record counts (3,717 / 3,651 / 3,526) and no shared key was established; the paper
  says "1000 test prefixes" without saying whether the variants share them;
- excluded: async_http_client.
Result (`runs/2026-11-13/sample/`): 88,524 items = RQ1 85,524 (CC+CA 21,125; WC+CA 21,982; CC+WA 21,469;
WC+WA 20,948) + RQ2 3,000; ids sha256 `244552802d19cb22…`; `experiment_case` value matched the file suffix in every
record (0 mismatches, `sample_summary.tsv`).
Impact: our records are not the paper's records; any per-cell comparison carries sampling difference. Later runs
(pilot/main) draw sub-samples from this manifest in rank order (`scripts/select_items.py`), so they are nested and
reproducible.

## D4 Answer decoding — Choice
Paper: binary answer expected ("e.g. True/False, Correct/Incorrect", §3.3); "we manually checked that all unique
answers given by the models were decoded correctly, and fixed any mistakes found" (§6.2). Table not published.
Ours (`decode.py`, version `d1`): lower-case, strip markdown/punctuation; first word in
{correct, true, yes, valid, right, pass, passes, accurate} → correct; in {incorrect, false, no, invalid, wrong, fail,
fails, inaccurate, incorrectly} or "not correct/true/valid/right" → incorrect; otherwise, if the answer contains words
of only one class → that class; else unparsed. Every run writes `unique_answers.tsv` (answer, decoded label, count,
empty `audit` column) so the §6.2 manual check can be repeated; a changed rule gets a new version (`d2`) and is
applied to all models of a comparison.
Local run: all 48 answers decoded (unique answers: true/True/false/False/Yes), 0 unparsed.
**Superseded by D4a (P5):** the keyword fallback (rule 3) inverted answers such as "No issues" and "Yes, it is wrong"
(review finding 6). d1 is kept in code as `decode_d1` only to re-read P4 runs.

## D5 Aggregation — Choice
Paper: Eq. 2 per scenario, Eq. 1 overall; Table 1 = "average accuracy across all repositories" (§4.1). P1 found Table 1
Overall is 0.06–0.39 points below the unweighted mean of the four scenario columns, so the exact pooling is unknown.
Ours (`aggregate.py`): per (model, PV, scenario) report `acc_all` pooled over items and `acc_all_repo_mean` (unweighted
mean of per-repository accuracies); Overall reported both pooled over all RQ1 items (Eq. 1) and as repo mean.
Protocol uses the repo mean as the paper-comparable figure and the pooled value for statistics.

## D6 Sampling settings — Deviation (model-dependent)
Paper (§3.5): temperature 0.1; one independent session per record; GPT-5-mini settings (§5.3) not stated.
Ours:
- Inspect task default `temperature=0.1` (`task.py`), seed 42.
- Local HF model: sampling on (`do_sample=True`, Inspect hf default) at T=0.1, with the model's own
  `generation_config.json` defaults still active: top_p 0.8, top_k 20, repetition_penalty 1.1 (Qwen2.5-Coder
  revision 2e1fd397…). Two runs with seed 42 gave identical answers and token counts (48/48).
- Claude 5.x tiers (later tasks): per PLAN, temperature 0.1 cannot be set on the new Claude models (and Fable has
  thinking always on, default effort high). The run records `effort`, `thinking` and the effective sampling settings in
  `run_manifest.json`; temperature is recorded as null when not sent. This is a method difference reported in every
  results table.

## D7 Output length — Choice
Paper: not stated. Ours: `max_tokens=16` for non-thinking models (one-word answers need 1–3 tokens; the local model used
2 incl. end token). For thinking models the visible-answer budget stays small but the thinking budget/effort is set and
recorded separately (protocol §6). Truncated answers would show up as unparsed.
**Superseded by D13 (P5):** truncation is now its own outcome (never decoded), and thinking-model caps are numbers.
The mock run keeps 16; the local anchor uses 64.

## D8 Local smoke subset — Deviation
16 items (4 per RQ1 scenario), first in seeded rank order with rendered PV3 prompt ≤ 16,000 characters and at most one
item per repository per scenario (`runs/2026-11-13/local_items.jsonl`). The length cap keeps a 1.5B model on a 16 GB
laptop fast but biases towards smaller classes (median PV3 prompt in the full sample: 7.9k–13.9k chars per scenario,
max 104k). The run is a pipeline check and anchor seed, **not** an estimate of accuracy.

## D9 Models — Deviation
Paper: GPT-3.5-turbo, GPT-4o-mini, DeepSeek V3, Codestral (+ GPT-5-mini in §5.3); snapshots not stated.
Here: no original model was run (no paid API before 2026-11-20; snapshots unknown → layer 2 only if weights can be
locked). Local anchor: `Qwen/Qwen2.5-Coder-1.5B-Instruct` @ `2e1fd397ee46e1388853d2af2c993145b0f1098a` (Apache-2.0),
bf16 on Apple MPS, transformers 5.22.2, torch 2.15.0, inspect-ai 0.3.289. Label: "local anchor" (not an original
model, not a contemporary frontier model).

## D10 WC+WA construction — Data observation (affects interpretation)
Measured (`scripts/wa_alignment_check.py` → `runs/2026-11-13/wa_alignment_check.txt`): in all 24 repos, record k of
WC+WA has exactly the same assertion as record k of CC+WA (38,671 / 38,671 pairs), but the same test prefix in only 203
pairs (0.5%) and the same MUT signature in 1,506 (3.9%). So WC+WA pairs a CC+WA wrong assertion with an unrelated
(mutated) method and test prefix; such an assertion often references variables or methods absent from the prefix
(P1 heuristic: 24–87% of WC+WA rows in 5 repos). It is rejectable without reasoning about behaviour, which likely
inflates WC+WA accuracy (Table 1: 77–97%). We keep WC+WA exactly as published (no data change) and report it, but the
protocol does not use WC+WA for the main conclusion. Whether this is intended by the authors is not stated.

## D11 Refusals and unparsed answers — Choice
Paper: no refusals discussed. Ours (`task.py`, `aggregate.py`): refusal = `stop_reason == "content_filter"` (Inspect's
mapping of API refusals), category kept; unparsed = no refusal and decoder returns None. Reported per cell: `n`,
`hits`, `refusals`, `unparsed`, `acc_all` = hits / all (refusals and unparsed as misses, the Eq. 2 reading),
`acc_valid` = hits / decoded answers, `coverage`. Inspect's built-in `accuracy` metric equals `acc_all`. No retries,
no fallbacks, no model substitution.
**Updated (P5, review finding 3):** five outcomes — answered, unparsed, refusal, truncated (stop_reason `max_tokens` /
`model_length`), error (Inspect sample error: transport/API failure, no score). Errors are excluded from every
denominator and counted (provider retries apply; a refusal is never retried). n = all − errors; acc_all = hits / n;
acc_valid = hits / answered; coverage = answered / n; truncation_rate, refusal_rate per n; parse_fail_rate =
unparsed / (answered + unparsed). A Δ statement needs acc_all and acc_valid in the same class (protocol §3.2).
Inspect's built-in `accuracy` equals acc_all only when there are no errors.

## D12 Chat template of the local model — Deviation (local only)
Inspect's hf provider applies the tokenizer chat template. Qwen2.5's template inserts "You are Qwen, created by Alibaba
Cloud. You are a helpful assistant." as system message when none is given, so the local model sees a system message
the paper's prompt does not have. Kept (it is the model's documented default usage); measured overhead including chat
tokens ≈ 45 tokens per prompt (`runs/2026-11-13/budget/estimate.json`).

## D4a Answer decoding d2 — Choice (P5)
Ours (`decode.py`, version `d2`; audit table `oracle_cls/decode_map_d2.tsv`, hashed into the scorer sha256):
normalise (strip `<think>`/`<thinking>` blocks and flag it, lower-case, remove markdown marks and quotes, collapse
whitespace, strip surrounding punctuation); the whole normalised answer must be one word of POSITIVE / NEGATIVE (same
word lists as d1) or exactly "not" + positive word; otherwise the exact string is looked up in the audit table (label
correct / incorrect / unparsed, auditor, date); otherwise it is *pending*. The audit is done by a human on
`unique_answers.tsv`, which has no scenario or label column; pending strings fail gate H2, so no accuracy is reported
until they are mapped. The table starts empty. Impact versus d1: verbose answers are no longer guessed; for models that
answer in one word (the local anchor: 100% in P4 and in the P5 paired pilot) nothing changes.
Dated note 2026-12-01: for the pilot runs and the layer-3 runs that follow, the audit is done by two models
while the author is away (D22); layer 2 keeps the author's audit.

## D13 Fixed per-model settings — Choice (P5)
`oracle_cls/settings.py` (protocol §6): Haiku 5.5 thinking disabled, Sonnet 5.5 `between_tools`, both effort low and
max_tokens 256; Opus 5.5 and Fable 5.2 adaptive thinking (cannot be disabled), effort low, max_tokens 8,192; temperature
not sent to Claude (rejected under API version 2026-10-21); local anchor T = 0.1, max_tokens 64; mock 16. Basis: the
installed inspect-ai 0.3.289 Anthropic provider (reasoning_effort "none" → disabled / between_tools; explicit
max_tokens sent as given) and current Claude API notes. Fable's API default effort is high; running it at low keeps the
ladder at one effort level and is a stated difference. A cell whose truncation rate exceeds 5% in the pilot gets a
higher cap for that model before the main run (recorded), never a per-item change.

## D14 Paired design — Choice (P5)
`oracle_cls/pairs.py`, `oracle_cls/sampler.py`, `scripts/build_pairs.py` → `runs/2026-11-13/pairs/`. Pairing key
(package, test class, test prefix, assertion) verified on all 24 repositories: 99,556/99,556 filtered WC+CA records
have a filtered CC+CA partner. One mutant per test (first in the WC+CA seeded rank order), mutants with an unchanged MUT
excluded (414), CC+WA partner attached when the test prefix has one (7,289 of 23,705 pairs). Stages pilot (13 pairs),
main (300), ext1000 (700, Haiku only) are disjoint consecutive blocks per repository, allocated equally over the 24
repositories. The ≤1000 manifest of D3 is unchanged (sha256 `4b1201c1…`) and still supplies CC+WA/WC+WA fillers and the
secondary unpaired analysis. Impact: CC+CA items are tests that have a mutant (7.8% of filtered CC+CA tests), not all
tests; the paired Δ removes the test-population difference from the primary estimate.

## D15 PV0 no-code control — Added variation (P5)
`prompt.render(item, 0)` = test prefix, instruction, assertion (no MUT, docstring or CUT); version `cls-v1-pv0`;
PV1–PV3 (`cls-v1`) unchanged. Run for Haiku 5.5 and the local anchor only; never part of a statement. In a pair both
members have the same PV0 prompt, so the PV0 Δ measures answer noise and PV0 acceptance measures what is accepted from
the test alone (protocol §8 item 2). Local anchor, paired pilot: PV0 Δ = −7.7 points on 13 pairs with identical prompts
(sampling noise at T = 0.1; `runs/2026-11-13/local-pilot-paired-210359/analysis/`).

## D16 Claude request parameters as sent — Deviation, model-dependent (P10)
Paper (§3.5): temperature 0.1 for every model; calling mode not stated.
Ours (`oracle_cls/settings.py`, `scripts/run_classification.py`, `oracle_cls/paid.py`): the request each Claude tier
would receive was checked offline (no network; Anthropic provider of inspect-ai 0.3.289 with anthropic SDK 2.8.0,
placeholder key, `tests/test_p10_ladder.py::test_anthropic_request_parameters_follow_fixed_settings`):

| tier | sent | not sent |
|---|---|---|
| claude-haiku-5-5 | `max_tokens` 256, `output_config.effort` "low", `thinking` {"type": "disabled"} | temperature, top_p, top_k, fallbacks |
| claude-sonnet-5-5 | `max_tokens` 256, effort "low", `thinking` {"type": "between_tools"} (Sonnet 5.5 rejects "disabled") | same |
| claude-opus-5-5 | `max_tokens` 8,192, effort "low", `thinking` {"type": "adaptive", "display": "summarized"} (cannot be disabled) | same |
| claude-fable-5-2 | `max_tokens` 8,192, effort "low" (API default is "high"), `thinking` adaptive, summarized | same |

- **Temperature:** the paper's 0.1 cannot be set: under API version 2026-10-21 `temperature`, `top_p` and `top_k`
  are rejected on every Claude model, and Inspect drops them with a warning. Each Claude answer is therefore one draw
  at the provider's default sampling. Recorded as `temperature: null` in every run_manifest.
- **Effort:** set explicitly to "low" for every tier (protocol §6, B-level P5) and recorded; for Fable 5.2 this is
  below its default "high". An effort comparison on one model is a separate analysis (PLAN P10 step 4), not part of
  the ladder.
- **Thinking:** Opus 5.5 and Fable 5.2 always think; their billed output tokens include thinking
  (`output_tokens_details.thinking_tokens` is stored per sample as `reasoning_tokens`). The returned thinking is a
  summary; it is stored in the log, never decoded (the decoder reads only the text answer) and the prompt never asks
  for reasoning (no `reasoning_extraction` trigger from our wording, D2).
- **Calling mode:** Message Batches (`batch=True`), via Inspect eval-set (resumable; completed samples are not
  re-sent). The paper's calling mode is unknown (protocol §8 item 4).
- **Refusals:** HTTP 200 with `stop_reason` "refusal" (Inspect: `content_filter`) — in Batches the request shows as
  "succeeded" — is outcome *refusal* with `stop_details.category` stored (`refusal_category`); never retried, never
  replaced, no `fallback_models` (explicitly None; Inspect also ignores fallbacks in batch mode), counted per model
  and category (D11). Served model ids are stored and compared with the requested tier; a mismatch is recorded, not
  corrected.
- **Environment:** P10 added `anthropic==2.8.0` (+ `jiter`) to the shared venv (Inspect's Anthropic provider needs
  anthropic ≥ 2.0.0); `requirements-lock.txt` updated. No request was sent.
Impact: Claude results are not sampled at T = 0.1, and the always-thinking tiers answer after internal reasoning
the paper's models did not do; both are stated next to every Claude row.

## D17 Local anchor on the main paired stage — Choice (P10)
PLAN P10 step 5 asks for the full stage if the machine can do it, else a stratified subsample with its fraction.
Measured first (`make local-probe` equivalent → `runs/2026-11-13/local-main-probe/`): 10 main-stage items chosen at
PV3-length ninths plus the longest item (61,205 chars, 10,991 tokens) × PV0–PV3 = 40 prompts, 69.3 s in total;
per-prompt wall time fitted as a + b·tokens + c·tokens² (`scripts/local_anchor_plan.py fit` →
`throughput_plan.json`). Predicted time for the whole main stage (300 pairs = 1,200 items × PV0–PV3 = 4,800 prompts):
2.0 h, within the 2.5 h limit, so the **full main stage was run (fraction 1.0, no subsample)**; the fallback rule
(largest "first K pairs per repository" subsample under the limit, all four roles of a pair kept together) is
implemented (`make local-main K=<k>`) but was not needed. The machine was shared with other jobs during the probe;
that load is part of the measurement. Actual run (`runs/2026-11-13/local-main-paired-212206/`, commit b0941e7, clean
worktree): 4,800 prompts in 1 h 53 min (PV0 20.8 min, PV1 20.7, PV2 20.7, PV3 50.8; prediction 2.0 h), 0 errors /
refusals / truncations / unparsed, decode gate passed. PV0 is run on all four scenarios (as in the P5 local pilot), not only on CC+CA.
Same settings as D6/D12 (T = 0.1, seed 42, max_tokens 64, Qwen chat template). Exploratory; no statement.
Current analysis (EXPLORATORY-labelled): `runs/2026-11-14/local-main-analysis-xr-f5/`. The run folder's own unlabelled
`analysis/` files are superseded in place; `SUPERSEDED.md` there has both paths and SHA-256 values (ANCHOR-INPLACE).

## D18 Paid-batch sizing, effort sweep, RQ2 re-run and comparator settings — Choice (READY-ORACLE, 2026-11-14)
Status: **Implemented** (`oracle_cls/batches.py`, `scripts/paid_batch.py`), checked on mocks only; nothing has run on
a paid model. Applies only once the batches run; recorded now because the sizes are decided by rule, not by results.
1. **Sizes** follow the caps, never results (protocol §5.2 freeze rule): each paid batch has one size unit (whole pairs
   per repository for paired stages, whole pilot pairs, equal records per RQ2 variant) and is shrunk only when the
   task's expected cost exceeds min(task cap − spent, workspace cap − spent − caps of reserved tasks not yet run).
   *Update (B1-TASKCAP, 2026-12-02): the task-cap term of that min no longer binds (D26); the shrink rule and order
   are unchanged.* *Update (B1-REVERT, 2026-12-07): it binds again (D26, dated end).*
   Order inside P10-expand: effort sweep → Sonnet → Opus → Fable → Haiku (PLAN: Sonnet, Opus first, Fable last;
   Haiku last because it costs ~1% of the task); unused money from the last step is given back in reverse order.
   This replaces the P10 B-level recommendation "Haiku/Sonnet/Opus at 300 pairs, Fable variable"
   with the PLAN's order; the old policy is available as `FLOORS='expand-opus=13 expand-sonnet=13'`. Each tier's
   n and MDE are reported (protocol §5.3) whatever the size.
2. **Effort sweep** (PLAN P10 step 4, "2–3 effort levels on one model"): Claude Haiku 5.5, whose main run has thinking
   disabled, re-run with adaptive thinking at effort low / medium / high (max_tokens 16,384, otherwise main settings)
   on the first 2 main pairs per repository at PV1 (192 items × 3). Chosen because it is the cheapest tier and gives a
   four-point frontier (off, low, medium, high) without taking budget from the main tiers; Opus/Fable cannot turn
   thinking off and cost 40–80× more per thinking token. Offline request check: thinking adaptive and
   `output_config.effort` = the level (tests/test_ready_oracle.py).
3. **RQ2 anonymisation re-run** (PLAN P9 step 5): uses the package's own anonymised files
   (`inputs_gitbug_java_anonymous_methods*.csv`, the paper's transformation) rather than a re-implementation; the
   three variants are independent seeded samples (D3; the files are not row-aligned: 3,717 / 3,651 / 3,526 records),
   so variant comparisons are between samples, not matched tests. All three PVs as in the paper's Table 2; "about
   1,200 records" = 400 per variant at full size, shrunk to the $10 cap in equal records per variant.
   *Update (P9-CAP-15, 2026-12-02): the cap is US$15 since the author note of 2026-12-02 03:26 NZDT (D25); the
   shrink rule (equal records per variant) is unchanged.*
   *Update (B2, 2026-12-02): records 102–400 per variant sent as `rq2-anon-rest`; the two runs are one sample under
   D27.*
4. **Non-Claude comparator** (protocol §6): `deepseek/deepseek-chat` is a placeholder id to verify when the author opens
   the account; thinking disabled (`reasoning_effort` none, the D13 rule), temperature 0.1, max_tokens 256, no batch
   API (Inspect's DeepSeek provider has none), so each run records one `nobatch-…` ledger row before any request.
   *Id superseded by D20 (2026-11-16): the comparator sends `deepseek/deepseek-flash`; `deepseek-chat` was
   retired by the provider on 2026-07-24 and is never sent. The settings in this item are unchanged.*

## D19 Post-cutoff fresh-sample probe — Added stratum with its own deviations (FRESH-PROBE-PREP, 2026-11-14; updated FRESH-PROBE-EXEC, FRESH-REV)

`docs/fresh_probe.md` has the full text. In short:

- **New stratum**: 50 frozen CC+CA / WC+CA pairs = 100 items, `runs/2026-11-14/fresh_probe/`. They come from Java
  bug-fix commits dated ≥ 2026-07-01 (after the Claude 5.x cutoff, Jun 2026) in permissively licensed repositories.
- **Extraction**: built with the package's GitBug-Java rules as reverse-engineered in `oracle_cls/fresh.py`. Agreement
  with the package on its own data: 99.5% of records, and 98.5% field-identical.
- **Deviations from the package**:
  1. WC = the developer's pre-fix method, transplanted into the post-fix class, instead of a μBERT mutant.
  2. No execution check (fail-before / pass-after), so WC+CA is not execution-verified. *(v1 only; resolved for v2,
     see the update below.)*
  3. Only prefixes whose brackets balance (Q1).
  4. `cut` ≤ 46,440 characters (the package's GitBug-Java maximum).
  5. At most one pair per test method, 3 per commit and 8 per repository.
- **Reading**: the paid run is registered as task FRESH-PROBE (leftover-only, cap $5). Its results are descriptive
  (contemporary model) and never compared with the paper.
- **Update (FRESH-PROBE-EXEC, 2026-11-14) — deviation 2 resolved by an execution check, stratum refrozen as
  fresh-probe-v2** (`docs/fresh_probe.md` §9; rules pre-registered in `docs/fresh_exec_rules.md`):
  - every v1 pair was built and run in a pinned (`maven:3.9-eclipse-temurin-21` by digest), network-less container,
    twice. The record test (prefix + assertion, as the model sees it) and the developer's own test were each run on
    the fixed code (CC) and on the fix commit with only the MUT reverted (WC);
  - keep rule: the record builds (≤ 2 attempts), passes on CC, its assertion fails on WC, and the verdict is the same in
    both runs. This is stricter than GitBug-Java's fail-before / pass-after, which accepts any test failure;
  - result: 21 of 50 pairs kept (42 items). Removed: 23 whose record assertion also holds on WC, 5 that do not build
    (4 pre-fix MUTs that do not compile in the post-fix class, 1 record broken by line-based prefix extraction), and
    1 whose record fails on CC (dropped assertions had side effects). Of the 24 mixed-class pairs, 6 are kept;
  - v2 keeps v1's order, ids and per-item content hashes. The paid FRESH-PROBE batches now read v2 (126 requests per
    model; the full size fits the $5 cap in the planning scenario). No refill from the other eligible pairs;
  - new choices: one JDK (21) for all projects, class-path build, on-demand compilation, and the JUnit Platform
    Launcher through our own runner instead of each project's Maven build. Dependencies were resolved from sanitised
    poms (no plugins), so no repository code ran with network access.
- **Update (FRESH-REV, 2026-11-14) — after a review; rules pre-registered as
  amendments 2–8 of `docs/fresh_exec_rules.md` before they were applied** (`docs/fresh_probe.md` §7, §10):
  - F5 matches word stems (deviation list unchanged otherwise); `fresh-044` leaves the probe;
  - deviation 5 changes: one pair per test method and ≤ 3 per commit remain, the per-repository cap of 8 is dropped
    (a repository-capped subset is kept as a sensitivity reading); all 145 test methods of the eligible pool were
    executed (`r3`, `r4`);
  - two analysis sets: the CC+CA set (103 pairs whose record passes on CC, flagged by the WC outcome) and the paired set
    (52 pairs that also pass K4); **fresh-probe-v3**, 155 items;
  - new stratum **fresh-control-v1**: the same pipeline on fix commits of the same repositories dated 2025-07-01 to
    2026-05-31 (one logged `git fetch --deepen` per clone), execution-checked the same way, matched to fresh units by
    repository and pair type: 41 matched units (18 paired) in 7 repositories, 59 items;
  - new choice: dependency class paths without a network step (cached → offline from the existing cache → nearest
    resolved pom of the same repository; per pair `fresh_exec_cp_route`);
  - reading: the only fresh-vs-old statement is fresh vs the matched control, run in the same batch for every tier;
    the fresh paired Δ is not comparable with the layer-A Δ (the familiar code is the wrong code in 43 of the 52
    paired fresh pairs).


## D20 Non-Claude comparator: id sent, version record and request check — Choice (ORACLE-NONCL-PREP, 2026-11-16)
Status: **Implemented** (`oracle_cls/noncl.py`, `oracle_cls/mock_compat.py`, `scripts/run_classification.py`,
`scripts/paid_batch.py`), **verified on mocks only** (`tests/test_noncl_prep.py`); nothing has run on the provider.
Supersedes the id part of D18 item 4; the settings of D18 item 4 are unchanged.

Paper: "DeepSeek V3", temperature 0.1, no endpoint, model id or date (`replication/layer2.md` §1). The paper's model is
not run (layer 2: 原模型不可访问); the comparator is a layer-3 contemporary model.

1. **Id sent.** `deepseek/deepseek-flash` (the provider's own endpoint), the name the provider documents for its Flash
   line. The id registered in D18, `deepseek/deepseek-chat`, was retired by the provider on 2026-07-24 15:59 UTC; it
   is kept in the record as the retired placeholder and never sent. On the account day the author confirms the id is
   exposed; otherwise DD-006 §4.5 applies (renamed Flash id → `deepseek-v4-pro` after a cost re-plan → not run). The
   row is labelled "contemporary model" and never compared with the paper's DeepSeek V3 figures beyond protocol §3.2.
2. **Version as served.** The id is an alias without a dated version. The batch reads the documented MODEL VERSION
   of the id (provider pricing page, S1) before and after every sub-run (`<batch dir>/version_reads.jsonl`: URL, UTC
   time, SHA-256; body not stored); an unreadable version before a sub-run stops it before anything is sent. The C3
   rule (`<batch dir>/version_record.json`): every response kept; the primary row is the whole run with every pair;
   a changed version flags the row and the repeat-agreement figure "crossing versions"; a per-version split is a
   prespecified sensitivity analysis, run only when the per-response `model` or `system_fingerprint` lines up with
   the documented versions, on pairs whose members fall in one group; a fingerprint change alone is counted and
   splits nothing. The rule reads no accuracy figure.
3. **Per-response capture.** The comparator runs with Inspect `log_model_api=True`, so every raw response is kept;
   `samples.tsv` gets `system_fingerprint` and `api_retries` columns, `run_manifest.json` the counts per served model
   and fingerprint (`model.system_fingerprints`). The served model (response `model`) was already kept per sample.
4. **Request as sent.** `deepseek-flash`, `thinking: {"type": "disabled"}` (Inspect's mapping of `reasoning_effort`
   none), temperature 0.1, max_tokens 256; no `safety_check` (so the provider's default content checks apply), no
   `tools`, `tool_choice`, `response_format` or `top_p`. Every logged request is checked on a real run; a difference
   fails the sub-run's verification. Refusals (`finish_reason` content_filter) are scored as refusals with no category.
5. **Temperature wording.** Reports say "temperature 0.1 sent; any server-side mapping to the model temperature is
   not documented", not "model temperature 0.1" (for V3-0324 the provider documented such a mapping,
   `replication/layer2.md` §4).
6. **Throttling.** At most 500 concurrent connections (the lower of the documented limits, 2,500 Flash and 500 Pro);
   before, the runner opened as many as there were requests (3,660). Inspect retries a 429 as a rate-limit retry with
   backoff and no cap (the runner sets no `max_retries` / `timeout`), so throttling delays requests and is not counted
   as an error under H2; on mocks, simulated 429s end with 0 errors and the retries on the rows.
7. **Plan price.** `deepseek-flash` at the documented peak rate, 0.30 / 1.20 USD per M tokens (off-peak 0.15 / 0.60):
   full design size $2.01 expected, $3.40 worst; before, the placeholder at 0.27 / 1.10
   ($1.81 / $3.09). The author's account cap applies, not the oracle workspace cap.

Effect: no prompt, item, scoring step or sample size changes. What changes is the label of the comparator row (id,
documented version, retired placeholder), what is recorded per response, and the wall time of the run.

## D21 Layer-2 rerun of GPT-4o-mini: settings where the paper is silent — Deviation and choices (LAYER2-RUN-PREP, 2026-11-17; author note 2026-11-17 ~22:35)

Status: 计划 for the run (nothing is submitted before 2026-11-20 and the author's own steps); 已实施 / 已验证 on mocks for
the code (`oracle_cls/layer2.py`, `scripts/layer2_run.py`, `tests/test_layer2_run.py`).
Update (REPL-WRITEUPS, 2026-12-01; supersedes "计划 for the run" above, which is kept as written): the run has
happened under these settings. The author started it under the run's own gate (2026-11-18); it completed on
2026-11-19 and is settled. The decode gate, the author's blind audit and the full report followed, and the report is
written up in `REPORT.md` §3.1 and §5 (`reports/layer2_run_2026-11-18.md`; `replication/layer2.md` §10). No item
of this entry was changed after outputs were seen. Still open, and not paid: committing the run folder's small files
and a `run_manifest.json` (`replication/layer2_analysis_rules.md` §13).

1. **Model and snapshot.** `gpt-4o-mini-2024-07-18` is sent, never the alias; every response's `model` must equal it
   (exact equality; a difference stops the run). It is the paper's version **by inference** from the public model list,
   not by a statement of the authors; every row and report says so ("layer 2 (snapshot by inference)").
2. **Output cap 32 tokens (`max_completion_tokens`).** The paper states no cap; the provider default is the model's
   maximum (16,384), which cannot be bounded under a prepaid cap. Recorded as a deviation from the provider default
   and from the repository's 256 for non-thinking models (D13). Its effect: an answer of 33–256 tokens becomes
   *truncated* (a miss under `acc_all`, excluded from `acc_valid`) instead of a long string that d2 would not decode by
   its one-word rules anyway. Every report gives the share of responses that end at the cap and says so in its first
   lines when that share exceeds 1%. The cap is never changed after outputs are seen (author point 2): a C3 failure on
   wave 0 stops the run for the author and wave 0 stays the datum.
3. **No seed.** The paper states none and the provider default is none; seed 42 (D6) is the Inspect task default of the
   repository's layer-3 runs, not a paper setting. A stated difference from the layer-3 runs.
4. **No system message**, template `cls-v1` (D1), one user message, temperature 0.1 sent, nothing else in the body
   (`top_p`, `n`, penalties, `logit_bias`, `stop`, `logprobs`, `response_format`, `tools`, `store`, `service_tier`
   not sent: provider defaults).
5. **Batch serving.** `/v1/chat/completions` through the Batch API, 24 h window. That batch and synchronous serving give
   the same distribution is not verified; a method difference.
6. **Framing tokens.** Before wave 0 the plan adds 10 input tokens per request for the chat format; wave 0 measures the
   real value (prompt_tokens − the exact local o200k count) and the measured maximum replaces the allowance for every
   later wave.
7. **RQ2 bands.** The ±5-point cell bands of `protocol.md` §3.3 are applied to Table 2 as an extension of §3.3,
   descriptive, with no statement word.
8. **Records.** The repository's seeded sample (D3), not the paper's unpublished records; stated in every report.
9. **Budget.** One plan for the full paper design, core first then the tail (WC+WA at PV3), workspace `layer2`, cap
   US$45 (author note ~22:35). Every wave is priced at the bound output (32 before measurement, then
   min(32, max(1.5 × p95, max))); the tail runs whenever the budget gate on measured spend admits the whole of it; any
   refusal stops the run for the author and no cell is dropped automatically.

Effect: no prompt, item, decoder or scoring rule changes. What differs from the paper's (unknown) run: the records,
the rendering (D1), the decoding table (D4a), Batch serving, the cap, no seed, and the serving stack of a deprecated
snapshot that cannot be compared with the paper's.
Dated note 2026-12-01: the shared audit table also holds `model-audit:` rows for layer-3 runs, so its
version (decoder sha) changes; no such row decodes a layer-2 answer (guard in `sample_rows`), and the layer-2
report stays tied to the decoder version it was computed under.

## D22 Decode audit of the pilot and layer-3 runs by models — Deviation (PAID-H2, 2026-12-01)
Written rule (D4a, `protocol.md` §9 H2(a)): a human maps every pending string, blind to
scenario and label. Done instead, for the three pilot runs of 2026-11-24 and for the layer-3 runs that follow them
(waves applied through 2026-12-11): two models (Claude Opus 5.5 and Claude Fable 5.2, each in a fresh context) mark
one merged sheet that shows the normalised strings and nothing else; a string is decoded only when both give the same
verdict, otherwise it is unparsed; the rows carry the auditor `model-audit:<model ids> (owner step not done)`.
Authority: the author's standing note of 2026-12-01 05:16 NZ (no author steps to 11 December; a step that was his is
decided or marked "model-reviewed, owner step not done") and his note of 05:21 NZ (the remaining paid steps are to
run). Decided before any re-score and without any accuracy or Δ. Not changed: the decoder rules, the labelling rule,
the gate limits, the layer-2 audit (the author's own, 2026-11-19).
Effect and how it is reported: the marks decide which rows count as answered, and with that H2(b). Every figure
from a run decoded with a model row is therefore given twice, under the full table and with the model marks counted
as unparsed, and a statement needs the same class under both (§9 H2(a) item 9). Limit: the auditors are Claude
models, of the same family as the audited answers and in two cases of the same tier; the sheet hides which model gave
a string. Elsewhere in the study the author chose a model of another vendor for a model audit; no such auditor is
available without his account and key. Reversal: the author's blind audit replaces the model rows (kept in
`oracle_cls/decode_map_d2.model_audit_superseded.tsv`); `make rescore` re-decodes every run offline at no cost.
Tools (PAID-H2-BUILD-ORACLE): `scripts/pilot_audit.py` (`make pilot-audit-sheet`, `pilot-audit-transcript-check`,
`pilot-audit-apply`, `pilot-audit-owner-sheet`, `pilot-audit-owner-apply`), `make rescore QUIET=1` and
`make rescore-strict` (`<run>/sens-ownerrows-<sha8>/`), the column `decode_basis` (`oracle_cls/model_audit.py`). After
each commit of the table, every run whose gate or figures are read later is re-scored both ways (the three pilots,
the local-anchor runs used in the ladder, every settled layer-3 and rq2-anon run), because the table's bytes are in
every run's decoder sha; layer 2 is not re-scored.
Transcript-check fix (2026-12-01, PAID-H2-TCHECK-FIX, decided before any mark was applied or read): the first check
voided both auditors of `runs/2026-12-01/pilot-audit` only because of the harness's own report call
(in one transcript a hook-refused one), which takes no path, so the
check now allows exactly a closed list of three harness calls
when the call carries no file path or path-like argument at all (printed `harness (no path)`, arguments never
printed), while any other tool, any path outside the two allowed files, any shell or search call and a second read
still void the auditor.
Author confirmation of a sheet over 300 rows (2026-12-03 02:4x NZDT, author decision of that time): the U1 sheet (`runs/2026-12-03/audit-5`, the 31 `unpaired-haiku-*` runs, D28) has 991 rows. The
author confirmed that row count for this sheet after seeing only the count, before any rate or answer was read, and
chose not to audit by hand; the sheet is written with `--confirm-rows 991` and marked by the two-model blind audit of
this entry under the same rules (own copy only, equal marks or unparsed, transcript checks; `model-audit:<ids> (author
step not done)`). The auditors may read their own copy in consecutive chunks if context requires; it stays one sheet
and one marks file per auditor, no row dropped or reordered. Because a 991-row sheet cannot be copied back in one reply, the marks file may instead be one line per data row, `<line>\t<mark>`, where <line> is the copy's own line number of that row; every data row exactly once, in sheet order, else nothing is applied (scripts/pilot_audit.py read_marks; the transcript check also allows consecutive chunked reads of the own copy). Both changes were made before any mark existed. A read the tool refused (an error result, e.g. for size) delivered nothing and is not counted by the transcript check (it must still be of the own copy); this was decided before any mark was applied. Dated facts (2026-12-03, from file times and the state log): this rule (`3f4b217`, 03:06:38 NZDT) was
committed after auditor-2 (Fable 5.2) had written its marks file (02:48:11 NZDT; not read, not applied) and after it
was known that auditor-2's transcript held two reads refused for size, each retried at the same offset, which the
check of `9bc5daa` would have voided, so the rule decided whether those existing marks could be applied; it is not
in the author's words of 2026-12-03 ("transcript checks as before") but a reading of them, with no
decision entry, and the alternative recorded at 02:46 NZDT, a fresh auditor session with smaller chunks,
was taken for auditor-1 (marks written 03:10:28 NZDT, after this rule) but not for auditor-2. From this decision on, a sheet over 300 rows needs a
self-check only (row count recorded and the cause stated in one line in the state log), not
the author.

## D23 Appended answer-format line, template `cls-v2` — Deviation, layer 3 only (PAID-FORMAT, 2026-12-01)
Paper: the prompt ends with the instruction "... Answer with only one word" and the assertion (Figure 3a); the
expected answer is binary, "e.g. True/False, Correct/Incorrect" (§3.3). The prompt does not name the words.
Ours until 2026-12-01 (`cls-v1`): exactly that. What happened: the three pilot runs of 2026-11-24 (Claude Haiku 5.5,
Opus 5.5, Fable 5.2) failed decode gate H2 on the parse-failure limit (b) only, under the model-audited and under
the strict decode table; truncation and error share were within their limits.
Ours from 2026-12-01 for every layer-3 run (`cls-v2`, `prompts/classification_cls-v2.md`): the `cls-v1` prompt
unchanged, then one blank line, then "Answer with exactly one word: Correct or Incorrect. Do not write anything
else." Same line for every model, PV and scenario, and for the PV0 control (`cls-v2-pv0`). Not changed: the
instruction text, the slot order, the decoder (d2) and its audit, every model setting, the gate limits, the items.
Decided from the failing gate condition alone, before any `cls-v2` output and without opening any answer, rate,
count or accuracy of the `cls-v1` pilots (internal memo).
The two auditor contexts of DD-096 saw the strings; the memo and its review were written without sight of
them.
Why this and not a decoder rule or a constrained output: the gate failed under the model-audited table, after every
pending string had been marked by two auditors (a string is decoded only when both give the same verdict), so
reading more strings mechanically cannot be relied on; a constrained output would turn every non-answer into a
verdict and change what `acc_all` measures.
What it can change. (1) Against the paper: the models now see the two answer words; the paper's models did not.
This can move how often a model accepts an assertion, and with it each accuracy column. Layer-3 figures are not
compared with the paper's tables (protocol §2, §3.2); the column of the paper's Δ range in a layer-3 table, headed
"original models (not comparable)", gains the note "different prompt: one appended answer-format line (D23)". Both
members of a pair get the same line, so the line is not a difference between them; it can still change the paired
Δ, because it can change how a model answers each member (a hedge that counted as a miss under `cls-v1` may become a
verdict). A layer-3 statement is therefore a statement about the `cls-v2` prompt, and every layer-3 table lists D23
next to D1, D6 and D16. Layer 2, the only comparison with the paper's numbers, keeps `cls-v1`; layer-2 and layer-3
figures are not set side by side as a comparison. (2) Against the `cls-v1` pilots: not comparable and
never pooled. The `cls-v1` pilot runs stay as data with validity counts only. (3) Against the local anchor: its
`cls-v1` runs are not part of the `cls-v2` ladder; the anchor is run again under `cls-v2` on the same items. The
anchor's `cls-v1` and `cls-v2` runs on identical items, seed and settings are reported side by side as a
descriptive template-sensitivity table for that one model (no statement, no test; `make template-sensitivity`,
`scripts/template_sensitivity.py`).
Limits: the order of the two words is fixed (Correct first) and not varied. On the Claude tiers the effect of the
line is seen only on the form of the answers: the `cls-v1` and `cls-v2` pilots of each tier ran on the same 13
pairs, and their validity counts are shown side by side; its effect on acceptance is not measured there, because
the `cls-v1` pilots support no accuracy (gate not passed). The anchor's two runs (3) are the only acceptance
comparison, for that one model.
Reversal: `cls-v1` stays in code and in `prompts/`; a later run can use it again as its own version.
Code (PAID-FORMAT-BUILD): `oracle_cls/prompt.py` (current names `cls-v2`; frozen `cls-v1` names `render_v1`,
`V1_VERSION`, `V1_CONTROL_VERSION`, `template_sha256_v1`, used by `oracle_cls/layer2.py`, `scripts/build_sample.py`
and `oracle_cls/pairs.py`); `oracle_cls/batches.py` (`pilot2-*`; every post-pilot batch requires all three with H2
passed and template `cls-v2` recorded; the `cls-v1` pilots are `superseded_by` their `pilot2` batch and never planned
or sent again); `scripts/paid_batch.py` and `scripts/batch_fetch.py` (template recorded in each sub-run's plan row;
`RESUME=1` and a fetch from a checkout rendering another template exit 4); `oracle_cls/template_versions.py`
(analysis scripts refuse runs of different template versions in one comparison).

## D24 Per-model pilot gate, Fable 5.2 not measured, Sonnet 5.5 piloted — Deviation, layer 3 only (PAID-PERMODEL, 2026-12-01; author decision 2026-12-01 19:33 NZDT)
Written rule: the main stage runs for Haiku 5.5, Sonnet 5.5, Opus 5.5 and Fable 5.2 (protocol §5.2), Sonnet
without a pilot, and only when the decode gate H2 has passed for every pilot model (DD-103: all three
`cls-v2` pilots).
What happened: after the blind two-model audit (D22) and the re-scores, the `cls-v2` pilots of Haiku 5.5 and
Opus 5.5 passed H2. The `cls-v2` pilot of Fable 5.2 did not: it exceeded the 5% parse-failure limit (b) in 2 of
its 12 cells; no string was pending. Fable 5.2 had also failed (b) under `cls-v1` (D23). DD-103 held the whole
sequence.
Done instead, by the author's decision of 2026-12-01 19:33 NZDT: (1) the gate is read per model. A post-pilot
batch opens on the `cls-v2` pilot of the model it sends. (2) Fable 5.2 is not measured: its main-stage batch is
not run. (3) Sonnet 5.5 gets its own pilot, `pilot2-sonnet`, on the 13 pilot pairs at PV1 to PV3 under its
registered settings, and its main-stage and fresh batches wait for that gate. (4) The non-Claude comparator runs
on its own conditions.
When and on what: decided by the author on 2026-12-01 19:33 NZDT after the gate failure; in his words, "before
any rate, count or answer of any model was read" (item 3). The memo and its review were written
knowing only which model failed, on which gate condition and in how many of its cells (the author's figure), and
nothing else. The two auditor contexts of D22 saw strings without model names.
Not changed: the template (`cls-v2` stays; no third template), the decoder and its audit, every gate limit (no
pooled limit), every model setting (no structured output), the items, the caps, and the allocation rule (D18):
Fable is not among the batches the rule sizes, so its share returns to the other tiers in the rule's own order.
One rule for every later model, a reading decided before any Sonnet output: a model whose
`cls-v2` pilot does not pass H2 after its audit is recorded as not measured in the same way.
What it changes for comparability, plainly. (a) The layer-3 ladder has three Claude tiers and the comparator,
not four. Nothing can be said about Fable 5.2 on this task, in either direction; the missing tier is the newest
one, so "the effect across tiers" does not cover it. (b) The tiers that are measured are those whose answers the
one-word decoder could read under `cls-v2`. A reader must not take the measured tiers as a sample of "current
Claude models": the one left out was left out because of how it answers. (c) Sonnet 5.5 is the only tier piloted
after the gate results of the others were known to exist. Its pilot uses the same items, template, limits and
audit, and nothing in it was chosen from a result. (d) Sonnet's sizes now come from its own measured tokens
instead of the other tiers' tokens; this is the registered rule for a model with a pilot and it makes Sonnet's
budget bound tighter, not looser in rule. (e) Fable's share is no longer in the allocation, so the Haiku, Sonnet
and Opus sizes are set without it; each table states its achieved n and MDE as before. Under the registered give-back
order the freed share goes to Opus before Sonnet and the effort sweep, so at some limits Sonnet and the effort sweep plan
smaller than they would with Fable pending, and the effort sweep can end at size 0 (not run); this follows from the rule,
not from any result. (f) No statement of any
measured model depends on Fable's data, and Fable's pilot data enter no accuracy, Δ, interval, power simulation or
pooled figure.
Kept as findings: both Fable pilot runs (2026-11-24 under `cls-v1`; 2026-12-01 under `cls-v2`, submitted with the
other two `cls-v2` pilots by a single `owner_1120.py start --repo oracle` at about 19:14 NZDT on
2026-12-01, under the author's one-time start authorisation of 18:49 NZ that day; every later start is the author's
own) with their validity counts and both gate results, under the model-audited and the strict decode table.
Reversal: one registry entry (`NOT_MEASURED` in `oracle_cls/batches.py`). A later study can run Fable under a
new, recorded template version; that would be its own deviation and not part of this sprint.
Code (PAID-PERMODEL-BUILD): `oracle_cls/batches.py` (`PILOT_OF`, `own_pilot`, `NOT_MEASURED`, `not_measured`,
`pilot2-sonnet`, `pending_of`, `settled`), `scripts/paid_batch.py`, `scripts/ready_check.py`, `Makefile`;
`docs/fresh_exec_rules.md` amendment 11 and its marker in `scripts/analyse_fresh.py`; protocol §5.2 and §9 dated
notes; `REPORT.md` §4 and §7 (fixed wording "not measured").

Dated note 2026-12-02 (SONNET-NM-ORACLE; the D24 text above is kept as written): Sonnet 5.5
is recorded as not measured. After the blind two-model decode audit 1 (commit `e43dd7e` on branch `paid/seq-1201`;
auditors claude-opus-5-5 and claude-fable-5-2) and the re-scores, decode gate H2 of `pilot2-sonnet` (template
`cls-v2`) does not pass, with no string pending: 5 of its 12 model × scenario × PV cells fail, 3 on the
parse-failure limit (b) and 3 on the truncation limit (c). Sonnet 5.5 was not piloted under `cls-v1`. Under the one
rule for every later model stated above (DD-114 as its review C3 worded it, decided before any Sonnet output),
`SONNET` is added to `NOT_MEASURED` in `oracle_cls/batches.py` by this dated commit citing D24. Every effect follows
the existing code, nothing new: `expand-sonnet` and `fresh-sonnet` are never pending, never planned or sent
(`scripts/paid_batch.py` refuses them in every mode with exit 4), take no budget share and count as settled;
`scripts/ready_check.py` lists them under `not_measured` (they leave `RUN_ORDER`, as `expand-fable` did).
`pilot2-sonnet` is a pilot and stays as data: its run and its gate result are kept as findings, with validity counts
only, in its Q7-form write-up. Not changed: no third template, no structured output, no pooled limit; no setting,
cap, limit, decoder rule, item or allocation rule. Sonnet 5.5 is registered as not a thinking tier,
so the step for a truncation failure on a thinking tier does not apply, and
DD-114 changes no setting in any case.
What it adds for comparability, plainly. (g) The layer-3 ladder has two Claude tiers, Haiku 5.5 and Opus 5.5, and
the comparator. Two of the four registered Claude tiers were left out because of how they answer under these
prompts, so point (b) above applies with more force: the measured tiers say nothing about Sonnet 5.5 or Fable 5.2 on
this task, in either direction. (h) For Sonnet the gate failed on truncation as well as on parse failures; this is a
finding about answer length and format under `cls-v2` at Sonnet's registered settings, not a result about whether
Sonnet 5.5 can tell a correct assertion from an incorrect one. (i) Sonnet's shares in P10-expand and FRESH-PROBE
leave the allocation; the registered give-back order (D18) hands them to the other batches of each task, and the
fresh tables keep a Sonnet row that reads "not run" (amendment 9 of `docs/fresh_exec_rules.md`). No statement of any
measured model depends on Sonnet's data, and its pilot data enter no accuracy, Δ, interval, power simulation or
pooled figure.
Reversal: one registry entry (`SONNET` in `NOT_MEASURED`). Code and texts (SONNET-NM-ORACLE): `oracle_cls/batches.py`
(`NOT_MEASURED`), `scripts/ready_check.py` (`RUN_ORDER`), `REPORT.md` §4 and §7 (fixed wording "not measured"), tests that pin the not-measured set.

## D25 P9-step5 task cap US$10 → US$15 for the RQ2 re-run — Deviation, budget, RQ2 only (P9-CAP-15, 2026-12-02; author note 2026-12-02 03:26 NZDT)
Written rule: PLAN P9 step 5 caps the RQ2 anonymisation re-run (`rq2-anon`, task `P9-step5`) at US$10
(`oracle_cls/batches.py` `TASK_CAPS`); a batch whose expected cost exceeds its task's limit is shrunk in whole
units (D18 item 1; for RQ2, equal records per variant, D18 item 3).
What happened: the author's start of 2026-12-02 sent the `rq2-anon` canary tranche. The
canary passed its per-request bound; it cost US$0.792830 and measured a mean billed output of 103.3 tokens per
request against the plan's 83.2. The remainder, re-planned with max(basis, canary), expected US$9.380468 against
US$9.20717 left under the US$10 cap, so the budget check refused it and the step paused.
Done instead, by the author's note of 2026-12-02 03:26 NZDT:
the P9-step5 task cap is raised from US$10 to US$15 so that the re-run keeps its registered sample size; it is not
shrunk. Only `TASK_CAPS["P9-step5"]` changed (10.0 → 15.0).
When and on what: decided after the canary's cost and token measurement and before any RQ2 result was read. The
decision rests on the canary's cost and billed tokens only; no RQ2 answer, score or per-variant figure was read
for it, and the build that applied it opened no run file.
Not changed: the oracle workspace cap (US$115), every other task cap (P10-pilot US$25, P10-expand US$90,
FRESH-PROBE US$5, LAYER2-RUN US$45; P10-noncl set by the author), the items, the variants, the prompts and template,
the model and its settings, the canary rule and its bounds, the shrink order and the allocation rule (D18), the
leftover-only rule of the fresh probe (D19), and the analysis rules.
What it changes, plainly. (a) RQ2 runs at the size it was planned and canaried at, so its precision is the
registered one rather than a smaller budget-driven one. *Note (B2, 2026-12-02): "registered" here means the k = 101 size given by
the D18 shrink rule; the registered full size is 400 per variant; see D27.* (b) Any spend above US$10 (at most US$5) comes out of the
same US$115 workspace. The fresh probe takes only leftover money (`LEFTOVER_ONLY`): while P9-step5 is open its
unspent cap, now up to US$15, is held back from the probe, so the probe can get up to US$5 less. A later batch of
another task whose limit is set by the workspace's money left rather than by its own task cap also sees that money
as spent. (c) While P9-step5 has nothing submitted, the reserve held back from other oracle tasks is US$15 instead
of US$10 (P10-expand's limit before the pilot: US$75 instead of US$80; tested). (d) The planning table
(empty ledger, plan assumptions) is regenerated; its sizes are planning figures, not
the real allocation.
Reversal: one registry entry (`TASK_CAPS["P9-step5"]` in `oracle_cls/batches.py`).
Code and text (P9-CAP-15): `oracle_cls/batches.py` (`TASK_CAPS`, the `rq2-anon` comment and note),
`tests/test_fresh_probe.py`, `tests/test_ready_oracle.py`, `tests/test_ready_oracle_rev.py`, `tests/test_xr_oracle.py`
(pinned limits), `tests/test_ready_oracle_rev2.py` (its sandbox ledger copy now holds real P9-step5 rows; only the
run's own spend is compared), `docs/fresh_probe.md` (dated note), this file (D18 item 3
marker, D25).

## D26 Task caps not binding while the oracle workspace has money left — Deviation, budget, oracle layer 3 (B1-TASKCAP, 2026-12-02; author standing authorisation 2026-12-02 13:49 NZDT)
Status: **Implemented** (`oracle_cls/batches.py` `TASK_CAPS_BIND`, `task_limit()`), checked offline and on mocks only
(`tests/test_taskcap_nonbinding.py`); it changes no run already made.
Registered: the planner (D18) sized each paid batch inside min(task cap − task spent − committed − unfinished reserve,
workspace cap − workspace spent − committed − hold-backs − unfinished reserve), so a task cap could pause a step
(budget_check refusal) while the workspace still had money.
What happened: the author's second oracle start of 2026-12-02 sent the fresh-opus canary tranche, which passed its
per-request cost bound; budget_check then refused the remainder under the US$5 FRESH-PROBE task cap, although the
oracle workspace had about US$82.73 left against the remainder's bound. Figures here are costs only.
Done instead, by the author's standing authorisation of 2026-12-02 13:49 NZDT, item 1: "A task cap does not pause a step while the workspace cap has room; sample sizes stay at their
registered values." `TASK_CAPS_BIND = False` drops only the task's own cap term in `task_limit()`, so the limit is the
workspace term: the money left in the oracle workspace after spend, committed approvals, the `RESERVED_TASKS` /
`LEFTOVER_ONLY` hold-backs and the unfinished reserve. `scripts/paid_batch.py` passes the batch's share of that limit
to `ops/budget_check.py check` as the plan's `task_cap_usd`, so budget_check approves against the workspace money left
and still checks the estimate against the workspace cap; budget_check has no task caps of its own for oracle tasks and
needs no change.
When and on what: the author's authorisation came after the fresh-opus canary's cost measurement; the change rests
on cost alone (the canary's cost per request against the money left), the kind of change protocol §5.2 allows after
a pilot. No fresh-opus or fresh-probe answer, score or result was read for it, and the build that applied it opened
no run output.
Not changed: the cap values in `TASK_CAPS` (they still size the hold-backs), the oracle workspace cap (US$115) and every workspace cap in `ops/budget.yaml`, the hold-back rules (D18, D19),
`allocate()` with its shrink order, floors and the FRESH-AMEND floor rule (0 or all 41 matched units), the registered
sizes (`k_full`; fresh-opus 103 units), the bound check against the money left (`hard_limit`), the canary rule and its
bounds, `ops/budget_check.py`, the items, prompts, template, models, settings and analysis rules.
What it changes, plainly. (a) A batch is shrunk or paused only when the workspace money (expected or bound) is short,
by the unchanged rule; fresh-opus's remainder can now be planned at its registered 103 units (tested). (b) Money one
task spends above its recorded cap is money the other oracle tasks do not get; the hold-backs still keep the core
tasks' unspent caps away from the leftover-only probe while a core batch is open. (c) The planning table
(empty ledger, plan assumptions) is regenerated; each task there is sized inside the whole
workspace term, so its sizes are planning figures, not the real allocation. In the real run roots no batch other than
the paused fresh-opus is pending, so no other real allocation moves; a later top-up (for example the RQ2 top-up, spend
plan B2) is its own registration. (d) Amendment 9 of `docs/fresh_exec_rules.md` expected that "under the $5 task
cap Opus ... is never run"; that expectation no longer holds. Under the unchanged floor rule fresh-opus runs all 41
matched units or nothing, so if its remainder is completed, the two Opus rows of the six primary statements
(`scripts/analyse_fresh.py`) become run statements instead of "not run". The analysis rules, the statement set and
the floor rule are unchanged; amendment 9 itself is not edited (it is a once-written prespecification).
Dated end: the switch serves the author's standing authorisation, which runs to the end of 11 December 2026 NZ.
After that the caps bind again by reverting `TASK_CAPS_BIND` to True; that revert is a later task (to be recorded in
the 10 December closing summary). Reversal at any time: the same one line. The six files that pin limits under
binding caps (`tests/test_fresh_probe.py`, `test_ready_oracle.py`, `test_ready_oracle_rev.py`,
`test_ready_oracle_rev2.py`, `test_xr_oracle.py`, `test_fresh_amend.py`) run with the flag patched to True by an
autouse fixture.
Code and text (B1-TASKCAP): `oracle_cls/batches.py` (`TASK_CAPS_BIND`, `task_limit()`), `scripts/paid_batches_doc.py`
(the §2 scenario row and limit text follow the flag), `tests/test_taskcap_nonbinding.py` (new),
`tests/test_fresh_probe.py`, `tests/test_ready_oracle.py`, `tests/test_ready_oracle_rev.py`,
`tests/test_ready_oracle_rev2.py`, `tests/test_xr_oracle.py`, `tests/test_fresh_amend.py` (autouse fixture: flag True),
`docs/fresh_probe.md` (dated note), this file (D18 item 1 marker, D26).

*Update (B1-REVERT, 2026-12-07 22:56 NZDT; author note 2026-12-07 item 2, due 12 December): **the switch has ended.**
Every paid step it served is final (`ops/budget_check.py ceiling`: nothing unsettled in the oracle ledger) and the
author's note of 2026-12-07 17:23 item 4 allows no further spend, so it ends before the dated end of 11 December 2026
NZ. `TASK_CAPS_BIND = True` in `oracle_cls/batches.py` (dated comment); `task_limit()` again takes min(task term,
workspace term) as registered (D18). `tests/test_taskcap_nonbinding.py` asserts the flag is on again; its flag-off
tests patch the flag and keep the switch's behaviour checked. Five tests whose scenarios need caps not binding run
with the flag False (test-only): three written during the switch, and two older canary tests
(READY-ORACLE-REV2, 2026-11-14) that need it because B2 (D27) put `rq2-anon-rest` under the same US$15 P9-step5 cap,
so with caps binding the planner shrinks `rq2-anon` to k = 25. Consequence: with the caps binding, that US$15 cap
cannot plan the k = 101 first part together with the `rq2-anon-rest` top-up at its registered size; D27 was plannable
only while D26 was in force. Nothing live changes, because no further spend is allowed (author note 2026-12-07 17:23
item 4). The planning table is regenerated by
`make paid-batches-doc` with the pre-B1 limit text (rows added since B1, such as `rq2-anon-rest` and the X-FORMAT
section, stay); dated note in `docs/fresh_probe.md`. Runs
made while the switch was on are unchanged and keep D26 as their record; no run output was opened for this revert.*

## D27 RQ2 re-run reaches its registered size in two submissions — Deviation, execution, RQ2 only (B2, 2026-12-02; author standing authorisation 2026-12-02 13:49 NZDT)
Status: **Implemented** (B2-BUILD: `oracle_cls/batches.py` `rq2-anon-rest`, `scripts/paid_batch.py`,
`scripts/analyse_rq2.py`), checked offline and on mocks only (`tests/test_rq2_anon_rest.py`); nothing of it has run on
a paid model. Decision: an internal memo with one review (changes C1–C8; the review governs).
Written rule: the RQ2 re-run is one batch, `rq2-anon`, of the first k records of each variant of
`runs/2026-11-14/batch_items/rq2_anon_items.jsonl` in seeded rank order; full size 400 per variant; shrunk to the task
cap in equal records per variant (D18 item 3; PLAN P9 step 5).
What happened: under the US$10 cap the batch was sized at 101 per variant and ran at that size on 2026-12-02 (canary
02:48, remainder 13:17 NZDT). On 2026-12-02 13:49 NZDT the author made task caps non-binding below the workspace cap and
said sample sizes stay at their registered values (D26).
Done instead: records 102–400 of each variant (lines 304–1,200 of the same file, SHA-256 `683e1ab3…6ef3e35`) are sent
as a second batch, `rq2-anon-rest`, with the same model, settings, PVs and template `cls-v2`. The two runs are read as
one sample: the first (101 + k′) records per variant, where k′ is the top-up's final size (299 at full size).
When and on what: decided on 2026-12-02 after the first run's outputs existed. The trigger is budget only: the
author's note of 2026-12-02 13:39 NZDT (item 2: every registered stage shrunk for budget, including the frozen batch
items not yet run) and his standing authorisation of 13:49 NZDT (item 1: sample sizes stay at their registered
values). The size, the file and its order were committed on 2026-11-14 (`872d3db`). What the decision route knew of
the first run: its status, its size (k = 101), its batch ids, token counts and costs; and, outside the
memo, that its decode gate H2 passed under the audit table committed 2026-12-02 13:43:54 NZDT
(`5d1847b`), after the blind two-model audit (D22). The author's 13:39 note was recorded before that table commit. The
memo was written without knowledge of the gate result. No one on the route states having read an RQ2 answer, decoded label,
accuracy, rate or count from the answers, or per-variant figure; each says so in its own file. This entry and the code
were committed before the top-up's first submission (commit `add28dd`, 2026-12-02 15:01:08 NZDT, branch `ops/rq2-anon-rest`; rule (2)'s served-model comparison
corrected to non-error samples in commit `d1216b3`, 2026-12-02 15:26:22 NZDT (B2-CHECK C1), also before the first
submission; first submission: recorded at the start, with its SELFCHECK line naming this commit time).
Rules fixed with it: (1) file and id hashes pinned and checked before every submission; (2) pooled only if both runs
record the same requested model, the same served model ids on their non-error samples (`served_ids_nonerror`; an
errored request records no served model), the same settings and the same template; (3) both runs are read only from their re-score
under the one decoder and audit table current at analysis time, full and strict (D22; protocol §9 H2), never from
run-time scoring: `<run>/rescore-<d8>/` with one and the same `<d8>` = the current `decoder_sha256()[:8]`, and for the
strict reading `<run>/sens-ownerrows-<s8>/` with one and the same `<s8>`, the sha8 that `scripts/rescore.py --strict`
gives the strict copy of the current table; refused if any of the four folders is missing or either pair of sha8
differs; (4) accuracy is reported for the combined set only if each run's own decode gate and the gate on the union
pass; (5) the top-up's floor is 0 and its shrink is from record 400 downward; (6) the top-up is pooled only when final
at its planned size: a canary-only or unfinished top-up is "partial, not pooled"; a budget-shrunk one gives "first
(101 + k′) per variant, below the registered 400"; (7) the top-up's submission
depends only on the Opus `cls-v2` pilot gate and on two non-outcome fields of the first run (final with exit 0,
k = 101), never on anything the first run's answers show; (8) the k = 101 run is reported beside the combined set in every table,
and the top-up alone beside both, with no test between them; (9) the top-up's pending strings are decoded by the
blind two-model audit of D22 only if that wave is applied by the end of 2026-12-11 NZ; otherwise they stay pending,
the top-up's gate fails, and combined accuracy waits for the author's audit.
D22 covers audit waves applied through 2026-12-11. If the top-up's wave is not applied and committed by the end of
2026-12-11 NZ, its pending strings stay pending, its own gate fails (`decode_gate` condition (a)), and combined
accuracy is not reported (rule 4) until the author's own audit; the reading then reports k = 101 and the top-up's
validity status only. The 10 December closing summary states which of the two holds.
Not changed: the items, variants, model, settings, template, decoder rules, audit procedure, gate limits, canary rule,
shrink rule, workspace cap (US$115), and the first run's existing files (new re-score folders are added inside it,
D22). S3 stays descriptive with no statement word; any interval or test not registered for this re-run before
2026-12-02 02:48 NZDT is labelled exploratory.
Wording: in D25, "registered sample size" and "the size it was planned and canaried at" mean k = 101, the size the D18
shrink rule gave under the US$10 cap. The registered full size is 400 per variant (D18 item 3; `k_full`). D25's phrase
"its precision is the registered one" is corrected by this entry: 101 was a budget-driven size. Protocol S3
(`a281014`, 2026-11-13 20:41:30 NZDT) says the ablation runs on "~1,200 prompts", and PLAN's B-AUDIT row expects about
US$5–10. D18 item 3 (`872d3db`, 2026-11-14 01:14:22 NZDT, before any RQ2 output) fixed the reading as about 1,200
records, 400 per variant, each sent at PV1–PV3 (3,600 requests at full size); that reading, carried by the registry's
`k_full` 400 and the frozen 1,200-record file, is the registered one, and S3's "prompts" is read as records.
Limits: the two parts were sent on different dates; the served model id is checked equal, but an unannounced
provider-side change between the dates cannot be excluded and is not testable here. The decision to top up came after
the first part existed. The author's 13:39 note that set it predates the audit-table commit under which the first
part's current gate was computed; beyond that, the evidence that it did not depend on the first part is the budget
trigger and the route's statements, not a timestamp.
Fallback, fixed now: an RQ2 outcome here means any answer or decoded label of the first run, and any figure computed
from its answers: accuracy, acceptance, coverage, a per-variant, per-PV or per-cell figure, a difference between
variants, or a count or rate of refusals, unparsed, truncated or errored requests. It does not include the run's
status, size, batch ids, token counts and costs, or the binary result of decode gate H2, which are registered checks
read before any figure (protocol §9); who knew which of these is stated above. If it is found that anyone on the
decision route had read an RQ2 outcome of the first run before the commit named above, the k = 101 run is the
registered reading and the combined set is labelled exploratory.
Reversal: report k = 101 alone; nothing of the first run was changed.
Sequencing (B2-REV C4; cost only): this code lands in the paid-sequence checkout, and `rq2-anon-rest` is planned, only
when both hold: (1) B1 (`TASK_CAPS_BIND = False`, D26) is committed there; (2) fresh-opus is final: its
`batch_result.json` is final with every sub-run ended exit 0 and its settlement recorded, so `unfinished_reserve`
holds nothing for it. If (2) does not hold by the end of 2026-12-07 NZ (fresh-opus refused, failed or stuck), the
top-up is planned on 2026-12-08 against the money then left, with fresh-opus's unfinished bound still reserved, and
the registered shrink rule sizes it; a shrunk top-up is labelled "below the registered 400 (budget)" (rule 6).
Code and text (B2-BUILD): `oracle_cls/batches.py` (`RQ2_FIRST_K`, `RQ2_ITEMS_SHA256`, `RQ2_IDS_SHA256`,
`RQ2_FULL_K`; entry `rq2-anon-rest`, unit `per_variant`, `k_full` 299, `k_min` 0, `SubRun("rq2", "rq2rest", (1, 2,
3))`, requires the Opus `cls-v2` pilot with H2; `request_items` key `rq2rest`; the `subrun_plan` key map gains
`"rq2rest": "rq2"` (B2-REV C5); `rq2_pin_problem`, `rq2_first_status`, `rq2_rest_problem`, `rq2_rest_record`;
`shared_submissions` reads a settlement row as a batch's trace only when a sub-run name of that batch follows the
batch name, so the top-up's rows are not traces of `rq2-anon`), `scripts/paid_batch.py` (pins and the first run's
`finished` / `exit` / `k` checked before planning, also plan-only and mock, and again before each submission: exit 4;
plan rows record both hashes and the slice bounds), `scripts/analyse_rq2.py` (new; rules 2, 3, 6, 4, 8 and 9 above; served-model ids of non-error samples, B2-CHECK C1;
`make analyse-rq2`), `scripts/ready_check.py` (`rq2-anon-rest` after `rq2-anon`; the mock sequence runs `rq2-anon`
at k = 101), `Makefile` (`PAID_BATCHES`, `analyse-rq2`), `tests/test_rq2_anon_rest.py` (new; includes the two-run
invariance test of B2-REV C6), `REPORT.md` (status rows, wording only), this file (D18 item 3 and D25 markers, D27).

## D28 U1: protocol §3.4 paid-tier unpaired run on Haiku 5.5, and its comparator — Deviation, execution and analysis reading, §3.4 only (U1-BUILD, dated 2026-12-02)
Status: **Implemented** (U1-BUILD: `scripts/u1_items.py`, `oracle_cls/batches.py` batches `unpaired-haiku-01` …
`unpaired-haiku-31`, `scripts/paid_batch.py`, `scripts/u1_set.py`, `scripts/analyse_u1.py`), checked offline and on mocks
only (`tests/test_u1_build.py`, a full mock of all 31 sub-runs); nothing of it has run on a paid model. Decisions:
DD-126 and DD-127, an internal memo with one review (changes C1–C8;
the review governs). Entry written 2026-12-02 (22:36 NZDT), before any U1 output exists.
Written rule: protocol §3.4 (`60970f7`, 2026-11-13 21:13:09 NZDT) registers, as a descriptive secondary analysis with no
statements, an "unpaired, paper-style Δ: CC+CA drawn from all tests (≤1000 manifest) vs WC+CA, for the local anchor
(free) and for paid tiers only if budget remains", whose difference from the paired Δ "shows how much the test
population matters". §5.1 keeps the frozen manifest (`runs/2026-11-13/sample/sample_manifest.tsv.gz`, `f4aedac`) for it.
The paid-tier arm had not run (budget).
Done: the paid-tier arm runs on **Haiku 5.5** (registered settings and prices, template `cls-v2`), the only paid tier
whose cost fits: every CC+CA (21,125) and WC+CA (21,982) record of the manifest, each at PV1–PV3, **129,321
requests, all or nothing**. It is sent as 31 sub-runs of at most 4,296 requests, one registry batch each, each with its
own frozen items file whose file and id hashes are pinned through `runs/2026-12-02/u1_items/u1_items_meta.json`
(`U1_META_SHA256`). Sub-run 1 is the stratified slice of DD-126: the first 716 records of each scenario in manifest rank
order, at PV1–PV3 (716 per scenario × PV cell). Sub-runs 2–31 hold the rest of each scenario in 30 rank-order chunks.
Because the manifest rank is a record's hash rank within its repository, sub-run 1 is mostly from the repositories capped
at 1000, and the remainder is therefore re-planned per character (tokens per character and billed output per cell), not
per request (U1-BUILD-CHECK ruling (a), U1-FIX).
**Comparator (named here, before the first U1 submission):** Haiku 5.5's registered paired Δ by protocol §3.1
(`oracle_cls/stats.py`, `pair_scores` + `estimate`, acc_all, PV1–PV3; estimator `5aa3692`, 2026-11-14 18:21:23 NZDT) on
the §5.2 pair set of the Haiku main stage and its extension (`expand-haiku` sub-runs `main` and `ext1000`: 1,000 pairs,
`cls-v2`). Both figures are decoded by one route, that of the Haiku `cls-v2` runs (decoder d2 with the shared audit
table; pending strings by the DD-096 route; the re-score under the one decoder current at U1's gate, same decoder hash
for both). **The difference** U1 primary Δ minus the comparator is one descriptive subtraction, with **no interval**,
written only when U1's gate passed and U1 is complete.
The comparator figure is the Haiku `delta_all` of the analysis record the registered route (`scripts/analyse_pairs.py`)
wrote for the §5.2 statement, named with `--comparator-record`; the driver's own recomputation is only a cross-check (a
different decoder or a mismatch above 1e-9 writes no difference), and without that record the difference is captioned
"exploratory: comparator pooled by driver code of 2026-12-02" (U1-BUILD-CHECK C3, U1-FIX).
Estimator: the registered layer-2 unpaired functions, unchanged, called by a driver (`scripts/analyse_u1.py`):
`scripts/layer2_analyse.py` at `8874da5` (2026-11-19 11:28:26 NZDT) and `oracle_cls/layer2.py` at `4537a4c` (2026-12-01
07:55:41 NZDT), both before the first Haiku `cls-v2` outcome (2026-12-02 02:55:18 NZDT); the driver re-checks both files
against those blobs and refuses any difference. Per scenario × PV cell: validity counts, acc_all and acc_valid with
denominators and the §3.1 cluster-bootstrap interval (seed 20261113, B = 10,000); per-PV Δ and the primary Δ of §3.3 (i)
by acc_all with intervals, acc_valid beside them. Every figure is captioned "descriptive (§3.4), no statement". No
agreement class, ±5 band, per-PV or Finding 1 class, statement word or paper figure is written. Any later estimator or
selection code is exploratory. U1's own responses only.
Gate: the registered `decode_gate()` over U1's six cells, all or nothing: (a) passed: the figures above; (b) failed
after the audit: validity counts only, exploratory; (c) still pending audit at the 10 December closing summary:
validity counts only, status "gate pending audit", neither exploratory nor failed, figures computed later under this
same rule. No rule, limit or decoder is changed to avoid (b) or (c).
Schedule and money (DD-126 C4, DD-127): before sub-run 1, the planner's bound for the whole set must fit under the
DD-127 ceiling C = 96.342836 minus the oracle ledger spend, committed rows and unsettled bounds, and the queue-time check
(documented Message Batches limits) must show that the remainder can be submitted by 6 December 2026 NZ; else "not run
(cost)" or "not run (time)", nothing sent; `paid_batch.py` runs both checks itself before sub-run 1's first submission
(U1-BUILD-CHECK C1). Sub-run 1 is submitted by 5 December 2026 NZ; with at most 15 live children (C4) the queue-time
check passes only for a sub-run 1 submitted by 4 December 2026 24:00 NZ. After it settles, the remainder
is re-planned per cell on the larger of the basis and sub-run 1's settled tokens, checked once as a whole (else "partial
(cost)", none of it sent), then submitted back to back, each still checked at its own bound; every U1 submission by 6
December 2026 NZ, else "partial (time)" (§3.3 (iv)). The ceiling only refuses U1, never shrinks it. No X step is
submitted while any U1 sub-run is unsubmitted or unsettled (rule, DD-122 C4).
When and on what: decided 2026-12-02 on cost, time and registered text only. The decision to run, the tier, the PV set,
all or nothing and the comparator postdate the Haiku paired outcome (2026-12-02 03:04:39 NZDT, settlement of
`expand-haiku/main`); they are forced by registered prices and text, and no one on the route states having read any
Haiku result. U1's label stands because the estimator code of both figures predates both outcomes.
Label: registered secondary analysis (§3.4), descriptive, parameters fixed 2 December 2026 by cost and registered
text. Not changed: the manifest, the items, the model, settings, template, decoder rules, audit procedure, gate limits,
the paired analysis, the workspace cap (US$115) and every other batch.
Numbering note: if another entry dated 2026-12-02 (for example the X steps of the headroom addendum) also takes D28, the
later-committed one is renumbered at integration; the text above does not depend on the number.
2026-12-03 U1 reading: (U1-READING; the entry above is kept as written.) U1 ran in full (31 of 31
sub-runs final, 129,321 requests, first submission 01:28:49 NZDT on 2026-12-03, after the driver's last change
`3ffb89c` at 01:04:05); gate outcome (a). Two points where the reading departs from the written rules: (1) Two-table
rule (`protocol.md` §9 H2(a) item 9): U1's decoding uses `model-audit:` rows (audit-5, D22), so every accuracy, Δ
and interval is owed under the strict decoding as well. `scripts/analyse_u1.py` reads the `rescore-<decoder>`
folders only, and no committed command computes the set-level figures from the `sens-ownerrows-<sha8>` folders.
The strict column is therefore not given for the repository-mean accuracies, the Δ and the intervals. What is
given beside them: the strict gate of each sub-run (31 of 31 passed, `make rescore-strict`) and, as an exploratory
tabulation written after the outcomes (`runs/2026-12-03/u1-reading/sum_subrun_summaries.py`), the accepted,
truncated and unparsed counts per cell summed over the sub-run summaries under both decodings. The comparator
rests on `model-audit:` rows too (39 of its 7,800 rows are decoded by model marks: 22 of 3,600 in main, 17 of 4,200
in ext1000; its strict twin, and so that of the difference, is not computed by any committed command and is not
given). Decided (DD-130): a strict option of the driver, reading `sens-ownerrows-<sha8>/` through the same registered
functions, is code written after the outcomes, so its output is exploratory and captioned "strict twin (§9 H2(a)
item 9), computed by a driver option written after the outcome"; that option has run (`make analyse-u1 STRICT=1`,
exit 0, `runs/2026-12-03/u1-analysis-strict/`; see the strict-twin entry below), and the strict column is now given
in `REPORT.md` §4, each figure captioned "strict twin (protocol 9 H2(a) item 9), computed by a driver option written
after the outcome (DD-130); exploratory": strict set-level gate over the six cells passed; primary Δ acc_all 14.59
[10.31, 18.75] beside the model-audited 14.92 [10.60, 19.06]; per-PV Δ 12.32 [8.03, 16.72], 12.34 [8.01, 16.60],
19.11 [12.72, 25.88] beside 12.62, 12.58, 19.55; comparator 13.48 points on 1,000 pairs beside 13.92; difference
1.11 beside 1.00, no interval, exploratory under either decoding. (2) "Not changed: … audit procedure" above: the audit
mechanics for the 991-row U1 sheet were amended on 2026-12-03 (D22:
chunked reads of the own copy and compact marks by line number under the author's decision, `9bc5daa`, `b6e5581`,
02:43-02:44 NZDT; a refused read not counted, `3f4b217`, 03:06:38 NZDT, a reading made after
auditor-2's marks file existed (02:48:11 NZDT, unread, not applied) and its refused reads were known), after the U1
answers existed (last sub-run finished 02:04:35). The labelling rule, the equal-marks rule, the gate limits and the
estimator did not change; the model-audited figures depend on these mechanics, the strict decoding does not.
Decided: the model-audited U1 figures, and the comparator and difference that rest on model-audit rows,
are labelled exploratory as to decoding until the author's blind audit, in addition to "model-audited, author step
not done"; the marks stay applied (§9 H2(a) item 7). The
comparator was computed without `--comparator-record` (no record of the registered route covers main plus
extension as one set), so the difference keeps the caption "exploratory: comparator pooled by driver code of
2026-12-02", as the rule above provides; no comparator record is created.
Strict twin (dated 2026-12-03): `scripts/analyse_u1.py --strict` (`make analyse-u1 STRICT=1`) reads every U1
sub-run and the comparator from `sens-ownerrows-<s8>/` of the current strict table through the same registered functions
and writes to `runs/<date>/u1-analysis-strict/`, captioned "strict twin (protocol 9 H2(a) item 9), computed by a driver
option written after the outcome (DD-130); exploratory".

## D29 X-FORMAT: exploratory supplement for Sonnet 5.5 and Fable 5.2, template `cls-x1` — Work outside the protocol, exploratory, layer 3 only (X-FORMAT-BUILD, dated 2026-12-03)
Status: **Implemented** (X-FORMAT-BUILD: `oracle_cls/xfmt.py`, `scripts/xfmt_batch.py`, `scripts/xfmt_analyse.py`, the
`--template cls-x1` path of `scripts/run_classification.py`, X-aware `scripts/batch_fetch.py`, refusal lines in five
registered scripts), checked offline and on mocks only (`tests/test_xfmt.py`; a full mock of X1 and X2 for both models
and the extension in a fresh empty-ledger sandbox); nothing of it has run on a paid model. Entry written 2026-12-03
(04:44 NZDT), before any X output exists. Sources: an internal memo as changed by
its review (changes C1–C11, the review's replacement texts
govern); decisions DD-122 (the supplement), DD-127 (the oracle ledger ceiling replaces
DD-122's 6.56 reserve) and DD-128 (the larger Sonnet extension);
U1-BUILD-CHECK open point N1. Author note 2026-12-02 13:39 item 3 and standing
authorisation 13:49 item 2.
Status of the work: **outside the registered analysis**. Every X file and output carries the sentence "Exploratory
(X-FORMAT, template cls-x1, decode rule x1; written after the cls-v2 pilot gates failed): outside the registered
analysis. Sonnet 5.5 and Fable 5.2 remain not measured (D24)." Its rules were written after the `pilot2-sonnet` and
`pilot2-fable` gate outcomes that motivate them, so by the author's self-check rule they are exploratory, whatever the
X runs show. Nothing registered changes: no template, decoder, audit table, scorer, setting, item, size or number of a
registered run (pinned hashes `template_sha256` 91a3598e…, `template_sha256_v1` f1b65780…, `decoder_sha256` 1627c8e5…,
`scorer_sha256` fc8b4d3e… are equal before and after this build; test). D24's "No limit, template, decoder rule,
setting or item changes" stays true of every registered run.
Two registered sentences the supplement departs from, both kept in force for the registered analysis (X-REV C9):
`protocol.md` §9 "A failing pilot cell leads to a format/settings check; a fix is a new version applied to all models"
(`60970f7`, 2026-11-13 21:13) and the DD-103 note "If a `cls-v2` pilot fails H2(b) after its audit, the sequence stays
held and no further template is written during the sprint" (`4537a4c`, 2026-12-01 07:55). `cls-x1` is not a fix in the
first sense and does not continue the held sequence; the registered sequence stays held.
What the supplement is:
1. Template `cls-x1` = the frozen `cls-v1` rendering (`render_v1`) of the same item and PV, byte for byte, one blank line,
   then `The last line of your reply must be exactly "Answer: Correct" or exactly "Answer: Incorrect".` PV1–PV3 only.
   The paper's instruction "Answer with only one word" stays; replies may follow either instruction, and rule `x1`
   accepts both.
2. Rule `x1`: the registered d2 one-word / not-word rule on the whole normalised reply; else the last non-empty line
   (reasoning blocks removed, registered normalisation) must be "answer: <word>" or "answer <word>", the word decoded
   by the same rule; else unparsed. Never "pending"; the audit table is never read (no audit step). Scorer
   `x_accuracy` keeps the registered outcome order (refusal, truncated, then decoding).
3. Cap: Sonnet 5.5 `max_tokens` 256 → 1,024 for X runs only (one value, one try; X-REV C10, after the shape of the
   registered settings rule of `oracle_cls/settings.py`, `f5856fe`); Fable 5.2 8,192 unchanged. Other settings as
   registered.
4. Sizes: X1 = 13 pilot pairs × PV1–PV3 (156 requests per model; 13 or not run); X2 = main stage + PV1 repeat
   (3,660 requests at full size), shrunk in whole pairs per repository to 2, below that not run (cost); extension
   (Sonnet only) = the frozen ext1000 items × PV1–PV3 (4,200 requests at full size), same rule. Every step is
   sized by `allocate()` against the DD-127 ceiling C − S (`ops/budget_check.py ceiling` → `left_usd`, unsettled
   bounds counted, handed to `allocate()` as the expected and the bound limit; N1); DD-122's 6.56 reserve is replaced.
   Amended 2026-12-03 (author decision 07:1x): the extension's full size is k = 26 pairs per repository, the
   first 26 of each repository in design order (624 pairs, 3,744 requests); the planner may shrink it, never grow it.
5. Gate: "X-gate (H2 limits, exploratory)" = the registered `aggregate.decode_gate` limits (b)–(e) on `x1` rows,
   written to `x_gate.json`; never "H2 passed". An X run folder holds no `decode_gate.json`, no unique-answer sheet and
   no `rescore-*` folder; `batches.h2_passed` never reads `x_gate.json`.
6. Order (X-REV C1, C3, C4): registered work first (no registered oracle batch open; fresh-opus, rq2-anon-rest
   and the 31 U1 batches settled or recorded not run; no unsettled registered approval; the other workspace's ranks 3–4 submitted
   and settled), then X1 Sonnet → X1 Fable → X2 Sonnet → X2 Fable → extension. Each X2 only after its own X1 passed
   its X-gate; X2 Fable only after every X2 Sonnet tranche settled; the extension only after X2 Sonnet settled with
   its own X-gate passed and X2 Fable settled or not run (path B: only if X2 Fable is not run). X2 and the extension
   go canary first. A canary that fails or a remainder past the date leaves "canary-only (cost/time)", final. This
   departs from the registered order only in that the X steps exist at all.
7. Dates (author 2026-12-02 13:49): X1 may be submitted until 8 December, X2 and the extension until 9 December 2026
   NZ; nothing is submitted after 9 December. Enforced in code before planning and before every approval.
8. Folders: `runs/<date>/exploratory/<batch>/<sub-run>/run/`, outside the registered planner's roots; `EXPLORATORY.md`
   in every folder; analysis outputs `exploratory_*`. In the exploratory request files gitleaks' generic-api-key is
   silenced only for secrets of the exact inspect_ai request-id shape (shortuuid, 22 characters; path AND shape,
   X-FORMAT-CHECK C1, resting on the author decision 2026-12-02 14:06); any other generic finding there stops the push
   and is decided per string with evidence. Rule test (revision 1): paid 70 checks and exploratory 78 checks, 0 failed;
   an unquoted key-shaped api_key or auth_token value there still fires.
9. Refusal lines (X-MEMO B7): `analyse_pairs.py`, `analyse_fresh.py`, `ladder_budget.py`, `rescore.py` and
   `pilot_audit.py` (sheet, author sheet) stop with one line on any run whose manifest records `cls-x1` or
   `exploratory: true`, before reading a row; their outputs on registered runs are byte-identical (test).
10. Reading (`scripts/xfmt_analyse.py`): X1 validity only; X2 and the extension, when settled with every X-gate passed,
    per scenario × PV counts, coverage, acc_all and acc_valid with denominators, the §3.1 paired difference with the
    registered estimator and bootstrap, captioned "exploratory estimate", and the PV1 repeat agreement. No verdict or
    class word, no comparison with another model, with `cls-v2` runs or with the paper. A later registered measurement
    of the same items by these models would not be blind to this supplement.

Amendment (X3-BUILD, dated 2026-12-07; author decisions 2026-12-03 16:54 and 17:23; decisions DD-134, DD-135 with its
17:23 amendment, DD-136; an internal memo with its check, changes C1–C9 applied here). Decided on 3 December before
anyone read an X-FORMAT result; built and checked on mocks and plan-only only. Every output of the added stage also
carries "Added stage (author decision 2026-12-03 16:54 NZDT, DD-134): sized by cost alone on 3 December 2026, before
anyone read an X-FORMAT result; its pairs are the next ones of the frozen design in a fixed order."
- Item 4 (sizes): one further stage, same template, rule, settings and caps, no repeat sub-run: `xfmt-main2-fable`
  (main-stage pairs beyond Fable's first 4 per repository; 19 pairs = 228 requests at full size, floor 9) and
  `xfmt-ext2-sonnet` (ext1000 pairs beyond Sonnet's first 26; 29 pairs = 174 requests, floor 17); floors = the smallest
  sizes with a 100-request canary row. Pairs are taken rank by rank across the 24 repositories in ascending SHA-256 of
  "X3|<repo>" (new unit `pairs_next` with `Batch.skip` in `oracle_cls/batches.py`, an additive edit to a registered
  module: a stated exception to DD-122's new-modules-only rule, X3-CHECK C8; identity of `retained_pairs`,
  `request_items` and `canary_keys` for every registered and earlier X batch at every allowed size is tested, and the
  pinned registered hashes are unchanged). Item sets pinned (sorted ids, SHA-256 `be206537ef86…` and `d998eda6406c…`),
  checked before planning and before every approval. Money: every X3 plan row carries `out_tok_bound` =
  `max_tokens`, also on the canary's remainder re-plan (C4), so the bound is the worst case; it must fit (a) US$52 less
  every workspace's ledger spend above the 16:51 snapshot 171.032633, unsettled worst cases counted (C2), (b) the
  DD-127 ceiling left, and (c) the Console room 190.0 less the oracle ledger (C3, DD-135 amendment); Sonnet also fits
  52 less the worst cases of the Fable tranches actually submitted (C6). The planner shrinks from the end, never grows;
  below the floor not run (cost). Plan-only on 7 Dec: Fable 19 pairs (expected 4.762679, worst 50.313427), Sonnet 29
  (0.685395, 1.635390), money left 52.0 for each.
- Item 6 (order): `xfmt-main2-fable` after `xfmt-main-fable` settled; `xfmt-ext2-sonnet` after `xfmt-ext-sonnet` settled
  and after `xfmt-main2-fable` settled or recorded final; a prerequisite recorded not run or canary-only records the X3
  batch not run (C7). Canary first (22 and 17 requests at full size). A remainder whose re-planned worst case no longer
  fits the money left, or a late remainder, leaves "canary-only", final (C5).
- Item 7 (dates): the two X3 batches may be submitted until 14 December 2026 NZ; the five earlier X batches keep 8 and
  9 December (each batch is checked against its own last day).
- Item 10 (reading): the added stage alone is read for validity only (outcome counts, its own X-gate, tokens).
  Pooled readings, each pair once: Fable X2 main sub-run (never the repeat) + `xfmt-main2-fable`; Sonnet extension +
  `xfmt-ext2-sonnet`, and main + extension + `xfmt-ext2-sonnet`. Shown only if the earlier parts have their reading
  (own X-gates passed), the X3 batch settled in full and the X-gate limits pass on exactly the pooled rows; the X3
  part's own X-gate is printed beside it every time; the pooled reading comes first, then the earlier one. Not
  computed beyond DD-122's list: no difference between the new and the earlier pairs, no Sonnet-against-Fable
  difference. Sonnet 5.5 and Fable 5.2 remain not measured; nothing registered is touched.
- C1 of the build check (2026-12-07): (a) also subtracts the approved-but-unrecorded spend
  of every other workspace, and an X3 batch waits while a non-oracle paid run is approved or in flight (a layer2
  approval younger than 6 h, or a non-oracle ledger row after the 16:51 snapshot without its settlement row).

## D30 Ledger booked prompt-cache writes at the base input price — Deviation, budget accounting, oracle layer 3 (LEDGER-RECOST, dated 2026-12-03 07:05 NZDT; author note 2026-12-03 07:0x)

1. Error. Every Anthropic request of this repository carried a top-level `cache_control` `{"type": "ephemeral"}`
   (5-minute cache), set by Inspect's Anthropic provider, not by this repository. The provider billed the cached part
   of each prompt as a cache write at 1.25× the base input price (batch discount applied on top), but
   `oracle_cls/aggregate.py`, `oracle_cls/xfmt.py`, `oracle_cls/fetched.py` and `scripts/batch_fetch.py` added cache
   writes and cache reads to the input count, and `oracle_cls/paid.py` `cost_from_tokens` priced all input at the base
   price. Cache writes were 34–96% of input tokens by run (no cache reads: every prompt is unique), so the billed cost of a run
   was 1.6–23% above its booked figure.
2. Checked and not the cause: every paid run went through Message Batches at the batch price (msgbatch ids, provider
   "anthropic (Message Batches)", batch discount 0.5); the price rows in `ops/budget.yaml` equal the published prices
   (pricing page read 2026-12-03, Haiku 5.5 US$0.10 / 0.50 per MTok, batch 0.05 / 0.25, over 100,000 tokens 0.50 / 2.50);
   output tokens, thinking included, were counted as the provider reported them; no request set `inference_geo`.
3. Correction. A script recomputed all 58 Anthropic run folders from their logs (token counts
   only) with 1.25× on cache writes and the model's cache-read multiplier. The booked total it recomputes,
   US$104.786918, equals the oracle ledger to the cent; the real total is US$124.073254. Six dated correcting rows
   `correction-20261203-cachewrite-<task>` (+US$19.286336) were added to the ledger; no row was changed
   or removed. By task, booked → real: P10-pilot 4.7368 → 5.5057; P10-expand 18.7663 → 22.1884; FRESH-PROBE
   3.9028 → 4.6001; P9-step5 32.7714 → 39.5276; P10-unpaired (U1) 16.0273 → 19.6264; X-FORMAT 28.5823 → 32.6250.
   The author's Console reading of US$121.41 for the oracle workspace is US$2.66 below the recomputed total, most
   likely the Console's lag on the last X2 Fable batches.
4. Unchanged: no item, setting, size, analysis or result. Run manifests and settlement rows keep their booked figures
   as written; this entry and the correcting rows give the billed amounts. Plan estimates and the planner's per-step
   limits made before this date understated input cost by up to 25%. The effort-sweep costs in `REPORT.md` are
   corrected there. Before the next paid start, the booking and the planner must price cache writes at 1.25×.
5. Fixed in 853fca2 (CACHEWRITE-FIX, author decision 2026-12-03 07:1x item 1): booking and planner
   price cache writes at 1.25x; DD-127 ceiling 1:1. The multipliers are in `ops/budget.yaml`
   (`cache_write_multiplier` 1.25; `cache_read_multiplier` 0.025 Fable 5.2, 0.05 Opus 5.5 and Sonnet 5.5, 0.1 Haiku
   5.5), read by `oracle_cls/paid.py`, `oracle_cls/batches.py` and `ops/budget_check.py`. Booking (run_manifest
   `cost.computed_from_tokens`, fetched batches, X runs) prices base input, cache writes and cache reads apart per
   request, the Haiku 5.5 tier chosen on all input; on four run folders it reproduces the recomputed real cost of
   item 3 (`tests/test_cachewrite_fix.py`). The planner (`est_usd`, `est_bound`) and `budget_check.py estimate` price
   all input as cache writes; the canary check prices its input the same way. The DD-127 ceiling C is the oracle cap
   (no 60.177251 / 71.830809 scaling): at cap 170 and ledger 124.073254, US$45.926746 left. Nothing registered and no
   request field changed; `samples.tsv` keeps its columns and `input_tokens` all input.

## D31 Registered X-FORMAT confirmation sample for Fable 5.2 — Registered follow-up with an adjusted answer format, layer 3 only (XC-BUILD, dated 2026-12-08 00:35 NZDT; author decision 2026-12-07 23:5x)

1. What. A confirmation sample for Fable 5.2 under the X-FORMAT template `cls-x1`, decode rule `x1`, scorer
   `x_accuracy` and the X settings, registered before its first request (an internal memo with
   its changes after XC-CHECK C1–C4). Batch `xconf-fable`, task `X-CONFIRM`,
   one sub-run `conf` (CC+CA and WC+CA × PV1–PV3); code `oracle_cls/xconf.py`, `oracle_cls/xconf_used_pairs.json`,
   `scripts/xconf_batch.py`, `scripts/xconf_analyse.py`; `make batch-xconf-fable`, `make analyse-xconfirm`,
   `make xconf-mock`. New modules only: no shared module changed (identity tests in `tests/test_xconf.py`).
2. Items. Pairs not sent to Fable 5.2 in any X run (frozen list, 128 pairs, SHA-256 pinned and re-derived from the run
   folders by the tests), in the order: repositories by SHA-256("XC|<repo>"), each repository's unused main then
   ext1000 pairs by SHA-256("XC|<pair_id>"), taken rank by rank. 288 pairs (ids SHA-256 `2f568390…adc6d`), floor 110
   (`2015873728…69015`); every size is a prefix. 285 of the 288 (all 110 of the floor) were answered by Sonnet 5.5 in
   its X discovery runs. Sonnet 5.5 has 47 unused pairs (`2af6b758…a5d8`): skipped, label L5.
3. Money and steps. Priced at P_F = US$0.025988 per request (1.5 × the highest measured mean cost per request of
   Fable's X sub-runs, all input priced as cache writes); full size 1,728 requests = US$44.907264 against the stage
   limit US$45. Canary: the registered canary rule per stage at share 0.10 (111 main + 61 ext1000 = 172; 66 + 0 at the
   floor); then tranches in the same per-stage order, each sized so its max_tokens worst case W(step) ≤ R − 2.00
   (R = promotional credit left from the ledger) and its priced cost within check (e). After every settled step the
   cumulative measured cost per answered request is compared with P_F; above it the sample stops.
4. Outcomes. complete; "partial (cost)" (stop at P_F or a refused tranche) and "partial (time)" (remainder after 14
   December NZ): final, validity counts only, no Δ, interval or statement; "not run (cost)" / "not run (time)" before
   the canary.
5. Analysis (unchanged code of the registered analysis): gate "XC gate (H2 limits (b)–(e))" on the six cells, never
   worded "H2 passed"; estimator of protocol §3.1, `acc_all` primary and `acc_valid` beside; 95% one-stage cluster
   bootstrap over repositories (B = 10,000, seed 20261113); the layer-3 statement rule of §3.2 (`stats.verdict`), only
   with the gate passed, every step settled and the full size answered. Not pooled with, or compared against, any X
   discovery run, Sonnet, the registered Haiku and Opus rows, layer 2, `cls-v2` runs or the paper.
6. Unchanged: D24 (Sonnet 5.5 and Fable 5.2 remain not measured under `cls-v2`), D29 (the X discovery figures stay
   exploratory), every registered batch, item set, size, cap, template and analysis. The labels L1–L5 of the memo are
   written verbatim; L1's registration commit is read from git at run and analysis time (the last commit touching the
   XC code paths, required to be an ancestor of `main` and `github/main`, check (g)), because the build commit cannot
   name its own hash.
7. Dated 2026-12-08 01:1x NZDT (XC-BUILD-CHECK C1–C8, before any request): the date is read before every check;
   the stop rule is compared before any further step, also on resume; "verification failed" is final; transient check
   failures pause and never record a final outcome; approved unrecorded spend of another workspace pauses (f) and
   comes off R − 2; HEAD is pinned at the first submission and later steps need the same code; a statement needs
   B = 10,000; `SUPERSEDES_EXPLORATORY.md` in each XC folder supersedes the shared X runner's exploratory labels.
8. Dated 2026-12-08 01:3x NZDT (XC-BUILD-CHECK round 2, C9–C10, before any request): the stop rule is also compared
   right before "complete"; the first sizing reuses the ceiling result of the checks before it.
