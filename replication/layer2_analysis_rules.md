# Layer-2 analysis rules: GPT-4o-mini rerun, `gpt-4o-mini-2024-07-18`, layer 2 (snapshot by inference)

Task LAYER2-GATE-FIX (author answers of 2026-11-19, items 1–7). Written 2026-11-19 from 10:43 NZDT, on branch
`repl/layer2-gate-fix`, before any decode gate, cell or comparison of the layer-2 run was computed and before the
author ran any command of section 1. **No layer-2 outcome was seen**: no results file, response text, decode result,
score or accuracy of the real run was opened, and no command of this document was run on the real run directory. This
document holds no layer-2 figure; the paper's figures are cited by file and line only.

Status: **已实施** for the rules as they stand in code (every one is cited by file and line; the citations are checked
by `tests/test_layer2_gate_fix.py::test_rules_document_citations_point_at_the_named_code`); **已验证** on invented mock
runs only (tests named in each section). Every rule of sections 2, 3, 5, 6 and 7, and the one-row-per-request rule of section 4, was in code on main before the run's first batch was created (main `fbcb85d`, 2026-11-18 00:29:08 NZDT; first create 05:41:50; plan reading §1) and is unchanged; the re-submission rules cited in section 4 (l.630) were added during the run (LAYER2-REFUSED-APPLY and LAYER2-RETRY-FIX, 2026-11-18 11:56–12:43 NZDT) and depend on no outcome. Sections 8–11 and 13 are LAYER2-GATE-FIX additions: procedure (8), the failed-gate rule (9), what
the report writes (10), descriptive items (11), input hashes (13). Linked from `protocol.md` §3.3 and
`replication/layer2.md` §10. Plan reading: G1–G12; its check: F1–F6.

## 0. Three limits (check F4 of the plan reading)

1. **The analysis code and the gate logic stay unchanged.** `analyse()` and `render()` of `scripts/layer2_analyse.py`
   (`scripts/layer2_analyse.py` l.95 (`def analyse(rows: list[dict], step_status: dict[str, str]) -> dict:`)) and
   `decode_gate()` (`oracle_cls/aggregate.py` l.154 (`def decode_gate(`)) are byte-identical to main `7d4b9f7`,
   except the two lines DD-058 changed (the primary difference iterates its repositories in sorted order; section 14);
   LAYER2-GATE-FIX only appends functions after them (section 11), adds runner modes (section 8) and report lines
   (sections 9–10, 13). `tests/test_layer2_gate_fix.py::test_analysis_unchanged_on_the_mock_fixtures_before_and_after`
   compares the code with a golden record (`tests/fixtures/layer2_analysis_golden.json`) on ten invented fixtures: every
   key `analyse()` returned and every line `render()` printed is the same, and the band, the classes, the statement
   words and the paper constants are equal on a fixed grid. The record was first written from the unchanged code
   (commit `f005b5f`) and written again after DD-058; between the two only the `missing_output` fixture's primary
   `ci_valid` moved (lower end 29.17 → 29.30 points), with no class, cell, band, word or printed line changed.
2. **The gate-only mode prints no accuracy, difference, interval or statement**, and no cell value, count by cell or
   paper figure (`tests/test_layer2_gate_fix.py::test_gate_only_prints_the_gate_result_and_nothing_else`).
3. **The blind sheet is opened only by the author** (author item 3); nobody else opens it, filled or not, or the audit
   table rows written from it.

## 1. The order, the commands, who runs them and where (author items 2, 3, 7)

All commands are run **by the author**, each as one plain line from the primary
checkout (where the run directory `runs/2026-11-18/layer2-gpt4omini` exists; it is untracked).

| # | Step | Command | Writes |
|---|---|---|---|
| 1 | Gate only | `make layer2-gate L2_RUN=runs/2026-11-18/layer2-gpt4omini` | `decode_gate.json` in the run directory; prints pass / fail / pending audit and the unmet conditions only |
| 2 | Blind audit sheet (only if step 1 says "pending audit") | `make layer2-audit-sheet L2_RUN=runs/2026-11-18/layer2-gpt4omini`; above 300 rows it writes nothing and prints the row count; after the author's go: `make layer2-audit-sheet L2_RUN=runs/2026-11-18/layer2-gpt4omini CONFIRM_ROWS=<the row count printed>` | `unique_answers.tsv` in the run directory |
| 3 | The author's audit | the author fills the `audit` column of `runs/2026-11-18/layer2-gpt4omini/unique_answers.tsv` in a plain-text editor, one mark per row, by the rule of `protocol.md` §9 "H2(a) labelling rule" | the sheet In each row type the mark after the last tab (the cell after `unparsed`); add or remove no tab and edit no other column — the read-back refuses the sheet otherwise and writes nothing. |
| 4 | Read back | `make layer2-audit-apply L2_RUN=runs/2026-11-18/layer2-gpt4omini AUDITOR="<name>"` | rows appended to `oracle_cls/decode_map_d2.tsv` (normalised, label, auditor, date, note) |
| 5 | Commit the table | `git commit -m "Layer-2 decode audit by the owner" -- oracle_cls/decode_map_d2.tsv` | a new decoder version (its rows are part of `decoder_sha256`) |
| 6 | Gate again | `make layer2-gate L2_RUN=runs/2026-11-18/layer2-gpt4omini` | `decode_gate.json` (the latest result is the one that counts, `protocol.md` §9) |
| 7 | Full report | `make layer2-report L2_RUN=runs/2026-11-18/layer2-gpt4omini` | `report.md`, `report.json`, `samples.tsv.gz`, `decode_gate.json` in the run directory |

If step 1 prints "pass" or "fail" with condition (a) met, steps 2–6 are skipped. The full report is refused (exit 4,
nothing written) while any string is pending the audit (`scripts/layer2_run.py` l.1432 (`if pend and not
before_audit:`)), because it writes `samples.tsv.gz`, which shows scenario, ground-truth label and hit beside every
answer; `--before-audit` overrides that only as the author's explicit choice. The order gate-only → sheet → audit → gate →
report is the author's (item 2); the time of each step is the author's to record (the gate record and the report carry
their own time stamps).

## 2. The measure behind "agrees" is `acc_all` (plan reading G6)

- `acc_all` = hits ÷ non-error rows (refusal, truncated and unparsed count as misses); `acc_valid` = hits ÷ answered
  rows (`scripts/layer2_analyse.py` l.53–57 (`def _acc(rs, key):`); the same denominators as `oracle_cls/aggregate.py`
  l.9 (`acc_all    = hits / n`) and l.10 (`acc_valid  = hits / answered`)).
- Every agreement class (*agrees*, *differs*, *undetermined*) of the 12 counted Table 1 cells is taken on the `acc_all`
  interval: the cell interval is the bootstrap of the per-repository `acc_all` values (`scripts/layer2_analyse.py`
  l.115 (`pr_all = per_repo(rows, scen, pv, "acc_all")`), l.119 (`ci = boot(pr_all)`), l.124 (`c["agreement"] =
  agreement(ci_pts, paper) if c["complete"] else "partial"`)); the three per-PV Δ use the `acc_all` interval too (l.140
  (`agreement=agreement(ci_pts, PAPER_DELTA[pv]) if ok else "partial"`)). The RQ2 bands use `acc_all` pooled over items
  (non-error rows; l.171 (`g = [int(r["hit"]) for r in rows if r["scenario"] == scen`)).
- `acc_valid` is shown beside each cell (l.121 (`acc_valid=100 * mean(pr_val.values()) if pr_val else None`)) and gets
  **no class**. It enters only Finding 1, where `acc_all` and `acc_valid` in different classes give "inconclusive
  (missing-output sensitive; snapshot by inference)" (`oracle_cls/stats.py` l.193 (`key = a if a == v else
  "missing"`)). There is no rule for a cell whose `acc_valid` would fall in another class: cells have none.

## 3. The decode gate H2 is all or nothing (plan reading G5)

- H2 (`protocol.md` §9) is computed by `oracle_cls/aggregate.py` l.154 (`def decode_gate(`) over the 21 cells model ×
  scenario × PV (12 RQ1 + 9 RQ2) of the one-row-per-request data: (a) no unique normalised answer is pending audit;
  in every cell (b) parse failures ≤ 5% of answered + unparsed, (c) truncated ≤ 5% of non-error rows, (d) at least one
  non-error row, (e) errors ≤ 5% of the cell's rows (thresholds l.29 (`GATE_MAX_PARSE_FAIL = 0.05`), l.30
  (`GATE_MAX_TRUNCATION = 0.05`), l.33 (`GATE_MAX_ERROR_SHARE = 0.05`)).
- It passes only if every condition holds in every cell and the run has a cell at all (l.185 (`passed=bool(cells) and
  not pending and not failed_cells`)). One failing cell fails the whole gate: no cell is set aside.
- Until it passes the analysis returns validity counts only (`scripts/layer2_analyse.py` l.96 (`gate =
  decode_gate(rows) if rows else`), l.103–104 (`if not gate.get("passed"):`)). Section 9 says what is reported then.

## 4. One result per request; the re-sent wave (plan reading §5, G12)

- The analysis reads **one row per base request id**: the first non-error draw, or the last error when every draw
  errored (`scripts/layer2_run.py` l.1150 (`def sample_rows(`), l.1156 (`if b not in best or
  (L.outcome_of(best[b]) == "error"`)); a re-send carries the suffix `-r2` and stands for the same request
  (`oracle_cls/layer2.py` l.140 (`def base_id(cid: str) -> str:`)).
- A failed or cancelled batch writes **no result rows** (`scripts/layer2_run.py` l.894 (`failed = f["batch_status"] in
  ("failed", "cancelled")`), l.898 (`frows = []`)), so its requests stay without a result and are planned again; a
  re-submission is refused if any of its requests already has a result or is in flight (l.630 (`a request already has
  a result or is in flight`)). The run's wave 2 (17,902 requests, refused by the provider) therefore drew nothing, and
  its ids were sent again in later waves (`reports/layer2_run_2026-11-18.md`, structure counts only).
- Test with a duplicated request id: `tests/test_layer2_gate_fix.py::test_one_result_per_request_with_a_duplicated_request_id`
  (the same id twice keeps the first draw; an error then its re-send, or then the same id answered, keeps the answer).

## 5. Cell value, Δ and the primary pooling (memo §6.2; plan reading G12)

- **Cell value:** the unweighted mean over repositories of per-repository accuracy, both measures
  (`scripts/layer2_analyse.py` l.121 (`c = dict(acc_all=100 * mean(pr_all.values())`)).
- **Δ per PV:** per repository acc(CC+CA) − acc(WC+CA), then the mean over repositories (l.128 (`a, b =
  per_repo(rows, "CC+CA", pv, "acc_all"), per_repo(rows, "WC+CA", pv, "acc_all")`)); the paper's unpaired quantity on
  the full sample, not the paired estimator of `protocol.md` §3.1.
- **Primary Δ:** per repository the mean of its three per-PV Δ, then the mean over the repositories that have a Δ at
  every PV (`scripts/layer2_analyse.py` l.143 (`repos = sorted(set.intersection(`), l.144 (`prim = {r: mean(dvals[pv][0][r] for pv in L.PVS) for r in
  repos}`)), the repositories taken in sorted order (DD-058). This equals the memo's "mean of the three PVs" when every repository has a value at every PV; otherwise
  the repositories without a Δ at some PV are left out of the primary Δ. It is computed only when all three per-PV Δ
  are complete (l.142 (`if len(dvals) == 3 and all(v["complete"] for v in deltas.values()):`)).

## 6. Interval, ±5-point band, three classes and the statement words (unchanged; author item 2)

- **Interval:** 95% percentile interval of a one-stage cluster bootstrap over repositories, B = 10,000,
  `default_rng(20261113)` (`oracle_cls/stats.py` l.123 (`def cluster_bootstrap(`), l.47 (`BOOT_SEED = 20261113`), l.48
  (`B_DEFAULT = 10_000`)); fewer than 2 repositories give no interval, which classifies as *undetermined*
  (`scripts/layer2_analyse.py` l.72–74 (`def agreement(ci_pts, paper):`)). RQ2: item-level percentile bootstrap, the
  two variants of a drop resampled independently (l.83 (`def item_boot(`)).
- **Band:** ±5 points (l.46 (`BAND = 5.0`)): the 95% interval of (ours − paper) inside [−5, +5] → *agrees* (l.76 (`if
  -BAND <= lo and hi <= BAND:`)); wholly above +5 or below −5 → *differs* (l.78 (`if lo > BAND or hi < -BAND:`));
  otherwise *undetermined*. The report gives the three counts of 12 and `partial_or_missing` (l.158
  (`partial_or_missing`)); there is no all-cells rule and no single "reproduced" word. WC+WA and Overall are shown and
  enter no count (l.123 (`if scen != "WC+WA":`)).
- **Finding 1 classes:** lower bound > 0 → positive; upper bound < 0 → negative; whole interval inside (−3, +3) points
  → small; else inconclusive; the two measures in different classes → missing (`oracle_cls/stats.py` l.176 (`def
  classify(`), l.49 (`SESOI = 0.03`), l.193 (`key = a if a == v else "missing"`)).
- **Statement words** (review R7; `oracle_cls/layer2.py` l.113–119 (`STATEMENT_WORDS = {`)), used for Finding 1 only
  (`scripts/layer2_analyse.py` l.151 (`statement=L.STATEMENT_WORDS[v["key"]]`)): "replicated (direction; snapshot by
  inference)", "contradicted (direction reversed; snapshot by inference)", "not replicated (effect absent or below 3
  points: CI within (-3, +3) points; snapshot by inference)", "inconclusive (neither the direction nor its absence
  shown; snapshot by inference)", "inconclusive (missing-output sensitive; snapshot by inference)". RQ2 gets no
  statement word. The per-PV Δ classes are shown and are not used for the statement (l.139 (`cls=S.verdict(ci, civ,
  layer=2)["key"]`)).

## 7. Partial cells

- A cell is complete when its step is complete, the canary step is complete, and the cell is not marked incomplete
  (`scripts/layer2_analyse.py` l.110 (`complete = lambda s, pv:`)); the runner marks a cell incomplete when more than
  2% of its requests have no result (`scripts/layer2_run.py` l.1145 (`if ids and k / len(ids) >
  L.MAX_ERROR_SHARE:`); `oracle_cls/layer2.py` l.79 (`MAX_ERROR_SHARE = 0.02`)).
- A partial cell is shown with its value and interval, is "partial" instead of a class, and takes no part in the counts
  (`scripts/layer2_analyse.py` l.124 (`if c["complete"] else "partial"`)); without all three per-PV Δ complete there is no statement (l.153 (`primary
  comparison not complete: no statement`)). Overall is shown only for PVs whose four scenarios are complete.

## 8. Gate only, blind audit sheet, labelling rule, read-back (LAYER2-GATE-FIX; author items 2, 3)

- **Gate only** (`scripts/layer2_run.py` l.1275 (`def gate_only(ctx: Ctx) -> int:`)): decodes, computes H2 with the
  unchanged `decode_gate()`, writes `decode_gate.json` (its result without the pending strings themselves — so including the gate's per-cell validity rates by scenario and PV (parse-failure, truncation and refusal rates, errors) but no accuracy and no answer string — plus status,
  conditions, decoder hash, results-file hash; l.1256 (`def gate_record(`)) and prints the status (pass, fail or
  pending audit) and, for each of (a)–(e), met or unmet; for (a) the number of strings pending audit. It prints no
  accuracy, cell value, count by cell or paper figure, and writes no report.
- **Labelling rule:** `protocol.md` §9 "H2(a) labelling rule", committed in `2b88717` (2026-11-19 10:25 NZDT) before any
  code that can generate a sheet. Marks `correct`, `incorrect`, `unparsed` (`oracle_cls/decode.py` l.36 (`MAP_LABELS =
  {"correct", "incorrect", "unparsed"}`)); a string counts as a verdict only if it states exactly one verdict without
  qualification, anything else is `unparsed`; when in doubt `unparsed`. The question each string answers is the prompt's
  (`oracle_cls/prompt.py` l.15–17 (`is the following assertion correct? Answer with only one word`)). A string goes on
  the sheet when decoder d2 leaves it `pending` (`oracle_cls/decode.py` l.85 (`return dict(label=None,
  rule="pending"`)). The auditor is the author, never a model.
- Dated note 2026-12-01: the shared audit table also holds `model-audit:` rows for layer-3 runs, so its
  version (decoder sha) changes; no such row decodes a layer-2 answer (guard in `sample_rows`), and the layer-2
  report stays tied to the decoder version it was computed under.
- **Sheet** (`scripts/layer2_run.py` l.1321 (`def audit_sheet(ctx: Ctx, confirm_rows: int | None) -> int:`)): every unique string pending audit,
  once, sorted by the string; columns `normalised, decoded, rule, outcome, audit` (l.1186 (`SHEET_COLUMNS =
  ("normalised", "decoded", "rule", "outcome", "audit")`)): the aggregate sheet's format without `model` (author) and
  without `count` (section 14, A-level choice), with no scenario, label, hit, item, request or repository; the `audit`
  column is empty; the header repeats the labelling rule. It prints its row count; above 300 rows (l.1187
  (`SHEET_MAX_ROWS = 300`)) it writes nothing and stops (exit 6) unless `--confirm-rows` names that row count; a wrong
  count is refused. It is never sampled and never overwritten.
- **Read-back** (l.1354 (`def audit_apply(ctx: Ctx, auditor: str | None) -> int:`)): refuses, writing nothing, unless
  the sheet holds exactly the strings now pending, in order, unchanged, each with one of the three marks, and the
  auditor is named and is not a model (l.1190 (`NOT_AN_AUDITOR = re.compile(`)); then appends the rows to
  `oracle_cls/decode_map_d2.tsv` in its existing format (normalised, label, auditor, date, note). A real run always uses
  the repository's table, the one table of every model (`scripts/layer2_run.py` l.185 (`self.audit_table =
  DEC.MAP_PATH`)); a mock run uses a sandbox copy. The table's rows are part of `decoder_sha256` (`oracle_cls/decode.py`
  l.120 (`def decoder_sha256() -> str:`)), so the author's audit is a new decoder version; the gate that counts is the
  latest under the current table (`protocol.md` §9).
- Tests: `tests/test_layer2_gate_fix.py` (gate only, sheet, 300 rows, never overwritten, read-back, refusals, full
  report refused while pending, Makefile targets).

## 9. A failed gate after the audit (author item 4; the stricter reading was taken)

- **Rule:** if H2 is not passed after the author's audit, the layer-2 result is reported as **descriptive counts only,
  labelled exploratory, with no agreement statement against the paper**. The decoder is not changed and nothing is
  re-run or re-sent because of a failed gate. No cell is set aside to make the gate pass (section 3).
- **Reading taken (the stricter of two):** "descriptive counts" means the validity counts the code already returns
  before H2 — per cell the rows by outcome (answered, unparsed, refusal, truncated, error) and the gate's own per-cell
  rates in `decode_gate.json` — and nothing else: no accuracy, no difference, no interval, no class, no paper figure.
  The other reading (descriptive accuracies without the paper) was not taken.
- **In code:** `analyse()` already returns only `h2_passed`, `decode_gate`, `validity`, `step_status` and a note when H2
  is not passed (`scripts/layer2_analyse.py` l.103–105 (`return out`)); the descriptive items of section 11 are computed only when H2
  has passed (l.311 (`if not an.get("h2_passed"):`)); the report's first lines carry "EXPLORATORY: decode gate H2 not
  passed" with the status and the unmet conditions (`scripts/layer2_run.py` l.1449 (`expl = [] if an["h2_passed"] else
  [`)), and `report.json` has `exploratory: true`. Test:
  `tests/test_layer2_gate_fix.py::test_failed_gate_after_the_audit_gives_exploratory_counts_only` (no paper figure, no
  accuracy word, no interval in the report).

## 10. What the report writes, and where

`make layer2-report` (author, primary checkout) writes in the run directory `runs/2026-11-18/layer2-gpt4omini/`
(untracked): `decode_gate.json` (l.1437 (`jdump(ctx.run_dir / GATE_NAME, grec)`)), `report.md` (l.1484
(`(ctx.run_dir / "report.md").write_text(`)), `report.json` (l.1485 (`jdump(ctx.run_dir / "report.json"`)) and
`samples.tsv.gz` (l.1501 (`(ctx.run_dir / "samples.tsv.gz").write_bytes(`)), whose last column `report_label` holds
"layer 2 (snapshot by inference)" on every row (memo l.40; plan reading G12). It prints the report. It sends nothing,
changes no ledger row and does not write the audit table. `report.md` begins with the fixed statements
(`oracle_cls/layer2.py` l.627 (`def has_fixed_statements(text: str) -> bool:`)) and, when H2 is not passed, the
exploratory line; its Run section gives the token totals, the batch dates and the input hashes (section 13); it ends
with the method differences of memo §6.7 (`oracle_cls/layer2.py` l.102 (`METHOD_DIFFERENCES = (`)).

## 11. Items memo §6 promised and `analyse()` does not compute (author item 5; plan reading G7, G8)

Implemented now as pure computation from the same rows, descriptive, no new class, no new statement, computed only when
H2 has passed (`scripts/layer2_analyse.py` l.309 (`def descriptive(`), printed by l.423 (`def render_descriptive(`)),
tests `test_descriptive_items_follow_the_definitions_already_in_the_code`, `test_passed_gate_report_carries_the_promised_items`,
`test_analysis_is_identical_under_different_hash_seeds`:

| Item (plan reading) | Done as | Definition taken from |
|---|---|---|
| G7(a) Overall, repository-mean pooling | per repository `acc_all` pooled over the four RQ1 scenarios, mean over repositories | `oracle_cls/aggregate.py` l.139 (`overall_repo_mean=_repo_mean(rq1, "acc_all")`) |
| G7(b) intervals and differences from the paper for Overall | both poolings: cluster bootstrap over repositories (repository mean: `boot`; pooled: the same bootstrap of the pooled ratio, `scripts/layer2_analyse.py` l.281 (`def ratio_cluster_boot(`)); ours − paper with its interval; and the gap Overall − simple mean of the four cells, ours under both poolings and the paper's (memo §6.6) | memo §6.2 interval, §6.3 item 3, §6.6 |
| G7(c) S1 acceptance rate per scenario | share of answers decoded "correct", per RQ1 scenario × PV, repository mean, of non-error rows (with interval) and of answered rows | `protocol.md` §1 S1; cell value of memo §6.2 |
| G7(d) S2, Overall highest at PV3 | yes / no under each pooling, only when Overall exists at every PV (the tail ran) | memo §6.3 item 3 |
| G7(e) sensitivity interval, repositories fixed and items resampled within each | the 12 Table 1 cells (`acc_all`), the three per-PV Δ and the primary Δ (both measures); the mean of n resampled 0/1 items drawn as Binomial(n, h/n)/n (`scripts/layer2_analyse.py` l.293 (`def fixed_repo_boot(`)); not used for any class | memo §6.2; `protocol.md` §3.1 |
| G7(f) per cell n, errors, answered, refusals, truncated, unparsed, coverage | `aggregate.stats` per cell; refusals by channel (`message.refusal`, `finish_reason content_filter`) | `protocol.md` §3.1; memo §6.2 |
| G7(g) dates of the first and last batch; token totals (check F6); method differences | report Run section (`scripts/layer2_run.py` l.1401 (`def run_tokens(`), l.1411 (`def batch_dates(`)); `METHOD_DIFFERENCES` | memo §6.7 |
| G7(h) printing of the per-PV Δ classes, the 9 RQ2 cells and "GitBug clustering not modelled" | report lines after the analysis | memo §6.3 item 1, §6.4 |
| G8 Table 4 "correct-code only" (CC+CA and CC+WA together), `acc_all` | both readings registered: **shown value = repository mean** (per repository pooled over the two scenarios, mean over repositories), **sensitivity row = pooled over items**; intervals and ours − paper (`scripts/layer2_analyse.py` l.230 (`PAPER_TABLE4 = {1: 54.72, 2: 55.10, 3: 63.39}`)); no class | memo §6.3 item 3 and §6.1; check F5 |

**Not done, with the reason** (`scripts/layer2_analyse.py` l.231 (`NOT_DONE = (`); printed in the report):

- *Difference from the paper for the acceptance rate (S1):* the paper prints no acceptance rate; deriving one from
  Table 1 (100 − accuracy for the WA scenarios) assumes that every answer of the paper was decoded: an assumption, not
  a computation from our outputs.
- *An interval for S2:* the memo registers S2 as a yes / no on the Overall values; an interval for a maximum over three
  PVs is defined nowhere in the memo, the protocol or the code.
- *Refusal categories:* the provider returns no refusal category (`message.refusal` is free text); refusals are counted
  by channel instead.
- *Committing the run directory's small files and `run_manifest.json` (memo §9 storage; G11):* see section 13.

Nothing is added after any figure has been seen (author item 5).

## 12. Where the comparison is written, and by whom (plan reading G10)

The record of the comparison is the runner's `report.md` and `report.json` in the run directory, produced by the
author's `make layer2-report` (section 1). The table of `REPORT.md` §3 is copied from `report.json` only after the author's
go. No layer-2 figure is set beside a paper figure before that.

## 13. Inputs bound before the analysis (plan reading G11)

- **Done:** `decode_gate.json` and the report give the sha256 of the results file and its row count, the decoder hash
  used, the audit-table row count, and the decoder hash stored in `state.json` at the run's start (`scripts/layer2_run.py`
  l.1256 (`def gate_record(`)); the author can see whether the audit changed the decoder (it does whenever a row is
  added).
- **Open (not done here):** committing the run directory's small files (`state.json`, `batch_ids.jsonl`,
  `batch_events.jsonl`, `settlements.jsonl`, the sheet, `decode_gate.json`, `samples.tsv.gz`) and a `run_manifest.json`
  (memo §9 storage). Binding them would mean committing files of the real run directory, which this task may not open
  or copy; it is left to the author or a task whose brief allows it.

## 14. Choices made in this task, and one defect fixed by DD-058

- **No `count` column on the sheet** (A-level): the count of a string would let the auditor see how much a mark moves
  the gate; the labelling rule judges each string on its text alone (protocol §9 rule 5). The aggregate sheet's other
  columns are kept.
- **No answer strings in `decode_gate.json`** (A-level): `pending_examples` is left out so the strings exist only on
  the blind sheet.
- **The full report waits for the audit** (A-level, procedure): refused while a string is pending, so `samples.tsv.gz`
  (scenario, label and hit beside every answer) cannot unblind the auditor; `--before-audit` is the author's override.
- **Defect found by this task, fixed by DD-058:** the primary Δ took its repositories from a Python set, so the order
  in which the cluster bootstrap maps resampled indices to repositories, and with it the primary interval, depended on
  Python's per-process hash seed (`-I` ignores `PYTHONHASHSEED`); on invented fixtures the interval moved in its second
  decimal between seeds, and a Finding 1 class at a boundary could have changed between two runs of the same command.
  No other set's order reaches a bootstrap or a printed value in `scripts/layer2_analyse.py` (cells and per-PV Δ follow
  row order; the descriptive items of section 11 sort their repositories).
- 2026-11-19 10:58 NZDT, DD-058 (decided before any layer-2 gate or cell): the primary
  difference iterates its repositories in sorted order (`scripts/layer2_analyse.py` l.143 (`repos =
  sorted(set.intersection(`), l.145 (`reposv = sorted(set.intersection(`)), so the registered seed fixes the
  interval; no counted cell, band, class or statement word changed (test
  `tests/test_layer2_gate_fix.py::test_analysis_is_identical_under_different_hash_seeds`).
