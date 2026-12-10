# FRESH-PROBE-EXEC — rules of the execution check (pre-registered)

Status: **计划**, written and committed **before** any of the 50 pairs was built or run (2026-11-14). Changes after
the run are only allowed as dated amendments at the end of this file, never as edits above it.

Scope: the 50 pairs of `fresh-probe-v1` (`runs/2026-11-14/fresh_probe/fresh_probe_items.jsonl`, file sha256
`8143184c2b82…`). No model calls. The cloned repositories are untrusted data: they are only read with git object
commands on the host (no checkout, no hooks, no filters, no lazy fetch) and built / run only inside containers.

## 1. Environment

- **Image**: `maven:3.9-eclipse-temurin-21`, pinned by digest
  `sha256:99e61abcff91a9b1333463bd8451fb18495d6eba9250ac66a338b518f8278320` (arm64; Temurin JDK 21.0.12.1, Maven 3.9.16).
  JDK 21 because two projects need Java 17 (jackson-core 3, json-schema-validator); one JDK for all pairs.
- **Build / test containers** (`oracle-fresh-<pair>-<run>`): `--rm`, `--network none` (loopback only), read-only root
  file system, `--cap-drop ALL`, `no-new-privileges`, non-root user, pids / memory / CPU limits. Mounts: the exported
  source tree (read-only), the resolved dependency cache (read-only), our runner (read-only), the per-pair job directory
  (read-write, inputs and outputs only). The project is copied to a tmpfs inside the container and built there.
- **Sources**: the fix commit's `pom.xml`, `src/main/**` and `src/test/**`, exported from the local bare clones with
  `git ls-tree` / `git cat-file` (blobs missing from the partial clone are skipped and logged).
- **Dependencies**: resolved in a separate container that mounts **no repository code**, from a sanitised copy of each
  distinct `pom.xml` that keeps only `parent`, `properties`, `dependencyManagement`, `dependencies` and, per profile,
  `id` / `activation` / `properties` / `dependencies` / `dependencyManagement` (no `build`, plugins, extensions or
  repositories; the project's own artifact and SNAPSHOT dependencies dropped; a SNAPSHOT parent is replaced by the newest
  release of the same parent below it). Maven Central only, strict checksums, `maven-dependency-plugin` 3.8.1
  `build-classpath` with scope test, plus `junit-platform-launcher` at the resolved platform version.
- **Runner**: our own `scripts/fresh_exec/FreshRunner.java` drives the JUnit Platform Launcher on the selected
  method(s) and writes one line per test invocation (status, throwable class, stack frames of the test class).
- **JVM**: `-Xmx1g -Duser.language=en -Duser.country=US -Duser.timezone=UTC -Djava.io.tmpdir=/tmp`, plus the
  project's own `surefire.argLine` / `argLine` pom property if it holds only `-D` / `-X` options. Timeout 180 s per
  variant run.

## 2. What is built and run

Per pair, four variants: code ∈ {**CC** = the fix commit's tree; **WC** = the same tree with only the MUT replaced by
the pre-fix MUT, exactly as in the item} × test ∈ {**REC** = the item's record test; **ORIG** = the developer's
unmodified test method (diagnostic only, never used by the keep rule)}.

- **REC**: the record's method in the fix commit's test file is replaced in place (from its first non-annotation
  declaration line to its closing brace) by `tp` without its `"\n\n}"` suffix + `assertion` + `"\n}"`, i.e. the text
  the model is shown. Annotations above the method stay.
- **Methods run**: the record's method; if it is a helper (no JUnit test annotation), the JUnit test methods of the same
  class that call it. Parameterized tests: every invocation.
- **Construction checks** (before any build): the CUT and test file exist at the fix commit; `normalise_cut(CC source)`
  equals the item's CC `cut`; `normalise_cut(WC source)` equals the item's WC `cut`; the record method is found exactly
  once.

## 3. Build attempts (at most two per pair)

1. `javac` (JDK 21, `-proc:none`, the project's source encoding) of the test file with
   `-sourcepath src/main/java:src/test/java` (classes compiled on demand; `module-info.java` removed from the copy, so
   the build is on the class path as surefire's classpath mode), class path = the resolved test-scope dependencies.
2. Only if attempt 1 failed to compile any variant of the pair: all of `src/main/java` compiled first (plus sources
   generated from `src/main/java-templates` by substituting the `@package@`-style tokens, if the project has them), then
   the test file on demand; the WC source also gets the parent file's import lines that the fix commit's file lacks.

A variant **builds** if `javac` exits 0 and the runner finds the method(s).

## 4. Outcomes

Per test invocation, from the runner output (assertion line = the line of the record's assertion statement in the REC
file; "record frame" = the innermost stack frame in the record's method or one of its lambdas):

| outcome | meaning |
|---|---|
| `pass` | invocation successful |
| `assert_fail` | an `AssertionError` (or subclass) whose record frame is on the assertion line |
| `error_at_assertion` | another throwable whose record frame is on the assertion line (the statement's own evaluation throws) |
| `fail_before_assertion` | any throwable whose record frame is on an earlier line (the prefix fails first) |
| `setup_error` | a throwable with no record frame (lifecycle method, argument source, class initialisation) |
| `aborted` | assumption failed |
| `timeout` | killed after 180 s |

Per variant: **CC passes** = at least one invocation passes and no invocation has any other outcome than `pass` or
`aborted`. **WC assertion fails** = at least one invocation is `assert_fail` or `error_at_assertion`.

## 5. Keep rule for `fresh-probe-v2`

A pair is kept if and only if all hold; otherwise it is excluded with the first failing rule as its reason:

- **K1** construction checks pass;
- **K2** CC-REC and WC-REC build within the two attempts;
- **K3** CC-REC passes;
- **K4** the WC-REC assertion fails (`assert_fail` or `error_at_assertion`);
- **K5** a second, independent run of the whole check gives the same K2–K4 verdicts (flakiness).

Also reported, not used for keeping: the strict count (K4 with `assert_fail` only), the ORIG results (does the
developer's own test fail before and pass after), and every count separately for the 24 mixed-class pairs
(`fresh_methods_changed_in_class` > 1).

An excluded pair is removed whole (both items). `fresh-probe-v2` keeps the v1 order, item ids, pair ids and content
(the per-item content hashes stay the same); it is not refilled from the other eligible pairs.

## Amendments (dated; after the rules above were committed)

1. 2026-11-14, during harness development (dev run `dev1`, 3 pairs; before the reported runs): jackson-core 3 keeps
   its replacer template as `src/main/java/<package>/PackageVersion.java.in`, not under `src/main/java-templates`.
   Attempt 2 therefore also renders `*.java.in` files under `src/main/java` (same tokens). Build rule otherwise
   unchanged; no keep rule changed.

2. 2026-11-14, FRESH-REV (recorded after the fact; review finding 8). After the
   development run `dev2` (6 pairs: `fresh-000`, `-007`, `-010`, `-011`, `-015`, `-044`; started 21:27:56Z, harness not
   committed) and before the reported runs, the test-method detection was changed: `oracle_cls/fresh_exec.annotations`
   now collects annotation names written before a member by scanning back from the body's opening brace over balanced
   parentheses, so annotations with multi-line arguments (for example `@CsvSource({ … })` over several lines) are seen
   and `@ParameterizedTest` methods are recognised as JUnit tests. The change is part of commit `da07f2d` (21:29:19Z);
   `r1` and `r2` ran on `da07f2d` (`r1` `harness_dirty` false). The pre-change version is not in the git history. No
   build, outcome or keep rule changed. `dev1` / `dev2` used pairs of the frozen set; from FRESH-REV on, harness
   development uses only eligible pairs that no selection can pick (amendment 6).

3. 2026-11-14, FRESH-REV, **F5 subject rule matches word stems** (finding 8). `docs/fresh_probe.md` §1 lists word
   families; the frozen regex matched only the exact words (`optimi[sz]e` missed "optimizations"). From v3 and for the
   control stratum the rule is (case-insensitive, word start and end anchored):
   `backport\w*|cherry[- ]?pick\w*|revert\w*|merge[sd]?|refactor\w*|optimi[sz]\w*|performance|perf|javadoc\w*|typos?|`
   `clean ?ups?|checkstyle|sonar\w*|format(s|ted|ting)?|renam(e|es|ed|ing)|deprecat\w*`.
   Measured before any new run, on the 565 frozen fresh candidates: 127 excluded instead of 121; the 6 new exclusions
   are 4 candidate rows of jsoup `82aa791756e9` "HTML TreeBuilder optimizations (#2646)", commons-lang `13e38e1fb3b3`
   "Internal refactoring." and commons-compress `7bb0298ce47b` "Package-private class renames …". Of the 380 eligible
   pairs, the 13 of jsoup `82aa791756e9` leave the pool (367 remain), among them v1's `fresh-010`, `fresh-044`,
   `fresh-049`; **`fresh-044` (in v2) is removed in v3** and listed in the v2→v3 diff with this amendment as reason.

4. 2026-11-14, FRESH-REV, **refill and two analysis sets → fresh-probe-v3** (findings 2 and 3). Written before any
   pair outside v1 was built or run. No model output exists.
   - **Candidate set E** (what is executed): the eligible pool after amendment 3 (367 pairs), one pair per test method
     = the method's best-ranked pair (v1 seeded rank). 145 test methods, so 145 pairs: the 47 v1 pairs that stay in the
     pool (each is the best-ranked pair of its test method; checked) and 98 new ones. Same build, outcome and keep rules
     as above (§1–§5) and the same image; harness generalised to read a candidate item file (no rule change).
   - **Runs**: two complete runs `r3`, `r4` of all 145 pairs. The 47 v1 pairs keep their `r1`/`r2` verdicts (the basis
     of v2); their `r3`/`r4` verdicts are a regression check, reported, and any disagreement is listed.
   - **CC-valid** (validity of the CC+CA item alone): K1, CC-REC builds within the two attempts (in the attempt used:
     the first in which both REC variants build, else the last attempt run), K3, and the same CC verdict in both runs.
     **Type** of a CC-valid pair: `paired` if it also passes K2 (WC-REC builds), K4 and K5 (= the v2 keep rule);
     otherwise `cc_only`, with `fresh_k4` = `fail` (WC builds, assertion holds on WC), `wc_not_built`, or `flaky` (the
     WC verdict differs between the runs).
   - **Caps (stated):** one pair per test method (by construction of E), **≤ 3 pairs per commit**, applied to the
     CC-valid pairs in seeded rank order within each repository; **no per-repository cap** (D-F5's cap of 8 is
     relaxed). Reason: the per-repository cap spread a 50-pair probe over repositories; with a cap of 8 the paired set
     would stay near the reviewer's ~30-pair ceiling, which cannot resolve differences of the size the protocol cares
     about. Repository concentration is handled in the reading instead: clusters are repositories (amendment 7), the
     number of clusters and the largest cluster's share are reported, the control is matched per repository
     (amendment 5), and a **repository-capped sensitivity subset** (the first 8 pairs per repository in that order) is
     reported beside the main reading.
   - **CC+CA set** = the CC-valid pairs that survive the caps (their CC+CA items, flagged `fresh_k4`). **Paired set
     (v3)** = the `paired` pairs of the CC+CA set (both items). v2 minus `fresh-044` must be contained in v3; the
     freeze checks it.
   - **Order** (= the paid unit, "first k units"): round-robin over repositories in name order, each repository's
     CC+CA-set pairs in seeded rank order. v2 pairs keep their ids; new pairs get ids `fresh-050` … in that order.
   - Frozen as `runs/2026-11-14/fresh_probe_v3/` with a v2→v3 diff (every v2 pair, every added pair, reason).

5. 2026-11-14, FRESH-REV, **same-pipeline pre-cutoff control stratum → fresh-control-v1** (finding 1). Written before
   the clones were deepened or any control commit was mined.
   - **Repositories**: the 12 with eligible fresh pairs (jackson-core, commons-beanutils, -cli, -codec, -collections,
     -csv, -io, -lang, -text, -validator, jsoup, json-schema-validator).
   - **Network step (the only one)**: one or more logged `git fetch --deepen=<n>` per repository on the existing bare
     clones, until the shallow boundary is older than 2025-07-01; no refs are updated (the bare clones have no fetch
     refspec; only `FETCH_HEAD`); HEAD must be unchanged afterwards (checked). No Maven Central, no API, no account.
   - **Window**: fix commits with author **and** committer date in **2025-07-01 … 2026-05-31** (UTC date part; June
     2026, the cutoff month, excluded). The same mining rule (`src/main/java/**/X.java` modified, `src/test/java/**/
     XTest.java` added or modified, non-merge, one parent) and the same `build_pairs` rules as the fresh side
     (F3, MUT changed, package filters, Q1, `cut` ≤ 46,440 characters, amendment 3's F5) with the snapshot of F2 / F4
     taken at the window start (last commit before 2025-07-01) instead of the cutoff. Seeded rank
     `sha256("fresh-control-2026-11-14|repo|commit|test class|tp|assertion")`.
   - **Candidate set E_c**: one pair per test method (best-ranked), same as amendment 4. Same K1–K5, CC-valid and type
     definitions, same caps (≤ 3 per commit in rank order, no per-repository cap), two runs per pair.
   - **Matching** (what makes it a matched control): for each repository r and type t ∈ {`paired`, `cc_only`}, the
     control takes the first n(r, t) control pairs of type t in its own capped rank order, where n(r, t) is the
     fresh CC+CA set's count. Each fresh unit is paired with the control unit of the same repository, type and
     position. A shortfall (fewer control pairs of a type than needed) leaves those fresh units unmatched; they stay in
     the fresh sets but not in the fresh-vs-control comparison, and the shortfall is reported.
   - **Waves** (execution only): control candidates are executed in seeded rank order per repository, in waves, until
     every n(r, t) is met or the repository's E_c is exhausted. The selection uses only candidates whose every
     better-ranked candidate of the same repository has been executed in both runs, so it equals "execute all, then
     take the first n(r, t)".
   - If a matched control cannot be built at all (no deepen possible, or no control unit in any repository), the probe
     is reported standalone with no fresh-vs-old difference and the paid plan says so.
   - Frozen as `runs/2026-11-14/fresh_control_v1/`; per item `fresh_stratum` = `pre-cutoff control (same pipeline)`.

6. 2026-11-14, FRESH-REV, **dependency class path for commits not resolved before** (written before any new commit was
   built). FRESH-PROBE-EXEC resolved 27 poms from Maven Central; this task allows no network step except amendment 5's
   deepen. Per pair, in this order, recorded as `fresh_exec_cp_route`:
   1. `cached`: the pom blob was resolved by FRESH-PROBE-EXEC (its `cp_full.txt` exists);
   2. `offline`: the sanitised pom resolves with `mvn -o` (offline) in a `--network none` container from the existing
      cache only (read-only cache as a tail repository, a tmpfs head), plus the cached `junit-platform-launcher` of the
      resolved platform version;
   3. `nearest`: else the class path (with launcher), source encoding and JVM options of the `cached`/`offline`-resolved
      pom of the same repository whose commit date is closest to the pair's commit (ties: the later one).
   The K rules are unchanged: a pair that does not build on its route fails K2 like any other. Kept rates are reported
   per route and per stratum. **Harness development** (any run not used for verdicts, `dev3` …) uses only eligible
   pairs outside E and E_c (pairs that are not the best-ranked pair of their test method), so no selectable pair is
   used to tune the harness.

7. 2026-11-14, FRESH-REV, **reading rules for the probe** (findings 1–7; replaces `docs/fresh_probe.md` §7's plan;
   written before any model run).
   - The only fresh-vs-old statement is **fresh vs the matched same-pipeline control**, per model, on matched units:
     (a) CC+CA acceptance, fresh − control, on the CC+CA set, with `fresh_k4` as a stratifier; (b) paired Δ
     (CC+CA − WC+CA acceptance), fresh Δ − control Δ, on the paired set, **single-method pairs primary**; mixed-class
     pairs are listed per pair, not summarised.
   - 95% percentile cluster bootstrap over **repositories** (a repository's fresh and control units resampled
     together); reported with the number of clusters, the largest cluster's share and the number of distinct
     (class, MUT) units. Per-pair and per-repository tables always.
   - Every statement is "inconclusive" unless its 95% interval excludes zero; there is no "small" / "no difference of
     3 points or more" class for the probe. Direction only as "fresh lower / higher than the control, for this
     contemporary model"; descriptive, never attributed to contamination alone, never compared with the paper.
   - The fresh paired Δ is **not comparable with the layer-A Δ** in size or sign: in the fresh pairs the correct code
     is new and the wrong code is usually the long-published pre-fix method (`fresh_wc_mut_in_cutoff_snapshot`), in
     layer A the correct code is published and the wrong code a μBERT mutant. The GitBug-Java and layer-A strata are
     not old-side comparators of the probe; they are described on their own (GitBug-Java with a cluster key per
     project, not the single `gitbug_java` value).
   - Sensitivity subsets, reported beside the main reading: repository-capped (amendment 4); fresh units from commits
     dated 2026-08-01 or later (July 2026 pairs flagged) with their matched control units; items without static
     extraction flags (`mut_arity_matches_call` true and `prefix_balanced` true, computed for every stratum, package
     strata included); strict K4 (`AssertionError` only).
   - Q1, K3 and K4 are applied to the probe's strata only (fresh and control), never to the package's strata.
   - One fixed freshness sentence under every fresh table (wording in `docs/fresh_probe.md` §1).

8. 2026-11-14, FRESH-REV, **paid unit order** (finding 5; written after the control pool was mined, before `r3`/`r4`
   and `c1`/`c2` finished and before any freeze; no model output exists). The control pool turned out small: 175
   eligible pairs, 60 test methods, in 7 of the 12 repositories (none in jackson-core, commons-beanutils,
   -collections, -csv, -validator; `runs/2026-11-14/fresh_rev/pools_meta.json`). So many fresh units will have no
   control unit, and only matched units enter the fresh-vs-control statement. The paid unit file therefore lists
   **matched units first** (in v3 unit order), then the unmatched fresh units (in v3 unit order); "first k units" of
   a shrunk batch spends on matched units first. The control window is not widened: it was pre-registered, and a
   wider window would add older code (a larger age gap to the fresh side). Since the control pool has only 60
   candidates, all of E_c is executed in one wave (`c1`, `c2`), which amendment 5's wave rule allows.


9. 2026-11-14, FRESH-AMEND, **reading rules, analysis code and batch conditions after the round-2 review**
   (findings 1–6; finding 7 stays carried). Written and committed **before any
   fresh or control model output exists**: no fresh batch has been submitted (checked 2026-11-14 05:19 UTC: no
   `runs/*/paid/` directory in the repository or any of its worktrees, no workspace ledger and no
   `ops/budget_approvals/`). It replaces
   amendment 7 where the two differ; the rest of amendment 7 stands (fresh vs matched control only, wording, "not
   comparable with the layer-A Δ", Q1 / K3 / K4 on the probe's strata only, the fixed freshness sentence). The order is
   checkable from git commit times: the commit that adds this paragraph and the first commit of
   `scripts/analyse_fresh.py` must be older than the first batch id of a fresh run (`batch_ids.jsonl`); the script
   checks this per run (`prespecification`) and a run that fails it gets no statement.
   - **Exactly six primary statements**: {Haiku, Sonnet, Opus} × {(a) CC+CA acceptance, fresh − control; (b) paired
     Δ, fresh Δ − control Δ}. A tier whose batch was not run keeps its two rows as "not run". Sensitivity subsets get
     estimates and unit / cluster counts only (no test, no interval, no direction words) and **never upgrade, replace
     or reword a primary statement**.
   - **Units, cluster key, measure.** Matched units of the unit file only (41; amendment 5). Cluster = repository,
     keyed by **`fresh_gh_repo`** (the item field `repo` differs between the strata, `fresh-apache-commons-cli` vs
     `control-apache-commons-cli`, and is not used). y(i, p) = 1 if item i at PV p is answered and decoded "correct"
     (acceptance; both CA items carry the label correct). For two items a, b: s(a, b) = mean over the usable PVs
     p ∈ {1, 2, 3} of y(a, p) − y(b, p); usable under `acc_all`: neither item has outcome error at p (refusal,
     truncated and unparsed count as y = 0); under `acc_valid`: both answered (protocol §3.1, `stats.pair_scores`).
   - **(a) CC+CA, on all 41 matched units** (7 repositories with 23 / 6 / 5 / 2 / 2 / 2 / 1 units): d_u = s(fresh
     CC+CA, control CC+CA); D_r = mean of d_u over the units of repository r; **estimate = (1/R) Σ_r D_r**
     (repository-weighted, as protocol §3.1; the unit-weighted mean is printed beside it, descriptive). **Gate: the
     exact two-sided cluster-level sign-flip test** (`oracle_cls.stats.sign_flip_test`): p = #{s ∈ {−1, +1}^R :
     |Σ_r s_r D_r| ≥ |Σ_r D_r|} / 2^R over all 2^R sign vectors (enumerated: no resampling, so no B and no seed).
     Flipping D_r is swapping the fresh / control labels of all matched units of repository r at once. With 7 clusters
     the **smallest attainable p is 2/128** (1.6%). Statement "fresh lower / higher than the matched control, for this
     contemporary model" only if p ≤ 0.05 under `acc_all` **and** the same test under `acc_valid` gives the same class
     (the protocol §3.2 rule); different classes → "inconclusive (missing-output sensitive)"; fewer than 6 repositories
     with a usable unit → "inconclusive (fewer than 6 clusters)"; otherwise "inconclusive". `fresh_k4` stays a
     stratifier (estimates per fresh-side value, no test). The 95% percentile cluster bootstrap of amendment 7 is
     **withdrawn** for the probe; no interval is reported for a fresh-vs-control quantity.
   - **(b) paired: descriptive only.** The matched paired units lie in at most 5 repositories, where no cluster-level
     procedure can reach 5% (sign-flip floor 2/32 = 6.25%). The one reading of "single-method primary": the matched
     paired units whose fresh **and** control pair are single-method, **6 units** in 3 repositories (commons-lang 4,
     commons-codec 1, commons-cli 1); the other readings (fresh side 8, control side 12, of 18) are not used.
     dd_u = s(fresh CC+CA, fresh WC+CA) − s(control CC+CA, control WC+CA); estimate = (1/R) Σ_r mean_r dd_u. Reported:
     the estimate, per repository and per pair; no test, no interval, no direction words. All 18 matched paired units
     are listed per pair with both single-method flags; units with a mixed-class pair on either side are not
     summarised.
   - **Decode gate H2** as in the protocol (§9; `batches.h2_passed`, the latest result under the current decoder) on
     each fresh run's own output. A failed gate, a run model other than the tier's model, or a failed
     pre-specification check → estimates labelled EXPLORATORY, no statement.
   - **Sensitivity subsets** (named and fixed; estimates only). For (a): `k4_concordant` = the 30 units with the same
     `fresh_k4` on both sides (18 pass / pass, 10 fail / fail, 2 wc_not_built / wc_not_built; review minor 4: 11 of the
     23 matched `cc_only` units pair different values, 9 fresh `fail` with control `wc_not_built`, 2 the reverse);
     `repo_capped` (26 units), `no_july_2026` (39), `no_static_flags` (34, both CC+CA items unflagged), and the
     fresh-side `fresh_k4` strata (pass 18, fail 19, wc_not_built 4). For (b), on the 6 primary units: `repo_capped`
     (2), `no_july_2026` (6), `no_static_flags` (5), `strict_k4` (both WC items fail with an `AssertionError`: 0 of 6;
     in 5 of the 6 the fresh WC item fails by a throwable raised at the assertion), WC MUT in the cutoff snapshot /
     not (6 / 0).
   - **Why this test, at the real cluster sizes** (`.venv/bin/python -I scripts/analyse_fresh.py simulate`, seed
     20261114, 4,000 data sets per row, deterministic; size check in `tests/test_fresh_amend.py`). Null model: no
     fresh-vs-control difference, repository baselines shared by both strata, between-repository heterogeneity of the
     difference SD 0 / 10 / 20 points, PVs fully correlated or independent. The sign-flip test rejects in **0.9–3.0%**
     of null data sets (≤ 5% by construction; discrete and with ties, so conservative). The withdrawn percentile
     cluster bootstrap excludes zero in 12.7–15.2% (repository-weighted) / 10.8–13.9% (unit-weighted), as the review
     found. A within-repository permutation of the labels (unit-level flips) tests only the sharp null and over-rejects
     under heterogeneity (2.8–3.5% at SD 0, 5.6–10.8% at SD 10, 12.9–26.4% at SD 20 points), so it is not used.
     **Resolution, stated in advance**: for a true difference of −10 / −20 / −30 points the sign-flip test gives a
     correct-sign p ≤ 0.05 in 2.5% / 7.7% / 18.0% of data sets with fully correlated PVs and 8.9% / 29.5% / 55.0% with
     independent PVs. The CC+CA statement will be "inconclusive" unless the difference is very large and has the same
     sign in nearly every repository.
   - **Code**: `scripts/analyse_fresh.py run --run haiku=<run dir> [--run sonnet=…] [--run opus=…] --out <dir>`
     implements exactly the rules above (`analysis.json`, `analysis.md`, the fixed freshness sentence under every fresh
     table) and is tested on mock outputs in the paid path's own format (`tests/test_fresh_amend.py`: synthetic
     samples written by `aggregate.write_outputs`, and a `run_classification.py --model mock` run). The fresh outputs
     are analysed with this script only.
   - **Batch conditions** (`oracle_cls/batches.py`; review findings 3 and 6). (i) **Floor rule**, written before any
     `fresh-haiku` output exists: `fresh-opus` (B-level, finding 3) and, for the same reason, `fresh-sonnet` (A-level)
     run only if the limit covers **all 41 matched units** (the first 41 units of the unit file: 118 items, 354
     requests), else size 0 (the batch then ends as "not run: allocated size 0", i.e. below the matched set); a size of 1–40 is never planned (`allocate`) and is
     refused if forced (`--k`). Under the $5 task cap Opus (about $10.6 expected for the 41 units) is never run;
     Sonnet runs at full size in the planning scenario. (ii) `requires` + `requires_h2`: `fresh-haiku` after
     `pilot-haiku`, `fresh-opus` after `pilot-opus`, `fresh-sonnet` (no pilot of its own) after `pilot-haiku` and
     `pilot-opus`, each pilot finished with its decode gate passed. (iii) **Ordering**: no fresh batch requires
     another. The decision to submit `fresh-sonnet` and `fresh-opus` depends on the budget limit only (`task_limit`,
     `allocate`; they read pilot measurements and the ledger, never a fresh run's output), never on what `fresh-haiku`
     shows.
   - **Model-free control re-run `c3`** (review minor 5): all 60 control pairs on a clean harness (`harness_commit`
     `28b4698`, `harness_dirty` false; `runs/2026-11-14/fresh_rev/exec/c3/`, committed `519e4bf`), same image digest
     and container rules (container names `oracle-fa-*` through a docker shim outside the repository, `--pull=never`);
     verdicts identical to `c1` and `c2` on every `pairs.tsv` column (60 / 60). No rule or selection changed.
   - **Wording only** (after the FR2-REPORT12 review and REPORT12-REV2's rewrite of `REPORT.md` §2.7; no
     rule and no number changed): `docs/fresh_probe.md` §10.6 now says the static mismatch counts are "approximate in
     both directions" (same-count overloads are missed; a same-named method of another class can be flagged) instead
     of "lower bounds", and L5 says "we did not execute the package's records" instead of "never run as records".
   - Finding 7 (public-since dates) stays carried: no network step was allowed; the limit stays listed under every
     fresh table.

10. 2026-12-01, PAID-FORMAT (`docs/deviations.md` D23). **Prompt template and pilot prerequisites of the
   fresh batches.** Written and committed before any fresh or control model output exists: no `fresh-*` batch has
   been submitted (no `runs/*/paid/fresh-*` directory in the repository or its worktrees and no `FRESH-PROBE` row in
   the workspace ledger, checked when this paragraph is committed).
   (a) Every fresh batch renders its fresh and its control items with template `cls-v2` (`cls-v1` plus one appended
   answer-format line; D23), the template of every layer-3 run from 2026-12-01; the two strata of a unit are sent in
   the same batch under the same template.
   (b) Batch condition (ii) of the previous amendment now reads: every fresh batch requires the three `cls-v2`
   pilots `pilot2-haiku`, `pilot2-opus` and `pilot2-fable` to have finished with decode gate H2 passed, each run
   recording template `cls-v2`; the `cls-v1` pilots open no fresh batch. This is stricter than before (each batch
   needed only its own tier's pilot, or two for Sonnet) and follows the rule that the oracle paid sequence opens
   only when every pilot model has passed. Batch conditions (i) (floor rule)
   and (iii) (no fresh batch requires another; submitting `fresh-sonnet` and `fresh-opus` depends on the budget
   limit only) are unchanged.
   (c) `scripts/analyse_fresh.py` gives no statement (EXPLORATORY, with the reason) for a run whose
   `run_manifest.json` `prompt.version` is not `cls-v2`, and its pre-specification check also requires the commit
   that added this paragraph (marker "10. 2026-12-01, PAID-FORMAT") to be older than the run's first submission.
   No unit, set, cluster key, estimand, test, threshold, sensitivity subset, wording or fixed sentence of
   amendments 7 and 9 changes.

11. 2026-12-01, PAID-PERMODEL (D24). **Pilot prerequisite of the fresh batches.** Written and committed
   before any fresh or control model output exists (no `runs/*/paid/fresh-*` directory and no `FRESH-PROBE` ledger
   row, checked when this paragraph is committed: no such directory in the repository or its worktrees and no
   `FRESH-PROBE` row in the workspace ledger). Batch condition (ii) now reads: each fresh
   batch requires the `cls-v2` pilot of its own tier to have finished with decode gate H2 passed, the run recording
   template `cls-v2` (`fresh-haiku`: `pilot2-haiku`; `fresh-opus`: `pilot2-opus`; `fresh-sonnet`: `pilot2-sonnet`,
   Sonnet's own pilot, which replaces the two pilots its token basis came from). This returns to the own-tier
   reading of amendment 9 (ii) and replaces amendment 10 (b). Amendment 10 (a) and (c), conditions (i) and (iii),
   and every unit, set, cluster key, estimand, test, threshold, subset, wording and fixed sentence are unchanged. A
   tier recorded as not measured keeps its two primary rows as "not run". `scripts/analyse_fresh.py`'s
   pre-specification check also requires the commit that added this paragraph (marker "11. 2026-12-01,
   PAID-PERMODEL") to be older than the run's first submission.
