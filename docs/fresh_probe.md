# Post-cutoff fresh-sample probe (FRESH-PROBE-PREP, 2026-11-14; execution check + v2: FRESH-PROBE-EXEC, §9; v3 + matched control: FRESH-REV, §10; analysis rules + code: FRESH-AMEND, §7, §10.10)

PLAN "额度还用不完时" item 4. This is the model-free preparation. The paid run comes later, only on leftover credit, and
not before 2026-11-20.

Status:
- **已实施 + 已验证**: the extraction rules, their agreement with the package (§2), the 100 frozen items of v1 (§4) and
  their hashes (`verify`), the registered batch specs (§6), and the tests.
- **已实施 + 已验证 (FRESH-PROBE-EXEC)**: the execution check of all 50 pairs in a pinned, network-less container and the
  refreeze **fresh-probe-v2 = 21 pairs / 42 items** whose record test passes on the fixed code and whose record
  assertion fails on the pre-fix code (§9).
- **已实施 + 已验证 (FRESH-REV, after a review)**: amendments 2–8 of
  `docs/fresh_exec_rules.md` written before they were applied; refill and refreeze as **fresh-probe-v3** (CC+CA set
  103 pairs, paired set 52 pairs, 155 items) and a **matched same-pipeline pre-cutoff control fresh-control-v1**
  (41 matched units, 59 items), every pair execution-checked twice in the same network-less container (§10). The paid
  batches now read both, in one unit file.
- **已实施 + 已验证 (FRESH-AMEND, after the round-2 review)**: amendment 9 of
  `docs/fresh_exec_rules.md`, committed before any fresh or control model output exists: six primary statements, an
  exact cluster-level sign-flip gate for CC+CA, the paired comparison descriptive only, one primary subset and one
  estimator, cluster key `fresh_gh_repo`; the analysis script `scripts/analyse_fresh.py` with a mock-output test; the
  floor rule for fresh-sonnet / fresh-opus (all 41 matched units or nothing); `requires` + H2 and the ordering rule
  for the fresh batches; a clean-harness control re-run `c3` (§7, §6, §10.3, §10.10).
- **计划**: the paid run (leftover-only, not before 2026-11-20); its analysis follows §7 (amendment 9).

No model was called. No account was used. Web content (GitHub API metadata, public git repositories, and, for §9 only,
Maven Central artifacts and one Docker Hub image) was treated as data. FRESH-PROBE-PREP built and executed nothing;
FRESH-PROBE-EXEC and FRESH-REV built and ran the repositories' code only inside network-less containers (§9, §10).
FRESH-REV's only network step was a logged `git fetch --deepen` of the existing clones (§10.1).

## 1. What "fresh" means here

The planned Claude models (Fable 5.2, Opus 5.5, Sonnet 5.5, Haiku 5.5) all list their reliable knowledge cutoff and
training data cutoff as **Jun 2026**. The month is the only precision given (`replication/contamination_split.md` §2,
checked against the official models page on 2026-11-13). So **fresh = dated on or after 2026-07-01**, by both the author
date and the committer date. Every item must also pass these checks (`scripts/fresh_probe.py build`):

| check | rule |
|---|---|
| F1 date | non-merge commit; author and committer date ≥ 2026-07-01; exactly one parent |
| F2 new test record | the (test prefix, assertion) record cannot be extracted from the last pre-cutoff snapshot of the same test file (`git rev-list -1 --before=2026-07-01 HEAD`) |
| F3 new assertion | the assertion line is not in the parent's version of the test file. The assertion was written in the fix commit, as a regression test for it |
| F4 new code | the post-fix MUT (whitespace-collapsed) is not in the pre-cutoff snapshot of the CUT file |
| F5 subject | commit subjects containing backport / cherry-pick / revert / merge / refactor / optimise / performance / javadoc / typo / cleanup / checkstyle / sonar / format / rename / deprecat… are excluded. Backports can carry pre-cutoff fixes, and the other words signal changes that are probably not behavioural. v1 matched the exact words only ("optimizations" passed); **from v3 on, word stems** (amendment 3 of `docs/fresh_exec_rules.md`, `oracle_cls/fresh_rev.EXCLUDE_SUBJECT_V2`) |

**What "fresh" does not cover:**
- The rest of the class under test is older code that the models may have seen. GitBug-Java has the same property for
  its models.
- The pre-fix MUT used as wrong code (WC) existed before the cutoff in most items: in **17 of v2's 21 pairs** and in
  most v3 pairs (§10; per item `fresh_wc_mut_in_cutoff_snapshot`). **Consequence** (review finding 4): in the
  fresh pairs the correct code is new and the wrong code is the long-published version, while in layer A the correct
  code is the published one and the wrong code a μBERT mutant that was never part of the project. Prior exposure
  pulls in opposite directions in the two strata, so the fresh paired Δ is **not comparable with the layer-A Δ** in
  size or sign. It is read only against the matched same-pipeline control (§10), whose pre-fix code is also older
  than its post-fix code.
- An issue, pull request or fork can make a fix public before its commit date. Commit dates can also be rewritten.
  Pull-request / issue creation dates were not fetched in FRESH-REV (no network step was allowed beyond the git
  deepen); per item, `fresh_names_pr_or_issue` says whether the commit message names one, and the commits that name
  none are listed as unchecked (§10).
- The cutoff is documented to the **month only** ("Jun 2026"); the claim rests on reading it as "nothing after
  06-30". Pairs from July 2026 are flagged (`fresh_july_2026`) for a sensitivity reading without them.
- The claim holds for the Claude 5.x tiers only. Any other contemporary model needs its own documented cutoff before it
  is run on these items.
- So the claim is "**the test record and the fixed code were first committed after the cutoff on the default branch**",
  not "never seen", "unseen" or "held-out".

**Fixed sentence under every fresh table and in `REPORT.md` §4** (amendment 7): *"Test record and fixed method first
committed on the default branch after 2026-06-30; class context, and in most pairs the pre-fix method, are older;
cutoff documented to the month only."* (The table's own count of pairs whose pre-fix method is older replaces "most
pairs" where the table has one.)

## 2. "The same pipeline as the package": rules and measured agreement

The package ships the GitBug-Java inputs (`inputs_gitbug_java.csv`, 3,717 rows) and the classes they came from
(`gitbug_classes/`, 199 bug directories). It does not ship the extraction script. `oracle_cls/fresh.py` implements the
rules read off those two:

- **cut**:
  - drop the text up to and including the package line (licence headers);
  - remove every Javadoc comment, but keep its indentation and line break;
  - remove the non-wildcard imports;
  - strip leading whitespace;
  - keep `//` and `/* */` comments.
- **mut**:
  - the CUT method called **last** in the prefix body plus the assertion;
  - with overloads, the **first declared** one;
  - the text runs from its declaration line (annotation-only lines dropped) to its closing brace, taken from `cut`.
- **docstring**: that method's Javadoc as in the source, which may be followed by annotation or `//` lines. It is `""`
  if the method has none; the paper's filter then drops the record.
- **tp / assertion**: one record per single-line `assert…(…);` statement in every method of `<CUT>Test`. Helper methods
  count too, as in the package. The prefix is built line by line:
  - start with the declaration line(s);
  - add every non-blank body line before the assertion that holds no `assert…(` call;
  - add the text before `assert` on the assertion line (its indentation, or for example `Assert.`);
  - end with `"\n\n}"`;
  - an assertion spread over several lines is dropped from later prefixes and gets no record of its own.

**Agreement on the package's own GitBug-Java data** (`scripts/fresh_probe.py fidelity`;
`runs/2026-11-14/fresh_probe/fidelity/fidelity.json`; **已验证**). The 139 bug directories that hold both a CUT and its
`<CUT>Test` were re-extracted and compared with the 1,600 distinct package records (test class, prefix, assertion):

| measure | value |
|---|---|
| package records we reproduce (recall) | 99.5% (1,592 / 1,600) |
| our records that are in the package (precision, same 38 test classes) | 93.9% |
| the same with the probe's extra filter Q1 (bracket-balanced prefix) | recall 98.1%, precision 99.6% |
| on matched records: `mut` identical | 98.5% |
| `docstring` identical | 98.5% |
| `cut` identical from the first type declaration on | 100% |
| `cut` identical after collapsing whitespace | 99.6% |
| `cut` byte-identical | 92.7% (the package keeps a different number of blank lines in the file header) |
| `mut`, `docstring` and `cut` (from the type declaration) all identical | 98.5% |

The remaining mismatches are listed in `fidelity/{mut_mismatches,missed_keys,extra_keys}.tsv`:
- overloads where the package picks a later overload;
- one class whose package `cut` comes from another version of the file;
- prefixes the package drops for a reason we could not infer. Most of these are syntactically broken by the line-based
  removal of a multi-line assertion, which is what Q1 removes.

## 3. Sources

**Repositories** (A-level choice; `REPOS` in `scripts/fresh_probe.py`):
- 20 public, actively maintained Java libraries with JUnit tests named `<Class>Test`;
- unit-level classes only;
- the GitHub licence field must be Apache-2.0, MIT or BSD;
- the LICENSE text at HEAD must say the same (`repos.tsv`: all 20 ok);
- they include projects the package already uses (jsoup is in GitBug-Java; the commons-* projects are in layer A), so
  the fresh stratum can later be read against those projects' pre-cutoff items.

**Network steps (logged):**
- 20 unauthenticated GitHub API requests (`api.github.com/repos/<slug>`, metadata only, `repos.tsv` `fetched_at`), plus
  5 earlier manual probes (2 × `rate_limit`, 3 repository metadata requests);
- 20 bare shallow clones (`--shallow-since=2026-05-01 --single-branch --no-tags --filter=blob:limit=2m`), 55 MB in total,
  in `~/data/oracle-replication/fresh_probe/git/` (outside the repository);
- one `git fetch --deepen=40` for joda-time, whose shallow history started after the cutoff.

Only `git log / diff-tree / show / rev-list` were run on the clones, and every reading script ran with `python -I`.

**Mining** (`mine`, `runs/2026-11-14/fresh_probe/candidates.tsv`): a candidate is a fresh commit that modifies
`src/main/java/**/X.java` and adds or modifies `src/test/java/**/XTest.java`.
- 565 candidates in 19 repositories (joda-time has none);
- 387 carry a fix keyword. This is recorded but not required: many real fixes are phrased "Reject …" or "Keep … below …";
- 121 are excluded by F5.

## 4. The frozen item set, v1 (已验证; superseded for the paid run by v2, §9)

`runs/2026-11-14/fresh_probe/fresh_probe_items.jsonl` holds 100 items = 50 pairs. Its meta file is
`fresh_probe_meta.json`:
- `ids_sha256` `9df8ddebdd3a…`;
- `file_sha256` `8143184c2b82…`;
- (corrected by FRESH-PROBE-EXEC: this section had quoted `b88bc201…` /
  `d52da1b0…`, which match neither the committed file nor its meta; `shasum -a 256` of the file, the meta and
  `build.log` all give the values above, and `make fresh-probe-verify` passes);
- one content hash per item over cut / docstring / mut / tp / assertion / package_name / test_class.

The build is deterministic: rebuilding from the same clones gives a byte-identical file. `make fresh-probe-verify`
re-checks it (exit 0).

**Pair construction** (mirrors the package's WC+CA records, which are a CC+CA test whose MUT was mutated):

| role | cut | mut | docstring, tp, assertion | label |
|---|---|---|---|---|
| CC+CA | post-fix class | post-fix MUT | post-fix (the developer's new assertion) | correct |
| WC+CA (`experiment_case` 2) | post-fix class with **only the MUT** swapped for its pre-fix version | pre-fix MUT | same as CC+CA (the docstring is the post-fix one = the specification) | correct |

**Record outcomes over all candidate rows** (each row counted under the first check it fails):

| outcome | rows |
|---|---|
| MUT code unchanged by the commit (comments and layout ignored) | 31,038 |
| `cut` longer than the package's GitBug maximum (46,440 chars) | 20,418 |
| prefix not bracket-balanced (Q1) | 8,542 |
| no docstring (package filter) | 6,276 |
| assertion line not new (F3) | 2,652 |
| MUT absent before the commit (new method or changed signature) | 207 |
| already in the pre-cutoff snapshot (F2) | 38 |
| no package-style rows for the class | 31 |
| **eligible pairs** | **380** |

The eligible pairs are in `eligible_pairs.tsv`.

**Selection:**
- seeded rank `sha256("fresh-probe-2026-11-14|repo|commit|test class|tp|assertion")`;
- round-robin over repositories in name order;
- caps: 8 pairs per repository, 3 per commit, 1 per test method;
- the first 50 pairs are kept, so the first k pairs of the file stay spread over repositories (the paid unit, §6).

**Result:** 50 pairs from 36 commits in 12 repositories:

| repository | licence | pairs | commits | author dates |
|---|---|---|---|---|
| FasterXML/jackson-core | Apache-2.0 | 1 | 1 | 2026-09-08 |
| apache/commons-beanutils | Apache-2.0 | 1 | 1 | 2026-08-04 |
| apache/commons-cli | Apache-2.0 | 2 | 2 | 2026-08-01 – 08-08 |
| apache/commons-codec | Apache-2.0 | 7 | 5 | 2026-09-18 – 10-18 |
| apache/commons-collections | Apache-2.0 | 7 | 6 | 2026-07-02 – 08-29 |
| apache/commons-csv | Apache-2.0 | 1 | 1 | 2026-07-16 |
| apache/commons-io | Apache-2.0 | 7 | 5 | 2026-08-18 – 11-08 |
| apache/commons-lang | Apache-2.0 | 7 | 5 | 2026-07-17 – 11-03 |
| apache/commons-text | Apache-2.0 | 3 | 1 | 2026-09-09 |
| apache/commons-validator | Apache-2.0 | 4 | 3 | 2026-08-03 – 08-18 |
| jhy/jsoup | MIT | 7 | 4 | 2026-08-22 – 10-22 |
| networknt/json-schema-validator | Apache-2.0 | 3 | 2 | 2026-10-14 – 11-09 |

**Properties of the selected pairs:**
- 46 of the 50 pairs come from commits whose message matches the fix-keyword pattern (which also counts issue and pull
  request numbers);
- 24 pairs come from commits that changed more than one method of the class (L2);
- 9 prefixes come from parameterized tests (the package has these too);
- `cut` length: median 11,311 characters, range 1,440–44,192.

**Provenance per item** (`fresh_*` fields): repository, licence, commit, parent, author/commit dates, pre-cutoff snapshot,
paths, test method, MUT name, commit subject, rank, and `fresh_execution_verified: false`.

**Licences.** Every item carries code under Apache-2.0 (11 repositories) or MIT (jsoup). That is fine in a local
repository. Publishing the item file would need the licences' attribution and notice terms: the copyright notice for
MIT, and the licence plus any NOTICE file for Apache-2.0. Publishing is C-level anyway.

## 5. Deviations from the package and limitations

| id | deviation / limitation | effect |
|---|---|---|
| D-F1 | **WC = the real pre-fix method, not a μBERT mutant.** The package mutates the MUT with μBERT. Here the "wrong code" is the developer's own pre-fix version, transplanted into the post-fix class. No μBERT: it would mean running a local CodeBERT model, and this step allows no model calls. | Real bugs instead of synthetic mutants. The WC+CA half is a different population from the package's WC+CA. |
| D-F2 | **No execution in v1.** GitBug-Java keeps only fixes whose test fails before and passes after. v1 was built without building or running anything (static proxies: F3 and the MUT-changed rule). **Resolved in v2 (§9):** the record test itself (prefix + assertion, as the model sees it) is run on CC and WC; a pair is kept only if it passes on CC and its assertion fails on WC. | v1: 29 of 50 pairs fail that check (§9). v2 holds the 21 that pass it. Our check is stricter than GitBug-Java's (the record's own assertion, not any test failure) and runs on JDK 21 only. |
| D-F3 | **Q1, bracket-balanced prefixes only** (not a package rule). | Removes the prefixes that line-based assertion removal breaks: precision against the package rises from 93.9% to 99.6% and recall falls from 99.5% to 98.1% (§2). |
| D-F4 | **`cut` capped at 46,440 characters**, the longest package GitBug-Java `cut`. | Keeps PV3 prompts within the package's range. Large Apache classes such as `StringUtils` drop out (20,418 rows). |
| D-F5 | **One pair per test method, ≤ 3 per commit, ≤ 8 per repository.** The package keeps every assertion of every test. | Fewer near-duplicates in a 100-item probe. |
| D-F6 | **Header blank lines of `cut`**: we cannot reproduce the package's blank-line count before the type declaration (whitespace only, §2). | None on content. |
| L1 | v1's WC+CA was not execution-verified. **Resolved by v2 (§9)**: every v2 pair is execution-verified (record passes on CC, record assertion fails on WC, same verdict in two runs). | Read v2 only. v1 stays frozen as the pre-check reference. |
| L2 | 24 v1 pairs (6 of the 21 v2 pairs) come from commits that changed more than one method. Their WC class keeps the other post-fix changes, so it is a class state that never existed. This is analogous to a package mutant, which also changes only the MUT. §9: only 6 of these 24 pass the execution check (15 of 26 single-method pairs do). | PV3 only. `fresh_methods_changed_in_class` lets the analysis stratify. |
| L3 | Freshness is by commit date on the default branch (§1). | Claim wording: "first committed after the cutoff". |
| L4 | The stratum differs from both package strata: developer tests (like GitBug-Java, unlike layer A's EvoSuite tests), real fixes, and 2026 code. Its items are also *selected* differently: the assertion is new in the fix commit (F3), the MUT was changed by it, the record passes on CC (K3) and, for the paired set, fails on WC (K4). Neither package stratum is conditioned on any of these, and GitBug-Java keeps every single-line assertion of the test class (72 of the 100 `gitbug100` items are `ElementTest`). | **FRESH-REV:** the sign of a fresh − GitBug or fresh − layer-A difference carries no information about the date, so neither is computed. The only fresh-vs-old statement is fresh vs the **matched same-pipeline control** (§10), and it is descriptive (contamination_split.md §1). |
| L5 | **Q1, K3 and K4 are applied to the probe's strata only** (fresh and control), never to the package's strata. We did not execute the package's records (wording aligned with `REPORT.md` §2.7, FRESH-AMEND); a static check finds MUT / call-arity mismatches and unbalanced prefixes in them (§10.6), and the fresh side's K4 guarantees that the shown MUT is on the assertion's execution path, which nothing guarantees for a package record. PV1 and PV2 show only MUT + prefix, so these differences change what the prompt contains across strata. | Static flags (`fresh_static_*`; `runs/2026-11-14/fresh_rev/static_flags/`) for every stratum; comparisons are reported with and without flagged items (amendment 7). The matched control removes the asymmetry for the main comparison. |

## 6. Paid batch spec (registered; dry run only; revised by FRESH-REV)

`oracle_cls/batches.py` registers three batches under task **FRESH-PROBE**, workspace `oracle`. Each is one command:
`make batch-fresh-haiku`, `make batch-fresh-sonnet`, `make batch-fresh-opus`.

**The batches (FRESH-REV):**
- each runs the unit file `runs/2026-11-14/fresh_rev/probe_batch_items.jsonl` = fresh-probe-v3 (155 items) **and** its
  matched pre-cutoff control fresh-control-v1 (59 items) in **one batch**, so every tier has its old-side comparator
  in the same run (finding 5): 214 items at PV1–PV3 = 642 requests, the model's fixed settings (D13, D16),
  Message Batches;
- unit: one fresh pair (its CC+CA item, and its WC+CA item if it is in the paired set) + its matched control pair;
  **matched units first** (41), then the 62 unmatched fresh units (amendment 8); full size 103;
- rebalanced (finding 5): Haiku's floor is its full size (it never shrinks), Opus shrinks first, then Sonnet;
- **FRESH-AMEND (amendment 9)**: **floor rule**: fresh-sonnet and fresh-opus run only if the limit covers all 41
  matched units (118 items, 354 requests), else size 0 (the batch then ends as "not run: allocated size 0", i.e. below the matched set), `k_run_min`; a size of
  1–40 is never planned and is refused if forced); **prerequisites**: fresh-haiku after pilot-haiku, fresh-opus after
  pilot-opus, fresh-sonnet after pilot-haiku and pilot-opus, each pilot with decode gate H2 passed; **ordering**: no
  fresh batch requires another, so submitting fresh-sonnet / fresh-opus depends on the budget limit only, never on
  what fresh-haiku shows.

**Cap: task $5.00, leftover-only** (`LEFTOVER_ONLY`; rule unchanged). While any batch of P10-pilot, P10-expand or
P9-step5 is still open (not submitted, and not settled as "not run: allocated size 0"), the unspent cap of that core
task is held back. So the probe can never take money a core batch could still use. Once the core tasks are settled,
the limit is:

  min($5, workspace cap − workspace spent − committed).

The core tasks' own limits are unchanged ($25 / $80 / $10 before the pilot; tested).
*Update (P9-CAP-15, 2026-12-02; author note 2026-12-02 03:26 NZDT; `docs/deviations.md` D25): the P9-step5 cap is
$15, so these limits are now $25 / $75 / $15 before the pilot (tested). While P9-step5 is open its unspent cap, up
to $15 instead of $10, is held back from the probe, so the probe can get up to $5 less; the probe's own rule and $5
cap are unchanged.*
*Update (NONBINDING-TASK-CAPS, B1-TASKCAP, 2026-12-02; author standing authorisation 2026-12-02 13:49 NZDT item 1;
`docs/deviations.md` D26): task caps no longer bind while the workspace has money left
(`oracle_cls.batches.TASK_CAPS_BIND = False`). Once the core tasks are settled the probe's limit is the workspace term
(workspace cap − workspace spent − committed), not min($5, …). The leftover-only hold-back above, the floor rule
(fresh-sonnet / fresh-opus run all 41 matched units or nothing), the shrink order, the bound check and the canary are
unchanged, and so are the registered sizes (103 units). The decision rests on the fresh-opus canary's cost only.*
*Update (B1-REVERT, 2026-12-07; `docs/deviations.md` D26 dated end): the switch has ended; `TASK_CAPS_BIND` is True
again and the probe's limit is min($5, …) as registered. Runs made while the switch was on are unchanged.*

**Plan figures** (regenerated; plan assumptions, `prices_verified: false`):

| batch | requests (full) | input tok / request | billed output / request | USD expected (full) | USD worst (full) |
|---|---|---|---|---|---|
| fresh-haiku | 642 | 1,643 | 5 | $0.07 | $0.12 |
| fresh-sonnet | 642 | 1,643 | 5 | $1.35 | $2.37 |
| fresh-opus | 642 | 1,643 | 2,000 (1,995 thinking) | $18.91 | $69.20 |

(v2 figures, for the record: 126 requests each, $0.02 / $0.30 / $3.78; v1: 300 requests each, $0.03 / $0.67 / $8.92.)

- **Today:** limit $0.00, because the core tasks are open.
- **Scenario:** if the core tasks end at today's planned totals ($102.74 of $115), the leftover is $12.26 and the task
  gets its $5: Haiku 103 / 103 units ($0.07), Sonnet 103 / 103 ($1.35), **Opus 0 / 103** (the 41 matched units would
  cost about $10.6 expected; floor rule, amendment 9); $1.42 expected. (FRESH-REV plan before the floor rule: Opus
  13 / 103 units = 108 requests, $3.23, $4.65 in total: 69% of the money on 13 units that no reading rule could use,
  round-2 finding 3.)

**Dry run today** (`runs/2026-11-14/fresh_rev/paid-plan-fresh-*.log`, `paid-plan/<batch>/`; earlier: v2
`runs/2026-11-14/fresh_probe_v2/paid-plan-*`, v1 `runs/2026-11-14/fresh_probe/paid-plan-*`): it fails closed.
- fresh-haiku: exit 1 (k = 103, $0.07 expected; limit $0; budget_check `--dry-run` refuses, with the five gates closed);
- fresh-sonnet and fresh-opus: exit 1 (allocated size 0);
- no approval file was written.

## 7. Reading rules (计划; pre-registered as amendment 7 of `docs/fresh_exec_rules.md`, FRESH-REV, and amended 2026-11-14 by amendment 9, FRESH-AMEND, both before any model run)

The v1/v2 plan (fresh CC+CA against the GitBug-Java sub-run of `expand-haiku` and against the layer-A main stage) is
**withdrawn** (review findings 1, 4, 5): those strata are selected differently (L4), the familiar code is the
wrong code on the fresh side only (§1), and the GitBug-Java items carried a single `repo` value, so a "cluster
bootstrap over repositories" on them would have had one cluster. The rules now are:

- **The only fresh-vs-old statement is fresh vs the matched same-pipeline control** (§10), per model, on matched units,
  cluster key `fresh_gh_repo` (the item field `repo` differs between the strata). **Exactly six primary statements**
  (3 tiers × 2 estimands; a tier not run keeps its rows as "not run"):
  1. **CC+CA acceptance**, fresh − control, on all **41 matched units** (7 repositories, 23 / 6 / 5 / 2 / 2 / 2 / 1):
     d_u = s(fresh CC+CA, control CC+CA) with s = the protocol pair score (mean over the usable PVs 1–3 of the
     acceptance difference); estimate = unweighted mean over repositories of the repository means (unit-weighted mean
     printed beside it). **Gate: exact two-sided cluster-level sign-flip test** (all 2^7 sign vectors, no resampling;
     smallest attainable p = 2/128). "Fresh lower / higher than the matched control, for this contemporary model" only
     if p ≤ 0.05 under acc_all and acc_valid gives the same class; else "inconclusive" (or "inconclusive
     (missing-output sensitive)"). `fresh_k4` is a stratifier (estimates only).
  2. **paired Δ** (CC+CA − WC+CA acceptance), fresh Δ − control Δ: **descriptive only** (at most 5 repositories, where
     no cluster-level test can reach 5%: floor 2/32). Primary subset: the matched paired units whose fresh **and**
     control pair are single-method (**6 units**, 3 repositories; the other readings, fresh side 8 / control side 12 of
     18, are not used). Estimate, per-repository and per-pair tables; no test, no interval, no direction words. All 18
     matched paired units are listed per pair with both single-method flags; mixed-class pairs are not summarised.
- acc_all, acc_valid and coverage with their denominators (protocol); refusals by category, never retried; decode gate
  H2 on each fresh run's own output (failed: EXPLORATORY, no statement).
- **No interval** for a fresh-vs-control quantity: the 95% percentile cluster bootstrap of amendment 7 is withdrawn
  (at these cluster sizes it excludes zero in 11–15% of null data sets; §10.10). Reported with every estimate: the
  number of clusters, the largest cluster's share, the number of distinct (class, MUT) units, per-pair and
  per-repository tables.
- **No "small" class** for the probe: its resolution is far coarser than the protocol's 3-point SESOI (§10.5, §10.10).
  A direction is stated only as above; descriptive, never attributed to contamination alone, never compared with the
  paper.
- **Code**: `scripts/analyse_fresh.py run --run haiku=<run dir> [--run sonnet=…] [--run opus=…] --out <dir>`
  (tested on mock outputs, `tests/test_fresh_amend.py`); it also checks per run that amendment 9 and the script were
  committed before the run's first batch id.
- **Not comparable**: the fresh paired Δ vs the layer-A Δ (size or sign; §1); fresh vs GitBug-Java or layer A (L4).
  GitBug-Java is described on its own, clustered by project (`runs/2026-11-14/fresh_rev/gitbug100_cluster_keys.tsv`,
  §10.6).
- **Sensitivity subsets** (estimates only; they never upgrade, replace or reword a primary statement): for CC+CA the
  30 **`fresh_k4`-concordant** units (same `fresh_k4` on both sides), repository-capped (the first 8 pairs per
  repository, `fresh_repo_capped`), without the July 2026 fresh pairs (`fresh_july_2026`), without statically flagged
  items (`fresh_static_arity_matches` false or `fresh_static_prefix_balanced` false), the fresh-side `fresh_k4` strata;
  for the paired primary subset the same plus strict K4 (`fresh_exec_wc_strict`, `AssertionError` only) and WC MUT in
  the snapshot vs not. Sizes in amendment 9.
- The fixed freshness sentence (§1) under every fresh table.

## 8. Commands

```
make fresh-fidelity        # §2 against the package (needs ~/data/oracle-replication/23347378-extracted)
make fresh-probe           # §3-4 rebuild from the local clones (mine + build + verify); no network
make fresh-probe-verify    # hashes, pairing, labels, dates, licences of the frozen file
.venv/bin/python -I scripts/fresh_probe.py clone ~/data/oracle-replication/fresh_probe/git --out <dir>   # network step
make batch-fresh-haiku PLAN_ONLY=1    # dry run (also: fresh-sonnet, fresh-opus)
# FRESH-PROBE-EXEC (§9; needs docker; containers oracle-fresh-*)
make fresh-exec-export                # fix-commit trees from the clones (git objects only)
make fresh-exec-resolve               # NETWORK STEP: test class paths from sanitised poms (no repository code mounted)
make fresh-exec-run RUN_ID=<new id>   # 50 pairs x 4 variants in network-less containers (~5 min, 3 workers)
make fresh-exec-freeze                # K1-K5 over runs r1 r2 -> runs/2026-11-14/fresh_probe_v2 + verify
.venv/bin/python -I scripts/fresh_exec.py report r1 r2   # runs/2026-11-14/fresh_exec/summary.{md,json}
make fresh-probe-v2-verify
# FRESH-REV (§10; needs docker for the runs; containers oracle-fresh-*)
make fresh-rev-deepen                 # NETWORK STEP: logged git fetch --deepen of the 12 clones (refs unchanged)
make fresh-rev-pools                  # fresh + control pools, candidate sets E / E_c, dev-only candidate files
make fresh-rev-routes                 # export trees + class-path routes (cached / offline / nearest; no network)
make fresh-rev-run STRATUM=fresh RUN_ID=<new id>     # r3, r4 (145 pairs, ~12 min each, 3 workers)
make fresh-rev-run STRATUM=control RUN_ID=<new id>   # c1, c2 (60 pairs, ~7 min each)
make fresh-rev-freeze                 # v3, matched control, unit file, static flags, verify
make fresh-rev-verify                 # hashes, roles per set, dates / window, licences, F5, unit file = v3 + control
make fresh-rev-report-check           # REPORT.md number trace (B5 check with the v3 / control claims)
# FRESH-AMEND (§7, §10.10; no model, no network)
.venv/bin/python -I scripts/analyse_fresh.py sets       # analysis sets and cluster sizes from the unit file
.venv/bin/python -I scripts/analyse_fresh.py simulate   # null size / power at the real cluster sizes (seed 20261114)
.venv/bin/python -I scripts/analyse_fresh.py run --run haiku=runs/<date>/paid/fresh-haiku/fresh/run \
    [--run sonnet=…] [--run opus=…] --out <new dir>     # after the fresh batches: the six primary statements
make fresh-rev-run STRATUM=control RUN_ID=c3            # the clean-harness control re-run (done, §10.3)
```

## 9. Execution check and refreeze as fresh-probe-v2 (FRESH-PROBE-EXEC, 2026-11-14; 已实施 + 已验证)

**Rules first.** `docs/fresh_exec_rules.md` (build, outcome and keep rules K1–K5) was committed (`31d23cd`) before any
pair was built or run. One dated amendment followed a 3-pair development run (`dev1`): attempt 2 also renders
`*.java.in` replacer templates under `src/main/java` (jackson-core 3 keeps `PackageVersion.java.in` there). No keep rule
changed. The reported runs `r1` and `r2` used the committed harness (`da07f2d`).

**Environment** (`runs/2026-11-14/fresh_exec/environment.txt`, `r1/run_info.json`):
- image `maven:3.9-eclipse-temurin-21` pinned by digest `sha256:99e61abc…8320` (Temurin JDK 21.0.12.1, arm64), one JDK
  for all pairs (two projects need Java 17);
- build/test containers `oracle-fresh-<pair>-<run>-<attempt>`, `--rm`, `--network none` (probe: only `lo`, outbound TCP
  "Network is unreachable"), read-only root, all capabilities dropped, `no-new-privileges`, uid 501, memory / CPU /
  pids limits; the project is copied to a tmpfs inside the container; no container was left behind;
- sources: 36 fix-commit trees (18,863 files) exported from the bare clones with `git ls-tree` / `git cat-file` only,
  lazy fetch disabled; 2 blobs over 2 MB (commons-csv test resources) were absent from the partial clone and skipped
  (`sources.tsv`);
- dependencies (the network step): per distinct `pom.xml` (27), a sanitised copy (parent, properties, dependency
  management, dependencies, profile activation / dependencies only) resolved in a container that mounts no repository
  code, from Maven Central with strict checksums; jackson-core's SNAPSHOT parent became the newest release below it
  (`jackson-base` 3.2.4); plus `junit-platform-launcher` at the resolved platform version (1.14.x, or 6.x for
  jackson-core and json-schema-validator). 154 jars, each with its sha256 in `dependency_jars.tsv`; 254 MB of cache
  outside the repository;
- runner: our own `scripts/fresh_exec/FreshRunner.java` on the JUnit Platform Launcher; JVM fixed to en-US / UTC plus
  each project's own surefire `argLine` property when it is plain `-D` / `-X` options.

**What was run.** Per pair four variants, CC / WC × REC / ORIG:
- REC = the record test exactly as the model sees it: the developer's method replaced in place by `tp` + assertion;
- ORIG = the developer's unmodified method (diagnostic);
- WC = the fix commit's tree with only the MUT replaced; `normalise_cut` of the executed CC and WC sources equals the
  items' `cut` for all 50 pairs (K1).

**Results** (`runs/2026-11-14/fresh_exec/summary.md`, generated; counts cumulative down the rows):

| | all 50 | mixed-class 24 | single-method 26 |
|---|---|---|---|
| CC-REC and WC-REC build (K2; attempt 2 needed for 1) | 45 | 21 | 24 |
| record passes on CC (K3) | 44 | 20 | 24 |
| record assertion fails on WC (K4) | **21** | 6 | 15 |
| … of which an `AssertionError` (strict) | 18 | 6 | 12 |
| same verdict in the second run (K5) | 21 (50 / 50 verdicts identical) | 6 | 15 |
| developer's own test (ORIG): passes on CC / fails on WC | 50 / 33 (4 WC not built) | 24 / 13 | 26 / 20 |

**Why 29 pairs were removed** (`runs/2026-11-14/fresh_probe_v2/v1_to_v2_diff.tsv`):
- **K4, 23 pairs: the record's assertion also holds on the pre-fix code.**
  - 13 pairs: the developer's whole test passes on WC too, so swapping in the pre-fix MUT alone does not reproduce the
    bug for that test. Examples: the fix is elsewhere in a multi-method commit (9 of the 13 are mixed-class), or the
    fix is not observable in a single-threaded test (`fresh-032`, a racy lazy initialisation).
  - 10 pairs: the developer's test fails on WC, but at another assertion than the record's. Example: in `fresh-007`
    the MUT is `getValue(int)` (the package rule takes the first declared overload) while the record's assertion
    calls `getValue(long)`. `fresh-018` (flagged in FRESH-PROBE-PREP) is one of these.
- **K2, 5 pairs: no build within two attempts.**
  - 4 pairs: the WC source does not compile. The pre-fix MUT refers to a member the same commit removed or changed
    (`fresh-008`, `fresh-017`: `XmlStringLookup.DEFAULT_XPATH_FEATURES`; `fresh-049`: `reindexChildren()` arity), or
    the pre-fix MUT is `private` while the test calls it (`fresh-037`).
  - 1 pair: the record does not compile even on CC (`fresh-010`): line-based prefix extraction drops the line that
    opens a lambda, so its parameter `tb` is undefined.
- **K3, 1 pair: the record fails on the fixed code.** In `fresh-031` the dropped earlier assertions had side effects
  (`assertEquals(1, buffer.read())`), so the prefix overflows the buffer (`IllegalStateException`).

The package's own WC+CA validity notion is "mutants known to produce failing behaviour". K4 asks more: the record's own
assertion statement must fail. That means an `AssertionError` at that line (18 pairs), or a throwable raised while it
is evaluated (3 pairs: `StringIndexOutOfBoundsException`, `NullPointerException`, `IllegalArgumentException`). A
failure earlier in the prefix would not count; none of the kept pairs has one.

**fresh-probe-v2** (`runs/2026-11-14/fresh_probe_v2/`; `make fresh-probe-v2-verify` exit 0):
- 21 pairs = 42 items from 18 commits in 9 repositories, dated 2026-07-02 → 2026-11-09;
- 6 mixed-class pairs; 19 of the 21 pairs come from commits that match the fix keyword;
- `cut` median 11,583 characters (range 2,178–44,192);
- `ids_sha256` `ca9eaf187425…`, `file_sha256` `76cdb5181c10…`.

**v1 → v2 diff:**
- the same order, item ids, pair ids and content: the per-item content hashes are identical to v1's;
- 29 pairs (58 items) removed, each with its first failing rule in `v1_to_v2_diff.tsv`;
- changed fields: `fresh_dataset` = `fresh-probe-v2` and `fresh_execution_verified` = `true`;
- added fields: `fresh_exec_attempt`, `fresh_exec_cc`, `fresh_exec_wc`, `fresh_exec_wc_strict`;
- not refilled from the 330 other eligible pairs. A refill would need its own pre-registered selection and execution
  run.

Kept per repository:

| repository | v1 pairs | v2 pairs |
|---|---|---|
| FasterXML/jackson-core | 1 | 0 |
| apache/commons-beanutils | 1 | 1 |
| apache/commons-cli | 2 | 1 |
| apache/commons-codec | 7 | 5 |
| apache/commons-collections | 7 | 2 |
| apache/commons-csv | 1 | 0 |
| apache/commons-io | 7 | 2 |
| apache/commons-lang | 7 | 2 |
| apache/commons-text | 3 | 0 |
| apache/commons-validator | 4 | 3 |
| jhy/jsoup | 7 | 4 |
| networknt/json-schema-validator | 3 | 1 |

**Limits of the check:**
- one JDK (21) for every project; Java 8 projects are tested on 21, which is in their CI matrices;
- class-path build (no `module-info`), classes compiled on demand (attempt 1), no Maven plugins or resource filtering;
- flakiness was checked by two runs only;
- a kept pair proves that the record discriminates CC from WC on this JDK. It does not prove that the fix is
  complete, or that the label "correct" for WC+CA is what a reader of the PV3 prompt would infer.

## 10. FRESH-REV: refill → fresh-probe-v3, matched same-pipeline control → fresh-control-v1 (2026-11-14; 已实施 + 已验证)

Answers the review (1 critical / 3 high / 3 medium / 1 low). **Rules first:**
amendments 2–7 of `docs/fresh_exec_rules.md` were committed (`56bca5a`) before the clones were deepened and before any
pair outside v1 was built or run; amendment 8 (unit order) was committed (`96dbf40`) before any freeze. No model output
exists, so no change depends on one. Every count below is generated (`runs/2026-11-14/fresh_probe_v3/`,
`runs/2026-11-14/fresh_control_v1/`, `runs/2026-11-14/fresh_rev/`).

*Test record and fixed method first committed on the default branch after 2026-06-30; class context, and in 43 of the
52 paired pairs the pre-fix method, are older; cutoff documented to the month only.*

### 10.1 Network step, environment, class paths

- **Deepen** (the only network step; `runs/2026-11-14/fresh_rev/deepen_log.tsv`): one `git fetch --deepen=<n>
  --no-tags origin` per repository on the existing bare clones of the 12 repositories with eligible fresh pairs, all
  exit 0; HEAD unchanged in every clone (checked per fetch); the bare clones have no fetch refspec, so no ref moved.
  Afterwards `mine` and `build` of v1 reproduce `candidates.tsv`, `eligible_pairs.tsv` and the v1 item file
  byte-for-byte.
- **Same container and rules as §9**: image `maven:3.9-eclipse-temurin-21` by digest, `--network none`, read-only root,
  all capabilities dropped, uid 501, two build attempts, K1–K5. The harness (`scripts/fresh_exec.py`) now reads any
  candidate item file (`--items`) and writes to `--out`; no build, outcome or keep rule changed. No container was left
  behind.
- **Sources**: the fix-commit trees of 67 fresh and 33 control commits exported with git object commands only
  (53,226 files; 2 blobs over 2 MB absent from the partial clone, as in §9).
- **Class paths without Maven Central** (amendment 6; `runs/2026-11-14/fresh_rev/exec/routes.tsv`, `routes_poms.tsv`):
  of 101 commits (56 distinct poms), 57 commits use a pom resolved by FRESH-PROBE-EXEC (`cached`, 27 poms), 10 resolve
  `offline` from the existing cache in a network-less container (5 poms), 34 take the `nearest` resolved pom of the
  same repository (24 poms whose dependency versions are not in the cache, typically an older JUnit 5.13 or a newer
  test library). Executed pairs by route: fresh 130 cached / 14 offline / 1 nearest; control 60 nearest (no control
  pom resolves offline). CC-valid on each route: cached 124 of 130, offline 13 of 14, nearest 60 of 61.
- **Harness development** (`dev3`, not used for any verdict): 5 pairs outside E and E_c (amendment 6), covering the
  three routes.

### 10.2 fresh-probe-v3 (amendments 3, 4)

- **Pool and candidates**: 565 frozen candidates, 127 excluded by the stem-matching F5, 367 eligible pairs, **145 test
  methods → 145 executed pairs** (47 v1 pairs + 98 new), from 67 commits.
- **Runs** `r3`, `r4` (all 145 pairs): the 47 v1 pairs give the same CC-validity and type as `r1` + `r2` (0
  disagreements); for them the `r1` + `r2` verdicts stand (amendment 4).

| decision (145 executed) | pairs |
|---|---|
| `paired` (K1–K5: record passes on CC, its assertion fails on WC, same in both runs) | 63 |
| `cc_only`, WC builds but the assertion holds on WC (`fresh_k4` = fail) | 62 |
| `cc_only`, WC does not build (`wc_not_built`) | 13 |
| not CC-valid: K3 (record fails on CC) / K2 (CC does not build) / K1 (record method declared twice) | 5 / 1 / 1 |

- **Caps** (≤ 3 per commit in seeded rank order; one per test method by construction; no per-repository cap): 138
  CC-valid → **CC+CA set of 103 pairs** (35 dropped by the commit cap) → **paired set of 52 pairs** (34 single-method,
  18 mixed-class); `fresh_k4` in the CC+CA set: pass 52, fail 44, wc_not_built 7.
- **155 items** (103 CC+CA + 52 WC+CA) from 64 commits in 12 repositories, author dates 2026-07-02 → 2026-11-12;
  `ids_sha256` `f95ba8a3…`, `file_sha256` `7b50589b…` (`make fresh-rev-verify` exit 0).
- **v2 → v3** (`v2_to_v3_diff.tsv`): 20 of v2's 21 pairs stay in the paired set with the same ids and content hashes;
  `fresh-044` is removed by amendment 3; added: 26 v1 pairs whose record passes on CC (CC+CA set only) and 57 new pairs
  (32 of them paired). New pairs are numbered `fresh-050` … in unit order.
- **Clusters**: CC+CA set 12 repositories, largest commons-lang 42 of 103 (40.8%), 74 distinct (class, MUT) units;
  paired set 9 repositories, commons-lang 21 of 52 (40.4%), 39 distinct (class, MUT) units. Repository-capped
  sensitivity subset (first 8 per repository): 55 CC+CA / 23 paired pairs.

| repository | CC+CA set | paired | matched units (paired) |
|---|---|---|---|
| FasterXML/jackson-core | 1 | 0 | 0 |
| apache/commons-beanutils | 1 | 1 | 0 |
| apache/commons-cli | 2 | 1 | 2 (1) |
| apache/commons-codec | 10 | 7 | 2 (1) |
| apache/commons-collections | 12 | 5 | 0 |
| apache/commons-csv | 1 | 0 | 0 |
| apache/commons-io | 15 | 8 | 6 (2) |
| apache/commons-lang | 42 | 21 | 23 (12) |
| apache/commons-text | 3 | 0 | 1 (0) |
| apache/commons-validator | 4 | 3 | 0 |
| jhy/jsoup | 9 | 5 | 5 (2) |
| networknt/json-schema-validator | 3 | 1 | 2 (0) |
| **total** | **103** | **52** | **41 (18)** |

*Test record and fixed method first committed on the default branch after 2026-06-30; class context, and in 43 of the
52 paired pairs the pre-fix method, are older; cutoff documented to the month only.*

New per-item fields: `fresh_set` (`paired` / `cc_only`), `fresh_k4`, `fresh_unit`, `fresh_repo_capped`,
`fresh_exec_runs`, `fresh_exec_cp_route`, `fresh_wc_mut_in_cutoff_snapshot`, `fresh_july_2026`,
`fresh_names_pr_or_issue`, `fresh_item_freshness` (per item: the CC+CA item's record and fixed method were first
committed after 2026-06-30; the WC+CA item says whether the pre-fix method text was already in the pre-cutoff
snapshot), `fresh_static_*`.

### 10.3 fresh-control-v1: the matched same-pipeline pre-cutoff control (amendments 5, 8)

- **Window** 2025-07-01 … 2026-05-31 (author and committer date, UTC; June 2026 excluded), same 12 repositories, same
  mining, `build_pairs` rules (snapshot of F2 / F4 at 2025-07-01), F5 stems, caps and K1–K5; own seed.
- **Pool**: 401 candidates, 113 excluded by F5, **175 eligible pairs in only 7 repositories** (none in jackson-core,
  commons-beanutils, -collections, -csv, -validator), **60 test methods → 60 executed pairs** from 33 commits, author
  dates 2025-07-10 → 2026-05-29. The fresh months had many more test-carrying fix commits in these repositories.
- **Runs** `c1`, `c2` (all 60, one wave): paired 19, cc_only 40 (21 with the assertion holding on WC, 19 whose WC does
  not build), 1 not CC-valid (K3). After the commit cap, 45 pairs in the control's capped order.
- **Clean re-run `c3`** (FRESH-AMEND, round-2 minor 5): `c1` and `c2` ran with `harness_dirty: true`; `c3` ran all 60
  control pairs on a clean harness (`harness_commit` `28b4698`, `harness_dirty` false; same image digest, container
  rules and class-path routes; container names `oracle-fa-*` via a docker shim outside the repository that also adds
  `--pull=never`). Its verdicts equal `c1` and `c2` on every `pairs.tsv` column for all 60 pairs
  (`tests/test_fresh_amend.py::test_clean_control_rerun_c3_matches_c1_c2`). Nothing was re-selected.
- **Matching** (same repository, same type, same position): **41 matched units** (18 paired, of which 12
  single-method; 23 `cc_only`) in 7 repositories; 4 capped control pairs are not needed (their quota is met). **62 of
  the 103 fresh units have no control unit**: 19 in the 5 repositories without a control pool, 43 from shortfalls in
  the other 7 (`shortfall` in the control meta). They stay in the fresh sets (standalone description) but not in the
  fresh-vs-control statement.
- 59 items (41 CC+CA + 18 WC+CA), `ids_sha256` `394dc153…`, `file_sha256` `c69766f6…`; `fresh_matched_to` names the
  fresh pair; `runs/2026-11-14/fresh_rev/units.tsv` lists every unit.
- **Unit file** `runs/2026-11-14/fresh_rev/probe_batch_items.jsonl`: 214 items, 103 units, the 41 matched units first
  (amendment 8); `file_sha256` `232b98a1…`. `verify` checks that it is exactly v3 + control.

### 10.4 The familiar code is the wrong code (finding 4)

- Fresh paired set: the WC (pre-fix) MUT text is in the pre-cutoff snapshot of the class in **43 of 52** pairs
  (v2: 17 of 21, as the review found); in the other 9 the pre-fix method text is not in that snapshot (first
  committed after the cutoff, or changed since).
- Control paired units: the WC MUT text is in the 2025-07-01 snapshot in 10 of 18; in the control both versions are
  pre-cutoff, and the pre-fix version is the older one, as on the fresh side.
- Hence §1 and §7: the fresh paired Δ is not comparable with the layer-A Δ; it is read only against the control.

### 10.5 Expected precision (finding 2; normal approximation, before clustering, not a simulation)

95% half-widths in points (`half_widths` in the metas): one acceptance rate near 0.7; a paired Δ with rates 0.7 / 0.5
and no within-pair covariance (upper end); a difference of two such quantities between equally sized strata.

| analysis | n | rate | paired Δ | rate difference | Δ difference |
|---|---|---|---|---|---|
| fresh CC+CA set | 103 | 8.9 | 13.1 | 12.5 | 18.5 |
| fresh paired set | 52 | 12.5 | 18.4 | 17.6 | 26.1 |
| fresh paired, single-method | 34 | 15.4 | 22.8 | 21.8 | 32.2 |
| matched units (CC+CA) | 41 | 14.0 | 20.8 | 19.8 | 29.4 |
| matched paired units | 18 | 21.2 | 31.3 | 29.9 | 44.3 |

Clustering on 7–12 repositories, with commons-lang holding 40–67% of a set, widens these. So the fresh-vs-control
statements will almost certainly be "inconclusive" unless the difference is very large; there is no "small" class
(§7). **FRESH-AMEND** (§10.10): with the exact sign-flip gate at the real cluster sizes, a true CC+CA difference of
−10 / −20 / −30 points gives a correct-sign p ≤ 0.05 in 2.5% / 7.7% / 18.0% of simulated data sets (PVs fully
correlated) or 8.9% / 29.5% / 55.0% (PVs independent). The fresh pool cannot reach the protocol's 110-pair level
whatever is done (all 145 test methods were executed).

### 10.6 Static extraction flags in every stratum (finding 6; `runs/2026-11-14/fresh_rev/static_flags/`)

`oracle_cls/fresh_rev.static_flags`: the MUT's name declared more than once in the class (overloaded); the argument
count of the last call of that name in prefix + assertion vs the shown method's parameter count (varargs allowed);
bracket balance of the prefix (Q1). The mismatch counts are **approximate in both directions** (wording aligned with
`REPORT.md` §2.7 on 2026-11-14, FRESH-AMEND; no number changed): overloads with the same parameter count cannot be
told apart statically, so such mismatches are missed, and a same-named method of another class can be flagged.

| stratum | records | overloaded | arity mismatch (overloaded / other overload fits / single declaration) | name not called | prefix unbalanced |
|---|---|---|---|---|---|
| package GitBug-Java records (distinct) | 1,600 | 683 | 108 (66 / 30 / 42) | 4 | 23 |
| `gitbug100` (expand-haiku sub-run) | 100 | 65 | 5 (4 / 0 / 1) | 2 | 1 |
| fresh-probe-v2 | 42 | 6 | 2 (2 / 2 / 0) | 0 | 0 |
| fresh-probe-v3 | 155 | 24 | 15 (6 / 4 / 9) | 0 | 0 |
| fresh-control-v1 | 59 | 8 | 3 (3 / 3 / 0) | 0 | 0 |
| layer A, main stage (all 4 roles) | 1,200 | 385 | 165 (163 / 152 / 2) | 174 | 0 |
| layer A, ext1000 | 1,400 | 478 | 257 (253 / 249 / 4) | 5 | 0 |

- The package's GitBug-Java counts agree with the review's (66 / 30 / 42 / 4 / 23; overloaded 683 here vs 679 there,
  a difference in member parsing). They are reported as a layer-1 finding in neutral terms (`REPORT.md` §2.7).
- **Layer A is not comparable on this flag**: the package does not document how its layer-A MUT was chosen (the
  mutated method, with EvoSuite tests), so "not called" or an arity mismatch there is a property of the record, not
  evidence of an extraction error.
- On the fresh and control sides, K3 (and for the paired set K4) holds for every item, so a flagged item still runs
  as shown; the flag only marks that the shown method may not be the one called.
- **GitBug-Java cluster key** (finding 5): `runs/2026-11-14/fresh_rev/gitbug100_cluster_keys.tsv` maps each of the 100
  items to its project via the package's `gitbug_classes/`: 9 projects (jsoup 79), 15 test classes. The frozen
  `gitbug100_items.jsonl` is unchanged.

### 10.7 Freshness provenance (finding 7)

- July 2026 pairs (`fresh_july_2026`; the margin sensitivity reading drops them): 14 of the 103 CC+CA-set pairs, 5 of
  the 52 paired.
- 17 v3 commits name no pull request or issue in their message (`no_pr_or_issue_named` in the v3 meta); for them
  nothing but the commit date supports freshness ("unchecked"). Pull-request / issue creation dates
  (`fresh_public_since`) were **not fetched**: this task allowed no network step except the git deepen.
- The claim holds for the Claude 5.x tiers only (§1).

### 10.8 Review findings: what changed

| finding | status | where |
|---|---|---|
| 1 Critical: no comparable pre-cutoff stratum | fixed, partly matched: same-pipeline control built and execution-checked; 41 of 103 fresh units matched (18 paired) in 7 repositories | amendment 5, §10.3, §7 |
| 2 High: 21 pairs cannot support the readings | fixed within the pool: all 145 test methods executed; CC+CA set 103, paired 52; per-repository cap relaxed (justified, capped subset kept); half-widths stated; no "small" class | amendment 4, §10.2, §10.5, §7 |
| 3 High: keep rule biases CC+CA | fixed: CC+CA set (all CC-valid pairs, `fresh_k4` flag) and paired set; single-method primary; CC+CA items of `cc_only` pairs sent in the same batches | amendment 4, §7 |
| 4 High: familiar code is the wrong code | fixed: per-item flag, 43 of 52 (v2 17 of 21), "not comparable" rule | §1, §10.4, §7, `REPORT.md` §4 |
| 5 Medium: comparator for one tier only | fixed: control in every tier's batch; Haiku full, Opus shrinks first; GitBug cluster key | §6, §10.6 |
| 6 Medium: package-record weaknesses | fixed: static flags in every stratum, with / without flagged items; layer-1 finding; Q1 / K3 / K4 asymmetry stated | L5, §10.6, `REPORT.md` §2.7 |
| 7 Medium: freshness wording | partly: fixed sentence, July flag, unchecked commits listed, per-item freshness text; PR / issue creation dates not fetched (no network) | §1, §10.7 |
| 8 Low: F5 regex, undocumented fix | fixed: stem regex (`fresh-044` removed), amendment 2, development only on non-selectable pairs | amendments 2, 3, 6 |

### 10.9 Limits

- One JDK (21), two runs, one machine (as §9).
- The control's class paths all come from the nearest resolved pom of the same repository (later dependency
  versions); 59 of its 60 pairs are CC-valid on that route. A pair that fails only because of the route would count as
  K2 / K3 like any other; per-route kept rates are in the metas.
- The control commits are dated 2025-07 … 2026-05, the fresh ones 2026-07 … 2026-11; the control is smaller; matching is by repository and pair type only, not by
  single-method vs mixed-class (12 of the 18 matched paired control units are single-method; fresh side 8, both 6:
  the paired primary subset, §7).
- **WC not built** (round-2 minor 4): `wc_not_built` is 19 of the 59 CC-valid control pairs (32%) against 13 of the 138
  CC-valid fresh pairs (9%); the control cases are real signature changes (the CC variant builds on the same class
  path). So 11 of the 23 matched `cc_only` units pair different `fresh_k4` values (9 fresh `fail` with control
  `wc_not_built`, 2 the reverse); the 30 `fresh_k4`-concordant units are a named sensitivity subset (§7).
- Nothing here says how a model will do; the probe stays descriptive (contemporary model).

### 10.10 FRESH-AMEND: round-2 review findings and what changed (2026-11-14; amendment 9)

The round-2 review (0 blocker, 3 major, 4 minor) found the design itself
reproducible and the rules committed before the steps they govern; what was open was the analysis. Amendment 9 of
`docs/fresh_exec_rules.md` was committed before any fresh or control model output existed, in one commit together with
`scripts/analyse_fresh.py`; `analyse_fresh.py` checks per run that both are older than the run's first batch id.

| finding | change | where |
|---|---|---|
| 1 Major: percentile cluster bootstrap invalid at 3–7 clusters | CC+CA gated by the exact cluster-level sign-flip test (floor 2/128 at 7 clusters); paired comparison descriptive only (≤ 5 clusters, floor 2/32); exactly six primary statements; sensitivity subsets never upgrade one; size checked at the real cluster sizes (null rejection 0.9–3.0% against 10.8–15.2% for the withdrawn bootstrap) | amendment 9, §7, `oracle_cls/stats.py`, `tests/test_fresh_amend.py` |
| 2 Major: primary comparison not unique, no code | one primary subset (paired: fresh and control single-method, 6 units), one estimator (repository-weighted, PVs pooled per pair, acc_all with acc_valid agreeing, no resampling), cluster key `fresh_gh_repo`; `scripts/analyse_fresh.py` with a mock-output test | amendment 9, §7 |
| 3 Major: Opus money on 13 units | floor rule: fresh-opus (and fresh-sonnet) run all 41 matched units or nothing; under the $5 cap Opus is not run | amendment 9, §6, `oracle_cls/batches.py` |
| 4 Minor: `fresh_k4` unaligned | 30 concordant units as a named sensitivity subset; 32% vs 9% `wc_not_built` | amendment 9, §7, §10.9 |
| 5 Minor: control verdicts only from dirty-harness runs | clean re-run `c3`, identical to `c1` / `c2` | §10.3 |
| 6 Minor: no decode-gate / ordering condition | `requires` (own tier's pilot; Sonnet: Haiku and Opus pilots) + `requires_h2`; later tiers depend on the budget limit only | amendment 9, §6 |
| 7 Minor (carried): public-since dates | still not fetched (no network step); listed under every fresh table | §1, §10.7 |

Also in amendment 9 (wording only, no number changed): §10.6 and L5 now use `REPORT.md` §2.7's wording after the
FR2-REPORT12 review: the static mismatch counts are approximate in both directions, and we did not execute the
package's records.
