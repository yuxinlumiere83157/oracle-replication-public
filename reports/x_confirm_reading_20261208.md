Registered follow-up with an adjusted answer format (cls-x1): Fable 5.2 under template cls-x1 and decode rule x1 with the X-FORMAT settings, on pairs never sent to Fable 5.2 in any X-FORMAT run, most of them answered by Sonnet 5.5 in its X-FORMAT discovery runs, chosen by a fixed hash order; registered in commit 8b1d5cd9c1ae7e464ab7a4963610f0e7c85989db before its first request (DD-137); reported on its own.

# X-FORMAT confirmation sample (xconf-fable): reading, 8 December 2026

Status: 已验证 (reading written 2026-12-08 02:14 NZDT; checked, changes C1 C2 C3, all applied). Author decision 2026-12-07 23:5x; DD-137; `docs/deviations.md` D24, D29, D31.

Sources. `A` = `runs/2026-12-08/xconfirm-analysis-021100/xconfirm_analysis.json` (the `.md` beside it prints the same figures; written by `make analyse-xconfirm`). `B` = `runs/2026-12-08/xconfirm/xconf-fable/batch_result.json`. `S`, `G`, `M` = `summary.json`, `x_gate.json`, `run_manifest.json` in `runs/2026-12-08/xconfirm/xconf-fable/conf/run/`. In that folder the shared X runner's "exploratory" labels and gate name do not describe this run; `SUPERSEDES_EXPLORATORY.md` and `REGISTERED_FOLLOWUP.md` replace them. No `samples.tsv`, log or `.eval` file was opened. No paid, model or web call.

## 1. What was run

Fable 5.2 (`M model.served_ids` = `claude-fable-5-2`, `served_mismatch` empty, no fallback) under template `cls-x1` (`M prompt.version`, `prompt.sha256` 008fa6280a91…, the same as the X runs), decode rule `x1`, scorer `x_accuracy-x1`, effort low, `max_tokens` 8,192, adaptive thinking (`M settings`). Sample: 288 pairs never sent to Fable 5.2 in any X-FORMAT run (`A n_pairs`; pin `B pins.full` 2f568390…adc6d). 285 of them were answered by Sonnet 5.5 in its discovery runs (registered disclosure, D31 item 2). They come from 24 repositories (`A estimate.repositories_acc_all`), 185 main and 103 ext1000 (`B steps[].main` and `.ext1000` sum to 1,110 and 618 requests, 6 per pair). Each pair was sent as CC+CA and WC+CA × PV1–PV3, giving 1,728 requests (`M samples.count`; `S tokens.n_samples`). The work ran as a canary of 172 requests (111 main + 61 ext1000), then 8 tranches (`B steps[].requests`, `.main`, `.ext1000`), from 01:48:34 to 02:10:44 NZDT (`B first_started`, `B finished`). It finished complete, "every key of 288 pairs answered and verified in 9 steps" (`B xc_status`, `B xc_reason`). Cost was US$28.156761 (ledger task X-CONFIRM: `B ledger_spent_task`, `M cost.computed_from_tokens.usd`; the sum of the 20 X-CONFIRM rows in the ledger gives the same figure). The stop rule never triggered. The largest cumulative cost per answered request at any check was 0.01646395, against P_F = 0.025988 (`B stop_rule_checks[].per_request_usd`, all `stop` false; this check prices all input as cache writes, so its total of 28.4497 is above the ledger). Registration came before the first request: commit 8b1d5cd (01:45:10) was merged into oracle main as 6e6d166 and pushed at 01:47:32, and the canary started at 01:48:34 (`B registration_commit`, `B code_head`).

## 2. Validity

The registered XC gate (H2 limits (b)–(e)) passed on all 1,728 rows: 0 failed cells and 0 empty cells (`A gate.passed`, `gate.failed_cells`, `gate.empty_cells`, `gate.rows`). In each of the six scenario × PV cells (n = 288 each), the parse-fail, truncation, refusal and error counts are all 0 (`A gate.cells[]`). Every cell was 100% answered (`A cells[].coverage`). Because nothing was missing, `acc_all` and `acc_valid` are identical.

## 3. Result

- Paired Δ `acc_all` (primary) is **13.7 points**, with a 95% cluster-bootstrap interval over repositories of **[8.4, 19.3]** (B = 10,000, seed 20261113). It rests on 288 pairs from 24 repositories (`A estimate.delta_acc_all` 0.136574, `ci95_acc_all` [0.084491, 0.193287], `estimate.bootstrap`).
- `acc_valid` is the same: 13.7 [8.4, 19.3] (`A estimate.delta_acc_valid`, `ci95_acc_valid`).
- Cells (`A cells[].acc_all`): CC+CA 99.3 / 99.3 / 99.7 and WC+CA 85.1 / 87.5 / 84.7 at PV1 / PV2 / PV3.
- Reported beside, never for the statement (`A estimate.beside`): the stratified bootstrap gives [10.5, 17.0]. Per PV, the results are PV1 14.2 [9.0, 20.1], PV2 11.8 [6.6, 17.7] and PV3 14.9 [9.4, 21.5].
- The MDE80 at the achieved size is 6.7 points (τ = 0) / 7.2 points (τ = 5) (`A estimate.mde_at_achieved_size.mde80_points`).
- The registered statement, exactly as the analysis prints it (`A statement`; `verdict.key` positive for both measures, no note): **"Fable 5.2, registered follow-up with an adjusted answer format (cls-x1): direction holds for this contemporary model (acc(CC+CA) > acc(WC+CA))"**.

## 4. Labels

The status is "registered follow-up with an adjusted answer format (cls-x1)". The labels L1–L5 below are quoted verbatim from `A labels`. L1 is the first line of this file.
- L2: "The X-FORMAT discovery figures (seven steps, 3 to 7 December 2026) stay exploratory, outside the registered analysis, and are not pooled with this sample."
- L3: "Under the registered template cls-v2, Sonnet 5.5 and Fable 5.2 remain not measured (D24); this follow-up does not change that record."
- L4: "Protocol §5.2 registers the ext1000 items for Haiku 5.5 only; the Fable 5.2 rows on them belong to this follow-up alone."
- L5: "Sonnet 5.5 is not in the registered follow-up: only 47 pairs were never sent to it in an X-FORMAT run, too few for a useful sample (MDE 16.4–16.8 points against the registered 11.3), and no item was reused."

Sonnet 5.5 was skipped, so there is no confirmation result for Sonnet.

## 5. What it cannot show

- The result describes one model under one adjusted template, on this sample alone. It is not a finding when set against the registered Haiku 5.5 or Opus 5.5 rows, the comparator, layer 2, any `cls-v2` run, the paper or the X-FORMAT discovery figures. None of these was computed or tested (`A not_computed`).
- It gives no Sonnet-against-Fable figure and no tier ordering, and it makes no per-repository or per-stage statement.
- It does not change D24: under the registered template, Fable 5.2 is still not measured.
- Contamination is not removed or measured. The pairs come from the same public repositories as every other run, so the Δ cannot separate reading the shown code from memory of the original code (protocol §8 item 2).
- CC+CA acceptance is 99.3–99.7% in every PV, close to 100%, and WC+CA acceptance is 84.7–87.5% (`A cells[].acc_all`); this sample therefore says little about how CC+CA acceptance could change. This describes the cells and is not a further test or finding.
- The interval is percentile-based over only 24 repositories.
