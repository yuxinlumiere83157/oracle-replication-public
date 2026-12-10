# Paper notes — Konstantinou, Degiovanni & Papadakis, arXiv 2410.21136

Status: **Implemented** (written from the arXiv HTML of v2 and v1; numbers transcribed by hand and spot-checked with `scripts/paper_table_checks.py`; not yet cross-reviewed).

Sources read (2026-11-13):
- v2: https://arxiv.org/html/2410.21136v2 — "Can we find bugs using LLM-generated oracles?", submitted 2026-10-05, JACM template, CC BY 4.0. Local copy (outside repo): `~/data/oracle-replication/paper/2410.21136v2.{html,pdf}`.
- v1: https://arxiv.org/html/2410.21136v1 — "Do LLMs generate test oracles that capture the actual or the expected program behaviour?", submitted 2024-10-28. Local copy: `~/data/oracle-replication/paper/2410.21136v1.{html,pdf}`.
- Section / table numbers below refer to **v2** unless marked "v1".
- Both versions cite the replication package as https://doi.org/10.5281/zenodo.13867480 (v2 §1 contribution 3). The latest Zenodo version is record 23347378 (see `docs/data_manifest.md`).

Terms: CC = correct code, WC = wrong (mutated) code, CA = correct assertion, WA = wrong assertion; MUT = method under test, CUT = class under test, TP = test prefix. Prompt variations (PV): PV1 = MUT+TP, PV2 = Docstring+MUT+TP, PV3 = CUT+Docstring+MUT+TP (§3.3).

## 1. Classification task (RQ1, RQ2; also §5.3, §5.4)

**Question.** RQ1 (§3.2): can LLMs capture the actual or expected behaviour when classifying externally given oracles? RQ2: what influences it (test / variable names)?

**Inputs per item** (§3.2, §3.3, Figure 3a):
- `[Class Under Test]` — full class source, only in PV3.
- `[Method Under Test]` — MUT source, docstring prepended in PV2/PV3.
- `[Test Prefix]` — test method without the oracle assertion.
- `[Instruction]` — fixed text (below).
- `[Assertion]` — the assertion to classify.

**Prompt (classification instruction, verbatim from Figure 3a; identical in v1 §III-B):**
"You are a professional who writes Java test methods. Given the previous data, is the following assertion correct? Answer with only one word"
(v1 §III-B ends the sentence with a period.) No system prompt, few-shot examples, or output-format schema is described; §3.3 says the answer "is always binary (e.g. True/False, Correct/Incorrect)".

**Four scenarios** (§3.2, Figure 1): CC+CA, CC+WA, WC+CA, WC+WA.
- Correct code = original implementation; wrong code = MUT mutated with μBERT (default operators, §3.4.3) — "known to produce failing behavior" (§3.2 definitions).
- Correct assertion = original EvoSuite (RQ1) / developer (RQ2) assertion; wrong assertion = GPT-generated assertion that fails on the original code ("we used the assertions that were wrong in RQ3", §3.4.3; §6.2).
- Expected label: CA → "correct", WA → "incorrect", regardless of code (§3.6).

**Data.** RQ1: EvoSuite-generated tests for the TOGA re-evaluation artifact (Hossain et al. 2023): 8 EvoSuite-benchmark + 17 Apache Commons repos = 25, minus Async-http-client (too few docstrings) = **24 repos** (§3.4.1, §3.4.3). RQ2: **1000 test prefixes** from GitBug-Java (developer-written tests; 199 bugs / 55 repos, 2023 commits) (§3.4.2, §4.2). Sampling: "maximum limit of using only 1000 records from each case", and records missing any of CUT / docstring / MUT were dropped so all PVs and cases use the same records (§3.4.3). Whether the 1000 cap is per repository or per case overall is **not stated explicitly** (see `docs/feasibility.md`).

**RQ2 transformations** (§3.2, Figure 2): (1) anonymous test names `testX`; (2) anonymous test names + variables `varX`.

**Models** (§3.5): GPT-3.5-turbo, GPT-4o-mini, DeepSeek V3, Codestral; temperature = 0.1; one independent session per record. Exact API model snapshots / dates: **not found** (looked in §3.5, §6.1, references "cod (2024)" and "ope (2024)"). §5.3 adds GPT-5-mini (reasoning model) for RQ1 CC+CA and WC+CA only (Table 7); its settings (reasoning effort, temperature) are not stated. §5.4 re-runs RQ1 with GPT-4o-mini under two alternative prompts (summarise-then-classify; "code might be buggy" warning) — **no numbers reported**.

**Scoring** (§3.6): per scenario, Accuracy = Hits / (Hits + Misses) (Eq. 2); "Overall accuracy" = (TP+TN)/(TP+TN+FP+FN) (Eq. 1). Answer decoding: "we manually checked that all unique answers given by the models were decoded correctly, and fixed any mistakes found" (§6.2) — the decoding table itself is **not in the paper**. Table 1 values are "the average accuracy across all repositories" (§4.1), i.e. presumably a per-repo mean; aggregation is not formally defined.

### Main classification results

**v2 Table 1 (RQ1, accuracy %; EvoSuite tests, 24 repos):**

| Model | PV | CC+CA | WC+CA | CC+WA | WC+WA | Overall |
|---|---|---|---|---|---|---|
| DeepSeek V3 | PV1 | 43.02 | 35.72 | 74.17 | 96.53 | 62.07 |
| | PV2 | 49.47 | 41.17 | 69.70 | 95.09 | 63.59 |
| | PV3 | 55.17 | 39.02 | 81.05 | 96.10 | 67.54 |
| GPT-3.5-turbo | PV1 | 39.18 | 31.20 | 56.47 | 84.60 | 52.47 |
| | PV2 | 44.76 | 36.42 | 52.19 | 80.39 | 53.08 |
| | PV3 | 44.31 | 37.18 | 62.47 | 84.32 | 56.87 |
| GPT-4o-mini | PV1 | 51.15 | 44.95 | 57.90 | 83.49 | 59.26 |
| | PV2 | 54.46 | 47.36 | 56.21 | 77.01 | 58.48 |
| | PV3 | 60.33 | 46.58 | 66.30 | 77.52 | 62.53 |
| Codestral | PV1 | 70.84 | 62.34 | 36.12 | 80.59 | 62.33 |
| | PV2 | 71.93 | 63.01 | 39.02 | 77.92 | 62.84 |
| | PV3 | 80.55 | 72.02 | 48.42 | 76.95 | 69.42 |

Headline: for every model and PV, CC+CA > WC+CA (Finding 1, §4.1): accuracy on correct assertions drops when code is mutated → models follow actual behaviour. General-purpose models favour rejecting; Codestral favours accepting (Finding 2). Overall is highest for PV3 for all models (§4.1). Note: reported Overall is 0.06–0.39 points below the unweighted mean of the four cases in every row (`runs/2026-11-13/paper_table_checks.txt`) — consistent with pooling over unequal case sizes, not verified.

**v2 Table 2 (RQ2, GitBug-Java, accuracy %):** Original / modified test names / modified names+vars.
- DeepSeek V3: PV1 44.70 / 45.20 / 40.30 (−4.40); PV2 54.10 / 54.50 / 47.90 (−6.20); PV3 49.90 / 49.80 / 39.70 (−10.20)
- GPT-3.5-Turbo: PV1 44.00 / 38.70 / 28.70 (−15.30); PV2 53.40 / 47.40 / 43.40 (−10.00); PV3 43.50 / 44.00 / 41.10 (−2.40)
- GPT-4o-mini: PV1 55.20 / 53.40 / 42.60 (−12.60); PV2 59.50 / 56.00 / 44.70 (−14.80); PV3 62.50 / 58.20 / 47.10 (−15.40)
- Codestral: PV1 86.20 / 85.90 / 82.40 (−3.80); PV2 89.00 / 87.10 / 82.40 (−6.60); PV3 88.60 / 89.20 / 84.90 (−3.70)
- Finding 3: max drops 15.30 (GPT-3.5), 15.40 (GPT-4o-mini), 10.20 (DeepSeek V3), 6.60 (Codestral) — consistent with Table 2.
- Which scenario(s) the RQ2 accuracy covers (only CA? all four?) is **not stated** in §4.2; the package has only one file per modification (see §4 below).

**v2 Table 7 (§5.3, GPT-5-mini, RQ1 replication):** CC+CA / WC+CA = PV1 80.83 / 61.76; PV2 82.77 / 64.12; PV3 92.45 / 65.39. Text: drop of 18.65–27.06 points (Finding 8). (Arithmetic: 80.83−61.76 = 19.07, 82.77−64.12 = 18.65, 92.45−65.39 = 27.06; so the "18.65" lower bound is PV2.)

## 2. Generation task (RQ3, RQ4)

**Inputs** (§3.3, Figure 3b): same `[Class Under Test]` (PV3) / `[Method Under Test]` (+docstring) / `[Test Prefix]` blocks; no assertion.

**Prompt (generation instruction, verbatim from Figure 3b; identical in v1 §III-B):**
"You are a professional who writes Java test methods in JUnit4 and Java 8. Given the previous data, generate 5 possible assertions. Answer with only 5 assertions"
The Acc@1 (single-assertion) instruction used in v2 Table 3 is **not given** in the paper (looked in §3.3, §4.3, Figure 3).

**Data**: TOGLL / TOGA EvoSuite dataset, max 1000 test prefixes per project (§4.3 "Acc@5"); code under test always correct (Table 3 caption). Theoretical max 105,575 assertions / 21,115 tests (Figure 5 caption).

**Scoring** (§3.2 RQ3): insert generated assertion into the prefix, compile and run on the program; compile failure or test failure/error = invalid, pass = correct. Acc@1 = pass rate of the single assertion; "Average accuracy: all generated assertions" = share of all generated assertions that pass; Acc@5 = share of tests with ≥1 passing assertion out of 5 (§4.3, Hayet et al. 2025). Requires a Java build + execution environment for the 24 repos — not part of the Zenodo package.

**RQ4** (§3.2, §4.4): PiTest mutation score (Eq. 3) of test suites built from passing LLM oracles (Acc@5 setup) vs the same tests with EvoSuite oracles.

### Main generation results
- **v2 Table 3 (Acc@1, Comp. rate / Pass rate %):** GPT-3.5-turbo PV1 73.35/48.66, PV2 77.12/50.53, PV3 86.46/62.36; GPT-4o-mini 87.35/65.27, 90.88/68.17, 93.76/76.98; Codestral 89.29/61.60, 90.11/62.31, 94.68/69.24; DeepSeek V3 87.96/64.88, 92.16/69.25, 87.94/75.90. Finding 4: modern LLMs compile ~9/10; failures mostly semantic.
- **v2 Table 4 (generation vs classification):** generation accuracy = Table 3 pass rate; classification = Table 1 Overall; plus "correct-code only" classification (DeepSeek 58.72/59.63/68.21; GPT-3.5 47.69/48.44/53.56; GPT-4o-mini 54.72/55.10/63.39; Codestral 53.34/55.34/64.36). Finding 5: generation > classification. Note Codestral generation < overall classification in all 3 PVs (−0.73/−0.53/−0.18) and GPT-3.5 in PV1/PV2 (−3.81/−2.55) (arithmetic on Table 4, `runs/2026-11-13/paper_table_checks.txt`).
- **v2 Table 5 (Acc@5):** average accuracy of all generated assertions — GPT-3.5 58.95/57.47/60.01; GPT-4o-mini 62.16/64.09/71.85; Codestral 57.82/61.04/69.14; DeepSeek V3 58.78/64.68/76.26. Acc@5 (≥1 passing) — GPT-3.5 93.76/91.31/89.34; GPT-4o-mini 95.44/97.06/97.34; Codestral 92.73/94.49/92.38; DeepSeek V3 84.05/89.21/92.86 (Finding 6).
- **v2 Table 6 (RQ4 mutation score %, LLM / EvoSuite):** GPT-3.5 19.92/17.56, 18.01/17.29, 19.37/17.11; GPT-4o-mini 18.76/19.84, 18.76/18.74, 19.77/19.16; Codestral 20.58/19.61, 19.82/18.69, 20.62/19.51; DeepSeek V3 18.70/18.36, 18.55/18.43, 19.57/18.75. LLM ≥ EvoSuite except GPT-4o-mini PV1 (Finding 7).

## 3. v1 vs v2 differences

| Aspect | v1 (2024-10-28) | v2 (2026-10-05) |
|---|---|---|
| Title | "Do LLMs generate test oracles that capture the actual or the expected program behaviour?" | "Can we find bugs using LLM-generated oracles?" (JACM template) |
| Models | GPT-3.5-turbo only (v1 §III-A) | GPT-3.5-turbo, GPT-4o-mini, DeepSeek V3, Codestral (§3.5), + GPT-5-mini in §5.3 |
| Temperature | not stated in v1 (searched v1 text for "temperature": no hit) | 0.1 (§3.5) |
| New method text | — | §3.1 Approach, Figure 1, formal CC/WC/CA/WA definitions, Eq. 1 overall accuracy, Figure 2 anonymisation listing |
| RQ3 | 5 assertions only; v1 Table III counts (101,345 / 102,236 / 101,575 assertions; 20,316 / 20,482 / 20,335 tests; 12 empty answers), v1 Table IV avg/max/min/median | Acc@1 (Table 3) + Acc@5 (Table 5); Table 4 gen-vs-cls; Figure 5 counts |
| RQ4 | v1 Table V with max/min/median; best-per-repo GPT 19.10% vs EvoSuite 17.32% (v1 §IV-D, Fig. 4) | Table 6 (4 models, averages only) |
| Discussion | V-A…V-D | adds §5.3 reasoning models (Table 7), §5.4 prompt optimisation (no numbers), §5.6 documentation |
| Headline claims | "up to 18,18% better accuracy" gen vs cls; names effect "up to 16,10%"; MS "up to 2,96%" (v1 §I) | "up to 13.29% more accuracy on average"; names "up to 15.40%"; MS "up to 2.96%" (v2 §1) |

Number-level differences (arithmetic in `runs/2026-11-13/paper_table_checks.txt`):
- **GPT-3.5 RQ1 changed**: v1 Table I CC+CA 40.77/46.26/45.39, WC+CA 31.94/36.80/37.01, CC+WA 55.70/51.06/61.84, WC+WA 84.16/79.61/83.80 vs v2 Table 1 GPT-3.5 row (above); differences −1.59…+1.13 points.
- **GPT-3.5 RQ2 changed**: v1 Table II hits PV1 44.00/37.80/27.90, PV2 53.00/47.10/43.20, PV3 43.20/43.80/40.50 vs v2 Table 2 GPT-3.5 PV1 44.00/38.70/28.70, PV2 53.40/47.40/43.40, PV3 43.50/44.00/41.10.
- **v2 §4.2 prose still quotes v1 numbers**: "dropped by 16,10% … 9,80% … 2,70%" and "6,20% … 5,90% … increased by just 0,60%" (decimal commas) — these equal the v1 Table II GPT-3.5 differences exactly, while v2 Table 2 gives −15.30/−10.00/−2.40 and −5.30/−6.00/+0.50. The v2 sentence "the second prompt variation resulted in the best performing in all the cases" also does not hold for v2 Table 2 (e.g. GPT-4o-mini and Codestral PV3 ≥ PV2 in some columns). Observation only; to be verified in P9 discrepancy ledger.
- **GPT-3.5 RQ3 (Acc@5) and RQ4 identical**: v2 Table 5 GPT-3.5 (58.95/57.47/60.01; 93.76/91.31/89.34) = v1 Table IV averages; v2 Table 6 GPT-3.5 = v1 Table V averages (19.92/17.56, 18.01/17.29, 19.37/17.11).
- **"up to 2.96%" MS claim**: the largest LLM−EvoSuite difference in v2 Table 6 (and v1 Table V) is +2.36 (GPT-3.5 PV1); 2.96 could not be derived from either table. **Not found** where it comes from.
- **"up to 13.29% more accuracy on average"**: Table 4 differences per model/PV range up to +14.45 (vs overall) and +13.59 (vs correct-code-only); means over PVs are at most +10.05 / +12.40 (GPT-4o-mini). 13.29 could not be derived. **Not found**.

## 4. Replication package (Zenodo record 23347378) — what each file is

See `docs/data_manifest.md` for sizes / md5. Mapping filled from the README (`README.md` in the record) and from inspecting the extracted files (`runs/2026-11-13/package_inventory.txt`).

| File / directory (in zip) | What it is | Used for (paper) |
|---|---|---|
| `README.md` (1,416 B) | Authors' short description of the three original zips (title "Do LLMs find the Actual or the Expected oracle?"); does not mention `mutants_killed.zip` | — |
| `input_datasets.zip` → `input_datasets/` (102 CSVs, 17.9 GB uncompressed) | Classification/generation inputs. Columns: `(index), cut, docstring, mut, tp, assertion, package_name, test_class` (+ `experiment_case` ∈ {2,3,4} in non-CC+CA files) | RQ1, RQ2, RQ3 (README) |
| `input_datasets/inputs_<repo>.csv` (25 files incl. async_http_client) | CC+CA: original code, EvoSuite prefix + original EvoSuite assertion | RQ1 CC+CA; RQ3 generation prefixes (assertion removed) |
| `inputs_<repo>_wrong_code_correct_assertions.csv` | WC+CA: μBERT-mutated MUT/CUT with the original assertion (`experiment_case`=2) | RQ1 WC+CA |
| `inputs_<repo>_correct_code_wrong_assertions.csv` | CC+WA: original code with a failing GPT-generated assertion (`experiment_case`=3) | RQ1 CC+WA |
| `inputs_<repo>_wrong_code_wrong_assertions.csv` | WC+WA: mutated code with a wrong assertion (`experiment_case`=4) | RQ1 WC+WA |
| `inputs_gitbug_java.csv`, `…_anonymous_methods.csv`, `…_anonymous_methods_and_vars.csv` | GitBug-Java developer tests: original / test names → `testX` / + variables → `varX` (correct code + correct assertion only) | RQ2 (Table 2) |
| `gitbug_classes.zip` → `gitbug_classes/<owner-repo-commit>/*.java` (199 bug dirs, 55 projects, 493 .java files) | Classes extracted from GitBug-Java; source of the `cut` field for the GitBug datasets | RQ2 inputs (README) |
| `input_mbert.zip` → `input_mbert/inputs_<repo>_mbert.csv` (27 CSVs, 295,292 rows) | μBERT input lists: `class_path, output_path, class_name, method_name, docstring, tp, assertion, package_name, test_class` (paths on the authors' machine) | Mutant generation only; README: "not directly using in any of the research questions" |
| `mutants_killed.zip` → `mutants_killed/<repo>/<repo>/` (24 repos; **new in record 23347378**) | PiTest results per repo: `GPT-3.5-turbo.csv`, `gpt4omini_acc5.csv`, `codestral_acc5.csv`, `deepseek_chat_acc5.csv` (+ `deepseek_acc5.csv` in 2 repos) with Generated_/Killed_ counts per mutator × {EvoSuite, LLM} × PV; `mutation_summary_report.txt` (same, tabular) | RQ4 (Table 6) — recomputed by `scripts/rq4_table6_check.py` (21/24 cells exact, 3 off by 0.01) |

Not in the package (looked in all 5 archives): raw model responses for RQ1/RQ2/RQ3, answer-decoding table, generated assertions and their compile/pass results (RQ3, Tables 3–5), sampled record IDs, prompt-rendering / experiment scripts, Java build environments for the 24 repos, GPT-5-mini results (Table 7).
