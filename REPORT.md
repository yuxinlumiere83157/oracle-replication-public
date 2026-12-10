# Reanalysis and contemporary-model extension of "Can we find bugs using LLM-generated oracles?"

Technical report, public version 1 (December 2026). Robin Huang.

Target paper: Konstantinou, Degiovanni and Papadakis, "Can we find bugs using LLM-generated oracles?",
arXiv 2410.21136 v2 (CC BY 4.0). Authors' package: Zenodo record 23347378, DOI 10.5281/zenodo.23347378 (CC BY 4.0).

## 1. Summary

- **Layer 1, reanalysis of the authors' package.** Of 145 checks, 100 are consistent, 17 inconsistent, 22 not
  reconstructible and 6 are notes. Table 6 is the only table the package lets us recompute, and it matches the paper
  in 21 of 24 cells. Tables 1 to 5 and 7 cannot be recomputed, because the package has inputs but no model outputs.
- **Layer 2, rerun of an original model.** Only GPT-4o-mini could be rerun, and only with a snapshot we infer
  (`gpt-4o-mini-2024-07-18`). The paper's main finding holds in direction: correct assertions are accepted more often
  on correct code than on mutated code, by 10.76 points (95% CI 4.45 to 16.75). None of the 12 comparisons with the
  paper's numbers can be called an agreement or a difference.
- **Layer 3, contemporary models.** In the registered main stage the direction holds for Claude Haiku 5.5, Claude
  Opus 5.5 and `deepseek-flash`. These statements are provisional (section 6, item 2). Claude Sonnet 5.5 and Claude
  Fable 5.2 are not measured under the registered prompt. A registered follow-up with an adjusted answer format
  gives a statement for Fable 5.2.
- **Exploratory results** are kept in their own section (section 5) and are outside the registered analysis.
- Results for contemporary models are never compared with the paper's tables.

## 2. How to read the status labels

Every figure in this report carries one of three labels.

| Label | Meaning |
|---|---|
| Registered | The analysis rule is in `protocol.md` or a dated amendment in `docs/deviations.md`, and the command that produced the figure was committed before the first request of the run it reads. A statement word is defined for it. |
| Registered, descriptive | Registered as above, but the protocol defines no statement for it. The figure describes and tests nothing. |
| Exploratory | Anything else: the rule, template or command was written after outputs it could depend on existed, or the analysis was never in the protocol. |

`results/ladder_registration.csv` records the commit-order test for each main-stage figure (96 rows). The commit ids
in the registration documents refer to the private development history of this project. This public tree has a single
squashed history, so outsiders cannot verify the ordering from it (section 6, item 1).

## 3. Methods

### 3.1 Task and data

The paper's classification task shows a model a Java method under test (MUT), a test prefix and one assertion, and
asks whether the assertion is correct. Four scenarios cross correct or mutated code (CC, WC) with a correct or wrong
assertion (CA, WA). Three prompt variants add context: PV1 is MUT plus test prefix, PV2 adds the docstring, PV3 adds
the whole class under test. The paper's main finding (Finding 1) is that acc(CC+CA) > acc(WC+CA): a correct assertion
is accepted more often when the code is correct, so the answer follows the code shown and not the expected behaviour.

All inputs come from the authors' package. The paper's sampled records are unpublished, so every run here uses this
project's own seeded sample under the paper's filter and cap (`docs/deviations.md` D3). The WC+WA scenario is
reported but not interpreted, for the reason given in section 4.1.

### 3.2 Prompts and decoding

- `cls-v1`: the paper's Figure 3a prompt, one user message, no system message. Used for layer 2.
- `cls-v2`: `cls-v1` plus one final line, "Answer with exactly one word: Correct or Incorrect. Do not write anything
  else." Used for every layer-3 run. It was introduced after the three `cls-v1` pilots failed the decode gate on the
  share of unparsed answers, and was decided from the failing gate condition alone (D23).
- `cls-x1`: a further adjusted answer format with its own decode rule `x1`. Exploratory, except in the registered
  follow-up of section 4.4.

Answers are decoded by rule (`oracle_cls/decode.py`, decoder `d2`) plus an audit table for answers the rules do not
cover. A run is analysed only if it passes decode gate H2 (unparsed answers, truncation and errors each at most 5% per
cell). For layer 2 the audit table was filled by the author, blind to scenario and label. For layer 3 it was filled by
two models instead (section 6, item 2), so every layer-3 figure is given twice: "model-audited" uses the full table,
and "strict" counts every model-audited answer as unparsed.

### 3.3 Models

| Role | Model id as sent | Settings | Label |
|---|---|---|---|
| Layer 2 | `gpt-4o-mini-2024-07-18` (OpenAI Batch API) | temperature 0.1, output cap 32 tokens, `cls-v1` | layer 2 (snapshot by inference) |
| Layer 3 | `claude-haiku-5-5` | thinking disabled, effort low, `max_tokens` 256, temperature not sent | contemporary model |
| Layer 3 | `claude-opus-5-5` | adaptive thinking (cannot be disabled), effort low, `max_tokens` 8,192, temperature not sent | contemporary model |
| Layer 3 | `claude-sonnet-5-5` | thinking off, effort low, `max_tokens` 256, temperature not sent | contemporary model, not measured |
| Layer 3 | `claude-fable-5-2` | adaptive thinking (always on), effort low, `max_tokens` 8,192, temperature not sent | contemporary model, not measured under `cls-v2` |
| Layer 3 comparator | `deepseek-flash`, documented version DeepSeek-V4.1-Flash-1017 | temperature 0.1 sent, thinking disabled, `max_tokens` 256 | contemporary model |
| Local check | `Qwen/Qwen2.5-Coder-1.5B-Instruct` | local run, pipeline and noise check only | not reported |

Claude models were called through the Anthropic Message Batches API. The served model id of every response was stored
and had to match the requested family. Exact request parameters are in `oracle_cls/settings.py` and D16, D20, D21.

The paper's models other than GPT-4o-mini were not rerun. No source ties lockable weights or a dated hosted model id
to the paper's runs for DeepSeek V3, GPT-3.5-turbo, GPT-5-mini or Codestral (`replication/layer2.md`).

### 3.4 Design and statistics (layer 3)

The unit is a pair: one WC+CA record and the CC+CA record of the same test. The main stage has 300 pairs, 12 or 13
per repository, in 24 repositories, each at PV1 to PV3. The estimate Δ is the unweighted mean over repositories of the
within-pair difference in acceptance, CC+CA minus WC+CA, averaged over the three PVs. Two measures are required:
`acc_all` counts refused, truncated and unparsed answers as not accepted, and `acc_valid` uses answered pairs only.
The interval is the 95% percentile interval of a cluster bootstrap over repositories (B = 10,000).

The statement for a model is "direction holds", "direction reversed", "no difference of 3 points or more" or
"inconclusive", each followed by "for this contemporary model", and it needs the same class under `acc_all` and
`acc_valid` and under both decodings. The simulated minimum detectable effect of the 300-pair design at 80% power is
6.7 to 7.3 points. Differences between models are described, not tested.

For layer 2 a comparison with a paper number "agrees" when the 95% CI of ours minus the paper's lies within ±5
points, "differs" when it lies wholly outside, and is "undetermined" otherwise.

## 4. Registered results

### 4.1 Layer 1: the authors' package

Ledger: `replication/discrepancy_ledger.csv`, 145 rows (112 on v2 of the paper, 33 on v1).

- **Table 6 (mutation score, LLM against EvoSuite)** recomputes from the package's PiTest counts: 21 of 24 cells match
  at two decimals, and 23 of 24 under a rounding convention we infer. Every difference is 0.01.
- **Tables 1 to 5 and 7** are not reconstructible: the package has no model responses, no decoding table, no sampled
  record ids, no generated assertions and no execution results.
- **The 17 inconsistent rows have 8 root causes.** 12 of the 17 compare the paper's text with its own tables. The
  largest group (9 rows) is the RQ2 paragraph of section 4.2, which keeps the numbers of v1 and does not match v2
  Table 2. Two root causes (3 rows) occur only in the superseded v1.
- **WC+WA records are not built as the paper defines them.** In 38,671 of 38,671 records the k-th WC+WA assertion
  equals the k-th CC+WA assertion, but only 203 share its test prefix. 66.7% of WC+WA assertions use a variable their
  prefix does not define, against 1.1% for CC+WA. A model could reject many of them from the name mismatch alone.
- **Generation task.** We rebuilt 3 of the 24 repositories and reran PiTest on the authors' EvoSuite tests. Mutant
  counts match the package for every operator (784, 2,090 and 1,505 mutants). Killed counts can only be placed
  against ranges, because each model's EvoSuite test subset is unpublished.

### 4.2 Layer 2: GPT-4o-mini, snapshot by inference

265,572 requests. Of 43 batches created, 42 completed and hold all requests of the plan; one was refused by the
provider before any request ran, and its requests were sent again in later batches. No response was truncated.
Decode gate H2 passed after the author's blind audit, which added 4 rows to the audit table, each marked unparsed.

| Quantity | Ours | 95% CI | Paper | Reading |
|---|---|---|---|---|
| Finding 1, primary Δ (mean of PV1 to PV3) | 10.76 | [4.45, 16.75] | | replicated (direction; snapshot by inference) |
| Δ PV1 | 9.36 | [3.03, 15.57] | 6.2 | undetermined |
| Δ PV2 | 10.20 | [4.18, 16.24] | 7.1 | undetermined |
| Δ PV3 | 12.72 | [5.50, 19.73] | 13.75 | undetermined |

Of the 12 counted comparisons with the paper (the three Δ and nine accuracy cells), 0 agree, 0 differ and 12 are
undetermined. The statement is about direction only and says nothing about size. The snapshot is our inference from
OpenAI's public model list, not a statement by the authors. Source: `reports/layer2_run_2026-11-18.md` and its
figures file.

### 4.3 Layer 3: main stage under `cls-v2`

300 pairs in 24 repositories per model. Δ in points with the 95% cluster-bootstrap interval.

| Model (contemporary model) | Decode | Δ `acc_all` | Δ `acc_valid` | Statement |
|---|---|---|---|---|
| Claude Haiku 5.5 | model-audited | 16.4 [11.9, 20.7] | 16.7 [12.1, 21.3] | direction holds for this contemporary model (provisional) |
| | strict | 15.9 [11.4, 20.4] | 16.2 [11.5, 20.7] | same class |
| Claude Opus 5.5 | model-audited | 23.0 [16.2, 30.2] | 23.0 [16.2, 30.2] | direction holds for this contemporary model (provisional) |
| | strict | 22.5 [15.6, 29.8] | 23.1 [16.3, 30.2] | same class |
| `deepseek-flash` | model-audited | 14.4 [8.4, 20.9] | 14.4 [8.4, 20.9] | direction holds for this contemporary model (provisional) |
| | strict | 14.3 [8.3, 20.8] | 14.3 [8.3, 20.8] | same class |
| Claude Sonnet 5.5 | | not measured | not measured | not measured |
| Claude Fable 5.2 | | not measured | not measured | not measured |

Sonnet 5.5 and Fable 5.2 are not measured because each one's pilot did not pass the decode gate under `cls-v2`. This
is a finding about answer format under these prompts, not a result about whether either model can tell a correct
assertion from an incorrect one.

These figures cannot show whether Δ comes from reading the shown code or from memory of the original code.
Contamination is neither removed nor measured.

### 4.4 Registered follow-up for Fable 5.2 with an adjusted answer format (`cls-x1`)

Registered before its first request (D31). 288 pairs in 24 repositories that had never been sent to Fable 5.2, 1,728
requests, gate passed. Δ `acc_all` 13.7 points [8.4, 19.3]. Statement, as the analysis prints it: "Fable 5.2,
registered follow-up with an adjusted answer format (cls-x1): direction holds for this contemporary model
(acc(CC+CA) > acc(WC+CA))". It is reported on its own and is not pooled with section 4.3. Under `cls-v2`, Fable 5.2
and Sonnet 5.5 remain not measured. Sonnet 5.5 is not in the follow-up. Source: `reports/x_confirm_reading_20261208.md`.

### 4.5 Fresh probe

Java fix commits dated 2026-07-01 or later against a matched earlier control: 41 matched units in 7 repositories,
CC+CA, fresh minus control, sign-flip test.

| Model (contemporary model) | Estimate, `acc_all` | Estimate, `acc_valid` | Statement |
|---|---|---|---|
| Claude Haiku 5.5 | +2.8 (p 1.00) | −6.5 (p 0.56) | inconclusive for this contemporary model (provisional) |
| Claude Opus 5.5 | −5.4 (p 0.25) | −3.1 (p 0.50) | inconclusive for this contemporary model (provisional) |

Both decodings give the same class. Inconclusive is not a negative result: the rules stated in advance that this
test resolves only a very large difference with the same sign in nearly every repository. The probe does not test
contamination. The Sonnet 5.5 rows were not run.

### 4.6 Registered, descriptive (no statement)

| Analysis | Model | Result (model-audited; strict in brackets where it differs) |
|---|---|---|
| Extension stage, 700 further pairs | Haiku 5.5 | Δ `acc_all` 12.9 [9.0, 16.9] (strict 12.4 [8.6, 16.5]) |
| PV0 control, no code shown, CC+CA items | Haiku 5.5 | accepted 488 of 1,000 (485) |
| GitBug-Java stratum, 100 records | Haiku 5.5 | accepted 60, 59, 64 (63) of 100 at PV1, PV2, PV3 |
| Effort sweep with adaptive thinking, 48 pairs, PV1 | Haiku 5.5 | Δ `acc_all` 8.3 [−8.3, 25.0], 16.7 [4.2, 31.2], 20.8 [8.3, 35.4] at low, medium, high |
| Unpaired full-sample run (protocol section 3.4), 129,321 requests | Haiku 5.5 | primary Δ `acc_all` 14.92 [10.60, 19.06] |
| RQ2 anonymisation, 101 records per variant, PV1, PV2, PV3 | Opus 5.5 | original 99, 100, 100; names 99, 100 (99), 101 (99); names and variables 92, 89, 93 (92), each of 101 |

Notes. All rows rest on the model-audited decoding and are provisional in the sense of section 4.3. For the unpaired
run the caveat is stronger: its analysis rule and driver were committed before the first request, but one rule of
the audit that decoded its answers was set after those answers existed, so its figures count as exploratory as to
their decoding until the author's blind audit. The three RQ2 variants are independent samples, not matched tests, and no interval
or statement is defined for RQ2. Repeat runs on 10% of the main pairs completed, and their agreement figure is not
reported because no command committed before the runs computes it.

## 5. Exploratory results (outside the registered analysis)

Nothing in this section supports a statement about a model.

- **Adjusted answer format for Sonnet 5.5 and Fable 5.2 (template `cls-x1`, decode rule `x1`).** The template, rule
  and output cap were written after the `cls-v2` pilot gates failed. Paired difference CC+CA minus WC+CA: Sonnet 5.5
  0.177 (95% interval 0.122 to 0.233; 953 pairs, 24 repositories); Fable 5.2 0.117 (0.058 to 0.183; 115 pairs). 10 of
  9,330 requests were truncated. A later registered measurement on the same items would not be blind to these
  outputs. Source: `reports/x_format_reading_20261207.md`.
- **RQ2 anonymisation, 400 records per variant (Opus 5.5).** The rule that reads two submissions as one sample was
  committed after the first submission's answers existed. Original 391, 387, 393; names 387, 387, 392; names and
  variables 363, 358, 363, each of 400 at PV1, PV2, PV3 (model-audited).
- **Unpaired run, further readings (Haiku 5.5).** The strict twin of the primary Δ, 14.59 [10.31, 18.75], comes from
  a driver option written after the outcome. The paired Δ of the main and extension stages read as one 1,000-pair
  set (13.92, no interval) and its difference from the unpaired Δ (1.00 point) are exploratory too.
- **Pilots and the local model.** Pilot runs give validity counts only. The local Qwen model was a pipeline and noise
  check and is not reported.

## 6. Limitations

1. **Registration is internal.** The protocol, its amendments and the commit-order test live in a private
   development history. This package publishes the documents and the test's output, not the history, and nothing was
   registered with a third party.
2. **Layer-3 decoding was audited by models, not by a person.** The protocol asks for a human, blind audit of answers
   the decode rules do not cover. For layer 3 two models (Claude Opus 5.5 and Claude Fable 5.2, each in a fresh
   context) marked a sheet that shows the normalised answer strings and nothing else, and an answer was decoded only
   when both agreed (D22). The auditors are of the same family as most audited answers. Every layer-3 statement is
   therefore provisional until the author's blind audit, and each figure is shown with its strict twin.
3. **No independent human review.** The code, the registration documents and the analyses have not been reviewed
   by a second person. The author's own blind audit covers the layer-2 decoding only.
4. **The sample is ours.** The paper's sampled records, raw responses and decoding table are unpublished, so no run
   here uses the paper's own records.
5. **The layer-2 snapshot is inferred**, and one model is not the paper's model panel.
6. **Contamination.** The package's classification inputs and GitBug-Java were public before the training cut-off of
   the Claude 5.x models, so contamination is neither removed nor measured. The fresh probe is small and
   inconclusive.
7. **24 clusters.** All intervals resample 24 repositories. Per-repository statements are not supported.
8. **WC+WA** is reported but not interpreted (section 4.1).

## 7. What this package contains

| Path | Content |
|---|---|
| `protocol.md`, `docs/deviations.md` | the protocol and its dated amendments D1 to D31 (public copy: pointers to internal working records and notes on the working process removed; no rule, figure, date or amendment number changed) |
| `replication/` | the layer-1 ledger, the layer-2 source record and analysis rules |
| `results/` | main-stage table (`ladder.csv`), the registration test (`ladder_registration.csv`), cost table |
| `reports/` | the readings behind sections 4.2 to 5 |
| `runs/` | analysis-level outputs only |
| `oracle_cls/`, `scripts/`, `ops/`, `prompts/`, `tests/`, `Makefile` | the code, the prompt templates and the tests that run on this tree |

Not included: the authors' package (download it from Zenodo), the sampled item files, the raw requests and model
responses, the per-run manifests, and the project's internal working records. One file holds model output text: the
decode table `oracle_cls/decode_map_d2.tsv` lists the normalised text of the 1,231 answers that needed an audit
decision, with the decision and who made it. In the documents and code comments of this public copy, pointers to the internal
working records and notes on the working process were removed; no rule, figure, date or line of code was changed. The code and the recorded results keep some working labels (`DD-`
numbers, step names such as `P10-expand`, and "owner" for the author), because the results cite hashes of those
files. See `README.md` for the list and for how to run the code.

## 8. Licence

Code: MIT (`LICENSE`). Text, tables and derived data of this work: CC BY 4.0. The authors' package and the paper are
CC BY 4.0 and are attributed above. Details are in `LICENSES.md`.
