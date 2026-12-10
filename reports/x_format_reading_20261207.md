Exploratory (X-FORMAT, template cls-x1, decode rule x1; written after the cls-v2 pilot gates failed): outside the registered analysis. Sonnet 5.5 and Fable 5.2 remain not measured (D24).

# X-FORMAT reading, 7 December 2026

Status: 已验证 (reading written 2026-12-07 17:25 NZDT; checked, changes C1 C2 C3a C3b C4 C5, all applied 2026-12-07). Author note 2026-12-07 17:23, author decision 2026-12-03 16:54.

Sources. `A` = `runs/2026-12-07/exploratory-analysis-172417/exploratory_analysis.json` (the `.md` beside it prints the same figures). `S`, `G`, `M` = `summary.json`, `x_gate.json`, `run_manifest.json` in `runs/<date>/exploratory/<batch>/<sub-run>/run/` (dates 2026-12-03 and 2026-12-07). Rules: DD-122, DD-127, DD-128, DD-133 to DD-136; `docs/deviations.md` D24, D29, D30. No `samples.tsv`, log, `.eval`, request or result file, and no `batch_result.json`, was opened. No paid, model or web call.

## 1. What was run

Models: Sonnet 5.5 (`claude-sonnet-5-5`) and Fable 5.2 (`claude-fable-5-2`); the served model equals the requested one in every run, no fallback (`M model.served_ids`, `served_mismatch` empty, `fallback_samples` 0). Template `cls-x1` (the frozen cls-v1 rendering plus one final-line instruction; `M prompt.version`, one `prompt.sha256` 008fa6280a91… in all nine sub-runs), decode rule `x1` (`M prompt.decode_rule`), scorer `x_accuracy-x1`, PV1–PV3, Message Batches. Settings: effort low; Sonnet `max_tokens` 1,024, Fable 8,192 with adaptive thinking (`M settings`). All seven steps are settled (`A steps.<batch>.state`).

| Step | Batch | Size | Requests (`S tokens.n_samples`) | Booked cost, US$ (`M cost.computed_from_tokens.usd`; first five sub-runs before the D30 correction) |
|---|---|---|---:|---:|
| X1 | xfmt-pilot-sonnet | 13 pilot pairs | 156 | 0.405917 |
| X1 | xfmt-pilot-fable | 13 pilot pairs | 156 | 1.924756 |
| X2 | xfmt-main-sonnet | 300 main pairs + PV1 repeat | 3,600 + 60 | 10.094331 + 0.069645 |
| X2 | xfmt-main-fable | 96 main pairs (4 per repository) + PV1 repeat | 1,152 + 60 | 16.087696 + 0.485351 |
| Extension | xfmt-ext-sonnet | 624 ext1000 pairs (k = 26) | 3,744 | 13.050732 |
| X3 | xfmt-main2-fable | 19 further main pairs | 228 | 3.912294 |
| X3 | xfmt-ext2-sonnet | 29 further ext1000 pairs | 174 | 0.538833 |

Cost: US$50.612252, the oracle ledger's booking of task X-FORMAT (all rows of task X-FORMAT, including the D30 row `correction-20261203-cachewrite-X-FORMAT`, +4.042697). The nine manifest figures in the table sum to US$46.569555; the five sub-runs settled before the D30 fix (both pilots, Sonnet main and repeat, Fable main; 28.582345) priced cache writes at the base input price and keep those figures as written (D30 item 4), and the correction row brings them to 32.625042. X3 alone: US$4.451127. `M cost.actual_usd` is empty in every manifest, so no invoice figure is cited. Pair counts are `A …paired_difference.all.pairs` and the cell `n`; the Fable X2 size was set by cost under the DD-127 ceiling, the X3 sizes by cost alone on 3 December before any X result was read.

## 2. Validity

X-gate = "X-gate (H2 limits, exploratory)": per model × scenario × PV cell, parse failures, truncation and errors each at most 5% (`G max_parse_fail`, `max_truncation`, `max_error_share` = 0.05). It is never "H2 passed".

| Sub-run | Answered / requests (`S outcomes`) | Truncated | Unparsed (`M parse_failures`) | Refusals (`M refusals.count`) | Errors (`S errors`) | Failed cells (`G failed_cells`) | X-gate (`G passed`) |
|---|---:|---:|---:|---:|---:|---:|---|
| pilot-sonnet | 156 / 156 | 0 | 0 | 0 | 0 | 0 | passed |
| pilot-fable | 156 / 156 | 0 | 0 | 0 | 0 | 0 | passed |
| main-sonnet main | 3,597 / 3,600 | 3 | 0 | 0 | 0 | 0 | passed |
| main-sonnet repeat | 60 / 60 | 0 | 0 | 0 | 0 | 0 | passed |
| main-fable main | 1,152 / 1,152 | 0 | 0 | 0 | 0 | 0 | passed |
| main-fable repeat | 60 / 60 | 0 | 0 | 0 | 0 | 0 | passed |
| ext-sonnet | 3,737 / 3,744 | 7 | 0 | 0 | 0 | 0 | passed |
| main2-fable (X3) | 228 / 228 | 0 | 0 | 0 | 0 | 0 | passed |
| ext2-sonnet (X3) | 174 / 174 | 0 | 0 | 0 | 0 | 0 | passed |

- Every invalid reply in the supplement is a Sonnet `max_tokens` stop: 10 of 7,734 Sonnet requests. The highest cell truncation rate is 0.0033 (1 of 300; main) and 0.0032 (2 of 624; extension) (`G cells[].truncation_rate`). Fable has none in 1,596 requests. No reply was unparsed, refused or in error; no cell is empty and no string is pending (`G empty_cells`, `pending_unique_answers` = 0).
- Pooled, per DD-136, with the new part's own gate beside each pooled figure (`A x3_pooled.<block>.x3_part_x_gate.passed` and `.pooled_x_gate`):
  - Fable X2 main + main2: own X-gate of xfmt-main2-fable passed; pooled X-gate passed, 1,380 rows, 0 failed cells.
  - Sonnet extension + ext2: own X-gate of xfmt-ext2-sonnet passed; pooled passed, 3,918 rows, 0 failed cells.
  - Sonnet main + extension + ext2: own X-gate of xfmt-ext2-sonnet passed; pooled passed, 7,518 rows, 0 failed cells.
- The X3 parts alone are read for validity only (`A steps.xfmt-main2-fable.reading_withheld`, same for ext2); at 19 and 29 items per cell their own gate allows no invalid reply, and there was none.
- As gate results only: the cls-v2 pilots of both models did not pass H2 (D24: Fable 2 of 12 cells on parse failures; Sonnet 5 of 12 on parse failures and truncation); the cls-x1 pilots passed the X-gate with 0 failed cells. No accuracy or answer-derived figure is compared across the two templates.

## 3. What the accuracy figures show, and what they do not

All figures are exploratory estimates in the analysis's own estimands: per scenario × PV `acc_all` (hits over all requests) and `acc_valid` (hits over answered), and the paired difference CC+CA − WC+CA per pair, PV1–PV3, repository mean, with a one-stage bootstrap over repositories (`A …paired_difference.definition`). Each model is described on its own.

Sonnet 5.5, main + extension + ext2 pooled (`A x3_pooled.sonnet_main_extension_plus_x3.reading`), quoted first as DD-136 fixes:
- Cells, `acc_all` at PV1 / PV2 / PV3: CC+CA 0.951 / 0.928 / 0.966 (n = 953); WC+CA 0.800 / 0.795 / 0.722 (n = 953); CC+WA 0.763 / 0.753 / 0.863 and WC+WA 0.900 / 0.903 / 0.913 (n = 300; these two scenarios come from the main run only, since ext1000 pairs carry CC+CA and WC+CA).
- Paired difference, `acc_all`: 0.1766, 95% interval [0.1216, 0.2332], 953 pairs, 24 repositories; `acc_valid` 0.1767 [0.1217, 0.2336].
- Earlier readings, always printed beside it: main + extension 0.1736 [0.1179, 0.2315], 924 pairs (`A main_plus_extension_sonnet`); main alone 0.1903 [0.1299, 0.2552], 300 pairs; extension alone 0.1656 [0.1100, 0.2238], 624 pairs; extension + ext2 0.1702 [0.1157, 0.2268], 653 pairs.
- PV1 repeat agreement 58 of 60 (`A steps.xfmt-main-sonnet.repeat_agreement`).

Fable 5.2, X2 main + main2 pooled (`A x3_pooled.fable_x2_main_plus_x3.reading`):
- Cells, `acc_all` = `acc_valid` (coverage 1.0), PV1 / PV2 / PV3, n = 115: CC+CA 0.991 / 0.974 / 0.974; WC+CA 0.852 / 0.878 / 0.861; CC+WA 0.835 / 0.817 / 0.904; WC+WA 0.913 / 0.887 / 0.913.
- Paired difference: 0.1167, 95% interval [0.0583, 0.1826], 115 pairs, 24 repositories. Earlier reading (X2 main alone): 0.1354 [0.0660, 0.2153], 96 pairs.
- PV1 repeat agreement 59 of 60 (`A steps.xfmt-main-fable.repeat_agreement`).

What this shows. Under cls-x1 and rule x1, both models gave decodable answers within the gate limits on every step, so the cells can be described. For each model, in its own rows, the correct pair (CC+CA) is accepted more often than the pair with wrong code (WC+CA) at every PV; the paired difference and its interval are given above as exploratory estimates, with no test. `acc_all` and `acc_valid` differ by at most 0.0031 in any cell (at most 0.0029 in the pooled Sonnet reading), so the few truncated replies do not carry the picture.

What it does not show.
- Not a measurement. "Not measured" stands for Sonnet 5.5 and Fable 5.2 in every registered statement; no statement word of protocol §3.2 or §3.3, no test and no class is attached to any figure here.
- Nothing about these models against the registered Haiku 5.5 or Opus 5.5 results, the comparator, layer 2 or the paper, and no tier ordering.
- No Sonnet-against-Fable difference: the two models answered different item sets of different sizes, and none was computed.
- Not that the format "fixes" a model, and no cls-x1-against-cls-v2 difference in accuracy.
- No difference between the X3 pairs and the earlier pairs.

## 4. Limits

- Exploratory: the template, rule and cap were written after the cls-v2 pilot gate outcomes that motivated them (D29). The X3 sizes were fixed blind to X results, but the stage is exploratory all the same.
- Format change: cls-x1 adds an instruction the paper's prompt does not have, Sonnet's cap is four times its registered one, and rule x1 has no human audit. A figure here describes the model under this format only.
- Sample sizes: Fable rests on 115 main pairs (4 or 5 per repository) and 115 items per cell; its interval is about 0.12 wide. Sonnet's CC+WA and WC+WA cells have 300 items; its paired difference uses CC+CA and WC+CA only, as for Fable.
- Repository coverage: all pooled readings span the 24 repositories, but the bootstrap has only 24 clusters, and Fable has too few pairs per repository to say anything per repository. The ext1000 items are registered for Haiku 5.5 only; Sonnet's rows on them are outside the registered analysis.
- One run per item apart from 60 PV1 repeats per model; the repeat agreement is the only evidence on run-to-run variation.
- Every manifest records `dirty_worktree: true` (`M dirty_worktree`). The runner sets it when any file outside `runs/` is modified or untracked anywhere in the repository (`scripts/run_classification.py` `git_info`); the X submission path separately refused any step with uncommitted changes in `oracle_cls/`, `scripts/` or the Makefile or off main (`oracle_cls/xfmt.py` `build_commit_problem`), so the flag does not mean the code that ran was uncommitted, and it changes no figure here.
- Costs are computed from tokens, not read from an invoice.
- A later registered measurement of these models on the same items would not be blind to these outputs (D29 item 10).

Sentence for Appendix X of `REPORT.md`:

> Under the exploratory template cls-x1 and decode rule x1, all seven X-FORMAT steps for Sonnet 5.5 and Fable 5.2 passed the exploratory X-gate (10 truncated replies of 9,330 requests, none unparsed, refused or in error), and the exploratory estimate of the paired difference CC+CA − WC+CA was 0.177 (95% interval 0.122 to 0.233; 953 pairs, 24 repositories) for Sonnet 5.5 and 0.117 (0.058 to 0.183; 115 pairs, 24 repositories) for Fable 5.2, each read on its own; these figures are outside the registered analysis, are not compared with any other model, template or the paper, and both models remain not measured (D24).
