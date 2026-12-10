"""Registry of every planned paid batch of oracle-replication, its request sets, token/cost estimates and budget
allocation (READY-ORACLE; PLAN P10 steps 2-4 and 6, P9 step 5; protocol §5.2, §6, §9 H3). No network access here.

A batch is one model under one task id and one workspace, made of one or more sub-runs (item set x PVs x settings
profile). Its size is one integer "unit" k:
  pilot_pairs     the first k pairs of the pilot stage file (13 pairs, 4 items each)
  pairs_per_repo  the first k pairs of every repository, in design order (main stage; for Haiku the main pairs
                  followed by the ext1000 pairs, so shrinking Haiku drops extension pairs before main pairs)
  per_variant     the first k records of each RQ2 variant in manifest rank order
  pairs_next      (X3, DD-134; stated exception to DD-122's new-modules-only rule) the first k pairs of a sequence over
                  the batch's one stage: the first `skip` pairs of every repository (design order) are left out, then
                  rank by rank the next pair of every repository, repositories in ascending SHA-256 of
                  "<PAIRS_NEXT_SALT>|<repo>" (a repository with no pair left is passed over); shrinking drops pairs
                  from the end. Additive: no registered batch uses it, and `skip` defaults to 0
`scripts/paid_batch.py` turns an entry into plan -> `ops/budget_check.py check` -> one run_classification call per
sub-run (approval passed) -> batch ids recorded -> verification, as one command (`make batch-<name>`).

Token assumptions (plan only; measured pilot tokens replace them as soon as a pilot run of the model exists):
  input   rendered characters / calibrated Qwen chars-per-token x 1.3 (oracle_cls.paid), or the pilot's measured
          Claude input tokens per character for that model (Sonnet: the largest measured, as scripts/ladder_budget.py)
  output  billed output per request = thinking + answer. Non-thinking settings: 5 (or Haiku's measured mean).
          Always-thinking tiers (Opus 5.5, Fable 5.2, effort low): measured mean, else ASSUMED_THINKING_OUTPUT 2,000;
          Fable before its own pilot: max(2,000, 2 x Opus's measured mean) (pilot runbook step 4.3).
          Effort sweep (Haiku 5.5, thinking on): EFFORT_SWEEP_OUTPUT low/medium/high = 2,000 / 4,000 / 8,000 (assumed).
  worst   every request bills its full max_tokens.

READY-ORACLE-REV (FR-READY-ORACLE review, 2026-11-14):
  measured  a pilot run counts as a measurement only with <= 5% errors and >= 100 non-error requests, and (thinking
            tiers) a mean billed output of at least the answer length; otherwise it is reported as unusable and the
            plan keeps its assumptions (finding 1c). A submitted pilot whose run directory is missing is reported,
            not skipped (finding 2).
  bound     a batch whose output basis is not its own measurement (pilots, Sonnet, the effort sweep, Fable before
            its pilot) is bounded by its WORST case (every request at max_tokens) against the money actually left in
            the workspace (cap - ledger - committed - reserved rows of unfinished batches); expected costs still
            share the task caps (finding 3).
  reserved  the not-yet-run rows of a submitted, unfinished batch stay reserved until its batch_result.json is final
            (finding 6).
  paths     batch_result.json stores paths relative to the repository root (finding 2).

READY-ORACLE-REV2 (FR2-READY-ORACLE round-2 review, 2026-11-14):
  bound     a MEASURED row is bounded by a high quantile of its basis run, not by its mean: billed output per request
            min(max_tokens, max(1.5 x p95, maximum)) of the measured run (`out_tok_bound`); max_tokens itself is a fixed
            study setting and is not changed (finding 2a).
  basis     `measured_runs` prefers the latest settled main-stage run of a model (sub-run `main` of an expand-* batch,
            exit 0, settlement recorded) over its pilot (finding 2c).
  canary    a measured row of an always-thinking tier with >= CANARY_MIN_REQUESTS requests is sent in two tranches: a
            stratified canary of <= 10% of its requests first, then (after settlement) the remainder, only if the
            canary's measured cost per request is within the row's bound per request; the remainder is re-planned with
            the larger of the basis and the canary measurement (finding 2b; scripts/paid_batch.py).
  guard     the shared already-submitted guard sees used approvals bound to <any out-root>/<batch>/<sub-run>/run, not
            only out-roots named paid* (finding 4).
"""
from __future__ import annotations

import csv
import glob
import hashlib
import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .data import load_items
from .noncl import NONCLAUDE as NONCL_ID
from .noncl import VERSION_DOC
from .paid import ASSUMED_THINKING_OUTPUT, CHARS_PER_TOKEN, CLAUDE_DRIFT, NON_THINKING_OUTPUT, cache_multipliers, ops_env
from .paid import price_tier
from .paid import committed as committed_spend
from .paid import short_name, used_rows
from .prompt import render
from .settings import EFFORT_SWEEP_OUTPUT, THINKING_MODELS, effort_profile, settings_for
from .template_versions import run_template

ROOT = Path(__file__).resolve().parents[1]
DESIGN = "runs/2026-11-13/pairs/design_items.tsv"
ITEM_FILES = {
    "pilot": "runs/2026-11-13/pilot_paired_items.jsonl",
    "main": "runs/2026-11-13/main_paired_items.jsonl",
    "ext1000": "runs/2026-11-14/batch_items/ext1000_paired_items.jsonl",
    "gitbug": "runs/2026-11-14/batch_items/gitbug100_items.jsonl",
    "rq2": "runs/2026-11-14/batch_items/rq2_anon_items.jsonl",
    # FRESH-REV: fresh-probe-v3 (CC+CA set + paired set) and its matched same-pipeline pre-cutoff control
    # (fresh-control-v1), in paid-unit order (docs/fresh_exec_rules.md amendments 4, 5, 8; docs/fresh_probe.md §10).
    # Earlier: runs/2026-11-14/fresh_probe_v2/ (21 pairs, FRESH-PROBE-EXEC), runs/2026-11-14/fresh_probe/ (v1, 50).
    "fresh": "runs/2026-11-14/fresh_rev/probe_batch_items.jsonl",
}
# B2-BUILD (DD-121; an internal memo as changed by its review, changes C1-C8; deviation
# D27): the RQ2 re-run reaches its registered 400 records per variant in two submissions of ONE sample, the first
# (RQ2_FIRST_K + k') records per variant of the frozen file below: `rq2-anon` ran at RQ2_FIRST_K (sized by the D18
# shrink under the US$10 cap) and `rq2-anon-rest` sends records RQ2_FIRST_K+1 .. RQ2_FIRST_K+k' (lines 304-1,200 at full
# size). The file and its ids are pinned (items_meta.json of 2026-11-14, commit 872d3db) and re-hashed before planning
# and before every submission of the top-up (scripts/paid_batch.py; exit 4 on any difference).
RQ2_FIRST_K = 101
RQ2_ITEMS_SHA256 = "683e1ab3d52644ebcf3816bab8d830de1c4751df70b2a6791bb6846615ef3e35"
RQ2_IDS_SHA256 = "5d7d2598e2d20d411bb50ce88b4886d7c1b6e20f01c27cca3891d3a1cc407576"
RQ2_FULL_K = 400           # registered full size per variant (D18 item 3; rq2-anon k_full)
# U1-BUILD (DD-126, DD-127; an internal memo as changed by its review, changes C1-C8;
# deviation D28): the protocol §3.4 paid-tier unpaired run on Haiku 5.5, cls-v2. Every CC+CA and WC+CA record of the
# frozen <=1000 manifest (f4aedac), PV1-PV3, 129,321 requests, all or nothing, in 31 sub-runs of at most about 4,300
# requests, each its own registry batch `unpaired-haiku-NN` (one sub-run `u1`) with its own frozen items file
# (scripts/u1_items.py). Sub-run 1 is the stratified slice of DD-126 (the first 716 records of each scenario in manifest
# rank order, x PV1-PV3: 716 per scenario x PV cell); sub-runs 2-31 hold the rest of each scenario in 30 rank-order
# chunks. The meta file is pinned; each file's SHA-256, its ids' SHA-256 and its record count are re-checked against the
# meta before planning and before every submission (scripts/paid_batch.py; exit 4 on any difference).
U1_TASK = "P10-unpaired"
U1_ITEMS_DIR = "runs/2026-12-02/u1_items"
U1_META = f"{U1_ITEMS_DIR}/u1_items_meta.json"
U1_META_SHA256 = "4fc1b3a750aafb111ddaeb85b4247529c01726dd96c22135056878fb7cbc7d08"  # u1_items_meta.json (pinned)
U1_RECORDS = {"CC+CA": 21_125, "WC+CA": 21_982}   # manifest counts (sample_summary.tsv `selected`, HEADROOM-CHECK)
U1_FIRST_PER_SCENARIO = 716    # 716 x 2 x 3 = 4,296 requests in sub-run 1 (DD-126 C4 (i))
U1_REST_SUBRUNS = 30
U1_PVS = (1, 2, 3)


def _u1_sizes() -> tuple[int, ...]:
    """Records per U1 sub-run file (scripts/u1_items.py: sub-run 1, then the rest of each scenario in 30 near-equal
    contiguous chunks, the first len % 30 chunks one longer)."""
    rest = []
    for n in U1_RECORDS.values():
        q, r = divmod(n - U1_FIRST_PER_SCENARIO, U1_REST_SUBRUNS)
        rest.append([q + (1 if j < r else 0) for j in range(U1_REST_SUBRUNS)])
    return (2 * U1_FIRST_PER_SCENARIO,) + tuple(a + b for a, b in zip(*rest))


U1_SIZES = _u1_sizes()
U1_KEYS = tuple(f"u1-{i:02d}" for i in range(1, len(U1_SIZES) + 1))
U1_NAMES = tuple(f"unpaired-haiku-{i:02d}" for i in range(1, len(U1_SIZES) + 1))
U1_FIRST = U1_NAMES[0]
U1_SUBRUN = "u1"               # sub-run directory name of every U1 batch
U1_REQUESTS = 3 * sum(U1_SIZES)  # 129,321
# DD-127 (HEADROOM-DDC-REV C5): the oracle ledger ceiling C. CACHEWRITE-FIX (2026-12-03): C = the oracle cap_usd of
# the budget config, 1:1, rounded to 6 decimals (before: the cap x 60.177251 / 71.830809, DD-127's frozen
# ledger-to-Console reading, gone since the correcting ledger rows of 2026-12-03 (D30) make the ledger equal billing).
# C follows the cap, so moving money to oracle by editing the cap lines raises it (CEILING-FROM-CAP). The same rule as
# ops/budget_check.py oracle_ledger_ceiling_usd (a test pins them equal); the planner reads the cap from the same
# budget.yaml budget_check reads. The planner's hard limit of a U1 batch is
# min(workspace cap, C) - oracle ledger spend - committed rows - bounds of unfinished batches (task_limit), so the
# bounds of every U1 batch not yet submitted must fit under it together (all or nothing, DD-126 C4 (i)/(iii));
# ops/budget_check.py refuses each submission whose bound does not fit (WS-CEILING). The ceiling only refuses a U1
# batch (k_min = k_full: allocate() cannot shrink it).


def oracle_ledger_ceiling_usd(cfg: dict) -> float:
    """DD-127's C for the budget config `cfg` (ops/budget.yaml): the oracle cap_usd, 1:1, rounded to 6 decimals, as
    ops/budget_check.py oracle_ledger_ceiling_usd (CACHEWRITE-FIX)."""
    return round(float(cfg["workspaces"]["oracle"]["cap_usd"]), 6)


CEILING_TASKS = (U1_TASK,)
# DD-126 C4 (i), (iv): last NZ day of sub-run 1's submission and of every U1 submission (real runs only)
U1_FIRST_LAST_DAY = "2026-12-05"
U1_LAST_DAY = "2026-12-06"
ITEM_FILES.update({k: f"{U1_ITEMS_DIR}/u1_{i:02d}.jsonl" for i, k in enumerate(U1_KEYS, 1)})
FRESH_PAIRS = 21           # pairs in fresh-probe-v2 (kept for its tests; the batches read the unit file above)
FRESH_UNITS = 103          # units in probe_batch_items_meta.json (one fresh pair + its matched control pair, if any)
FRESH_MATCHED_UNITS = 41   # matched units (listed first in the unit file, amendment 8); FRESH-AMEND floor of a shrinkable
                           # fresh batch: it runs all 41 or nothing (docs/fresh_exec_rules.md amendment 9, R-finding 3)
ANSWER_TOKENS = 5          # visible one-word answer inside the billed output of a thinking request
MIN_MEASURED_REQUESTS = 100   # READY-ORACLE-REV finding 1c: fewer non-error requests -> keep the plan assumptions
MAX_MEASURED_ERROR_RATE = 0.05
BOUND_P95_FACTOR = 1.5        # READY-ORACLE-REV2 finding 2a: bound output = min(max_tokens, max(1.5 x p95, maximum))
CANARY_SHARE = 0.10           # finding 2b: first tranche <= 10% of a measured thinking row's requests
CANARY_MIN_REQUESTS = 100     # rows with fewer requests go in one tranche (bounded by the quantile bound only)
MAIN_STAGE_SUBRUN = "main"    # finding 2c: sub-run whose settled run may replace the pilot as a model's basis
REPEAT_PAIRS = 30          # protocol §5.5: repeat 10% of the main pairs at PV1
HAIKU, SONNET, OPUS, FABLE = ("anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-5",
                              "anthropic/claude-opus-5-5", "anthropic/claude-fable-5-2")
# DD-006 / D20: the comparator sends deepseek-flash (the retired placeholder deepseek/deepseek-chat is never sent).
# ORACLE-SEQ-FIX (2026-12-01): written as a literal because ops/owner_1120.py item 44 reads this line as text
# (`NONCLAUDE = "<provider>/<id>"`); the alias form `NONCLAUDE = NONCL_ID` did not match, so the check fell back to
# its 2026-11-16 default `deepseek-chat` although the runner already sent deepseek-flash. Must equal noncl.NONCLAUDE.
NONCLAUDE = "deepseek/deepseek-flash"
if NONCLAUDE != NONCL_ID:  # one id in one place: noncl.py is the source, this line its text-readable copy
    raise ImportError(f"oracle_cls.batches.NONCLAUDE {NONCLAUDE!r} != oracle_cls.noncl.NONCLAUDE {NONCL_ID!r}")
# Task caps (ops/tasks.yaml budget_usd; P9 step 5 = PLAN P9 "花费上限 $10"). None = set by the owner (own account).
# P9-CAP-15 (2026-12-02; owner note 2026-12-02 03:26 NZDT): P9-step5 raised from 10.0 to
# 15.0 so rq2-anon keeps its registered size (no shrink) after its canary measured longer outputs than planned;
# decided before any RQ2 result was read; the oracle workspace cap (US$115) is unchanged (docs/deviations.md D25).
TASK_CAPS = {"P10-pilot": 25.0, "P10-expand": 90.0, "P9-step5": 15.0, "P10-noncl": None, "FRESH-PROBE": 5.0,
             # LAYER2-RUN-PREP: the layer-2 rerun has its own workspace `layer2` and runner (scripts/layer2_run.py, not
             # an Inspect batch of BATCHES); cap US$45 by the owner's note of 2026-11-17 ~22:35 (oracle_cls.layer2.CAP_USD)
             "LAYER2-RUN": 45.0,
             # U1-BUILD (DD-126): no task cap of its own (None): bound by the oracle workspace's money left (D26) under
             # the DD-127 ceiling (oracle_ledger_ceiling_usd); not an owner-set cap and no cap is raised
             U1_TASK: None}
# NONBINDING-TASK-CAPS (B1-TASKCAP, 2026-12-02; owner standing authorisation 2026-12-02 13:49 NZDT item 1, to the end
# of 11 December 2026 NZ; build B1 of the spend plan of 2026-12-02; deviation D26):
# "A task cap does not pause a step while the workspace cap has room; sample sizes stay at their registered values."
# The values above stay as recorded and still size the RESERVED_TASKS / LEFTOVER_ONLY hold-backs; only the task's own
# cap term in task_limit() stops binding, so the limit is the workspace's money left. allocate(), the shrink order,
# floors, k_full, the bound check against the money left in the workspace (hard_limit), the canary and
# ops/budget_check.py are unchanged. DATED END: the switch serves the owner's standing authorisation, which runs to the
# end of 11 December 2026 NZ; after that the caps bind again by reverting this line to True (a later task, recorded in
# the 10 December closing summary; D26). Reversal at any time: set this to True.
# B1-REVERT (2026-12-07 22:56 NZDT; owner note 2026-12-07 item 2, due 12 December): the switch has ended; every paid step
# of the authorisation is final (ops/budget_check.py ceiling: unsettled 0) and the owner's note of 2026-12-07 17:23 item 4
# allows no further spend, so the task caps bind again from this commit (D26, dated end note).
TASK_CAPS_BIND = True
# Oracle-workspace tasks whose cap is held back while they have no submitted batch, when another task is planned.
# B-GEN-PILOT is deliberately absent: it may only use what is left after classification (owner 2026-11-14 ~01:15).
RESERVED_TASKS = {"oracle": ["P10-pilot", "P9-step5"]}
# Leftover-only tasks (PLAN "额度还用不完时" list: run only on credit the core tasks leave unused). While any batch of the
# listed core tasks is still open (neither submitted nor settled as "not run: allocated size 0"), the unspent cap of
# that core task is held back, so a leftover task can never take money a core batch could still use; once the core is
# settled only its actual spend counts. FRESH-PROBE-PREP (2026-11-14): PLAN item 4, after items 2-3 (P10-expand incl.
# the effort sweep) and the RQ2 re-run.
LEFTOVER_ONLY = {"FRESH-PROBE": ("P10-pilot", "P10-expand", "P9-step5")}


def rel(p: str | Path) -> str:
    """Path as stored in batch_result.json: relative to the repository root when inside it (READY-ORACLE-REV finding 2:
    a pilot run in a task worktree stays readable after the branch is integrated and the worktree removed)."""
    p = Path(p)
    try:
        return str(p.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(p)


def absp(p: str | Path) -> Path:
    """Inverse of rel(): stored relative paths resolve against this checkout's root; absolute paths stay as they are."""
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


@dataclass(frozen=True)
class SubRun:
    name: str                 # sub-run directory name
    items: str                # item-set key (see request_items)
    pvs: tuple[int, ...]
    effort: str | None = None  # effort-sweep profile (settings.effort_profile); None = fixed settings


@dataclass(frozen=True)
class Batch:
    name: str
    task: str
    workspace: str
    model: str
    purpose: str
    unit: str
    k_full: int
    k_min: int
    subruns: tuple[SubRun, ...]
    submit_order: int
    shrink_order: int          # within the task: lower shrinks first (PLAN: Sonnet, Opus first, Fable last)
    batch_api: bool = True
    split: str = "exploratory"
    stages: tuple[str, ...] = ("main",)
    owner_block: str | None = None   # real run impossible until the owner acts (C-level), even after 11/20
    note: str = ""
    requires: tuple[str, ...] = ()   # batches that must have finished first (real runs)
    requires_h2: bool = False        # ... and passed the decode gate H2 (protocol §9; runbook §6, §8)
    k_run_min: int = 0               # FRESH-AMEND: allowed sizes are 0 or >= k_run_min (a smaller run cannot carry the
                                     # batch's purpose: fresh-sonnet / fresh-opus run all matched units or nothing)
    version_doc: str | None = None   # DD-006 C3 (ORACLE-NONCL-PREP): documentation page whose MODEL VERSION cell is read
                                     # before and after every sub-run (oracle_cls/noncl.py; scripts/paid_batch.py)
    superseded_by: str | None = None  # PAID-FORMAT (DD-103): a cls-v1 pilot replaced by its cls-v2 batch; never planned as
                                      # pending, never sent again (scripts/paid_batch.py refuses a real run, exit 4)
    skip: int = 0                     # X3 (DD-134): unit pairs_next only: pairs of every repository already sent


MAIN_SUBRUNS = (SubRun("main", "main", (1, 2, 3)), SubRun("repeat", "repeat", (1,)))
# PAID-PERMODEL (D24; owner decision 2026-12-01 19:33 NZDT, amending DD-103 / PAID-FORMAT review C2): each model
# proceeds only if its own cls-v2 pilot finished with H2 passed and template cls-v2 recorded. Every post-pilot Claude
# batch requires PILOT_OF[its model] and nothing else; the comparator has no pilot gate (its own conditions only).
# The cls-v1 pilots (V1_PILOTS) stay registered so their results stay readable; they cannot be sent again, open no
# batch and are never a token basis.
V1_PILOTS = ("pilot-haiku", "pilot-opus", "pilot-fable")
PILOT_OF = {HAIKU: "pilot2-haiku", OPUS: "pilot2-opus", FABLE: "pilot2-fable", SONNET: "pilot2-sonnet"}
PILOTS = tuple(PILOT_OF.values())  # the cls-v2 pilots: the token basis (measured_runs), no longer a gate as a set
# Models recorded as not measured (D24): the model's post-pilot batches are never planned, never sent, take no
# budget share and count as settled. Its pilot runs and gate results stay as data. A model is added here only by a
# dated commit citing D24, when its own cls-v2 pilot did not pass H2 after its audit.
NOT_MEASURED = {FABLE: "not measured: decode gate H2 not passed under cls-v1 and under cls-v2 (parse-failure limit "
                       "(b) only); owner decision 2026-12-01 19:33 NZDT; docs/deviations.md D24",
                # SONNET-NM-ORACLE, 2026-12-02: pilot2-sonnet failed H2 after its blind two-model audit and the
                # re-scores, nothing pending; added under the delegated reading DD-114 (decided before any Sonnet output)
                SONNET: "not measured: decode gate H2 not passed under cls-v2 after its audit (parse-failure limit (b) "
                        "and truncation limit (c); not piloted under cls-v1); delegated reading DD-114, recorded "
                        "2026-12-02; docs/deviations.md D24"}


def own_pilot(model: str) -> tuple[str, ...]:
    return (PILOT_OF[model],)

BATCHES: dict[str, Batch] = {b.name: b for b in [
    # --- P10-pilot (PLAN P10 step 2; protocol §5.2 pilot stage; runbook order Haiku -> Opus -> re-check -> Fable)
    Batch("pilot-haiku", "P10-pilot", "oracle", HAIKU, "B-LADDER pilot: tokens, refusal / truncation / parse rates (H2)",
          "pilot_pairs", 13, 5, (SubRun("pilot", "pilot", (0, 1, 2, 3)),), 1, 1, stages=("pilot",),
          superseded_by="pilot2-haiku"),
    Batch("pilot-opus", "P10-pilot", "oracle", OPUS, "B-LADDER pilot: tokens incl. thinking, refusal / truncation / parse rates",
          "pilot_pairs", 13, 5, (SubRun("pilot", "pilot", (1, 2, 3)),), 2, 2, stages=("pilot",),
          superseded_by="pilot2-opus"),
    Batch("pilot-fable", "P10-pilot", "oracle", FABLE, "B-LADDER pilot: Fable thinking tokens (sized with Opus's measured thinking)",
          "pilot_pairs", 13, 5, (SubRun("pilot", "pilot", (1, 2, 3)),), 3, 3, stages=("pilot",),
          requires=("pilot-opus",), superseded_by="pilot2-fable"),
    # --- P10-pilot under template cls-v2 (PAID-FORMAT, DD-103; D23): copies of the three cls-v1 pilots (same items, PVs,
    # settings, unit, size, floor and sub-run), runbook order Haiku -> Opus -> Fable
    Batch("pilot2-haiku", "P10-pilot", "oracle", HAIKU,
          "B-LADDER pilot under template cls-v2 (D23): parse, truncation and refusal rates for gate H2; tokens",
          "pilot_pairs", 13, 5, (SubRun("pilot", "pilot", (0, 1, 2, 3)),), 4, 4, stages=("pilot",)),
    Batch("pilot2-opus", "P10-pilot", "oracle", OPUS,
          "B-LADDER pilot under template cls-v2 (D23): parse, truncation and refusal rates for gate H2; tokens",
          "pilot_pairs", 13, 5, (SubRun("pilot", "pilot", (1, 2, 3)),), 5, 5, stages=("pilot",)),
    Batch("pilot2-fable", "P10-pilot", "oracle", FABLE,
          "B-LADDER pilot under template cls-v2 (D23): parse, truncation and refusal rates for gate H2; tokens",
          "pilot_pairs", 13, 5, (SubRun("pilot", "pilot", (1, 2, 3)),), 6, 6, stages=("pilot",),
          requires=("pilot2-opus",)),
    # PAID-PERMODEL (D24): Sonnet 5.5 gets a cls-v2 pilot of its own (same items, PVs, size, floor and sub-run as the
    # other non-Haiku pilots; Sonnet's registered settings); its later batches wait on this gate and take its tokens
    Batch("pilot2-sonnet", "P10-pilot", "oracle", SONNET,
          "B-LADDER pilot under template cls-v2 (D23, D24): parse, truncation and refusal rates for gate H2; tokens",
          "pilot_pairs", 13, 5, (SubRun("pilot", "pilot", (1, 2, 3)),), 7, 7, stages=("pilot",)),
    # --- P10-expand (PLAN P10 steps 3-4; protocol §5.2 main / ext1000 / GitBug / PV0, §5.5 repeat)
    Batch("expand-haiku", "P10-expand", "oracle", HAIKU,
          "B-LADDER main + Haiku extension to 1,000 pairs + PV0 control + GitBug-Java stratum", "pairs_per_repo", 0, 2,
          MAIN_SUBRUNS + (SubRun("ext1000", "ext1000", (1, 2, 3)), SubRun("pv0", "pv0", (0,)),
                          SubRun("gitbug", "gitbug", (1, 2, 3))), 1, 6, stages=("main", "ext1000"),
          requires=own_pilot(HAIKU), requires_h2=True,
          note="shrinks only after Fable: it costs ~1% of the task, so shrinking it frees almost nothing"),
    Batch("expand-sonnet", "P10-expand", "oracle", SONNET, "B-LADDER main stage (own cls-v2 pilot, D24)",
          "pairs_per_repo", 0, 2, MAIN_SUBRUNS, 2, 2, requires=own_pilot(SONNET), requires_h2=True),  # D24: not run (NOT_MEASURED, 2026-12-02)
    Batch("expand-opus", "P10-expand", "oracle", OPUS, "B-LADDER main stage", "pairs_per_repo", 0, 2, MAIN_SUBRUNS, 3, 3,
          requires=own_pilot(OPUS), requires_h2=True),
    Batch("expand-fable", "P10-expand", "oracle", FABLE, "B-LADDER main stage (shrinks last)", "pairs_per_repo", 0, 2,
          MAIN_SUBRUNS, 4, 5, requires=own_pilot(FABLE), requires_h2=True),  # D24: not run (NOT_MEASURED)
    Batch("expand-effort", "P10-expand", "oracle", HAIKU,
          "PLAN P10 step 4: accuracy-cost frontier over effort (Haiku thinking off in main vs on at low/medium/high)",
          "pairs_per_repo", 2, 0, tuple(SubRun(f"effort-{e}", "main", (1,), e) for e in ("low", "medium", "high")),
          5, 1, requires=own_pilot(HAIKU), requires_h2=True, note="secondary analysis: shrinks / drops first (k=0 = not run)"),
    # --- P9 step 5 (PLAN P9 step 5: RQ2 anonymisation on one Claude model, Batches, cap $10; $15 since the owner
    # note of 2026-12-02 03:26 NZDT, D25)
    Batch("rq2-anon", "P9-step5", "oracle", OPUS,
          "P9 step 5: RQ2 test-name / variable anonymisation (package variants) on a contemporary model",
          "per_variant", 400, 25, (SubRun("rq2", "rq2", (1, 2, 3)),), 1, 1, stages=("rq2",),
          requires=own_pilot(OPUS), requires_h2=True,  # PLAN P9 step 5 + D24: needs the Opus cls-v2 pilot with H2 passed
          note="400 records per variant = ~1,200 records (PLAN); shrunk to the task cap in equal records per variant "
               "($10 in PLAN; $15 since the owner note of 2026-12-02 03:26 NZDT, D25)"),
    # B2-BUILD (DD-121, D27): the top-up of records RQ2_FIRST_K+1 .. 400 per variant, read with the k = RQ2_FIRST_K
    # rq2-anon run as ONE registered sample. Floor 0 (it never stands alone); shrinks from record 400 downward in equal
    # records per variant (allocate, unchanged); its submission depends on the Opus cls-v2 pilot gate only, plus two
    # non-outcome fields of the first run (final, k = RQ2_FIRST_K: rq2_rest_problem, checked in scripts/paid_batch.py)
    Batch("rq2-anon-rest", "P9-step5", "oracle", OPUS,
          "P9 step 5 top-up (D27): records 102-400 per variant of the frozen RQ2 file, one sample with the k = 101 "
          "rq2-anon run", "per_variant", RQ2_FULL_K - RQ2_FIRST_K, 0, (SubRun("rq2", "rq2rest", (1, 2, 3)),), 2, 2,
          stages=("rq2",), requires=own_pilot(OPUS), requires_h2=True,
          note="D27 (DD-121): same frozen file (hashes pinned), model, settings, PVs and template as rq2-anon; pooled "
               "only when final at its planned size (scripts/analyse_rq2.py)"),
    # --- P10 step 6: contemporary non-Claude comparator (own account, own preset cap)
    # --- PLAN "额度还用不完时" item 4: post-cutoff fresh-sample probe (FRESH-PROBE-PREP; docs/fresh_probe.md). Since
    # FRESH-REV every batch runs the fresh items AND their matched same-pipeline pre-cutoff control in the same batch
    # (review finding 5): unit = one fresh pair (CC+CA, + WC+CA if paired) + its matched control pair; matched
    # units first (amendment 8). Leftover-only (LEFTOVER_ONLY). Rebalanced: Haiku runs the full set (floor = full),
    # Opus shrinks first, then Sonnet.
    # FRESH-AMEND (amendment 9; round-2 review findings 3 and 6): (a) floor rule: Sonnet and Opus run only if the limit
    # covers all 41 matched units (k_run_min), else size 0 (it ends as "not run: allocated size 0", below the matched set); (b) each fresh batch
    # requires its own tier's cls-v2 pilot to have finished and passed decode gate H2 (amendment 11); (c) no fresh batch requires another fresh batch: submitting fresh-sonnet /
    # fresh-opus depends on the budget limit only (allocate / task_limit), never on what fresh-haiku shows (allocation
    # reads pilot measurements only, `measured_runs`).
    Batch("fresh-haiku", "FRESH-PROBE", "oracle", HAIKU,
          "fresh probe v3 + matched pre-cutoff control, Haiku (full size)",
          "fresh_units", FRESH_UNITS, FRESH_UNITS, (SubRun("fresh", "fresh", (1, 2, 3)),), 1, 3, stages=("fresh",),
          note="leftover-only: the probe takes only what P10-pilot / P10-expand / P9-step5 leave unused",
          requires=own_pilot(HAIKU), requires_h2=True),
    Batch("fresh-sonnet", "FRESH-PROBE", "oracle", SONNET, "fresh probe v3 + matched pre-cutoff control, Sonnet",
          "fresh_units", FRESH_UNITS, 0, (SubRun("fresh", "fresh", (1, 2, 3)),), 2, 2, stages=("fresh",),
          requires=own_pilot(SONNET), requires_h2=True, k_run_min=FRESH_MATCHED_UNITS,
          note="runs all 41 matched units or nothing (FRESH-AMEND floor rule)"),  # D24: not run (NOT_MEASURED, 2026-12-02)
    Batch("fresh-opus", "FRESH-PROBE", "oracle", OPUS,
          "fresh probe v3 + matched pre-cutoff control, Opus (always thinking; shrinks first)",
          "fresh_units", FRESH_UNITS, 0, (SubRun("fresh", "fresh", (1, 2, 3)),), 3, 1, stages=("fresh",),
          requires=own_pilot(OPUS), requires_h2=True, k_run_min=FRESH_MATCHED_UNITS,
          note="runs all 41 matched units or nothing (FRESH-AMEND floor rule; Fable round-2 finding 3)"),
    Batch("noncl-comparator", "P10-noncl", "noncl", NONCLAUDE,
          "PLAN P10 step 6: contemporary non-Claude comparator on the main stage (label: contemporary model)",
          "pairs_per_repo", 0, 2, MAIN_SUBRUNS, 1, 1, batch_api=False, version_doc=VERSION_DOC,
          owner_block="owner opens a capped account, confirms that it exposes the id sent (deepseek-flash; DD-006 "
                      "§4.5 fallback order otherwise) and its price, and adds the model and a `noncl` workspace (cap) "
                      "to ops/budget.yaml (C-level); until then budget_check cannot approve it"),
    # --- U1-BUILD (DD-126, DD-127; D28): protocol §3.4 paid-tier unpaired run, Haiku 5.5, cls-v2, all or nothing. One
    # batch per sub-run (each its own frozen file and hash, its own approval and lock), so the remainder can be sent back
    # to back (scripts/u1_set.py) while each sub-run is still checked at its own bound. k_full = k_min = k_run_min = the
    # file's record count: sizes are 0 or full (a shrunk set is not the registered "in full"). Shrinks never: the
    # DD-127 ceiling only refuses.
    *[Batch(name, U1_TASK, "oracle", HAIKU,
            "protocol §3.4 secondary analysis, paid tier: unpaired paper-style Δ, every CC+CA and WC+CA record of the "
            f"frozen <=1000 manifest (U1 sub-run {i} of {len(U1_NAMES)}; DD-126, D28)",
            "u1_records", n, n, (SubRun(U1_SUBRUN, key, U1_PVS),), i, 1, stages=("u1",),
            requires=own_pilot(HAIKU), requires_h2=True, k_run_min=n,
            note=("stratified slice: the first 716 records of each scenario in manifest rank order (DD-126 C4 (i))"
                  if i == 1 else "remainder: re-planned on the larger cost per request of sub-run 1 per cell "
                  "(DD-126 C4 (ii)); sent back to back after the whole-remainder check (scripts/u1_set.py)"))
      for i, (name, key, n) in enumerate(zip(U1_NAMES, U1_KEYS, U1_SIZES), 1)],
]}


# ----------------------------------------------------------------------------- design and item sets
@lru_cache(maxsize=None)
def _design() -> tuple[dict, dict]:
    """(pairs[stage][repo] -> [pair_id in design order], pair_of[item_id] -> pair_id)."""
    pairs: dict[str, dict[str, list[str]]] = {}
    pair_of: dict[str, str] = {}
    with open(ROOT / DESIGN, newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            lst = pairs.setdefault(r["stage"], {}).setdefault(r["repo"], [])
            if not lst or lst[-1] != r["pair_id"]:
                if r["pair_id"] not in lst:
                    lst.append(r["pair_id"])
            pair_of[r["item_id"]] = r["pair_id"]
    return pairs, pair_of


@lru_cache(maxsize=None)
def _items(key: str) -> tuple[dict, ...]:
    return tuple(load_items(ROOT / ITEM_FILES[key]))


@lru_cache(maxsize=None)
def chars_table(key: str) -> dict[str, dict[int, int]]:
    return {it["id"]: {pv: len(render(it, pv)) for pv in (0, 1, 2, 3)} for it in _items(key)}


def k_full(b: Batch) -> int:
    if b.k_full:
        return b.k_full
    pairs, _ = _design()
    return max(sum(len(pairs[s].get(repo, [])) for s in b.stages) for repo in pairs["main"])


PAIRS_NEXT_SALT = "X3"  # X3 (DD-134): repository order of unit pairs_next = ascending sha256("X3|<repo>")


def pairs_next_order(stage: str) -> list[str]:
    """X3 (DD-134): the repositories of `stage` in ascending hex SHA-256 of the UTF-8 string "X3|<repo>"."""
    pairs, _ = _design()
    return sorted(pairs[stage], key=lambda r: hashlib.sha256(f"{PAIRS_NEXT_SALT}|{r}".encode("utf-8")).hexdigest())


def pairs_next_sequence(stage: str, skip: int) -> list[str]:
    """X3 (DD-134): every pair of `stage` beyond the first `skip` of its repository, rank by rank across the
    repositories in pairs_next_order (a repository with no pair left is passed over)."""
    pairs, _ = _design()
    lanes = [pairs[stage][repo][skip:] for repo in pairs_next_order(stage)]
    seq: list[str] = []
    for rank in range(max((len(x) for x in lanes), default=0)):
        seq += [lane[rank] for lane in lanes if rank < len(lane)]
    return seq


def retained_pairs(b: Batch, k: int) -> list[str]:
    """Pair ids kept at size k, in design order (stage by stage, repository by repository); unit pairs_next (X3):
    the first k pairs of its sequence, in sequence order."""
    pairs, _ = _design()
    if b.unit == "pairs_next":  # X3 (DD-134): the one added branch; every other unit is unchanged
        (stage,) = b.stages
        return pairs_next_sequence(stage, b.skip)[:k]
    if b.unit == "pilot_pairs":
        order = [p for repo in pairs["pilot"] for p in pairs["pilot"][repo]]
        return order[:k]
    if b.unit != "pairs_per_repo":
        return []
    keep: set[str] = set()
    for repo in pairs["main"]:
        seq = [p for s in b.stages for p in pairs[s].get(repo, [])]
        keep.update(seq[:k])
    return [p for s in b.stages for repo in pairs[s] for p in pairs[s][repo] if p in keep]


def request_items(b: Batch, sub: SubRun, k: int) -> list[dict]:
    """Items of one sub-run at size k (file order preserved)."""
    _, pair_of = _design()
    if sub.items == "rq2":
        return list(_items("rq2")[: 3 * k])
    if sub.items == "rq2rest":  # B2 (D27): records RQ2_FIRST_K+1 .. RQ2_FIRST_K+k of each variant, same file and order
        return list(_items("rq2")[3 * RQ2_FIRST_K: 3 * (RQ2_FIRST_K + k)])
    if sub.items in U1_KEYS:  # U1 (DD-126): the whole frozen file, or nothing (sizes are 0 or full)
        return list(_items(sub.items)[:k])
    if sub.items == "gitbug":
        return list(_items("gitbug"))
    if sub.items == "fresh":
        # the first k units of the unit file's order (matched units first; a unit = a fresh pair + its control pair)
        keep = set(list(dict.fromkeys(it["fresh_unit"] for it in _items("fresh")))[:k])
        return [it for it in _items("fresh") if it.get("fresh_unit") in keep]
    keep = set(retained_pairs(b, k))
    if sub.items in ("pilot", "main", "ext1000"):
        return [it for it in _items(sub.items) if pair_of.get(it["id"]) in keep]
    if sub.items == "repeat":
        main_pairs = [p for p in retained_pairs(b, k) if p in _main_pair_set()]
        rep = set(main_pairs[:: max(1, len(main_pairs) // REPEAT_PAIRS)][:REPEAT_PAIRS])
        return [it for it in _items("main") if pair_of.get(it["id"]) in rep and it["scenario"] in ("CC+CA", "WC+CA")]
    if sub.items == "pv0":
        return [it for s in ("main", "ext1000") if s in b.stages for it in _items(s)
                if pair_of.get(it["id"]) in keep and it["scenario"] == "CC+CA"]
    raise KeyError(sub.items)


@lru_cache(maxsize=None)
def _main_pair_set() -> frozenset:
    pairs, _ = _design()
    return frozenset(p for repo in pairs["main"] for p in pairs["main"][repo])


# ----------------------------------------------------------------------------- settings, tokens, cost
def subrun_settings(b: Batch, sub: SubRun) -> dict:
    return effort_profile(b.model, sub.effort) if sub.effort else settings_for(b.model)


def is_thinking(b: Batch, sub: SubRun) -> bool:
    return bool(sub.effort) or b.model in THINKING_MODELS


def quantile(xs: list[float], q: float) -> float | None:
    """Nearest-rank quantile (no interpolation): the smallest value with at least q of the values at or below it."""
    if not xs:
        return None
    s = sorted(xs)
    rank = math.ceil(round(q * len(s), 9))  # nearest rank, 1-based
    return float(s[max(0, min(len(s), rank) - 1)])


def measure_rows(rows: list[dict], run: str | Path | None = None) -> dict:
    """Measured tokens of sample rows (samples.tsv dicts): per-PV Claude input tokens per prompt character, mean
    billed output and thinking per request, outcome rates, and (READY-ORACLE-REV2 finding 2a) the per-request p95 and
    maximum of billed output of the non-error requests. Same reading as scripts/ladder_budget.py."""
    by_pv: dict[int, dict] = {}
    oc: dict[str, int] = {}
    outs: list[float] = []
    for r in rows:
        oc[r["outcome"]] = oc.get(r["outcome"], 0) + 1
        if r["outcome"] == "error" or not r["prompt_chars"]:
            continue
        d = by_pv.setdefault(int(r["pv"]), dict(chars=0, tokens=0, out=0, think=0, n=0))
        d["chars"] += int(r["prompt_chars"])
        d["tokens"] += int(r["input_tokens"] or 0)
        d["out"] += int(r["output_tokens"] or 0)
        d["think"] += int(r["reasoning_tokens"] or 0)
        d["n"] += 1
        outs.append(float(int(r["output_tokens"] or 0)))
    n = sum(oc.values())
    nn = sum(d["n"] for d in by_pv.values())
    return dict(run=None if run is None else str(run), n=n, n_nonerror=nn, outcomes=oc,
                tokens_per_char={pv: d["tokens"] / d["chars"] for pv, d in by_pv.items() if d["chars"]},
                mean_billed_output=sum(d["out"] for d in by_pv.values()) / max(1, nn),
                p95_billed_output=quantile(outs, 0.95), max_billed_output=max(outs) if outs else None,
                mean_thinking=sum(d["think"] for d in by_pv.values()) / max(1, nn),
                refusal_rate=oc.get("refusal", 0) / max(1, n - oc.get("error", 0)),
                truncation_rate=oc.get("truncated", 0) / max(1, n - oc.get("error", 0)),
                error_rate=oc.get("error", 0) / max(1, n) if n else 1.0)


def measure(run: str | Path) -> dict:
    """Measured tokens of one finished run dir (its samples.tsv); see measure_rows."""
    run = Path(run)
    with open(run / "samples.tsv", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return measure_rows(rows, run)


def output_bound(m: dict, max_tokens: int) -> float | None:
    """Billed output per request a measured row is bounded by (finding 2a): min(max_tokens, max(1.5 x p95, maximum))
    of its basis run. None if the measurement has no quantiles (then the row counts at its worst case)."""
    p95, mx = m.get("p95_billed_output"), m.get("max_billed_output")
    if p95 is None or mx is None:
        return None
    return float(min(max_tokens, max(BOUND_P95_FACTOR * float(p95), float(mx))))


def measurement_problem(m: dict | None, model: str) -> str | None:
    """Why a measurement must not size a plan (None = usable). READY-ORACLE-REV finding 1c."""
    if m is None:
        return "no measurement"
    if m.get("problem"):
        return m["problem"]
    if m.get("error_rate", 1.0) > MAX_MEASURED_ERROR_RATE:
        return f"error rate {m.get('error_rate', 1.0):.1%} > {MAX_MEASURED_ERROR_RATE:.0%}"
    if m.get("n_nonerror", 0) < MIN_MEASURED_REQUESTS:
        return f"{m.get('n_nonerror', 0)} non-error requests < {MIN_MEASURED_REQUESTS}"
    if model in THINKING_MODELS and m.get("mean_billed_output", 0.0) < ANSWER_TOKENS:
        return (f"thinking tier with mean billed output {m.get('mean_billed_output', 0.0):.1f} < the answer length "
                f"{ANSWER_TOKENS}")
    return None


def usable(meas: dict[str, dict], model: str) -> dict | None:
    """The measurement of `model` if it may size a plan, else None (the plan keeps its assumptions)."""
    m = meas.get(model)
    return m if m is not None and measurement_problem(m, model) is None else None


def token_basis(b: Batch, sub: SubRun, meas: dict[str, dict]) -> dict:
    """tokens per character per PV and expected billed output per request for one sub-run, with its source."""
    default_tpc = {pv: CLAUDE_DRIFT / CHARS_PER_TOKEN[pv] for pv in (0, 1, 2, 3)}
    meas = {k: m for k, m in meas.items() if usable(meas, k)}  # unusable measurements never size a plan (1c)
    claude = [m for k, m in meas.items() if k.startswith("anthropic/")]
    own = f"measured ({meas[b.model].get('basis') or 'pilot'})" if b.model in meas else None
    if b.model in meas:
        tpc = {pv: meas[b.model]["tokens_per_char"].get(pv) or default_tpc[pv] for pv in (0, 1, 2, 3)}
        src_in = own
    elif b.model.startswith("anthropic/") and claude:
        tpc = {pv: max([m["tokens_per_char"].get(pv, 0) for m in claude] + [0]) or default_tpc[pv] for pv in (0, 1, 2, 3)}
        src_in = "largest measured pilot tier"
    else:
        tpc, src_in = default_tpc, "Qwen-calibrated chars/token x 1.3"
    cfg = subrun_settings(b, sub)
    out_bound = None  # READY-ORACLE-REV2 finding 2a: only a row with its own measurement gets a quantile bound
    if sub.effort:
        out, src_out = min(EFFORT_SWEEP_OUTPUT[sub.effort], cfg["max_tokens"]), f"assumed (effort {sub.effort})"
    elif b.model in THINKING_MODELS:
        if b.model in meas:
            out, src_out = meas[b.model]["mean_billed_output"], own
            out_bound = output_bound(meas[b.model], cfg["max_tokens"])
        elif b.model == FABLE and OPUS in meas:
            out = max(ASSUMED_THINKING_OUTPUT, 2 * meas[OPUS]["mean_billed_output"])
            src_out = "max(2,000, 2 x Opus measured)"
        else:
            out, src_out = ASSUMED_THINKING_OUTPUT, "assumed 2,000 (PLAN: thinking +1-2K)"
    else:
        if b.model in meas:
            out, src_out = max(1.0, meas[b.model]["mean_billed_output"]), own
            out_bound = output_bound(meas[b.model], cfg["max_tokens"])
        elif HAIKU in meas and b.model.startswith("anthropic/"):
            out, src_out = max(float(NON_THINKING_OUTPUT), meas[HAIKU]["mean_billed_output"]), "Haiku measured (no pilot)"
        else:
            out, src_out = float(NON_THINKING_OUTPUT), "assumed 5 (one word)"
    if out_bound is not None:
        out_bound = max(out_bound, float(out))
    return dict(tpc=tpc, out=float(out), out_bound=out_bound, src_in=src_in, src_out=src_out,
                max_tokens=cfg["max_tokens"])


def subrun_plan(b: Batch, sub: SubRun, k: int, meas: dict[str, dict]) -> dict:
    items = request_items(b, sub, k)
    tb = token_basis(b, sub, meas)
    # B2-REV C5: the item-set key of a sub-run maps to its ITEM_FILES key (rq2rest is a slice of the rq2 file)
    key = {"repeat": "main", "pv0": None, "rq2rest": "rq2"}.get(sub.items, sub.items)
    tin = 0.0
    tmax = 0.0
    for it in items:
        src = key or ("main" if it["id"] in chars_table("main") else "ext1000")
        ch = chars_table(src)[it["id"]]
        tin += sum(ch[pv] * tb["tpc"][pv] for pv in sub.pvs)
        tmax = max([tmax] + [ch[pv] * tb["tpc"][pv] for pv in sub.pvs])
    n = len(items) * len(sub.pvs)
    cfg = subrun_settings(b, sub)
    think = is_thinking(b, sub)
    row = dict(model=short_name(b.model), n=n, in_tok=round(tin / max(1, n), 1), out_tok=round(tb["out"], 1),
               batch=b.batch_api, subrun=sub.name, items=len(items), pvs=list(sub.pvs), effort=cfg["effort"],
               thinking=cfg["thinking"], max_tokens=cfg["max_tokens"],
               out_tok_worst=cfg["max_tokens"],
               thinking_tok=round(max(0.0, tb["out"] - ANSWER_TOKENS), 1) if think else 0.0,
               thinking_tok_worst=(cfg["max_tokens"] - 1) if think else 0,
               max_in_tok=round(tmax, 1),  # largest single request (long-context guard, finding 8)
               src_in=tb["src_in"], src_out=tb["src_out"])
    if tb["out_bound"] is not None:
        row["out_tok_bound"] = round(tb["out_bound"], 1)  # READY-ORACLE-REV2 finding 2a
    row["canary"] = canary_needed(b, row)
    return row


def row_measured(row: dict) -> bool:
    """A plan row whose billed output comes from this model's own usable measurement (pilot or main stage)."""
    return str(row.get("src_out", "")).startswith("measured")


def canary_needed(b: Batch, row: dict) -> bool:
    """READY-ORACLE-REV2 finding 2b: a measured row of an always-thinking tier (billed output can grow far beyond the
    measured mean) with at least CANARY_MIN_REQUESTS requests is sent in two tranches (canary first). Pilots never:
    they are the measurement."""
    return (b.model in THINKING_MODELS and row_measured(row) and "pilot" not in b.stages
            and int(row.get("n_total", row["n"])) >= CANARY_MIN_REQUESTS)


def canary_keys(b: Batch, sub: SubRun, k: int, share: float = CANARY_SHARE) -> list[tuple[str, int]]:
    """The canary tranche of one sub-run at size k: floor(share x requests) (at least 1) request keys (item id, PV),
    spread over the strata: keys are grouped by (PV, scenario), each group ordered round-robin over its repositories
    (file order inside a repository; group g starts at a different repository, rotated by g x repositories / groups),
    and the groups are interleaved, so the first keys touch every PV x scenario cell and as many repositories as the
    size allows. Deterministic (no randomness)."""
    items = request_items(b, sub, k)
    n = len(items) * len(sub.pvs)
    c = max(1, int(math.floor(share * n + 1e-9)))
    groups: dict[tuple, dict[str, list]] = {}
    for pv in sub.pvs:
        for it in items:
            groups.setdefault((pv, it.get("scenario")), {}).setdefault(it.get("repo") or "", []).append((it["id"], pv))
    ordered = []
    for gi, g in enumerate(groups.values()):
        seq, lanes = [], [list(v) for v in g.values()]
        rot = (gi * max(1, len(lanes) // max(1, len(groups)))) % max(1, len(lanes))
        lanes = lanes[rot:] + lanes[:rot]
        while any(lanes):
            for lane in lanes:
                if lane:
                    seq.append(lane.pop(0))
        ordered.append(seq)
    out: list[tuple[str, int]] = []
    while len(out) < c and any(ordered):
        for seq in ordered:
            if seq and len(out) < c:
                out.append(seq.pop(0))
    return out


def long_context_rows(cfg: dict, items: list[dict]) -> list[str]:
    """Plan rows with a request above the model's long-context threshold (READY-ORACLE-REV finding 8): such a row
    would be priced at the base tier from its mean in ops/budget_check.py, so the planner refuses it instead."""
    bad = []
    for it in items:
        lc = (cfg["models"].get(it["model"]) or {}).get("long_context")
        if lc and float(it.get("max_in_tok", 0.0)) > lc["above_input_tokens"]:
            bad.append(f"{it['subrun']}: largest request ~{int(it['max_in_tok']):,} input tokens > "
                       f"{lc['above_input_tokens']:,} ({it['model']} long-context tier)")
    return bad


def size_allowed(b: Batch, k: int) -> bool:
    """FRESH-AMEND floor rule: 0 or at least k_run_min units."""
    return k == 0 or k >= b.k_run_min


def batch_plan(b: Batch, k: int, meas: dict[str, dict]) -> list[dict]:
    if not size_allowed(b, k):  # e.g. `--k 13` for fresh-opus: refused, never planned (amendment 9)
        raise ValueError(f"{b.name}: size {k} is below its floor of {b.k_run_min} units (0 or >= {b.k_run_min}; "
                         "docs/fresh_exec_rules.md amendment 9)")
    return [subrun_plan(b, s, k, meas) for s in b.subruns] if k > 0 else []


def _smaller(b: Batch, k: int, floor: int) -> int | None:
    """Next allowed size below k (one unit, or straight to 0 below k_run_min), or None if that is under the floor."""
    nk = k - 1
    if 0 < nk < b.k_run_min:
        nk = 0
    return nk if nk >= floor else None


def _larger(b: Batch, k: int) -> int:
    """Next allowed size above k (one unit, or straight from 0 to k_run_min)."""
    nk = k + 1
    return b.k_run_min if 0 < nk < b.k_run_min else nk


def est_usd(cfg: dict, items: list[dict], worst: bool = False, margins: bool = True, bound: bool = False) -> float | None:
    """ops/budget_check.py estimate (same formula, margins on) summed over plan items; None if a price is missing.
    worst: every request at max_tokens; bound: every request at its row's quantile bound `out_tok_bound`
    (READY-ORACLE-REV2), max_tokens for a row without one. CACHEWRITE-FIX (D30): all input is priced as cache writes
    (budget.yaml cache_write_multiplier, 1.25) for a prompt-cached model, as ops/budget_check.py estimate does: the
    conservative and observed case (every prompt is unique, no cache reads)."""
    tot = 0.0
    for it in items:
        m = cfg["models"].get(it["model"])
        if m is None:
            return None
        out = it["out_tok_worst"] if worst else (it.get("out_tok_bound", it["out_tok_worst"]) if bound else it["out_tok"])
        p_in, p_out, _tier = price_tier(m, it["in_tok"])  # same tier rule as ops/budget_check.py (row mean)
        cw = cache_multipliers(cfg, it["model"])[0]       # = ops/budget_check.py cache_write_multiplier
        per = (it["in_tok"] * p_in * cw + out * p_out) / 1e6
        disc = cfg["batch_discount"] if it.get("batch", True) else 1.0
        d = cfg["defaults"]
        mult = (1 + d["retry_margin"]) * (1 + d["safety_buffer"]) if margins else 1.0
        tot += it["n"] * per * disc * mult
    return round(tot, 6)


def est_bound(cfg: dict, items: list[dict]) -> float | None:
    """Money a plan can actually cost: worst case (every request at max_tokens) for rows without their own measurement
    (READY-ORACLE-REV finding 3); for measured rows every request at the quantile bound of the basis run,
    min(max_tokens, max(1.5 x p95, maximum)) (READY-ORACLE-REV2 finding 2a; before: the expected cost); a measured
    row whose basis has no quantiles counts at its worst case."""
    tot = 0.0
    for it in items:
        v = est_usd(cfg, [it], worst=not row_measured(it), bound=row_measured(it))
        if v is None:
            return None
        tot += v
    return round(tot, 6)


# ----------------------------------------------------------------------------- ledger, status, allocation
def ledger_rows(ops_dir: Path | None) -> list[dict]:
    if ops_dir is None:
        return []
    p = ops_dir / "ledger" / "batches.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def spent(rows: list[dict], workspace: str, task: str | None = None) -> float:
    return round(sum(r.get("actual_usd", r.get("estimated_usd", 0.0)) for r in rows
                     if r["workspace"] == workspace and (task is None or r["task"] == task)), 6)


def subrun_done(s: dict) -> bool:
    """A sub-run entry of batch_result.json is finished: exit 0 and not just its canary tranche (READY-ORACLE-REV2:
    the canary invocation exits 0 while the rest of the sub-run is still to send)."""
    return s.get("exit") == 0 and not s.get("tranche")


def result_path(out_root: Path, name: str) -> Path:
    return out_root / name / "batch_result.json"


def submitted(name: str, roots: list[Path]) -> dict | None:
    """The batch_result.json of a submitted run of this batch under any of the roots (latest first), else None."""
    hits = []
    for r in roots:
        hits += glob.glob(str(r / name / "batch_result.json"))
    for h in sorted(hits, reverse=True):
        d = json.loads(Path(h).read_text())
        if d.get("submitted"):
            d["_result_path"] = h
            return d
    return None


def shared_submissions(b: Batch, ops_dir: Path | None, ledger: bool = True) -> list[dict]:
    """Traces of this batch in the SHARED state of the ops dir (READY-ORACLE-REV finding 2), so a checkout that has
    no batch_result.json of it (another worktree ran it, not integrated yet) still sees that it was submitted:
      used approvals  <ops>/ledger/used_approvals.jsonl rows of the batch's task bound to <out-root>/<batch>/<sub>/run,
                      under ANY out-root (READY-ORACLE-REV2 finding 4: before, only out-roots named paid*)
      settlements     <ops>/ledger/batches.jsonl rows named settle-<task>-<batch>-<sub>-... (ledger=True; mock runs
                      skip these because a sandbox ledger starts as a copy of the real one)"""
    if ops_dir is None:
        return []
    subs = {s.name for s in b.subruns}
    hits = []
    for r in used_rows(Path(ops_dir) / "ledger" / "used_approvals.jsonl"):
        rid = Path(str(r.get("run_id", "")))
        if r.get("task") == b.task and rid.name == "run" and rid.parent.name in subs \
                and rid.parent.parent.name == b.name:
            hits.append(dict(source="used_approvals", run_id=str(rid), batch_dir=str(rid.parent.parent),
                             t=r.get("t")))
    if ledger:
        pre = f"settle-{b.task}-{b.name}-"
        for r in ledger_rows(ops_dir):
            bid = str(r.get("batch_id", ""))
            # B2-BUILD: the prefix must be followed by one of THIS batch's sub-run names, so the settlements of
            # rq2-anon-rest (settle-P9-step5-rq2-anon-rest-rq2-...) are not read as traces of rq2-anon
            if bid.startswith(pre) and any(bid[len(pre):].startswith(s + "-") for s in subs):
                hits.append(dict(source="ledger", batch_id=r["batch_id"], t=r.get("t")))
    return hits


def measured_runs(roots: list[Path], mock: bool) -> dict[str, dict]:
    """Measured tokens of submitted pilot runs (model -> measure()). Real mode ignores mock runs and vice versa.
    READY-ORACLE-REV: a submitted pilot whose run directory or samples are missing, or whose measurement fails the
    rules of `measurement_problem`, is returned with `problem` set (reported in allocation.json / plan_result.json;
    `usable` keeps it out of every plan)."""
    out: dict[str, dict] = {}
    for name in PILOTS:  # PAID-FORMAT (B4): the cls-v2 pilots only; a cls-v1 pilot is never a basis
        b = BATCHES[name]
        d = submitted(name, roots)
        if not d or not d.get("subruns"):
            continue
        run = absp(d["subruns"][0]["out"])
        man = run / "run_manifest.json"
        if not (run / "samples.tsv").exists() or not man.exists():
            out[b.model] = dict(run=str(run), problem=f"submitted pilot {name}: run directory {run} has no samples.tsv "
                                "/ run_manifest.json (submitted from another checkout, not integrated, or still "
                                "running?)", n=0, n_nonerror=0)
            continue
        prov = json.loads(man.read_text())["model"]["provider"]
        if prov.startswith("mockllm") != mock:
            continue
        m = measure(run)
        m["basis"] = "pilot"
        why = measurement_problem(m, b.model)
        if why:
            m["problem"] = f"pilot {name} not usable as a measurement: {why}; plan keeps its assumptions"
        out[b.model] = m
    # READY-ORACLE-REV2 finding 2c: the latest settled main-stage run of a model replaces its pilot as the basis
    for model, m in main_stage_runs(roots, mock).items():
        if measurement_problem(m, model) is None:
            m["basis"] = "main stage"
            if model in out:
                m["replaces"] = out[model].get("run")
            out[model] = m
    return out


def main_stage_runs(roots: list[Path], mock: bool) -> dict[str, dict]:
    """Per model, the measurement of its latest settled main-stage run: sub-run MAIN_STAGE_SUBRUN of a submitted batch
    of that model whose sub-run ended with exit 0 and has a recorded settlement (finding 2c). Latest = most recent
    batch `finished` (else `started`) time. Mock / real runs are kept apart as in measured_runs."""
    best: dict[str, tuple[str, dict]] = {}
    for name, b in BATCHES.items():
        if "pilot" in b.stages or MAIN_STAGE_SUBRUN not in {s.name for s in b.subruns}:
            continue
        d = submitted(name, roots)
        if not d:
            continue
        sub = next((s for s in d.get("subruns", []) if s.get("name") == MAIN_STAGE_SUBRUN), None)
        if not sub or not subrun_done(sub) or not (sub.get("settlement") or {}).get("recorded"):
            continue
        run = absp(sub["out"])
        man = run / "run_manifest.json"
        if not (run / "samples.tsv").exists() or not man.exists():
            continue
        if json.loads(man.read_text())["model"]["provider"].startswith("mockllm") != mock:
            continue
        when = str(d.get("finished") or d.get("started") or "")
        if b.model not in best or when > best[b.model][0]:
            best[b.model] = (when, measure(run))
    return {k: v[1] for k, v in best.items()}


def check_measured_run(run: str | Path, model: str, mock: bool) -> tuple[dict | None, str | None]:
    """A hand-named measurement (`--measured model=run_dir`, READY-ORACLE-REV finding 7): accepted only if the run's
    manifest is of the named model (real: requested id = model, provider not mockllm; mock: a mockllm run as that
    model) and the measurement passes `measurement_problem`."""
    run = absp(run)
    man = run / "run_manifest.json"
    if not man.exists() or not (run / "samples.tsv").exists():
        return None, f"{run}: no run_manifest.json / samples.tsv"
    m = json.loads(man.read_text())["model"]
    prov = str(m.get("provider", ""))
    if mock:
        if not prov.startswith("mockllm") or model not in prov:
            return None, f"{run}: not a mock run as {model} (provider {prov!r})"
    else:
        if prov.startswith("mockllm"):
            return None, f"{run}: a mock run cannot size a real plan"
        if m.get("requested_id") != model:
            return None, f"{run}: requested model {m.get('requested_id')!r} is not {model}"
    meas = measure(run)
    why = measurement_problem(meas, model)
    if why:
        return None, f"{run}: {why}"
    return meas, None


def allocate(task: str, cfg: dict, limit: float, meas: dict[str, dict], pending: list[str],
             floors: dict[str, int] | None = None, hard_limit: float | None = None,
             registry: dict | None = None, plan_fn=None) -> dict:
    """Sizes for the task's pending batches so that their expected total <= limit and (READY-ORACLE-REV finding 3)
    their bound total <= hard_limit, where a batch's bound is its worst case (every request at max_tokens) unless its
    output basis is its own usable measurement (est_bound). hard_limit None = no bound check (planning tables).

    Shrink rule (A-level scaling inside the cap, PLAN 预算预检 order): batches shrink one unit at a time in
    `shrink_order` (task-specific: secondary analyses first, then Sonnet, Opus, ..., Fable last), each down to its
    floor before the next one is touched. If everything is at its floor and a total is still over: infeasible.
    FRESH-AMEND: a batch with k_run_min jumps from k_run_min straight to 0 (and back), so it never gets 1..k_run_min-1.
    X-FORMAT-BUILD (DD-122, DD-127 N1): `registry` / `plan_fn` let the exploratory X registry (oracle_cls/xfmt.py) use
    this same shrink rule with its own batches and its own plan rows; the defaults (BATCHES, batch_plan) are unchanged.
    """
    registry = BATCHES if registry is None else registry
    batch_plan_ = batch_plan if plan_fn is None else plan_fn
    bs = sorted((registry[n] for n in pending), key=lambda b: b.shrink_order)
    floors = floors or {}
    k = {b.name: k_full(b) for b in bs}
    cost = {b.name: est_usd(cfg, batch_plan_(b, k[b.name], meas)) for b in bs}
    bound = {b.name: est_bound(cfg, batch_plan_(b, k[b.name], meas)) for b in bs}
    if any(v is None for v in cost.values()):
        return dict(feasible=False, reason="price missing in budget config", k=k, cost=cost, limit=limit)

    def total():
        return round(sum(cost.values()), 6)

    def btotal():
        return round(sum(bound.values()), 6)

    def over(t=None, bt=None):
        t, bt = total() if t is None else t, btotal() if bt is None else bt
        return t > limit or (hard_limit is not None and bt > hard_limit)

    steps = 0
    for b in bs:
        fl = floors.get(b.name, b.k_min)
        while over() and _smaller(b, k[b.name], fl) is not None:
            k[b.name] = _smaller(b, k[b.name], fl)
            pl = batch_plan_(b, k[b.name], meas)
            cost[b.name], bound[b.name] = est_usd(cfg, pl), est_bound(cfg, pl)
            steps += 1
    full = {b.name: k_full(b) for b in bs}
    # give back what the last shrink step left unused, in reverse shrink order (shrink no more than needed)
    if not over():
        for b in reversed(bs):
            while k[b.name] < full[b.name]:
                nk = min(_larger(b, k[b.name]), full[b.name])
                pl = batch_plan_(b, nk, meas)
                c, cb = est_usd(cfg, pl), est_bound(cfg, pl)
                if over(total() - cost[b.name] + c, btotal() - bound[b.name] + cb):
                    break
                k[b.name] = nk
                cost[b.name], bound[b.name] = c, cb
    return dict(feasible=not over(), limit=round(limit, 6), total=total(), k=k, k_full=full, cost=cost,
                hard_limit=None if hard_limit is None else round(hard_limit, 6), bound=bound, bound_total=btotal(),
                bound_ok=hard_limit is None or btotal() <= hard_limit,
                shrunk=[n for n in k if k[n] < full[n]], shrink_steps=steps,
                order=[b.name for b in bs])


def unfinished_reserve(workspace: str, roots: list[Path], exclude: str | None = None,
                       registry: dict | None = None) -> dict:
    """Not-yet-paid rows of submitted batches whose batch_result.json is not final (READY-ORACLE-REV finding 6): for
    each sub-run that has not finished with exit 0, its planned cost minus what the ledger already holds for it
    (recorded estimates + settlements). `expected` uses the expected figures, `bound` the worst case of unmeasured
    rows. `exclude`: the batch being planned (it plans its own remaining rows). `registry` (X-FORMAT-BUILD): the
    exploratory X registry for its own unfinished batches; default BATCHES (unchanged)."""
    res = dict(expected=0.0, bound=0.0, batches={})
    for name, b in (BATCHES if registry is None else registry).items():
        if name == exclude or b.workspace != workspace:
            continue
        d = submitted(name, roots)
        if not d or d.get("finished") or not d.get("plan_rows"):
            continue
        done = {s["name"] for s in d.get("subruns", []) if subrun_done(s)}
        held = {s["name"]: float(s.get("ledger_usd", s.get("estimated_usd_recorded", 0.0)) or 0.0)
                for s in d.get("subruns", [])}
        e = bd = 0.0
        for sub, pr in d["plan_rows"].items():
            if sub in done:
                continue
            e += max(0.0, float(pr.get("est_expected") or 0.0) - held.get(sub, 0.0))
            bd += max(0.0, float(pr.get("est_bound") or pr.get("est_expected") or 0.0) - held.get(sub, 0.0))
        if e or bd:
            res["batches"][name] = dict(task=b.task, expected=round(e, 6), bound=round(bd, 6))
            res["expected"] += e
            res["bound"] += bd
    res["expected"], res["bound"] = round(res["expected"], 6), round(res["bound"], 6)
    return res


def task_limit(task: str, workspace: str, cfg: dict, rows: list[dict], roots: list[Path],
               ops_dir: Path | None = None, exclude_prefix: str | None = None, exclude_batch: str | None = None) -> dict:
    """Money available to the task's pending batches: min(task cap - task spent - task committed - task's unfinished
    reserve, workspace cap - workspace spent - workspace committed - caps of other reserved tasks that have not
    submitted anything yet - unfinished reserve), plus `hard_limit` (READY-ORACLE-REV finding 3) = workspace cap -
    workspace spent - all committed rows - unfinished reserve at the bound: the money actually left, against which
    worst cases of unmeasured batches are checked.

    committed (XR-ORACLE F7): approved-but-unrecorded approval rows of `ops_dir` (oracle_cls.paid.committed: unused
    and < 6 h old, or used by a run that has not recorded a batch id yet), so two approvals issued close together
    cannot each pass alone. exclude_prefix: rows of the batch being resumed (it re-plans them). exclude_batch: that
    batch's name (its own remaining rows are not reserved against itself)."""
    cap = TASK_CAPS.get(task)
    ws = cfg["workspaces"].get(workspace)
    if ws is None:
        return dict(ok=False, reason=f"workspace {workspace!r} not in budget config")
    reserve = 0.0
    held = []
    for t in ([] if task in LEFTOVER_ONLY else RESERVED_TASKS.get(workspace, [])):
        if t == task or any(r["task"] == t for r in rows):
            continue
        if any(submitted(b.name, roots) for b in BATCHES.values() if b.task == t):
            continue
        reserve += TASK_CAPS[t] or 0.0
        held.append(t)
    for t in LEFTOVER_ONLY.get(task, ()):
        if all(settled(b.name, roots) for b in BATCHES.values() if b.task == t):
            continue
        reserve += max(0.0, (TASK_CAPS[t] or 0.0) - spent(rows, workspace, t))
        held.append(t)
    com = committed_spend(ops_dir, workspace, exclude_prefix=exclude_prefix)
    com_task = round(sum(r["est_usd"] for r in com["rows"] if r["task"] == task), 6)
    # a reserved task's whole cap is already held back: its committed rows are inside that reserve, not on top of it
    com_ws = round(sum(r["est_usd"] for r in com["rows"] if r["task"] not in held), 6)
    unf = unfinished_reserve(workspace, roots, exclude=exclude_batch)
    unf_task = round(sum(v["expected"] for v in unf["batches"].values() if v["task"] == task), 6)
    unf_ws = round(sum(v["expected"] for v in unf["batches"].values() if v["task"] not in held), 6)
    ws_left = ws["cap_usd"] - spent(rows, workspace) - com_ws - reserve - unf_ws
    # NONBINDING-TASK-CAPS (D26): the task-cap term applies only while TASK_CAPS_BIND is true; otherwise it is the
    # workspace term without the hold-backs (as for a task with no cap of its own), so min() below = ws_left
    task_left = (cap - spent(rows, workspace, task) - com_task - unf_task) if (cap is not None and TASK_CAPS_BIND) \
        else ws["cap_usd"] - spent(rows, workspace) - com_ws - unf_ws
    hard = ws["cap_usd"] - spent(rows, workspace) - com["usd"] - unf["bound"]
    ceiling = None
    if task in CEILING_TASKS and workspace == "oracle":  # DD-127: the bound must fit under C minus the ledger spend
        c_usd = oracle_ledger_ceiling_usd(cfg)
        ceiling = round(c_usd - spent(rows, workspace) - com["usd"] - unf["bound"], 6)
        hard = min(hard, ceiling)
    return dict(ok=True, limit=round(max(0.0, min(ws_left, task_left)), 6), task_cap=cap,
                ceiling=None if ceiling is None else dict(ref="DD-127", ceiling_usd=c_usd,
                                                          left_usd=round(max(0.0, ceiling), 6)),
                task_spent=spent(rows, workspace, task), ws_cap=ws["cap_usd"], ws_spent=spent(rows, workspace),
                committed_ws=com_ws, committed_task=com_task, committed_rows=com["rows"],
                reserved_for=held, reserve=reserve, unfinished=unf, hard_limit=round(max(0.0, hard), 6))


def rq2_pin_problem(path: Path | None = None) -> str | None:
    """B2 (D27; memo §3 item 1): the frozen RQ2 items file must still have the pinned file SHA-256 and ids SHA-256
    (ids joined by newlines, as scripts/batch_items.py). None = ok; else one line (the caller exits 4)."""
    import hashlib
    p = path or ROOT / ITEM_FILES["rq2"]
    if not p.exists():
        return f"rq2 items file {rel(p)} is missing"
    data = p.read_bytes()
    fsha = hashlib.sha256(data).hexdigest()
    ids = [json.loads(x)["id"] for x in data.decode("utf-8").splitlines() if x.strip()]
    isha = hashlib.sha256("\n".join(ids).encode()).hexdigest()
    bad = []
    if fsha != RQ2_ITEMS_SHA256:
        bad.append(f"file SHA-256 {fsha[:12]}... is not the pinned {RQ2_ITEMS_SHA256[:12]}...")
    if isha != RQ2_IDS_SHA256:
        bad.append(f"ids SHA-256 {isha[:12]}... is not the pinned {RQ2_IDS_SHA256[:12]}...")
    return f"rq2 items file {rel(p)}: " + "; ".join(bad) if bad else None


def rq2_first_status(roots: list[Path]) -> dict:
    """The two non-outcome facts of the first RQ2 run that the top-up may depend on (memo §3 item 7): whether its
    batch_result.json is final (finished, exit 0) and its size k. Reads only `finished`, `exit` and `k`."""
    d = submitted("rq2-anon", roots)
    if not d:
        return dict(submitted=False, final=False, k=None)
    return dict(submitted=True, final=bool(d.get("finished")) and d.get("exit") == 0, k=d.get("k"),
                result=rel(d["_result_path"]))


def rq2_rest_problem(roots: list[Path]) -> str | None:
    """B2 (D27): before planning and before each submission of rq2-anon-rest: the pins hold, and the settled
    rq2-anon result is final with k == RQ2_FIRST_K. None = ok; else one line (scripts/paid_batch.py exits 4)."""
    pin = rq2_pin_problem()
    if pin:
        return pin
    st = rq2_first_status(roots)
    if not st["submitted"]:
        return "rq2-anon has no submitted batch_result.json in these run roots"
    if not st["final"]:
        return f"rq2-anon ({st['result']}) is not final (finished with exit 0)"
    if st["k"] != RQ2_FIRST_K:
        return f"rq2-anon ({st['result']}) has k = {st['k']}, not the registered first part k = {RQ2_FIRST_K} (D27)"
    return None


def rq2_rest_record(k: int) -> dict:
    """What a plan row of the top-up records (memo §7 item 3): both pins, the first part's size and the slice bounds
    (1-based file lines and records per variant)."""
    return dict(rq2_items_sha256=RQ2_ITEMS_SHA256, rq2_ids_sha256=RQ2_IDS_SHA256, rq2_first_k=RQ2_FIRST_K,
                rq2_slice_lines=[3 * RQ2_FIRST_K + 1, 3 * (RQ2_FIRST_K + k)] if k > 0 else [],
                rq2_slice_records_per_variant=[RQ2_FIRST_K + 1, RQ2_FIRST_K + k] if k > 0 else [])


def is_u1(b: Batch) -> bool:
    return b.task == U1_TASK


def u1_pin_problem(keys: tuple[str, ...] | None = None, items_dir: Path | None = None,
                   meta_sha256: str | None = None) -> str | None:
    """U1 (DD-126; D28): the meta file has its pinned SHA-256, and each named file (default: all 31) has the file SHA-256,
    ids SHA-256 (ids joined by newlines, as scripts/u1_items.py) and record count the meta records, and the registry's
    size. None = ok; else one line (scripts/paid_batch.py exits 4)."""
    import hashlib
    d = items_dir or ROOT / U1_ITEMS_DIR
    mp = d / Path(U1_META).name
    if not mp.exists():
        return f"U1 meta file {rel(mp)} is missing"
    want = meta_sha256 or U1_META_SHA256
    msha = hashlib.sha256(mp.read_bytes()).hexdigest()
    if msha != want:
        return f"U1 meta file {rel(mp)}: SHA-256 {msha[:12]}... is not the pinned {want[:12]}..."
    files = json.loads(mp.read_text())["files"]
    bad = []
    for key in keys or U1_KEYS:
        f = files.get(key)
        p = d / Path(ITEM_FILES[key]).name
        if f is None or f.get("file") != p.name:
            bad.append(f"{key}: not in the meta file")
            continue
        if not p.exists():
            bad.append(f"{key}: {rel(p)} is missing")
            continue
        data = p.read_bytes()
        if hashlib.sha256(data).hexdigest() != f["file_sha256"]:
            bad.append(f"{key}: file SHA-256 differs from the meta file")
            continue
        ids = [json.loads(x)["id"] for x in data.decode("utf-8").splitlines() if x.strip()]
        if hashlib.sha256("\n".join(ids).encode()).hexdigest() != f["ids_sha256"]:
            bad.append(f"{key}: ids SHA-256 differs from the meta file")
        if len(ids) != f["items"] or len(ids) != U1_SIZES[U1_KEYS.index(key)]:
            bad.append(f"{key}: {len(ids)} records, meta {f['items']}, registry {U1_SIZES[U1_KEYS.index(key)]}")
    return "U1 items: " + "; ".join(bad) if bad else None


def u1_first_status(roots: list[Path]) -> dict:
    """Non-outcome facts of U1 sub-run 1 the remainder may depend on (DD-126 C4 (ii)): submitted, final with exit 0, and
    its settlement recorded. Reads only `finished`, `exit` and the sub-run's settlement flag and run path."""
    d = submitted(U1_FIRST, roots)
    if not d:
        return dict(submitted=False, final=False, settled=False)
    sub = next((s for s in d.get("subruns", []) if s.get("name") == U1_SUBRUN), {})
    return dict(submitted=True, final=bool(d.get("finished")) and d.get("exit") == 0,
                settled=bool((sub.get("settlement") or {}).get("recorded")), run=sub.get("out"),
                settled_usd=(sub.get("settlement") or {}).get("actual_usd"), requests=sub.get("requests"),
                result=rel(d["_result_path"]))


def u1_date_problem(b: Batch, today: str) -> str | None:
    """DD-126 C4 (i), (iv): sub-run 1 is submitted by 5 December 2026 NZ, every U1 sub-run by 6 December 2026 NZ.
    `today` = the NZ date (YYYY-MM-DD). Real runs only (scripts/paid_batch.py)."""
    if b.name == U1_FIRST and today > U1_FIRST_LAST_DAY:
        return f"not run (time): sub-run 1 is submitted by {U1_FIRST_LAST_DAY} NZ (DD-126 C4 (i)); today is {today}"
    if today > U1_LAST_DAY:
        return f"partial (time): every U1 submission is made by {U1_LAST_DAY} NZ (DD-126 C4 (iv)); today is {today}"
    return None


def u1_problem(b: Batch, roots: list[Path], need_first: bool = True) -> str | None:
    """Before planning and before each submission of a U1 batch: the pins hold for its file (and, for sub-run 1, for
    every file of the set: all or nothing); a remainder batch needs sub-run 1 final with exit 0 and settled (its re-plan
    reads sub-run 1's tokens; need_first False: a plan-only call before sub-run 1, on the basis alone). None = ok."""
    pin = u1_pin_problem(None if b.name == U1_FIRST else (b.subruns[0].items,))
    if pin:
        return pin
    if b.name != U1_FIRST and need_first:
        st = u1_first_status(roots)
        if not st["submitted"]:
            return f"{U1_FIRST} has no submitted batch_result.json in these run roots (sub-run 1 goes first)"
        if not st["final"] or not st["settled"]:
            return (f"{U1_FIRST} ({st['result']}) is not final with exit 0 and a recorded settlement: the remainder is "
                    "re-planned on sub-run 1's settled cost first (DD-126 C4 (ii))")
    return None


def u1_record(key: str) -> dict:
    """What a U1 plan row records (D28): the pinned meta hash, the file key and the file's hashes from the meta."""
    mp = ROOT / U1_META
    f = (json.loads(mp.read_text())["files"].get(key) or {}) if mp.exists() else {}
    return dict(u1_meta_sha256=U1_META_SHA256, u1_items_key=key, u1_file_sha256=f.get("file_sha256"),
                u1_ids_sha256=f.get("ids_sha256"))


def merge_basis(basis: dict | None, m: dict) -> dict:
    """The larger of two token bases (tokens per character per PV, mean, p95 and maximum of billed output); request
    counts and error rate of `basis` when it exists (the same rule as scripts/paid_batch.py merged_basis)."""
    if not basis:
        return dict(m)
    pvs = set(map(int, basis.get("tokens_per_char") or {})) | set(map(int, m.get("tokens_per_char") or {}))
    g = lambda d, pv: float((d.get("tokens_per_char") or {}).get(pv) or (d.get("tokens_per_char") or {}).get(str(pv))  # noqa: E731
                            or 0.0)
    mx = lambda k: max(float(basis.get(k) or 0.0), float(m.get(k) or 0.0))  # noqa: E731
    return dict(basis, tokens_per_char={pv: max(g(basis, pv), g(m, pv)) for pv in pvs},
                mean_billed_output=mx("mean_billed_output"), p95_billed_output=mx("p95_billed_output"),
                max_billed_output=mx("max_billed_output"))


def u1_remainder_basis(basis: dict | None, roots: list[Path]) -> tuple[dict | None, dict]:
    """DD-126 C4 (ii): the remainder's token basis = in each scenario x PV cell, the larger of the basis and U1 sub-run
    1's settled measurement (tokens per character and billed output; cost per request is linear in both, and the
    settlement is computed from the same tokens). Returns (merged basis, record). Reads sub-run 1's samples.tsv token
    columns in-process (as `measure` does for every basis); prints nothing from it."""
    st = u1_first_status(roots)
    run = absp(st["run"]) if st.get("run") else None
    if run is None or not (run / "samples.tsv").exists():
        return None, dict(problem=f"U1 sub-run 1 run directory {run} has no samples.tsv")
    with open(run / "samples.tsv", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    merged = dict(basis) if basis and measurement_problem(basis, HAIKU) is None else None
    cells = {}
    for scen in U1_RECORDS:
        for pv in U1_PVS:
            m = measure_rows([r for r in rows if r["scenario"] == scen and str(r["pv"]) == str(pv)], run)
            cells[f"{scen} PV{pv}"] = dict(tokens_per_char=m["tokens_per_char"].get(pv),
                                           mean_billed_output=m["mean_billed_output"])
            if m["n_nonerror"]:
                merged = merge_basis(merged, m)
    if merged is None:
        return None, dict(problem="no usable basis and no non-error request in U1 sub-run 1")
    if not basis or measurement_problem(basis, HAIKU) is not None:  # sub-run 1 alone: its counts make it usable
        whole = measure_rows(rows, run)
        merged.update(n=whole["n"], n_nonerror=whole["n_nonerror"], error_rate=whole["error_rate"])
    merged.update(basis=f"{(basis or {}).get('basis') or 'none'} + U1 sub-run 1 (per cell, larger)",
                  run=(basis or {}).get("run"), u1_first_run=rel(run))
    merged.pop("outcomes", None)
    return merged, dict(cells=cells, settled_usd=st.get("settled_usd"), requests=st.get("requests"))


def not_measured(b: Batch) -> str | None:
    """D24: the reason when the batch's model is recorded as not measured. Pilot batches are never 'not measured':
    they are the data the record rests on."""
    return None if "pilot" in b.stages else NOT_MEASURED.get(b.model)


def settled(name: str, roots: list[Path]) -> bool:
    """A batch is settled once it was submitted, or a real (not plan-only) attempt ended as "not run: allocated size 0",
    or its model is recorded as not measured (D24)."""
    if not_measured(BATCHES[name]):
        return True
    if submitted(name, roots):
        return True
    for r in roots:
        p = result_path(r, name)
        if p.exists() and str(json.loads(p.read_text()).get("status", "")).startswith("not run"):
            return True
    return False


def pending_of(task: str, roots: list[Path], include: str | None = None) -> list[str]:
    """Batches of the task still to plan: not submitted, (PAID-FORMAT) not superseded by a later version, and (D24) not
    of a model recorded as not measured."""
    return [n for n, b in BATCHES.items() if b.task == task
            and (n == include or (not submitted(n, roots) and not b.superseded_by and not not_measured(b)))]


def workspace_roots(root: Path) -> list[Path]:
    """Real-mode output roots: runs/<date>/paid for every date (ready-check sandboxes live elsewhere)."""
    return [Path(p) for p in sorted(glob.glob(str(root / "runs" / "*" / "paid")))]


def env_ops(ops_dir: Path) -> dict:
    """P15_OPS = ops_dir; P15_NOW only for a sandbox (oracle_cls.paid.ops_env; XR-ORACLE F2)."""
    return ops_env(ops_dir)


def h2_passed(run: Path) -> tuple[bool, str]:
    """Decode gate H2 of a finished run, read from its LATEST decode-gate result (XR-ORACLE F4):
      1. if the re-decode with the CURRENT decoder and audit table exists (`make rescore` ->
         <run>/rescore-<decoder sha8>/decode_gate.json), it alone decides (a failing re-score is a fail even when
         the original run passed);
      2. otherwise the run's own decode_gate.json counts only if the run was scored with the current scorer and
         decoder (run_manifest.json scorer.sha256 == oracle_cls.task.scorer_sha256(), which hashes the decoder and
         audit table); a run scored under an older decoder needs `make rescore` first."""
    from .decode import decoder_sha256
    from .task import scorer_sha256
    resc = run / f"rescore-{decoder_sha256()[:8]}" / "decode_gate.json"
    if resc.exists():
        if json.loads(resc.read_text()).get("passed"):
            return True, str(resc)
        return False, f"latest decode gate {resc} (current decoder) FAILED"
    own = run / "decode_gate.json"
    if not own.exists():
        return False, f"no decode_gate.json in {run} or its rescore-{decoder_sha256()[:8]}/"
    man = run / "run_manifest.json"
    scorer = (json.loads(man.read_text()).get("scorer") or {}).get("sha256") if man.exists() else None
    if scorer != scorer_sha256():
        return False, (f"{own} was scored with another scorer/decoder ({(scorer or 'no run_manifest')[:12]}); "
                       f"make rescore RUN={run} first")
    if json.loads(own.read_text()).get("passed"):
        return True, str(own)
    return False, f"decode gate {own} FAILED"


def template_problem(run: Path) -> str | None:
    """PAID-FORMAT (DD-103, review C2): a gating run must record the CURRENT template, because the template is not part
    of scorer_sha256 and h2_passed alone cannot tell a cls-v1 run from a cls-v2 run. None = ok."""
    from .prompt import TEMPLATE_VERSION
    ver, _ = run_template(run)
    if ver != TEMPLATE_VERSION:
        return (f"run {run} records template {ver or 'none (no run_manifest.json)'}, not the current "
                f"{TEMPLATE_VERSION} (D23): it opens no batch")
    return None


def current_template() -> dict:
    """The template this checkout renders: recorded in every sub-run's plan row (PAID-FORMAT, review C2)."""
    from .prompt import TEMPLATE_VERSION, template_sha256
    return dict(template_version=TEMPLATE_VERSION, template_sha256=template_sha256())


def subrun_template_problem(plan_row: dict | None, run: Path | None) -> str | None:
    """PAID-FORMAT (review C2): a RESUME=1 or a batch fetch of a sub-run continues only from a checkout that renders the
    template recorded for that sub-run: its plan row's template_version / template_sha256 (written by
    scripts/paid_batch.py since PAID-FORMAT), else the run's run_manifest.json prompt.version / sha256. Nothing
    recorded -> refused as well (the template of the requests already sent is unknown). None = ok."""
    cur = current_template()
    rec_v = (plan_row or {}).get("template_version")
    rec_s = (plan_row or {}).get("template_sha256")
    src = "plan row"
    if not rec_v and run is not None:
        rec_v, rec_s = run_template(run)
        src = "run_manifest.json"
    if not rec_v:
        return "no template recorded for this sub-run (plan row or run_manifest.json): refused"
    if rec_v != cur["template_version"] or (rec_s and rec_s != cur["template_sha256"]):
        return (f"this checkout renders {cur['template_version']} ({cur['template_sha256'][:12]}) but the sub-run "
                f"was sent with {rec_v} ({(rec_s or '?')[:12]}, from its {src}): refused")
    return None


def prerequisites(b: Batch, roots: list[Path], mock: bool) -> list[str]:
    """Unmet ordering prerequisites of a batch (empty = ok). Mock runs check order only: mock answers fail H2 by
    design (strings pending a human audit). PAID-FORMAT (C2): a requires_h2 prerequisite also needs every sub-run to
    record the current template (run_manifest.json prompt.version == TEMPLATE_VERSION)."""
    unmet = []
    for name in b.requires:
        d = submitted(name, roots)
        if not d or d.get("exit") != 0:
            unmet.append(f"{name} has not finished (exit 0) yet")
            continue
        if b.requires_h2:
            for sub in d.get("subruns", []):
                run = absp(sub["out"])
                if not run.exists():
                    unmet.append(f"{name}: run directory {run} is missing in this checkout (pilot submitted from "
                                 "another worktree and not integrated yet?)")
                    continue
                if not mock:
                    ok, why = h2_passed(run)
                    if not ok:
                        unmet.append(f"{name}: decode gate H2 not passed ({why}); human audit + make rescore first")
                tp = template_problem(run)  # PAID-FORMAT C2: checked on mocks too (a mock run records its template)
                if tp:
                    unmet.append(f"{name}: {tp}")
    return unmet
