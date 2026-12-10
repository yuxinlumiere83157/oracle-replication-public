# oracle-replication — classification task (Inspect AI) pipeline.
# `make smoke` runs the full mock pipeline offline (no network, no paid API, no downloaded data needed).
PY      := .venv/bin/python
DATE    := $(shell date +%F)
TIME    := $(shell date +%H%M%S)
DATA    ?= $(HOME)/data/oracle-replication/23347378-extracted/input_datasets/input_datasets
SAMPLE  ?= runs/2026-11-13/sample/sample_manifest.tsv.gz
HF_REPO ?= Qwen/Qwen2.5-Coder-1.5B-Instruct
HF_REV  ?= 2e1fd397ee46e1388853d2af2c993145b0f1098a
PAPER   ?= $(HOME)/data/oracle-replication/paper
EXTRACTED ?= $(HOME)/data/oracle-replication/23347378-extracted
AUDIT_OUT ?= runs/$(DATE)/b_audit
WAPROBE ?= runs/2026-11-13/b_audit/wa_probe.tsv
SANITY_PAPER ?= runs/2026-11-14/b_audit_ledger_rev/paper_values.json
# REPL-PACKAGE-PREP: output paths, overridable so `make package-check` can rebuild into a temp dir (defaults unchanged)
AUDIT_LEDGER ?= replication/discrepancy_ledger.csv
SANITY_OUT ?= results/sanity_check.md
BGEN    ?= runs/2026-11-14/bgen
OFFLINE := HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 INSPECT_DISPLAY=plain

.PHONY: ladder ladder-check smoke test sample fixture local-items local budget calibrate probes pairs pilot-items local-pilot analyse power audit audit-probe sanity main-items local-probe local-plan local-main pilot-plan rescore ladder-budget lit-synthesis lit-pipeline lit-check ready-check batch-fetch paid-batches-doc batch-items package-check package-manifest help

help:
	@echo "make smoke    unit tests + mock-model run of PV1-3 on tests/fixtures/smoke_items.jsonl -> runs/<date>/smoke-<time>/"
	@echo "make test     unit tests only"
	@echo "make sample   rebuild the seeded <=1000/repo/scenario sample manifest from DATA -> runs/<date>/sample/"
	@echo "make fixture  rebuild tests/fixtures/smoke_items.jsonl from SAMPLE + DATA"
	@echo "make local    local open model ($(HF_REPO)@$(HF_REV)) on runs/2026-11-13/local_items.jsonl"
	@echo "make budget   token/cost estimate for the full classification task -> runs/<date>/budget-<time>/ (make calibrate: re-tokenise 250 items)"
	@echo "make probes   WC+WA vs CC+WA alignment probe (needs DATA) -> runs/<date>/wa_alignment_check.txt"
	@echo "make pairs    verify CC+CA/WC+CA(+CC+WA) pairing on all 24 repos and build the staged paired design -> runs/<date>/pairs/"
	@echo "make pilot-items  materialise the paired pilot stage -> runs/<date>/pilot_paired_items.jsonl"
	@echo "make local-pilot  local anchor on the paired pilot (PV0-PV3) -> runs/<date>/local-pilot-paired-<time>/"
	@echo "make main-items   materialise the paired main stage -> runs/<date>/main_paired_items.jsonl"
	@echo "make local-probe  local-anchor throughput probe (10 main items x PV0-PV3 = 40 prompts) -> runs/<date>/local-main-probe-<time>/"
	@echo "make local-plan PROBE=<probe run>  fit time per prompt, pick the largest K pairs/repo within LOCAL_BUDGET_H (default 2.5 h)"
	@echo "make local-main [K=<pairs per repo>]  local anchor on the main stage (PV0-PV3; K = stratified subsample) -> runs/<date>/local-main-paired-<time>/"
	@echo "make pilot-plan   B-LADDER pilot budget plan JSON + ops/budget_check.py check --dry-run + exact commands (no model call) -> runs/<date>/pilot-plan/"
	@echo "make rescore RUN=<run dir>  re-decode a run with the current audit table -> <run>/rescore-<decoder sha8>/"
	@echo "make rescore-strict RUN=<run dir> [QUIET=1]  strict decoding (model-audit rows read as unparsed) -> <run>/sens-ownerrows-<sha8>/"
	@echo "make pilot-audit-sheet RUNS='<run dirs>' OUT=<dir> / pilot-audit-apply DIR=<dir> A1=<id> A2=<id>  blind two-model decode audit (DD-096)"
	@echo "make ladder-budget PILOT_RUNS='anthropic/claude-opus-5-5=<run> ...'  main-stage budget from measured pilot tokens -> results/budget.md"
	@echo "make analyse RUN=<run dir> STAGES=<pilot|main>  paired Δ, cluster-bootstrap CI, statement -> <run>/analysis/"
	@echo "make ladder / make ladder-check  results/ladder.csv, pareto.csv, pareto.png, ladder_registration.csv (P10-ANALYSIS)"
	@echo "make power    simulated power / MDE of the paired design -> runs/<date>/power-<time>/"
	@echo "make audit    B-AUDIT (P9): parse paper copies, recompute Table 6 / v1 Table V, rebuild replication/discrepancy_ledger.csv + strata -> runs/<date>/b_audit/"
	@echo "              (incl. generation-task layer-1 rows GEN-* from the B-GEN evidence in BGEN=$(BGEN), scripts/b_audit_gen.py)"
	@echo "make audit-probe  B-AUDIT WA-construction probe over all CC+WA / WC+WA files (~20 s) -> runs/<date>/b_audit/wa_probe.tsv"
	@echo "make lit-pipeline   FR-lit: rerun the X-LIT chain merge -> post-screening log -> v2 re-adjudication check -> rank (rule v2) -> matrix -> light records -> synthesis -> manual PDF requests"
	@echo "make lit-check      FR-lit: end-to-end byte-identity check of every generated lit/ file (temp copy), synthesis --check, paper-quote verification, round-2 adjudication / hard-case / reference checks, local-reader intake --check, lit tests incl. the round-2 report and intake tests"
	@echo "make lit-synthesis  LIT-MATRIX: rebuild lit/synthesis_matrix.csv, synthesis_evidence.csv, synthesis_codebook.md, gap_map.md from lit/notes + lit/synthesis_coding.md, then --check"
	@echo "make sanity  B3 layer-1 summary: recompute Table 6 / v1 Table V (both rounding conventions) + per-table verdicts -> results/sanity_check.md"
	@echo "make package-check [PKG_QUICK=1] [PKG_NETWORK=1] [PKG_KEEP=<dir>]  replication package v0.1 (layers 1-2): verify the data"
	@echo "              manifest, rebuild every layer-1/layer-2 table into a temp dir and compare byte for byte (check mode, no repo writes)"
	@echo "make package-manifest  regenerate package/v0.1/MANIFEST.tsv (after a pinned file changed on purpose)"
	@echo "make batch-<name>  ONE paid batch end to end: plan -> ops/budget_check.py check -> submit -> record batch ids -> verify"
	@echo "                   names: $(PAID_BATCHES)  (docs/paid_batches.md)"
	@echo "                   MOCK=1: same path offline (mockllm, sandbox budget config); PLAN_ONLY=1: plan + budget_check --dry-run only;"
	@echo "                   RESUME=1: continue an interrupted submission; RUN_DATE=<d>: runs/<d>/paid/<name>/;"
	@echo "                   FLOORS='expand-opus=13 ...': allocation floors (pass the same to every batch of a task)"
	@echo "make ready-check  gate status (date, owner_prerequisites, prices_verified) + plan-only of every batch + every batch on mocks"
	@echo "                  READY_OUT=<dir> SANDBOX_DIR=<dir>: report and mock sandbox outside runs/ (e.g. /tmp; READY-ORACLE-REV2)"
	@echo "make batch-fetch RUN=<sub-run run dir> ID=<batch id> [ABANDON='<reason>']  fetch an orphaned batch's results (or mark it"
	@echo "                  abandoned) before RESUME=1 (READY-ORACLE-REV; docs/paid_batches.md §3); since READY-ORACLE-REV2 the"
	@echo "                  fetched results are scored into sample rows (first draw = datum) and RESUME=1 never re-sends them"
	@echo "make analyse-rq2 FIRST=<rq2-anon run> REST=<rq2-anon-rest run> [OUT=<dir>]  RQ2 re-run read as one sample (D27)"
	@echo "make paid-batches-doc  regenerate the tables of docs/paid_batches.md from oracle_cls/batches.py and ops/budget.yaml"
	@echo "make batch-xfmt-<pilot-sonnet|pilot-fable|main-sonnet|main-fable|ext-sonnet|main2-fable|ext2-sonnet> [MOCK=1|PLAN_ONLY=1|RESUME=1|NOT_RUN=..]"
	@echo "                   exploratory X-FORMAT supplement (cls-x1, rule x1; DD-122, D29); make xfmt-mock; make analyse-xfmt"
	@echo "make batch-xconf-fable [MOCK=1|PLAN_ONLY=1|RESUME=1]  registered X-FORMAT confirmation sample (DD-137, D31);"
	@echo "                   make xconf-mock (all outcomes offline); make analyse-xconfirm [XCROOT=<runs/<date>/xconfirm>]"
	@echo "                   (PAID-FORMAT, D23: the pilot batches are pilot2-*, template cls-v2; pilot-* are superseded, never sent again)"
	@echo "                   (PAID-PERMODEL, D24: each later batch needs its own model's pilot2 gate; pilot2-sonnet added;"
	@echo "                    expand-fable is not run, Fable 5.2 not measured: make batch-expand-fable exits 4)"
	@echo "make template-sensitivity V1=<cls-v1 run> V2=<cls-v2 run> OUT=<dir>  one model's two template runs side by side"
	@echo "                  (descriptive; acceptance only for the local anchor; PAID-FORMAT D23)"
	@echo "make batch-items  rebuild the frozen ext1000 / GitBug-Java / RQ2 item files from DATA -> runs/<date>/batch_items/"
	@echo "make fresh-fidelity     FRESH-PROBE: re-extract the package's GitBug-Java rows with oracle_cls.fresh and compare"
	@echo "make fresh-probe        FRESH-PROBE: mine + build + verify the post-cutoff probe from the local clones (no network)"
	@echo "make fresh-probe-verify FRESH-PROBE: re-check the frozen runs/2026-11-14/fresh_probe item file (hashes, pairs, dates)"
	@echo "make fresh-exec-export / fresh-exec-resolve (network step) / fresh-exec-run RUN_ID=<id> / fresh-exec-freeze"
	@echo "                        FRESH-PROBE-EXEC: execution check of the 50 pairs in network-less containers -> fresh-probe-v2"
	@echo "make fresh-probe-v2-verify  re-check the refrozen runs/2026-11-14/fresh_probe_v2 item file"
	@echo "make fresh-rev-deepen (network: git fetch --deepen only) / fresh-rev-pools / fresh-rev-routes /"
	@echo "     fresh-rev-run RUN_ID=<id> STRATUM=fresh|control / fresh-rev-freeze / fresh-rev-verify"
	@echo "                        FRESH-REV: v3 (CC+CA + paired sets) and the matched pre-cutoff control (docs/fresh_probe.md §10)"

test:
	$(OFFLINE) $(PY) -m pytest -q tests

smoke: test
	$(OFFLINE) $(PY) -I scripts/run_classification.py --items tests/fixtures/smoke_items.jsonl \
	    --model mock --out runs/$(DATE)/smoke-$(TIME) --split smoke --task-id P4

sample:
	$(PY) -I scripts/build_sample.py $(DATA) --out runs/$(DATE)/sample

fixture:
	$(PY) -I scripts/select_items.py $(SAMPLE) $(DATA) --per-scenario 2 --max-chars-pv3 6000 \
	    --scenarios CC+CA,WC+CA,CC+WA,WC+WA,RQ2-original --out tests/fixtures/smoke_items.jsonl

local-items:
	$(PY) -I scripts/select_items.py $(SAMPLE) $(DATA) --per-scenario 4 --max-chars-pv3 16000 \
	    --out runs/$(DATE)/local_items.jsonl

local:
	$(OFFLINE) $(PY) -I scripts/run_classification.py --items runs/2026-11-13/local_items.jsonl \
	    --model hf-local --hf-repo $(HF_REPO) --hf-revision $(HF_REV) \
	    --out runs/$(DATE)/local-$(TIME) --split exploratory --task-id P4

budget:
	$(PY) -I scripts/estimate_budget.py estimate --manifest $(SAMPLE) \
	    --calibration runs/2026-11-13/budget/calibration.tsv \
	    --local-run runs/2026-11-13/local-qwen2.5-coder-1.5b --out runs/$(DATE)/budget-$(TIME)

calibrate:
	$(OFFLINE) $(PY) -I scripts/estimate_budget.py calibrate --manifest $(SAMPLE) --data $(DATA) \
	    --per-scenario 50 --out runs/$(DATE)/calibration-$(TIME)

probes:
	$(PY) -I scripts/wa_alignment_check.py $(DATA) > runs/$(DATE)/wa_alignment_check.txt

PAIRS   ?= runs/2026-11-13/pairs/design_items.tsv
STAGES  ?= main

pairs:
	$(PY) -I scripts/build_pairs.py $(DATA) --manifest $(SAMPLE) --out runs/$(DATE)/pairs

pilot-items:
	$(PY) -I scripts/select_items.py $(SAMPLE) $(DATA) --design $(PAIRS) --stage pilot \
	    --out runs/$(DATE)/pilot_paired_items.jsonl

local-pilot:
	$(OFFLINE) $(PY) -I scripts/run_classification.py --items runs/2026-11-13/pilot_paired_items.jsonl \
	    --model hf-local --hf-repo $(HF_REPO) --hf-revision $(HF_REV) --pvs 0,1,2,3 \
	    --out runs/$(DATE)/local-pilot-paired-$(TIME) --split exploratory --task-id P5

MAIN_ITEMS ?= runs/2026-11-13/main_paired_items.jsonl
LOCAL_BUDGET_H ?= 2.5
PROBE ?= runs/2026-11-13/local-main-probe
K ?=

main-items:
	$(PY) -I scripts/select_items.py $(SAMPLE) $(DATA) --design $(PAIRS) --stage main \
	    --out runs/$(DATE)/main_paired_items.jsonl

local-probe:
	$(PY) -I scripts/local_anchor_plan.py probe --items $(MAIN_ITEMS) --out runs/$(DATE)/local_probe_items.jsonl
	$(OFFLINE) $(PY) -I scripts/run_classification.py --items runs/$(DATE)/local_probe_items.jsonl \
	    --model hf-local --hf-repo $(HF_REPO) --hf-revision $(HF_REV) --pvs 0,1,2,3 \
	    --out runs/$(DATE)/local-main-probe-$(TIME) --split exploratory --task-id P10

local-plan:
	$(PY) -I scripts/local_anchor_plan.py fit --run $(PROBE) --items $(MAIN_ITEMS) --design $(PAIRS) --stage main \
	    --budget-h $(LOCAL_BUDGET_H) --out $(PROBE)/throughput_plan.json

local-main:
	$(if $(K),$(PY) -I scripts/local_anchor_plan.py subsample --items $(MAIN_ITEMS) --design $(PAIRS) --stage main \
	    --k $(K) --out runs/$(DATE)/main_paired_items_k$(K).jsonl,)
	$(OFFLINE) $(PY) -I scripts/run_classification.py --items $(if $(K),runs/$(DATE)/main_paired_items_k$(K).jsonl,$(MAIN_ITEMS)) \
	    --model hf-local --hf-repo $(HF_REPO) --hf-revision $(HF_REV) --pvs 0,1,2,3 \
	    --out runs/$(DATE)/local-main-paired-$(TIME) --split exploratory --task-id P10 \
	    --notes "local anchor on the paired main stage$(if $(K), (first $(K) pairs per repository),) PV0-PV3; exploratory, no claims"

PILOT_DATE ?= RUN_DATE

pilot-plan:
	$(PY) -I scripts/pilot_plan.py --items runs/2026-11-13/pilot_paired_items.jsonl --run-date $(PILOT_DATE) \
	    --out runs/$(DATE)/pilot-plan

rescore:
	$(PY) -I scripts/rescore.py $(RUN) $(if $(QUIET),--quiet,)
# PAID-H2 (DD-096, review C3): the strict decoding of the two-table rule (model-audit rows read as unparsed)
rescore-strict:
	$(PY) -I scripts/rescore.py $(RUN) --strict $(if $(QUIET),--quiet,)

# PAID-H2 (DD-096; memo B1 with review C4-C6): blind two-model decode audit of the pilot and later layer-3 runs while
# the owner is away (protocol.md §9 H2(a) items 6, 7, 9). Order: pilot-audit-sheet RUNS="<run dirs>" OUT=<dir> ->
# two auditors (fresh contexts, brief T4) -> pilot-audit-transcript-check for each -> pilot-audit-apply DIR=<dir>
# A1=<model id> A2=<model id> -> commit the table and <dir> -> rescore and rescore-strict (QUIET=1) for every run whose
# gate or figures are read later. CONFIRM_ROWS is the owner's alone. The owner's later audit:
# pilot-audit-owner-sheet OUT=<dir> [RUNS=...] -> he fills `audit` -> pilot-audit-owner-apply DIR=<dir> AUDITOR="<name>".
RUNS ?=
A1 ?=
A2 ?=
N ?=
TRANSCRIPT ?=
.PHONY: rescore-strict pilot-audit-sheet pilot-audit-apply pilot-audit-transcript-check pilot-audit-owner-sheet pilot-audit-owner-apply
pilot-audit-sheet:
	$(PY) -I scripts/pilot_audit.py sheet --runs $(RUNS) --out $(OUT) $(if $(CONFIRM_ROWS),--confirm-rows $(CONFIRM_ROWS),)
pilot-audit-apply:
	$(PY) -I scripts/pilot_audit.py apply --dir $(DIR) --auditor-1 "$(A1)" --auditor-2 "$(A2)"
pilot-audit-transcript-check:
	$(PY) -I scripts/pilot_audit.py transcript-check --transcript $(TRANSCRIPT) --sheet-copy $(DIR)/auditor-$(N)/sheet.tsv \
	    --marks $(DIR)/auditor-$(N)/marks.tsv
pilot-audit-owner-sheet:
	$(PY) -I scripts/pilot_audit.py owner-sheet --out $(OUT) $(if $(RUNS),--runs $(RUNS),) $(if $(CONFIRM_ROWS),--confirm-rows $(CONFIRM_ROWS),)
pilot-audit-owner-apply:
	$(PY) -I scripts/pilot_audit.py owner-apply --dir $(DIR) --auditor "$(AUDITOR)"

PILOT_RUNS ?=
ladder-budget:
	$(PY) -I scripts/ladder_budget.py $(foreach r,$(PILOT_RUNS),--pilot $(r)) --out runs/$(DATE)/ladder-budget-$(TIME) \
	    --md results/budget.md

analyse:
	$(PY) -I scripts/analyse_pairs.py $(RUN) --design $(PAIRS) --stages $(STAGES)

# P10-ANALYSIS (owner note 2026-12-07 22:5x): results/ladder.csv, pareto.csv/.png, ladder_registration.csv from committed
# outputs only (no model call); ladder-check rebuilds in memory and compares byte for byte
ladder:
	$(PY) -I scripts/ladder_results.py build

ladder-check:
	$(PY) -I scripts/ladder_results.py build --check

power:
	$(PY) -I scripts/power_sim.py --out runs/$(DATE)/power-$(TIME)
audit:
	mkdir -p $(AUDIT_OUT)
	$(PY) -I scripts/b_audit_paper.py $(PAPER) --out $(AUDIT_OUT)/paper_values.json
	$(PY) -I scripts/b_audit.py --paper $(AUDIT_OUT)/paper_values.json \
	    --mutants $(EXTRACTED)/mutants_killed/mutants_killed --gitbug $(EXTRACTED)/gitbug_classes/gitbug_classes \
	    --counts runs/2026-11-13/item_counts.tsv --wa-probe $(WAPROBE) --bgen $(BGEN) \
	    --ledger $(AUDIT_LEDGER) --outdir $(AUDIT_OUT)
	$(PY) -I scripts/b_audit_strata.py --paper $(AUDIT_OUT)/paper_values.json --manifest $(SAMPLE) --outdir $(AUDIT_OUT)

audit-probe:
	mkdir -p $(AUDIT_OUT)
	$(PY) -I scripts/b_audit_wa_probe.py $(DATA) > $(AUDIT_OUT)/wa_probe.tsv

sanity:
	$(PY) -I scripts/sanity_check.py --ledger replication/discrepancy_ledger.csv --paper $(SANITY_PAPER) \
	    --mutants $(EXTRACTED)/mutants_killed/mutants_killed --wa-probe $(WAPROBE) --out $(SANITY_OUT)

# REPL-PACKAGE-PREP: replication package v0.1, layers 1-2 (package/v0.1/README.md). Check mode only: rebuilds into a
# temp dir (PKG_KEEP=<dir outside the repo> keeps it) and compares with the committed files; exit 0 / 1 differs / 2 no data.
PKG_QUICK   ?=
PKG_NETWORK ?=
PKG_KEEP    ?=
package-check:
	$(PY) -I scripts/package_v01.py check $(if $(PKG_QUICK),--quick,) $(if $(PKG_NETWORK),--network,) $(if $(PKG_KEEP),--keep $(PKG_KEEP),)

package-manifest:
	$(PY) -I scripts/package_v01.py manifest --write

lit-synthesis:
	$(PY) -I lit/scripts/build_synthesis.py
	$(PY) -I lit/scripts/build_synthesis.py --check

lit-pipeline:
	$(PY) -I lit/scripts/screen_subagents.py merge
	$(PY) -I lit/scripts/apply_fulltext_decisions.py
	$(PY) -I lit/scripts/readjudicate_t2.py select --check
	$(PY) -I lit/scripts/readjudicate_t2.py apply --check
	$(PY) -I lit/scripts/rank_includes.py
	$(PY) -I lit/scripts/build_extraction_matrix.py
	$(PY) -I lit/scripts/build_includes_light.py
	$(PY) -I lit/scripts/build_synthesis.py
	$(PY) -I lit/scripts/build_manual_pdf_requests.py

lit-check:
	$(PY) -I lit/scripts/check_pipeline.py
	$(PY) -I lit/scripts/build_synthesis.py --check
	$(PY) -I lit/scripts/verify_paper_checks.py
	$(PY) -I lit/scripts/rel2_kappa.py --check-adjudication lit/rel2/adjudication.csv
	$(PY) -I lit/scripts/rel2_supplement.py hard-cases check
	$(PY) -I lit/scripts/rel2_supplement.py reference --check
	$(PY) -I lit/scripts/local_reader_intake.py --check
	$(PY) -I lit/scripts/r0634_read2_audit.py --check
	$(PY) -m pytest -q tests/test_lit_synthesis.py tests/test_lit_revision.py tests/test_lit_rel2_report.py tests/test_lit_local_reader_intake.py tests/test_lit_r0634_apply.py
# ---------------------------------------------------------------- READY-ORACLE: paid batches, one command each
PAID_BATCHES := pilot-haiku pilot-opus pilot-fable pilot2-haiku pilot2-opus pilot2-fable pilot2-sonnet expand-haiku expand-sonnet expand-opus expand-fable expand-effort rq2-anon rq2-anon-rest noncl-comparator fresh-haiku fresh-sonnet fresh-opus unpaired-haiku-01 unpaired-haiku-02 unpaired-haiku-03 unpaired-haiku-04 unpaired-haiku-05 unpaired-haiku-06 unpaired-haiku-07 unpaired-haiku-08 unpaired-haiku-09 unpaired-haiku-10 unpaired-haiku-11 unpaired-haiku-12 unpaired-haiku-13 unpaired-haiku-14 unpaired-haiku-15 unpaired-haiku-16 unpaired-haiku-17 unpaired-haiku-18 unpaired-haiku-19 unpaired-haiku-20 unpaired-haiku-21 unpaired-haiku-22 unpaired-haiku-23 unpaired-haiku-24 unpaired-haiku-25 unpaired-haiku-26 unpaired-haiku-27 unpaired-haiku-28 unpaired-haiku-29 unpaired-haiku-30 unpaired-haiku-31
MOCK      ?=
PLAN_ONLY ?=
RESUME    ?=
RUN_DATE  ?=
FLOORS    ?=
SANDBOX   ?= /tmp/oracle-ready-sandbox-$(DATE)
PAID_ARGS = $(if $(MOCK),--mock --sandbox $(SANDBOX),) $(if $(PLAN_ONLY),--plan-only --out-root runs/$(DATE)/paid-plan-$(TIME),) \
            $(if $(RESUME),--resume,) $(if $(RUN_DATE),--run-date $(RUN_DATE),) $(foreach f,$(FLOORS),--floor $(f))

.PHONY: $(addprefix batch-,$(PAID_BATCHES))
$(addprefix batch-,$(PAID_BATCHES)): batch-%:
	$(PY) -I scripts/paid_batch.py $* $(PAID_ARGS)

# U1-BUILD (DD-126, DD-127; docs/deviations.md D28): the protocol §3.4 paid-tier unpaired run on Haiku 5.5 (cls-v2),
# 31 batches unpaired-haiku-01..31 (one frozen items file each, runs/2026-12-02/u1_items). Order: `make u1-check` (whole
# set bound under the DD-127 ceiling + queue-time check) -> `make batch-unpaired-haiku-01` (sub-run 1, by 5 Dec NZ) ->
# after it is final and settled, `make batch-unpaired-haiku-rest` (whole-remainder check, then every remainder batch
# back to back, by 6 Dec NZ) -> `make rescore` of each sub-run -> `make analyse-u1`. MOCK=1 runs each in $(SANDBOX);
# `make u1-mock` is the full offline mock of the set (pilot2-haiku mock first, then all 31 sub-runs; remainder at
# MAX_LIVE live children, default 4 in the mock for memory). MAX_LIVE=N also sets the real launcher's live children
# (real mode: 1-15, default auto 10 or 15; 0 = all at once in a mock only; see scripts/u1_set.py).
U1_ARGS = $(if $(MOCK),--mock --sandbox $(SANDBOX),) $(if $(RUN_DATE),--run-date $(RUN_DATE),) $(if $(MAX_LIVE),--max-live $(MAX_LIVE),)
.PHONY: u1-items u1-check batch-unpaired-haiku-rest u1-status u1-mock analyse-u1 u1-measure
u1-items:
	$(PY) -I scripts/u1_items.py build ~/data/oracle-replication/23347378-extracted/input_datasets/input_datasets
u1-measure:
	$(PY) -I scripts/u1_items.py measure
u1-check:
	$(PY) -I scripts/u1_set.py check $(U1_ARGS)
batch-unpaired-haiku-rest:
	$(PY) -I scripts/u1_set.py rest $(U1_ARGS)
u1-status:
	$(PY) -I scripts/u1_set.py status $(U1_ARGS)
u1-mock:
	$(PY) -I scripts/paid_batch.py pilot2-haiku --mock --sandbox $(SANDBOX)
	$(PY) -I scripts/u1_set.py check --mock --sandbox $(SANDBOX)
	$(PY) -I scripts/paid_batch.py unpaired-haiku-01 --mock --sandbox $(SANDBOX)
	$(PY) -I scripts/u1_set.py rest --mock --sandbox $(SANDBOX) --max-live $(or $(MAX_LIVE),4)
# STRICT=1 (DD-130): the strict twin (protocol §9 H2(a) item 9; exploratory, option written after the outcome): every
# U1 sub-run and the comparator read from <run>/sens-ownerrows-<s8>/ (`make rescore-strict RUN=<run> QUIET=1` first)
# -> runs/<date>/u1-analysis-strict/ (never the default u1-analysis/); takes no COMPARATOR_RECORD (DD-131).
analyse-u1:
	$(PY) -I scripts/analyse_u1.py $(if $(MOCK),--mock --sandbox $(SANDBOX),) $(if $(CLOSING),--closing-summary,) $(if $(COMPARATOR_RECORD),--comparator-record $(COMPARATOR_RECORD),) $(if $(STRICT),--strict,)

# LAYER2-RUN-PREP (DD-045 as reviewed; owner note 2026-11-17 ~22:35): the layer-2 rerun on gpt-4o-mini-2024-07-18.
# One command; every call resumes from the run's state.json (RESUME=1 is accepted and means the same). MOCK=1 runs the
# same path offline in $(SANDBOX)/layer2 with the mock provider; PLAN_ONLY=1 writes the plan and cost table and runs
# budget_check --dry-run only. Real runs refuse without the owner's key, rows and cap, and before 2026-11-20 unless the
# OWNER has written the key layer2_gate_20261118 into ops/budget.yaml (DD-050, owner note 2026-11-18 ~05:00).
# `make layer2-check` prints every requirement and the refusal of the other paid runs; it sends nothing.
# L2_RUN=<run dir> is passed as --run-dir: the real run is always resumed with the same directory (a new run directory
# is refused once the ledger has layer-2 rows or a results file exists; LAYER2-RUN-FIX, review finding 4).
L2_QUEUE ?=
L2_WAIT  ?=
L2_RUN   ?=
.PHONY: batch-layer2-gpt4omini layer2-report layer2-prepare layer2-check
layer2-check:
	$(PY) -I scripts/layer2_run.py check $(if $(MOCK),--mock --sandbox $(SANDBOX)/layer2,) \
	    $(if $(L2_QUEUE),--queue-limit $(L2_QUEUE),)
batch-layer2-gpt4omini:
	$(PY) -I scripts/layer2_run.py $(if $(PLAN_ONLY),plan,advance) $(if $(MOCK),--mock --sandbox $(SANDBOX)/layer2 --wait,) \
	    $(if $(L2_WAIT),--wait,) $(if $(L2_QUEUE),--queue-limit $(L2_QUEUE),) $(if $(L2_RUN),--run-dir $(L2_RUN),)
layer2-report:
	$(PY) -I scripts/layer2_run.py report $(if $(MOCK),--mock --sandbox $(SANDBOX)/layer2,) $(if $(L2_RUN),--run-dir $(L2_RUN),)
# LAYER2-GATE-FIX (owner answers 2026-11-19 items 2-4; replication/layer2_analysis_rules.md): the owner's order is
# layer2-gate -> layer2-audit-sheet [CONFIRM_ROWS=<rows> above 300] -> the owner fills `audit` -> layer2-audit-apply
# AUDITOR="<name>" -> commit oracle_cls/decode_map_d2.tsv -> layer2-gate -> layer2-report. Agents run none of these on
# a real run directory.
CONFIRM_ROWS ?=
AUDITOR ?=
L2_ARGS = $(if $(MOCK),--mock --sandbox $(SANDBOX)/layer2,) $(if $(L2_RUN),--run-dir $(L2_RUN),)
.PHONY: layer2-gate layer2-audit-sheet layer2-audit-apply
layer2-gate:
	$(PY) -I scripts/layer2_run.py report --gate-only $(L2_ARGS)
layer2-audit-sheet:
	$(PY) -I scripts/layer2_run.py audit-sheet $(L2_ARGS) $(if $(CONFIRM_ROWS),--confirm-rows $(CONFIRM_ROWS),)
layer2-audit-apply:
	$(PY) -I scripts/layer2_run.py audit-apply --auditor "$(AUDITOR)" $(L2_ARGS)
layer2-prepare:
	$(PY) -I scripts/layer2_prepare.py --data $(DATA) --items-out $(HOME)/data/oracle-replication/layer2/prep-$(DATE)/items.jsonl.gz \
	    --out runs/$(DATE)/layer2-prep

# READY-ORACLE-REV2: READY_OUT=<dir> SANDBOX_DIR=<dir> write the report and the mock sandbox there instead of
# runs/<date>/ready-check-<time>/ and a new temp dir (the /tmp-output equivalent, e.g. for a task worktree:
# make ready-check READY_OUT=/tmp/rc-$$$$ SANDBOX_DIR=/tmp/rc-sb-$$$$)
READY_OUT   ?=
SANDBOX_DIR ?=
ready-check:
	$(PY) -I scripts/ready_check.py $(if $(READY_OUT),--out $(READY_OUT),) $(if $(SANDBOX_DIR),--sandbox-dir $(SANDBOX_DIR),)

# READY-ORACLE-REV (FR-READY-ORACLE finding 4): results of a batch whose run did not log them, before RESUME=1
RUN     ?=
ID      ?=
ABANDON ?=
batch-fetch:
	@test -n "$(RUN)" -a -n "$(ID)" || (echo "usage: make batch-fetch RUN=<sub-run run dir> ID=<batch id> [ABANDON='<reason>']"; exit 4)
	$(PY) -I scripts/batch_fetch.py $(RUN) --batch-id $(ID) $(if $(ABANDON),--abandon "$(ABANDON)",)

paid-batches-doc:
	$(PY) -I scripts/paid_batches_doc.py --write

# X-FORMAT-BUILD (DD-122, DD-127, DD-128; docs/deviations.md D29): the exploratory X-FORMAT supplement (template cls-x1,
# decode rule x1; outside the registered analysis). One command per X batch, as the registered batches (plan-only, mock,
# canary, remainder); dates enforced in code (X1 by 8 Dec, X2 and the extension by 9 Dec NZ). Order: xfmt-pilot-sonnet
# -> xfmt-pilot-fable -> xfmt-main-sonnet -> xfmt-main-fable -> xfmt-ext-sonnet; X3 (DD-134, last day 14 Dec NZ):
# xfmt-main2-fable -> xfmt-ext2-sonnet, canary first, sized by the X3 stage limit (DD-135). NOT_RUN='<reason>' records a step as
# not run (final). `make xfmt-mock` runs every X step offline in a fresh empty-ledger sandbox; `make analyse-xfmt`.
X_BATCHES := xfmt-pilot-sonnet xfmt-pilot-fable xfmt-main-sonnet xfmt-main-fable xfmt-ext-sonnet \
             xfmt-main2-fable xfmt-ext2-sonnet
XSANDBOX ?= /tmp/oracle-xfmt-sandbox-$(DATE)-$(TIME)
NOT_RUN  ?=
X_ARGS = $(if $(MOCK),--mock --sandbox $(SANDBOX),) $(if $(PLAN_ONLY),--plan-only,) $(if $(RESUME),--resume,) \
         $(if $(RUN_DATE),--run-date $(RUN_DATE),) $(if $(NOT_RUN),--record-not-run "$(NOT_RUN)",)
.PHONY: $(addprefix batch-,$(X_BATCHES)) xfmt-mock analyse-xfmt
$(addprefix batch-,$(X_BATCHES)): batch-%:
	$(PY) -I scripts/xfmt_batch.py $* $(X_ARGS)
xfmt-mock:
	$(PY) -I scripts/xfmt_batch.py xfmt-pilot-sonnet --mock --sandbox $(XSANDBOX) --empty-ledger
	$(PY) -I scripts/xfmt_batch.py xfmt-pilot-fable --mock --sandbox $(XSANDBOX)
	$(PY) -I scripts/xfmt_batch.py xfmt-main-sonnet --mock --sandbox $(XSANDBOX)
	$(PY) -I scripts/xfmt_batch.py xfmt-main-fable --mock --sandbox $(XSANDBOX)
	$(PY) -I scripts/xfmt_batch.py xfmt-ext-sonnet --mock --sandbox $(XSANDBOX)
	$(PY) -I scripts/xfmt_batch.py xfmt-main2-fable --mock --sandbox $(XSANDBOX)
	$(PY) -I scripts/xfmt_batch.py xfmt-ext2-sonnet --mock --sandbox $(XSANDBOX)
	$(PY) -I scripts/xfmt_analyse.py --root $(XSANDBOX)/exploratory --out $(XSANDBOX)/exploratory_analysis
XROOT ?=
analyse-xfmt:
	@test -n "$(XROOT)" -a -n "$(OUT)" || (echo "usage: make analyse-xfmt XROOT=<runs/<date>/exploratory> OUT=<new dir>"; exit 4)
	$(PY) -I scripts/xfmt_analyse.py --root $(XROOT) --out $(OUT)

# XC-BUILD (DD-137, docs/deviations.md D31; an internal memo with its changes after XC-CHECK): the
# registered X-FORMAT confirmation sample, Fable 5.2 only, template cls-x1 and rule x1 unchanged, 288 unused pairs
# (floor 110), canary then tranches each sized so W(step) <= R - 2.00, cumulative stop at P_F = 0.025988, last day
# 14 Dec NZ. `make batch-xconf-fable [MOCK=1|PLAN_ONLY=1|RESUME=1|RUN_DATE=..]`; `make xconf-mock` runs every outcome
# offline in fresh sandboxes (complete + analysis, stop at P_F, refused tranche, date 15 refused, partial (time));
# `make analyse-xconfirm [XCROOT=<runs/<date>/xconfirm>]` (gate, estimator, interval, statement rule; labels L1-L5).
XCSANDBOX ?= /tmp/oracle-xconf-sandbox-$(DATE)-$(TIME)
XCROOT    ?=
XC_ARGS = $(if $(MOCK),--mock --sandbox $(SANDBOX),) $(if $(PLAN_ONLY),--plan-only,) $(if $(RESUME),--resume,) \
          $(if $(RUN_DATE),--run-date $(RUN_DATE),)
.PHONY: batch-xconf-fable xconf-mock analyse-xconfirm
batch-xconf-fable:
	$(PY) -I scripts/xconf_batch.py $(XC_ARGS)
xconf-mock:
	$(PY) -I scripts/xconf_batch.py --plan-only --mock --sandbox $(XCSANDBOX)/plan
	$(PY) -I scripts/xconf_batch.py --mock --sandbox $(XCSANDBOX)/full
	$(PY) -I scripts/xconf_analyse.py --root $(XCSANDBOX)/full/xconfirm --out $(XCSANDBOX)/full/xconfirm_analysis \
	    --power-sims 200 --power-boot 200
	$(PY) -I scripts/xconf_batch.py --mock --sandbox $(XCSANDBOX)/stop --mock-output-price 200; test $$? -eq 1
	$(PY) -I scripts/xconf_batch.py --mock --sandbox $(XCSANDBOX)/refused --mock-spend-before tranche-2=46; test $$? -eq 1
	$(PY) -I scripts/xconf_batch.py --mock --sandbox $(XCSANDBOX)/date15 --today 2026-12-15; test $$? -eq 4
	$(PY) -I scripts/xconf_batch.py --mock --sandbox $(XCSANDBOX)/ptime --today 2026-12-14 --mock-pause-after canary; test $$? -eq 2
	$(PY) -I scripts/xconf_batch.py --mock --sandbox $(XCSANDBOX)/ptime --today 2026-12-15 --resume; test $$? -eq 4
	$(PY) -I -c "import json,sys; from pathlib import Path; r=Path('$(XCSANDBOX)'); \
	  want={'full':'complete','stop':'partial (cost)','refused':'partial (cost)','date15':'not run (time)','ptime':'partial (time)'}; \
	  got={k: json.loads((r/k/'xconfirm'/'xconf-fable'/'batch_result.json').read_text())['xc_status'] for k in want}; \
	  print('xconf-mock outcomes', got); sys.exit(0 if got == want else 1)"
analyse-xconfirm:
	$(PY) -I scripts/xconf_analyse.py $(if $(XCROOT),--root $(XCROOT),) --out runs/$(DATE)/xconfirm-analysis-$(TIME)

# B2-BUILD (DD-121, docs/deviations.md D27): the one analysis of the RQ2 re-run read as one sample (rq2-anon k = 101 +
# the rq2-anon-rest top-up), from both parts' re-score folders under the current decoder and audit table (run make
# rescore and make rescore-strict QUIET=1 on both run folders first); writes a new runs/<date>/paid/rq2-combined-<d8>/
FIRST ?=
REST  ?=
.PHONY: analyse-rq2
analyse-rq2:
	@test -n "$(FIRST)" -a -n "$(REST)" || (echo "usage: make analyse-rq2 FIRST=<rq2-anon run dir> REST=<rq2-anon-rest run dir> [OUT=<dir>]"; exit 4)
	$(PY) -I scripts/analyse_rq2.py --first $(FIRST) --rest $(REST) $(if $(OUT),--out $(OUT),)

# PAID-FORMAT (DD-103, B5): template-sensitivity table of one model (exactly two runs: its cls-v1 and its cls-v2 run)
V1 ?=
V2 ?=
.PHONY: template-sensitivity
template-sensitivity:
	@test -n "$(V1)" -a -n "$(V2)" -a -n "$(OUT)" || (echo "usage: make template-sensitivity V1=<cls-v1 run> V2=<cls-v2 run> OUT=<dir>"; exit 4)
	$(PY) -I scripts/template_sensitivity.py --v1 $(V1) --v2 $(V2) --out $(OUT)

batch-items:
	$(PY) -I scripts/batch_items.py $(DATA) --out runs/$(DATE)/batch_items

# ---------------------------------------------------------------- FRESH-PROBE-PREP: post-cutoff fresh-sample probe (docs/fresh_probe.md)
FRESH_RUN    ?= runs/2026-11-14/fresh_probe
FRESH_CLONES ?= $(HOME)/data/oracle-replication/fresh_probe/git
.PHONY: fresh-fidelity fresh-probe fresh-probe-verify
fresh-fidelity:
	$(PY) -I scripts/fresh_probe.py fidelity $(EXTRACTED) --out runs/$(DATE)/fresh_probe/fidelity

fresh-probe:
	$(PY) -I scripts/fresh_probe.py mine $(FRESH_CLONES) --repos $(FRESH_RUN)/repos.tsv --out runs/$(DATE)/fresh_probe/candidates.tsv
	$(PY) -I scripts/fresh_probe.py build $(FRESH_CLONES) --candidates runs/$(DATE)/fresh_probe/candidates.tsv \
	    --repos $(FRESH_RUN)/repos.tsv --out runs/$(DATE)/fresh_probe
	$(PY) -I scripts/fresh_probe.py verify --out runs/$(DATE)/fresh_probe

fresh-probe-verify:
	$(PY) -I scripts/fresh_probe.py verify --out $(FRESH_RUN)

# ---------------------------------------------------------------- FRESH-PROBE-EXEC: execution check -> fresh-probe-v2
# (docs/fresh_exec_rules.md; builds and runs only in network-less oracle-fresh-* containers; needs docker)
FRESH_V2   ?= runs/2026-11-14/fresh_probe_v2
EXEC_RUNS  ?= r1 r2
.PHONY: fresh-exec-export fresh-exec-resolve fresh-exec-run fresh-exec-freeze fresh-probe-v2-verify
fresh-exec-export:
	$(PY) -I scripts/fresh_exec.py export
fresh-exec-resolve:
	$(PY) -I scripts/fresh_exec.py resolve
fresh-exec-run:
	$(PY) -I scripts/fresh_exec.py run --run-id $(RUN_ID)
fresh-exec-freeze:
	$(PY) -I scripts/fresh_exec.py freeze $(EXEC_RUNS)
	$(PY) -I scripts/fresh_probe.py verify --out $(FRESH_V2)
fresh-probe-v2-verify:
	$(PY) -I scripts/fresh_probe.py verify --out $(FRESH_V2)

# ---------------------------------------------------------------- FRESH-REV: v3 + matched pre-cutoff control
# (docs/fresh_exec_rules.md amendments 2-8; builds and runs only in network-less oracle-fresh-* containers)
FRESH_REV ?= runs/2026-11-14/fresh_rev
STRATUM   ?= fresh
.PHONY: fresh-rev-deepen fresh-rev-pools fresh-rev-routes fresh-rev-run fresh-rev-freeze fresh-rev-verify fresh-rev-report-check
fresh-rev-deepen:
	$(PY) -I scripts/fresh_rev.py deepen
fresh-rev-pools:
	$(PY) -I scripts/fresh_rev.py pools
fresh-rev-routes:
	$(PY) -I scripts/fresh_exec.py --items $(FRESH_REV)/exec_candidates_fresh.jsonl,$(FRESH_REV)/exec_candidates_control.jsonl --out $(FRESH_REV)/exec export
	$(PY) -I scripts/fresh_exec.py --items $(FRESH_REV)/exec_candidates_fresh.jsonl,$(FRESH_REV)/exec_candidates_control.jsonl --out $(FRESH_REV)/exec resolve-offline
fresh-rev-run:
	$(PY) -I scripts/fresh_exec.py --items $(FRESH_REV)/exec_candidates_$(STRATUM).jsonl --out $(FRESH_REV)/exec run --run-id $(RUN_ID)
fresh-rev-freeze:
	$(PY) -I scripts/fresh_rev.py freeze-v3
	$(PY) -I scripts/fresh_rev.py freeze-control
	$(PY) -I scripts/fresh_rev.py units
	$(PY) -I scripts/fresh_rev.py flags
	$(PY) -I scripts/fresh_rev.py verify
fresh-rev-verify:
	$(PY) -I scripts/fresh_rev.py verify
fresh-rev-report-check:
	$(PY) -I $(FRESH_REV)/check_report_numbers_rev.py
