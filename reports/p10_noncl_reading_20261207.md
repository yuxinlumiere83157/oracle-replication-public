# P10-noncl reading — `deepseek-flash` (contemporary model), the non-Claude comparator, registered rules

P10-ANALYSIS (author note 2026-12-07 22:5x); reading checked (changes C1 C2, both applied, `901e0e6`).
Written 2026-12-07 from 23:03 NZDT. No model, paid or web call was made for this reading.
Status: 已验证 (figures from committed outputs; reading checked, see above).

The comparator is a contemporary model. It is not the paper's DeepSeek V3, it is not a rerun of it, and nothing here
is compared with the paper's figures. Where `REPORT.md` §4 already gives a figure, the figure here is the same.
The Statement is provisional until the author's blind decode audit (D22). Abbreviations as in the P10-expand reading:
`P` = `runs/2026-12-02/paid`; `F` = `rescore-cd020300` (model-audited); `S` = `sens-ownerrows-9467207e` (strict).

## 1. What was sent and which version answered (D20)

- **Id sent:** `deepseek/deepseek-flash` (`P/noncl-comparator/main/run/run_manifest.json` `model.requested_id`; served
  id `deepseek-flash` on every response, `model.served_ids`, `model.served_mismatch` empty). The registered
  placeholder `deepseek/deepseek-chat` was retired by the provider on 2026-07-24 15:59 UTC and was never sent
  (`model.id_record`; D20 item 1).
- **Documented version:** `DeepSeek-V4.1-Flash-1017` at all 6 reads (before and after each of the two main
  invocations and the repeat; `P/noncl-comparator/version_record.json` `reads[].version`, `versions_read`), every
  read HTTP 200 with the same page SHA-256 (`reads[].sha256`). `crossing_versions` is false, so the row is not
  flagged "crossing versions"; the registered per-version split did not run ("one documented version read: no
  split", `sensitivity.reason`). The alias has no dated version of its own; the version is the one the provider's
  page documented at those times, not a verified identity of the weights served (`model.id_record.open_weights_note`).
- **Fingerprints:** one system fingerprint on all 3,660 responses (3,600 main, 60 repeat; `version_record.json`
  `fingerprints[]`, `primary.responses`; `run_manifest.json` `model.system_fingerprints`).
- **Request as sent:** temperature 0.1 sent, max_tokens 256, thinking disabled, no batch API, at most 500 connections
  (`run_manifest.json` `settings`). Any server-side mapping to the model temperature is not documented
  (`settings.temperature_note`; D20 item 5). All 3,600 logged main requests were checked against the registered
  request with no problem (`model.request_check`: checked 3,600, problems 0). The provider's default content checks
  applied (`model.content_checks`).

## 2. How the main sub-run ran

The main sub-run was submitted at 04:12:17 NZDT on 2026-12-02 (`P/noncl-comparator/main/run/batch_ids.jsonl`, first
`t`). The first invocation ended partial: 693 of 1,980 sent requests errored and 1,620 of 3,600 were not sent
(`P/noncl-comparator/main/run.log`, the first `status=partial` line); the error lines in that log are local
`OSError(24, 'Too many open files')` errors on this machine. Under the resume rule committed on 2026-11-14 (`RESUME=1`
re-sends only the requests that errored or are missing), the second invocation at 13:21
NZDT re-sent those 2,313 requests (`P/noncl-comparator/plan-resume1.json` `items[0].n`;
`run_manifest.json` `samples.requests_this_invocation`; `batch_result.json` `first_started` 04:12:13, `resumed` 1). The
final record has 3,600 rows, errors 0, missing 0 (`run_manifest.json` `samples.errors`, `samples.missing`). The
documented version was read before and after both invocations and did not change (section 1). No answer was
re-sent after it had been received, so no second draw enters the figures (`samples.second_draws` 0).

## 3. Main stage, paired Δ (300 pairs, 24 repositories, PV1–PV3)

From `P/noncl-comparator/main/run/{F,S}/analysis/analysis.json` (`delta_all`, `ci_all`, `delta_valid`, `ci_valid`,
`n_pairs_*`, `n_repos_all`, `verdict.key`, shown ×100):

| Model (contemporary model) | Decode | Δ acc_all [95% CI] | Δ acc_valid [95% CI] | pairs acc_all / acc_valid; repos | Statement |
|---|---|---|---|---|---|
| `deepseek-flash`, documented version DeepSeek-V4.1-Flash-1017 (D20) | model-audited | 14.4 [8.4, 20.9] | 14.4 [8.4, 20.9] | 300 / 300; 24 | direction holds for this contemporary model (provisional) |
| | strict | 14.3 [8.3, 20.8] | 14.3 [8.3, 20.8] | 300 / 300; 24 | same class |
| Claude Sonnet 5.5 (contemporary model) — not measured | not measured | not measured | not measured | not measured | not measured |
| Claude Fable 5.2 (contemporary model) — not measured | not measured | not measured | not measured | not measured | not measured |

Table note: Fable 5.2 was not measured. Sonnet 5.5 was not measured. Each one's pilot did not pass the decode gate (D24).
The fixed text and sentence of the PAID-PERMODEL and SONNET-NM-ORACLE updates in `REPORT.md` §4 apply to
this table unchanged. This is a finding about answer format under these prompts, not a result about whether
either model can tell a correct assertion from an incorrect one.

Both decodings give the class "positive" and the strict gate passed, so the word stands under the two-table rule
(protocol §9 H2(a) item 9). The registered-rules test (`results/ladder_registration.csv`, rows for this run): every
code file of the analysis was last changed before the first submission at 04:12:17 (latest `4537a4c`, 2026-12-01
07:55:41 NZDT); `oracle_cls/noncl.py` (version record; imported by `aggregate.py`) is in that test too, last changed at `489aa4d`,
2026-11-16 21:43:27, before the run.

Accepted / requests (`{F,S}/summary.json` `by_scenario[].hits`, `.n`): CC+CA 176 (strict 175), 191, 242 of 300 at
PV1, PV2, PV3; WC+CA 151, 148, 180 of 300. Errors 0 and refusals 0 (0 of 3,600). Strata (`source_strata`, Δ
acc_all, model-audited / strict): Apache Commons, 213 pairs, 16.8 [9.2, 25.4] / 16.7 [9.0, 25.3]; the other 7
repositories, 87 pairs, 8.5 [1.9, 15.8] under both.

Tokens and cost (`results/ladder.csv`; `summary.json` `tokens`; `run_manifest.json`
`cost.computed_from_tokens.usd`): 3,600 requests, 4,352,170 input and 5,886 output tokens, no thinking, US$1.312714
at the documented peak rate (0.30 / 1.20 USD per M tokens), on the author's own account, not the oracle workspace.
This equals the sum of its ledger rows (estimate 2.036321, settlements −0.883155 and +0.159548;
`results/ladder_sources/ledger_rows.jsonl`). The D30 cache-write correction concerns Anthropic requests only, so
booked and corrected cost are the same. The repeat sub-run: 60 of 60 answered, errors 0 (`P/noncl-comparator/repeat/
run/{F,S}/summary.json`); its agreement with the main pass is not given (no command committed before the run
computes it).

## 4. What these figures cannot show

- Whether the Δ comes from reading the shown code or from memory of the original code: contamination is neither
  removed nor measured (protocol §8 item 2); the strata describe and do not test it.
- Anything about the paper's DeepSeek V3, or agreement with the paper's tables.
- Any difference between this model and Haiku 5.5 or Opus 5.5: tiers are described, not tested.
- Whether the effective sampling temperature was 0.1 (only that 0.1 was sent).
- Which weights served the answers: the version is the documented one at six reads, with one fingerprint; it is not
  a verified weight identity.
- How the figures would change after the author's blind audit; they are provisional (D22).
