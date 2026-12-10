# P10-expand reading — Claude Haiku 5.5 and Claude Opus 5.5 (contemporary models), registered rules

P10-ANALYSIS (author note 2026-12-07 22:5x); reading checked (changes C1 C2, both applied, `901e0e6`).
Written 2026-12-07 from 23:03 NZDT. No model, paid or web call was made for this reading.
Status: 已验证 (figures from committed outputs; reading checked, see above).

Every figure below is read from a committed file named beside it. Where `REPORT.md` §4 ("2026-12-02 paid reading")
already gives a figure, the figure here is the same; nothing in this file replaces it. All models are contemporary
models. No figure is compared with the paper's tables. Tiers are described, never tested against each other. Every
Statement is provisional until the author's blind decode audit (D22): the primary decoding is model-audited (author
step not done), with the strict decoding (model marks counted as unparsed) beside it. Sonnet 5.5 and Fable 5.2 are
not measured (D24); in `results/ladder.csv` each has one row with every figure cell "not measured". The X-FORMAT
figures for those two models are exploratory, outside the registered analysis, and are not in this file.

Abbreviations: `P` = `runs/2026-12-02/paid`; `F` = re-score folder `rescore-cd020300` (model-audited);
`S` = `sens-ownerrows-9467207e` (strict). Δ = paired CC+CA minus WC+CA acceptance in points, 95% cluster-bootstrap
interval over repositories (protocol §3.1), fields `delta_all`, `ci_all`, `delta_valid`, `ci_valid`,
`n_pairs_all`, `n_pairs_valid`, `n_repos_all` of `<folder>/analysis/analysis.json` (shown ×100, one decimal).

## 1. Which figures are registered (dates)

The test is the one ORACLE-PAID-READING used: a figure is registered only if the command that produces it was
committed before the first submission of the run it reads. `make ladder` writes the table of that test,
`results/ladder_registration.csv`: for each run and decoding, each code file of the paired analysis
(`scripts/analyse_pairs.py`, `oracle_cls/stats.py`, `oracle_cls/aggregate.py`, `scripts/rescore.py`,
`oracle_cls/model_audit.py`, `oracle_cls/decode.py`, `oracle_cls/template_versions.py`, `oracle_cls/noncl.py`), its
last change before the
commit that added the analysis output, and the run's first submission (`<run>/batch_ids.jsonl`, first `t`, in NZDT).
All 96 rows read "code first", "registered". The latest code change is `4537a4c` at 2026-12-01 07:55:41 NZDT
(`analyse_pairs.py`, `template_versions.py`); the first submission is `expand-haiku/main` at 2026-12-02 02:55:18
(`expand-opus/main` 03:33:19; `expand-effort/effort-low` 03:52:55). Decode-table rows are written after a run by
design (protocol §9 H2(a)) and are not code.

Not given, for the reason in the same file (rows labelled "not given"):

- **Haiku 5.5 at 1,000 pairs (main plus extension as one set).** Protocol §5.2 registers Haiku 5.5 at 1,000 pairs
  "from the start" (finding 8). A pre-registered command was looked for before concluding: `scripts/analyse_pairs.py`
  reads one run folder's `samples.tsv`, and the main and extension stages are two sub-run folders
  (`P/expand-haiku/main/run`, `P/expand-haiku/ext1000/run`). `--stages main,ext1000` on either folder takes the
  1,000 design pairs but finds rows for only that folder's stage. No Makefile target, script or document committed
  before the runs reads the two folders as one set (search of `Makefile`, `scripts/`, the paid-batch plan and
  the pilot runbook). So the registered 1,000-pair figure does not exist. The only pooled figure is the U1
  driver's comparator in `REPORT.md` §4 (13.92 points, strict 13.48, no interval), from code committed at 23:00:55
  NZDT on 2026-12-02, after these runs, and labelled exploratory there; it is not repeated as a result here.
- **Repeat agreement (protocol §5.5).** The protocol names the figure; no code committed before the runs computes
  it. Not added post hoc.
- **Thinking-off point of the effort sweep on the same 48 pairs.** The paid-batch plan (expand-effort row)
  names the Haiku main run as the thinking-off point; no committed command restricts the main run to the 48 sweep
  pairs. Not added post hoc, so the plot has no exploratory point and no exploratory frontier.

## 2. Main stage (300 pairs, 24 repositories, PV1–PV3)

| Model (contemporary model) | Decode | Δ acc_all [95% CI] | Δ acc_valid [95% CI] | pairs acc_all / acc_valid; repos | Statement |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | model-audited | 16.4 [11.9, 20.7] | 16.7 [12.1, 21.3] | 300 / 299; 24 | direction holds for this contemporary model (provisional) |
| | strict | 15.9 [11.4, 20.4] | 16.2 [11.5, 20.7] | 300 / 298; 24 | same class |
| Claude Opus 5.5 | model-audited | 23.0 [16.2, 30.2] | 23.0 [16.2, 30.2] | 300 / 300; 24 | direction holds for this contemporary model (provisional) |
| | strict | 22.5 [15.6, 29.8] | 23.1 [16.3, 30.2] | 300 / 299; 24 | same class |
| Claude Sonnet 5.5 (contemporary model) — not measured | not measured | not measured | not measured | not measured | not measured |
| Claude Fable 5.2 (contemporary model) — not measured | not measured | not measured | not measured | not measured | not measured |

Table note: Fable 5.2 was not measured. Sonnet 5.5 was not measured. Each one's pilot did not pass the decode gate (D24).
The fixed text and sentence of the PAID-PERMODEL and SONNET-NM-ORACLE updates in `REPORT.md` §4 apply to
this table unchanged. This is a finding about answer format under these prompts, not a result about whether
either model can tell a correct assertion from an incorrect one.

Sources: `P/expand-haiku/main/run/{F,S}/analysis/analysis.json` and `P/expand-opus/main/run/{F,S}/analysis/analysis.json`
(fields above; Statement class from `verdict.key`, "positive" in all four, put through the two-table rule
`model_audit.two_table_statement`: strict gate passed, same class). The same rows, with tokens and cost, are in
`results/ladder.csv`.

In plain words: under both decodings, both models accepted the correct assertion more often when it was shown with
the correct code than with a mutant, by about 16 points (Haiku 5.5) and 23 points (Opus 5.5), and each interval
lies above 0. n is 300 pairs in 24 repositories; the MDE of the 300-pair design is 6.7–7.3 points at 80% power
(protocol §5.3, `runs/2026-11-14/power-f1/`, `power-f1-itemsd0/`), not re-simulated with measured rates.

Accepted / requests behind the Δ (`<folder>/summary.json`, `by_scenario[].hits` and `.n`, model-audited with strict
in brackets where it differs): Haiku 5.5 CC+CA 159 (157), 167 (165), 238 (236) of 300 at PV1, PV2, PV3 and WC+CA 122
(121), 134 (133), 161 of 300; Opus 5.5 CC+CA 294 (291), 295 (293), 296 (292) of 300 and WC+CA 228, 236 (234), 214
(212) of 300. Errors 0 and refusals 0 in both runs (`summary.json` `errors`, `by_scenario[].refusals`; 0 of 3,600
each).

Requests, tokens and cost of the main sub-run (`results/ladder.csv`, from `summary.json` `tokens`,
`run_manifest.json` `cost.computed_from_tokens.usd`, and the D30 re-cost row `real_usd` of
`results/ladder_sources/recost_rows.jsonl`, a verbatim copy of the re-cost log rows):
Haiku 5.5 3,600 requests, 7,171,201 input and 30,373 output tokens, no thinking (disabled), US$0.366153
booked and US$0.446674 corrected for cache writes; Opus 5.5 3,600 requests, 7,178,401 input and 335,323 output
tokens of which 311,242 thinking, US$17.710032 booked and US$20.931525 corrected. The booked figure equals the sum of
the sub-run's oracle ledger rows (estimates plus settlements; `results/ladder_sources/ledger_rows.jsonl`), which the
generator checks.

**Data-source strata** (`analysis.json` `models.*.source_strata`, Δ acc_all, model-audited / strict): Haiku 5.5
Apache Commons (213 pairs) 19.6 [14.8, 24.4] / 19.1 [14.2, 24.1], other 7 repositories (87 pairs) 8.5 [2.3, 15.0] /
8.1 [2.2, 14.4]; Opus 5.5 26.5 [18.3, 35.4] / 26.0 [17.7, 35.1] and 14.7 [5.8, 23.4] / 13.9 [5.4, 22.6]. The strata
differ in more than exposure; they describe and do not test contamination (protocol §8 item 2).

What these figures cannot show: whether the Δ comes from reading the shown code or from memory of the original code
(contamination is neither removed nor measured); any difference between Haiku 5.5 and Opus 5.5 (not tested); anything
about Sonnet 5.5 or Fable 5.2; agreement or disagreement with the paper.

## 3. Haiku 5.5 extension stage (700 pairs, 24 repositories)

`P/expand-haiku/ext1000/run/{F,S}/analysis/analysis.json`: Δ acc_all 12.9 [9.0, 16.9], acc_valid 12.8 [8.9, 16.8]
(699 pairs); strict 12.4 [8.6, 16.5] and 12.6 [8.7, 16.7] (697 pairs). This describes the stage. The script prints a
Statement word for it, which is not adopted: the §3 Statement belongs to the main stage, and the 1,000-pair reading
has no registered command (section 1). So the Haiku 5.5 Statement rests on the 300 main pairs (MDE 6.7–7.3 points),
not on the 1,000 pairs (MDE 3.8–4.7 points) the protocol registered. No MDE is simulated for 700 pairs alone. The
extension's tokens and cost (`P/expand-haiku/ext1000/run/summary.json` `tokens`; `run_manifest.json`): 4,200
requests, 8,728,424 input and 32,070 output tokens, US$0.444439 booked.

## 4. PV0 no-code control and GitBug-Java stratum (Haiku 5.5)

- PV0 on the CC+CA items of the 1,000 pairs (`P/expand-haiku/pv0/run/{F,S}/summary.json`, `by_scenario`, PV0
  CC+CA): accepted 488 / 1,000 (strict 485 / 1,000), truncated 4, unparsed 13 (strict 16), errors 0.
- GitBug-Java, 100 RQ2-original records (`P/expand-haiku/gitbug/run/{F,S}/summary.json`, `by_scenario`
  RQ2-original): accepted 60 / 100, 59 / 100 and 64 / 100 (strict 63 / 100) at PV1–PV3.

Both are descriptive and carry no statement (protocol §3.4). PV0 acceptance without the code cannot separate memory
of the original test from guessing; the GitBug-Java cells are not compared with the RQ1 CC+CA cells by any
registered test.

## 5. Effort sweep (Haiku 5.5, adaptive thinking; 48 pairs in 24 repositories, PV1 only)

From `P/expand-effort/effort-{low,medium,high}/run/{F,S}/analysis/analysis.json` and `summary.json`, collected in
`results/pareto.csv` and drawn in `results/pareto.png` (Δ acc_all against corrected cost):

| Effort | Δ acc_all [95% CI] | CC+CA / WC+CA accepted of 48 | output tokens (thinking) | cost US$ booked / corrected |
|---|---|---|---|---|
| low | 8.3 [−8.3, 25.0] | 34 / 30 | 43,992 (42,734) | 0.014483 / 0.014792 |
| medium | 16.7 [4.2, 31.2] | 40 / 32 | 64,055 (62,911) | 0.019498 / 0.019807 |
| high | 20.8 [8.3, 35.4] | 41 / 31 | 80,562 (79,416) | 0.023625 / 0.023934 |

The same under both decodings (the generator stops if they differ). Corrected costs round to the US$0.015, 0.020 and
0.024 of `REPORT.md` §4. Each level is 192 requests (`summary.json` `tokens.n_samples`), errors 0. The
re-score folders of effort-medium and effort-high record `decode_basis` "author audit"; that label means no
model-audit row decodes any of their answers (ORACLE-PAID-READING candidate 4), not that the author audited them.

Reading: higher effort used more output tokens and cost more; the Δ point estimates are 8.3, 16.7 and 20.8 at low,
medium and high, the intervals overlap widely, and no registered test compares the levels. A single-PV Δ is never used for a statement (protocol
§3.1), so the sweep has none. The line in the plot joins the three measured points in effort order; it is a drawing
of these points, not a tested frontier. The thinking-off point is not given (section 1).

## 6. Repeat (10% of the main pairs, PV1)

`P/expand-haiku/repeat/run/{F,S}/summary.json` and `P/expand-opus/repeat/run/...`: 60 of 60 requests answered in each,
errors 0, the decode gate passed under both decodings. The agreement between the two passes is not given: no
command committed before the runs computes it (section 1).

## 7. What this reading does not do

It adds no new analysis rule and no post-hoc figure. It does not compare models, does not compare anything with the
paper, does not read contamination into the strata, and does not change any committed result, run record, ledger row
or REPORT figure. The author's blind audit may change the model-audited figures; after it, `make rescore`,
`make rescore-strict`, `make analyse` on the new folders and `make ladder` would be run again.
