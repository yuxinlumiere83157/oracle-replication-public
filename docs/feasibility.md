# Feasibility — can the classification-task scoring be rebuilt from the replication package alone?

Status: **Implemented** (verdict and counts from the downloaded, md5-verified package, Zenodo record 23347378; counting is re-runnable; no paid model API was called).

## Verdict: **部分（partial）**

| Component of the RQ1/RQ2 classification scoring | From the package alone? | Evidence |
|---|---|---|
| Input items (CUT, docstring, MUT, test prefix, assertion) for all four scenarios × 24 repos (RQ1) and the 3 GitBug-Java variants (RQ2) | **Yes** | `input_datasets/*.csv`, columns `cut, docstring, mut, tp, assertion, package_name, test_class` (+ `experiment_case` in the three non-CC+CA scenario files) |
| Ground-truth label per item | **Yes, implicitly** | label = "correct" for CA files, "incorrect" for WA files (§3.6); scenario from the file-name suffix; `experiment_case` codes observed: 2 = WC+CA, 3 = CC+WA, 4 = WC+WA (CC+CA files have no such column) |
| Prompt template and instruction | **Yes, from the paper** (not in the package) | Figure 3a gives block order and the instruction text verbatim; the exact separators / headers around blocks are not given |
| Scoring rule | **Yes, from the paper** | Accuracy = hits / (hits + misses) per scenario (Eq. 2); Overall = (TP+TN)/all (Eq. 1) |
| **Model responses (raw LLM answers) for any model** | **No** | No file in any of the 5 archives contains model outputs or per-item predictions for RQ1/RQ2 (only inputs). The only model-output-derived data are RQ4 PiTest summaries in `mutants_killed.zip` |
| Answer decoding (free text → correct/incorrect) | **No** | §6.2 says unique answers were checked and fixed manually; the mapping is not published |
| Which ≤1000 records per case were actually sent | **No** | no record IDs, seed or sampling script; only "maximum limit of using only 1000 records from each case" + CUT/docstring/MUT filter (§3.4.3). Per-repo vs per-case cap is ambiguous |
| Aggregation to Table 1 ("average accuracy across all repositories") | **Partly** | per-repo mean is implied (§4.1) but not defined; reported Overall is 0.06–0.39 points below the unweighted mean of the four cases (`runs/2026-11-13/paper_table_checks.txt`), so pooling is not the simple mean |
| Original model snapshots (GPT-3.5-turbo, GPT-4o-mini, DeepSeek V3, Codestral) | **No** | §3.5 names model families and temperature 0.1 only; no snapshot/date |
| RQ2 scenario coverage | **Partly** | package has only `inputs_gitbug_java{,_anonymous_methods,_anonymous_methods_and_vars}.csv`, all without WA/WC variants ⇒ RQ2 apparently uses correct assertions on correct code only (inference, not stated in §4.2) |

**Reasoning.** The scoring *procedure* (labels + accuracy formula) can be rebuilt exactly, so we can score any new model run in the same way. But the published Table 1 / Table 2 / Table 7 numbers **cannot be recomputed** from the package: it has no model responses, no decoding table and no list of sampled records. Layer 1 ("re-compute the original table") is therefore **not possible for the classification task** from the package alone (layer-1 status: "不可重建" for Tables 1, 2, 7).

Contrast: **RQ4 (Table 6) can be recomputed.** `mutants_killed/<repo>/<repo>/{GPT-3.5-turbo,gpt4omini_acc5,codestral_acc5,deepseek_chat_acc5}.csv` give PiTest generated/killed counts per mutator, approach (LLM vs EvoSuite) and prompt variation. Per-repo MS = Σkilled/Σgenerated, averaged over 24 repos, reproduces Table 6: 21/24 cells exact, 3 cells differ by 0.01 (rounding) — `scripts/rq4_table6_check.py`, output `runs/2026-11-13/rq4_table6_check.txt` (Verified, one command). This is the layer-1 anchor that exists.

## What is missing (to fully rebuild classification scoring)
1. Raw model responses per item, model, PV (or at least per-item hit/miss).
2. The answer-decoding table used after manual checking (§6.2).
3. IDs of the ≤1000 records per case/repo used in the runs (or seed + sampling code).
4. Exact prompt rendering (block headers/separators, system message if any).
5. Model snapshot identifiers and API dates; GPT-5-mini settings (§5.3).
6. Aggregation code for Table 1 Overall and for Table 4 "correct-code only".

## Full classification-task size

Counting command (streams every CSV with Python's `csv` module so multi-line Java source is one record; also counts records with non-empty `cut`, `docstring` and `mut`, the paper's §3.4.3 filter):

```
.venv/bin/python -I scripts/count_items.py ~/data/oracle-replication/23347378-extracted/input_datasets/input_datasets --out runs/2026-11-13/item_counts.tsv
```

Result (`runs/2026-11-13/item_counts.tsv`, summarised by `scripts/estimate_classification_size.py` → `runs/2026-11-13/classification_size_estimate.txt`):

| RQ1 scenario (24 repos) | records in package | with non-empty CUT+docstring+MUT | capped at 1000 per repo |
|---|---|---|---|
| CC+CA | 387,300 | 303,412 | 21,125 |
| WC+CA | 99,940 | 99,556 | 21,982 |
| CC+WA | 40,703 | 40,655 | 21,469 |
| WC+WA | 38,671 | 38,025 | 20,948 |
| **Total** | **566,614** | **481,648** | **85,524** |

RQ2 (GitBug-Java, correct code + correct assertion only): original 3,717 records (3,074 with CUT+docstring+MUT), anonymous names 3,651 (3,019), names+vars 3,526 (2,951); the paper used 1,000 test prefixes (§4.2).

**Estimate of the full classification task (as run in the paper):**
- RQ1: ≈ **85.5k unique items** (24 repos × 4 scenarios, ≤1000 each) → × 3 PVs = **≈256.6k prompts per model**.
- RQ2: 1,000 × 3 variants = 3,000 items → × 3 PVs = 9,000 prompts per model.
- Total ≈ **265.6k classification prompts per model** (≈1.06M for the paper's 4 models). Without the 1000 cap the filtered pool is ≈1.47M prompts per model (upper bound, not what the paper ran).
- Cross-check of the cap interpretation: the CC+CA capped count (21,125) is within 10 of the paper's theoretical maximum of **21,115 tests** for the generation task (Figure 5 caption; generation uses correct code + EvoSuite prefixes, i.e. CC+CA records). This supports "≤1000 records per scenario per repository after the CUT/docstring/MUT filter". The 10-record gap is unexplained (maybe a stricter emptiness test).
- Other package facts: the 24 RQ1 repos all have 4 scenario files; `async_http_client` (dropped by the paper) has CC+CA, CC+WA and an empty WC+CA file (header only) and no WC+WA. In 20 of 24 repos the CC+WA and WC+WA record counts are identical (exceptions: http_request, jsoup, scribejava, springside4), consistent with WC+WA reusing the CC+WA wrong assertions on mutated code (inference).

## Data-quality observation (Idea — needs verification in P4/P9)
In WC+WA files, many "wrong" assertions reference an EvoSuite-style variable (e.g. `string0`) that does not occur in the test prefix, i.e. the assertion does not belong to that test and is rejectable without reasoning about behaviour. Heuristic probe (identifier pattern `[a-z][A-Za-z_]*\d+` in assertion but not in prefix) on 5 small repos: WC+WA 24–87% of rows vs ≤3% in the other three scenarios (`runs/2026-11-13/wa_unbound_var_probe.txt`). This could explain the very high WC+WA accuracies in Table 1 (e.g. DeepSeek V3 95–97%). Not yet measured on all repos; heuristic may over/under-count (e.g. non-EvoSuite names, fields).

## Alternatives (A-level decision)
Because the published classification numbers cannot be recomputed from the package, three routes were considered:

1. **(Chosen) Rebuild the scorer from the paper + package and treat classification layer 1 as "不可重建".** Implement the classification task in Inspect AI with labels from file scenario, the Figure 3a prompt, a documented answer normaliser (exact-match word list + manual audit of every unique answer string, as in §6.2), a seeded reproducible sample following §3.4.3 (CUT/docstring/MUT non-empty, ≤1000 per case per repo — interpretation recorded in `docs/deviations.md`), and per-repo-mean aggregation. Use RQ4 Table 6 (already reproduced) as the layer-1 anchor; compare contemporary-model results only to directions/patterns (e.g. CC+CA > WC+CA), never to Table 1 numbers as a "replication". Cheap, fully under our control, no external contact. → feeds P4 (smoke run) and P9 (ledger).
2. **Layer 2: re-run the original models** (DeepSeek V3 open weights; GPT-3.5-turbo / GPT-4o-mini / Codestral via API) on the rebuilt sample to approximate Table 1. Only meaningful if exact weights/snapshots can be locked (H4); paid; after 2026-11-20 and budget pre-check. Kept as the P9 layer-2 investigation, not the main route.
3. **Ask the authors for raw outputs / sample IDs / decoding table.** Would make layer 1 possible, but contacting the authors is the author's own decision: at most a request is drafted, not sent.

Choice: route 1 (A-level). Reason: it is the only route that needs no money and no external action, it makes all later model runs score identically to the paper's rule, and the RQ4 recomputation already gives a verified layer-1 anchor. Route 2 stays open for P9; route 3 is draft-only.

## Recommendation for P4
P1 verdict is "部分", which meets P4's precondition ("能" or "部分"). P4 can start: Inspect AI task with mock model, then 10–20 items on a local open model.
