#!/usr/bin/env python3
"""Budget pre-check for every paid API batch (PLAN.md 护栏 > 预算预检).

estimate: cost = n * (in_tok*p_in*cw + out_tok*p_out)/1e6 * (batch ? discount : 1) * (1+retry) * (1+buffer)
  out_tok must be BILLED output tokens (thinking included; not double counted).
  cw (CACHEWRITE-FIX, oracle docs/deviations.md D30): every Claude request is sent with a 5-minute prompt-cache marker
  and every prompt is unique, so its input is billed as a cache write. cw = budget.yaml cache_write_multiplier (1.25)
  for a model with a cache_read_multiplier row, 1.0 for any other model (not prompt-cached: gpt-4o-mini, the
  non-Claude comparator) and for a config without those keys. All input is priced as cache writes: the conservative
  and observed case (no cache reads). The long-context tier is chosen on all input, as before.
check:    passes only if (a) date >= paid_api_not_before, (b) owner prerequisites are all true,
          (c) prices_verified, (d) spent+committed+estimate <= workspace cap, (e) estimate <= task cap.
          On pass, writes an approval file ops/budget_approvals/<task>-<ts>.json that the guard hook
          requires before paid model invocations (valid 6h). Every approval is its own file (DD-048): the file is
          created exclusively, and a second approval of the task in the same second is <task>-<ts>_2.json (then _3,
          ...), never a write over the first. On over-budget, proposes a shrunk plan
          (shrink lowest shrink_rank first: Sonnet/Haiku, then Opus, Fable last).
record:   append a submitted batch to ops/ledger/batches.jsonl; refuses duplicate batch ids so a
          resumed session cannot double-submit/double-count.
spent:    print spend per workspace.

MODEL-V2 (comp971, owner decision 2026-11-16 ~19:28 NZ items 2-3; proposed for the workspace copy by task MODEL-V2):
two pinned study records. Record 2 (config/study_model_v2.json) is the study setting for every attribution task of the other project;
record 1 (config/study_model_v1.json) is the A11 v1 sensitivity arm only. Every item of a study-record task must carry
one of the two digests (dry runs too); an APPROVING check refuses record 1 for any task but A11. Owner Q11: no shrink
proposal for the study collection (NO_SHRINK_TASKS); raising the cap is an owner decision.

MODEL-V2-REV (comp971 review, findings 1, 3 and 8; proposed by task MODEL-V2-REV):
* an approval's ARMS are its items grouped by study-record digest (one arm for a plan without digests). An approval
  stays committed, arm by arm, until each arm it covers is recorded or abandoned (or the approval is older than 6 h,
  after which it pays for nothing). `record` takes the arm's digest (--study-record-sha256) and the approval that paid
  for the batch (--approval); a row without a digest still releases a one-arm approval as before, never one arm of a
  multi-arm approval (fail closed). `abandon --approval F [--study-record-sha256 D]` releases an unused arm; the
  repository gate then refuses that arm (comp971 harness.paid.gate);
* the task cap is cumulative here too: the task limit is task_cap_usd minus the task's recorded spend and the
  committed arms of its other fresh approvals (`task_spent` in the output);
* the study collection (STUDY-COLLECTION) is a study-record task: record 2's digest and the study model only;
* the record digest is checked before the model and arm locks, so a missing digest is reported as missing.
Scope (follow-up 2026-11-16, after oracle-replication's checks): the per-arm commitment, `abandon` and the cumulative
task cap apply to the other project's study-record tasks (STUDY_RECORD_TASKS) only. Every other task (oracle-replication's
batches, the coding batch) keeps the earlier rules exactly: an approval is committed until any batch of its task is
recorded after it, and the task limit is the plan's own task_cap_usd (oracle passes a per-sub-run remaining share).

DD-050 (oracle-replication; owner note 2026-11-18 ~05:00 NZ): the floor of 2026-11-20 and
the Claude prerequisites gate every paid run except ONE: the layer-2 run on gpt-4o-mini-2024-07-18. A plan whose task is
LAYER2-RUN is judged by that run's own gate when, and only when, the OWNER has written the key `layer2_gate_20261118`
into budget.yaml (no default: without the key the plan is judged by the global gate, like every other plan). The own
gate requires: the key complete and naming exactly this run (task LAYER2-RUN, workspace layer2, model
gpt-4o-mini-2024-07-18), its own not_before date reached, the owner's three confirmations true, the plan's workspace
layer2, every item the dated model by the Batch API, the model's price row (input, output, checked_on) and the layer2
cap of exactly US$45. Anything else about the plan or the key is a reason, and the check refuses (exit 2). Every other
task, workspace, model or provider never reaches this code: `gate_reasons` returns the global reasons for it, as before.
Approvals of task LAYER2-RUN are written to ops/budget_approvals_layer2/ (under either gate), a directory the guard
hook does not read, so an approval of this run never counts as "a fresh approval" for any other paid invocation.
`committed`, `record --approval` and `abandon --approval` read both directories.

DD-127 (2026-12-02; HEADROOM-DDC-REV F5 and C5; task WS-CEILING): the oracle ledger
ceiling. C = oracle_ledger_ceiling_usd(c) = the oracle cap_usd in budget.yaml, rounded to 6 decimals (CACHEWRITE-FIX,
2026-12-03: 1:1). Before, C was the cap x 60.177251 / 71.830809 (DD-127's frozen Console reading, ledger against
Console), because the ledger booked prompt-cache writes at the base input price (D30); the dated correcting ledger rows
of 2026-12-03 make the ledger equal billing, and the booking now prices cache writes, so the scaling is gone. The
ceiling follows the cap when the owner moves money to oracle by editing the cap lines (CEILING-FROM-CAP). At every check of a plan in the oracle workspace
(every oracle submission: each sub-run's approving check, and the whole-batch dry run before it) the plan's bound must
fit under C minus the oracle ledger spend at that moment, with the bounds of unsettled batches counted
(`oracle_ceiling`): left = C - spent(oracle) - the sum,
over oracle approvals that are fresh and unused or used and not yet settled, of max(0, the approval row's bound - what
the ledger already holds for that use). The bound of a row is the planner's (oracle_cls.batches.est_bound, same formula
and margins): measured rows at `out_tok_bound`, other rows at `out_tok_worst` (then `max_tokens`; a row naming none of
them at its own `out_tok`). A misfit refuses the plan (exit 1) with no shrink proposal: here the ceiling only refuses,
it never shrinks (a registered step is refused whole; an exploratory step is sized upstream by the planner's
allocate(), whose expected-cost limit is the same difference: `budget_check.py ceiling` prints it, and this check also
caps limit_usd by it). It replaces DD-122's 6.56 reserve and is not stacked with it (no reserve is coded here). Caps
in budget.yaml are unchanged; plans of every other workspace are checked exactly as before.

Exit codes: 0 pass, 1 over budget, 2 date/prerequisite gate closed, 3 duplicate batch id, 4 bad input.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

CANONICAL_OPS = Path(__file__).resolve().parent
NZ = ZoneInfo("Pacific/Auckland")


def _resolve_ops() -> Path:
    """P15_OPS is honoured only for a config that declares `sandbox: true` (tests, mock e2e) or for the canonical workspace
    ops/ itself; any other override is refused so an environment variable can never open the real gates (XR-ORACLE F2)."""
    o = os.environ.get("P15_OPS")
    if not o or Path(o).resolve() == CANONICAL_OPS:
        return CANONICAL_OPS
    cfg_p = Path(o) / "budget.yaml"
    if cfg_p.exists() and (yaml.safe_load(cfg_p.read_text(encoding="utf-8")) or {}).get("sandbox") is True:
        return Path(o)
    raise SystemExit(json.dumps({"ok": False, "error": "P15_OPS override refused: target budget.yaml is not sandbox: true"}))


OPS = _resolve_ops()
SANDBOX = OPS != CANONICAL_OPS


def now():
    f = os.environ.get("P15_NOW") if SANDBOX else None  # P15_NOW only in sandbox configs
    return dt.datetime.fromisoformat(f) if f else dt.datetime.now(NZ)


def cfg():
    return yaml.safe_load((OPS / "budget.yaml").read_text(encoding="utf-8"))


def ledger_rows():
    p = OPS / "ledger" / "batches.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def spent(ws: str, task: str | None = None) -> float:
    """Recorded spend of a workspace (of one task when `task` is given): actual USD where recorded, else the estimate."""
    return round(sum(r.get("actual_usd", r.get("estimated_usd", 0.0)) for r in ledger_rows()
                     if r["workspace"] == ws and (task is None or r.get("task") == task)), 6)


def abandoned_rows():
    p = OPS / "ledger" / "abandoned.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def approval_arms(a: dict) -> dict:
    """{study-record digest or None: estimate} of an approval (MODEL-V2-REV): its items grouped by digest. An approval
    whose items carry no per-item estimate (written before est_usd existed) is one arm of its whole estimate."""
    items = a.get("items") or []
    if not items or any(not isinstance(it, dict) or "est_usd" not in it for it in items):
        digests = {it.get("study_record_sha256") for it in items if isinstance(it, dict)}
        return {digests.pop() if len(digests) == 1 else None: float(a.get("estimate_usd", 0.0))}
    arms: dict = {}
    for it in items:
        arms[it.get("study_record_sha256")] = arms.get(it.get("study_record_sha256"), 0.0) + float(it["est_usd"])
    return arms


def _arm_closed(a: dict, name: str, arm, n_arms: int, rows, gone) -> bool:
    """True if `arm` of approval `a` (file `name`) is recorded or abandoned since a's approval."""
    t = dt.datetime.fromisoformat(a["approved_at"])
    for g in gone:
        if g.get("approval") == name and g.get("study_record_sha256") in (None, arm):
            return True
    for r in rows:
        if r.get("task") != a.get("task") or dt.datetime.fromisoformat(r["t"]) < t:
            continue
        if r.get("approval") not in (None, name):
            continue                       # paid by another approval
        d = r.get("study_record_sha256")
        if d == arm or (d is None and n_arms == 1):
            return True                    # an untagged row releases a one-arm approval only (fail closed)
    return False


def committed(ws: str, max_age_h: float = 6.0, task: str | None = None) -> float:
    """Approved but not yet recorded spend (XR-ORACLE F7 proposal; MODEL-V2-REV per arm): for each approval < max_age_h
    old, the estimate of every arm it covers that is neither recorded nor abandoned since approval. Prevents two fresh
    approvals from both fitting under the same remaining cap, including the unspent arm of a two-arm approval whose
    first arm is recorded (review finding 1). With `task`, only that task's approvals."""
    files = [p for name in APPROVAL_DIRS if (OPS / name).exists() for p in (OPS / name).glob("*.json")]   # DD-050
    if not files:
        return 0.0
    rows = ledger_rows()
    gone = abandoned_rows()
    total = 0.0
    for p in files:
        try:
            a = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if a.get("workspace") != ws or not a.get("approved") or (task is not None and a.get("task") != task):
            continue
        t = dt.datetime.fromisoformat(a["approved_at"])
        if (now() - t).total_seconds() > max_age_h * 3600:
            continue
        if a.get("task") not in STUDY_RECORD_TASKS:   # every other task: the earlier rule, unchanged
            if any(r["task"] == a.get("task") and dt.datetime.fromisoformat(r["t"]) >= t for r in rows):
                continue
            total += float(a.get("estimate_usd", 0.0))
            continue
        arms = approval_arms(a)
        total += sum(est for arm, est in arms.items() if not _arm_closed(a, p.name, arm, len(arms), rows, gone))
    return round(total, 6)


def price_tier(m: dict, tin: float, declared: str | None = None) -> tuple[float, float, str]:
    """(input $/M, output $/M, tier) for one request. A model with `long_context` (owner decision 2026-11-14 E1: Haiku 5.5 above
    100K input tokens) is priced at the higher tier whenever the request exceeds the threshold; declaring the base tier for such a
    request is refused (ValueError -> exit 4)."""
    lc = m.get("long_context")
    if lc and tin > lc["above_input_tokens"]:
        if declared == "base":
            raise ValueError(f"request of {int(tin)} input tokens exceeds {lc['above_input_tokens']}: it must be priced at the "
                             "long-context tier, not 'base'")
        return lc["input"], lc["output"], "long_context"
    if declared == "long_context" and lc:
        return lc["input"], lc["output"], "long_context"
    return m["input"], m["output"], "base"


def cache_write_multiplier(c, model: str) -> float:
    """CACHEWRITE-FIX (D30): the factor on the base input price at which a plan prices a request's input. A model with
    a `cache_read_multiplier` row in budget.yaml is prompt-cached (every Claude request carries a 5-minute cache marker
    and every prompt is unique), so all its input is priced as cache writes: `cache_write_multiplier` (1.25). Any other
    model, and a config without the cache keys, 1.0 (base input, as before). oracle_cls.paid.cache_multipliers reads
    the same keys."""
    if model not in (c.get("cache_read_multiplier") or {}):
        return 1.0
    return float(c["cache_write_multiplier"])


def estimate(c, model, n, tin, tout, batch, retry=None, buffer=None, tier=None):
    m = c["models"][model]
    d = c["defaults"]
    retry = d["retry_margin"] if retry is None else retry
    buffer = d["safety_buffer"] if buffer is None else buffer
    p_in, p_out, _t = price_tier(m, tin, tier)
    per = (tin * p_in * cache_write_multiplier(c, model) + tout * p_out) / 1e6
    disc = c["batch_discount"] if batch else 1.0
    return round(n * per * disc * (1 + retry) * (1 + buffer), 6)


# ------------------------------------------------------------------------------------------- DD-050: the layer-2 gate
LAYER2_TASK = "LAYER2-RUN"                      # oracle-replication oracle_cls/layer2.py TASK
LAYER2_WORKSPACE = "layer2"                     # ... WORKSPACE
LAYER2_MODEL = "gpt-4o-mini-2024-07-18"         # ... MODEL_ID (the dated id; the alias is never priced here)
LAYER2_CAP_USD = 45.0                           # owner note 2026-11-17 ~22:35 item 1
LAYER2_GATE_KEY = "layer2_gate_20261118"        # the key only the owner writes into budget.yaml (owner note 2026-11-18)
LAYER2_GATE_FIELDS = ("task", "workspace", "model", "not_before", "owner_confirmed")
LAYER2_CONFIRMATIONS = ("prepaid_usd_45", "auto_recharge_off", "price_row_checked")
LAYER2_APPROVALS = "budget_approvals_layer2"    # approvals of task LAYER2-RUN; the guard hook reads budget_approvals/ only
APPROVAL_DIRS = ("budget_approvals", LAYER2_APPROVALS)


def approvals_dir(plan: dict) -> Path:
    """Where an approval of `plan` is written: task LAYER2-RUN in its own directory, every other task where it was."""
    return OPS / (LAYER2_APPROVALS if plan.get("task") == LAYER2_TASK else "budget_approvals")


def approval_file(name: str) -> Path | None:
    """The approval file `name` (a bare file name) in one of the two approval directories, else None."""
    for d in APPROVAL_DIRS:
        if (OPS / d / name).is_file():
            return OPS / d / name
    return None


def layer2_gate_reasons(c, plan) -> list | None:
    """The layer-2 run's own gate (DD-050). None = this plan is NOT judged here (the global gate applies, unchanged):
    any plan whose task is not LAYER2-RUN, and every plan while budget.yaml has no `layer2_gate_20261118` key.
    Otherwise the list of reasons why the own gate is closed ([] = open). Nothing here reads the global date floor,
    the owner prerequisites or prices_verified, and nothing here is reachable for another task."""
    if not isinstance(plan, dict) or plan.get("task") != LAYER2_TASK or c.get(LAYER2_GATE_KEY) is None:
        return None
    g, r, pre = c[LAYER2_GATE_KEY], [], f"layer-2 gate ({LAYER2_GATE_KEY})"
    if not isinstance(g, dict):
        return [f"{pre}: the key must be a mapping with {list(LAYER2_GATE_FIELDS)}"]
    extra = sorted(str(k) for k in g if k not in LAYER2_GATE_FIELDS)
    if extra:
        r.append(f"{pre}: unknown field(s) {extra}")
    for k, want in (("task", LAYER2_TASK), ("workspace", LAYER2_WORKSPACE), ("model", LAYER2_MODEL)):
        if g.get(k) != want:
            r.append(f"{pre}: {k} must be {want!r} (this key opens that run only)")
    try:
        floor = dt.date.fromisoformat(str(g.get("not_before")))
    except ValueError:
        r.append(f"{pre}: not_before must be a date (YYYY-MM-DD)")
    else:
        if now().date() < floor:
            r.append(f"{pre}: not before {floor}")
    conf = g.get("owner_confirmed") if isinstance(g.get("owner_confirmed"), dict) else {}
    extra = sorted(str(k) for k in conf if k not in LAYER2_CONFIRMATIONS)
    if extra:
        r.append(f"{pre}: unknown confirmation(s) {extra}")
    for k in LAYER2_CONFIRMATIONS:
        if conf.get(k) is not True:
            r.append(f"{pre}: owner confirmation not set: {k}")
    if plan.get("workspace") != LAYER2_WORKSPACE:
        r.append(f"{pre}: the plan's workspace must be {LAYER2_WORKSPACE!r}")
    items = plan.get("items")
    if not isinstance(items, list) or not items or any(not isinstance(it, dict) or it.get("model") != LAYER2_MODEL
                                                       for it in items):
        r.append(f"{pre}: every item must name the model {LAYER2_MODEL!r}")
    elif any(it.get("batch", True) is not True for it in items):
        r.append(f"{pre}: every item must be a Batch API item (batch: true)")
    m = (c.get("models") or {}).get(LAYER2_MODEL)
    m = m if isinstance(m, dict) else {}
    bad = [f for f in ("input", "output") if isinstance(m.get(f), bool) or not isinstance(m.get(f), (int, float))
           or m[f] <= 0]
    bad += [f for f in ("checked_on",) if not str(m.get(f) or "").strip()]
    if bad:
        r.append(f"{pre}: price row models.{LAYER2_MODEL} missing or invalid {bad}")
    ws = (c.get("workspaces") or {}).get(LAYER2_WORKSPACE)
    cap = ws.get("cap_usd") if isinstance(ws, dict) else None
    if isinstance(cap, bool) or not isinstance(cap, (int, float)) or abs(float(cap) - LAYER2_CAP_USD) > 1e-9:
        r.append(f"{pre}: workspaces.{LAYER2_WORKSPACE}.cap_usd must be {LAYER2_CAP_USD} (it is {cap})")
    return r


def gate_reasons(c, plan=None):
    """Why no approval may be issued ([] = open). Without a plan, and for every plan the layer-2 gate does not judge,
    the global gate: date floor, owner prerequisites, prices_verified (unchanged by DD-050)."""
    own = layer2_gate_reasons(c, plan)
    if own is not None:
        return own
    r = []
    if now().date() < dt.date.fromisoformat(c["paid_api_not_before"]):
        r.append(f"date gate: paid API not before {c['paid_api_not_before']}")
    for k, v in c["owner_prerequisites"].items():
        if not v:
            r.append(f"owner prerequisite not confirmed: {k}")
    if not c.get("prices_verified"):
        r.append("prices_verified is false: re-check the official pricing page first")
    return r


STUDY_RECORD_SHA256 = "61ad62880a5acffba1192a7ffe17d3c3286dea4a0461a240e56406eaa09f0b7d"  # comp971 config/study_model_v1.json (T7)
STUDY_RECORD_TASKS = {"A9", "A-LEAK-step4", "P7-step4", "A11", "STUDY-COLLECTION"}  # the other project's tasks on a study record
# (MODEL-V2-REV, review finding 3: the reserved study-collection task id is bound to record 2 and the study model too)
STUDY_MODEL_ID = "claude-sonnet-5-5"  # the model the frozen study record names (owner T7); approving checks bind it (FR2-MODEL F2)
# ("A-LEAK-step4" is the task id comp971's harness uses for aleak-flip, src/harness/paid/specs.py; "P7-step4" is the ops queue id)
# MODEL-V2 (owner 2026-11-16 ~19:28 item 3): record 2 is the study setting; record 1 (STUDY_RECORD_SHA256 above, name kept)
# is approved only for A11, as its v1 sensitivity arm. Same model id in both records.
STUDY_RECORD_V2_SHA256 = "952ff3b94e29058903d49f3fd1611354d9c03ea92e3dc5e4ea2d2bccb5db438b"  # comp971 config/study_model_v2.json
STUDY_RECORDS = {STUDY_RECORD_V2_SHA256: STUDY_RECORD_TASKS, STUDY_RECORD_SHA256: {"A11"}}  # digest -> tasks it may be approved for
# (record 2 for every study-record task, the study collection included; record 1 for A11 only)
# Owner 2026-11-16 ~19:28 item 2, Q11: never shrink the study collection (comp971 harness.paid.study_records.NO_SHRINK_TASKS).
NO_SHRINK_TASKS = {"STUDY-COLLECTION"}


def check_study_record(plan: dict) -> str | None:
    """Second lock (MODEL-REV / OPS-DIGEST-LOCK): a plan for an attribution task of the other project must carry the pinned study-record digest
    on every item; the repo-side gate is the first lock."""
    if plan.get("task") not in STUDY_RECORD_TASKS:
        return None
    bad = [i for i, it in enumerate(plan["items"]) if it.get("study_record_sha256") not in STUDY_RECORDS]
    if bad:
        return f"items {bad} lack the pinned study_record_sha256 for task {plan['task']}"
    return None


def check_study_arm(plan: dict) -> str | None:
    """Record lock for APPROVING checks (MODEL-V2): each item's record must be approvable for the plan's task (record 1 only
    for A11, its v1 sensitivity arm). Dry runs may still price record-1 items (the cost table) for any study task."""
    if plan.get("task") not in STUDY_RECORD_TASKS:
        return None
    bad = [i for i, it in enumerate(plan["items"]) if plan["task"] not in STUDY_RECORDS.get(it.get("study_record_sha256"), ())]
    if bad:
        return (f"items {bad} carry study record 1, which is approved only for task A11 (its v1 sensitivity arm); task "
                f"{plan['task']} uses record 2 (approval refused)")
    return None


def check_study_model(plan: dict) -> str | None:
    """Model-id lock for APPROVING checks (FR2-MODEL F2): a study-record task of the other project is approved only for STUDY_MODEL_ID.
    Dry runs may still price other tiers for comparison."""
    if plan.get("task") not in STUDY_RECORD_TASKS:
        return None
    bad = [i for i, it in enumerate(plan["items"]) if it.get("model") != STUDY_MODEL_ID]
    if bad:
        return f"items {bad} name a model other than {STUDY_MODEL_ID} for study-record task {plan['task']} (approval refused)"
    return None


# --------------------------------------------------------------------------- DD-127: the oracle ledger ceiling
ORACLE_WORKSPACE = "oracle"
# DD-127, CACHEWRITE-FIX (2026-12-03): C = the oracle cap_usd, 1:1 (oracle_ledger_ceiling_usd). The ledger-to-Console
# scaling 60.177251 / 71.830809 is gone: the correcting rows of 2026-12-03 (D30) make the ledger equal billing.
ORACLE_CEILING_REF = "DD-127"
USED_APPROVALS = Path("ledger") / "used_approvals.jsonl"   # oracle_cls.paid.USED_LOG: approval rows used by a run
APPROVAL_MAX_AGE_H = 6.0                # an unused approval can start a run for 6 h (as `committed`)
BATCH_MAX_H = 24.0                      # oracle_cls.paid.BATCH_MAX_H: a used row with no batch id yet, in flight that long
CEILING_TOL = 1e-9                      # the planner's own tolerance (scripts/paid_batch.py)


def _aware(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo else t.replace(tzinfo=NZ)


def _ts(s) -> dt.datetime | None:
    try:
        return _aware(dt.datetime.fromisoformat(str(s)))
    except (TypeError, ValueError):
        return None


def _jsonl(p: Path) -> list[dict]:
    if not p.is_file():
        return []
    out = []
    for x in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(x) if x.strip() else None
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def item_bound(c, it: dict) -> tuple[float, str]:
    """(bound US$, basis) of one plan row: the planner's bound (oracle_cls.batches.est_bound, same formula and margins
    as `estimate`): a row whose output basis is its own measurement (`src_out` starting "measured") at `out_tok_bound`,
    any other row at `out_tok_worst`; then `max_tokens`; a row that names none of them at its own `out_tok`."""
    measured = str(it.get("src_out", "")).startswith("measured")
    if measured and it.get("out_tok_bound") is not None:
        out, basis = it["out_tok_bound"], "out_tok_bound"
    elif it.get("out_tok_worst") is not None:
        out, basis = it["out_tok_worst"], "out_tok_worst"
    elif it.get("max_tokens") is not None:
        out, basis = it["max_tokens"], "max_tokens"
    else:
        out, basis = it["out_tok"], "out_tok (the row states no bound)"
    return estimate(c, it["model"], it["n"], it["in_tok"], float(out), it.get("batch", True),
                    tier=it.get("price_tier")), basis


def plan_bound(c, items: list) -> float:
    return round(sum(item_bound(c, it)[0] for it in items), 6)


def run_batch_state(run: Path) -> dict:
    """Mirror of oracle_cls.paid.batch_state (read-only, same rule as ops/owner_1120.py batch_state): per id in
    <run>/batch_ids.jsonl, finished = a `fetched` or `abandoned` event, or a `provider-completed` event followed by a
    `run-ended` event naming the id and no `failed` event; `nobatch-` ids are finished."""
    ev = _jsonl(run / "batch_events.jsonl")
    out = {}
    for r in _jsonl(run / "batch_ids.jsonl"):
        i = str(r.get("batch_id") or "")
        if not i or i in out:
            continue
        kinds = [e.get("event") for e in ev if e.get("batch_id") == i]
        done_at = [k for k, e in enumerate(ev) if e.get("batch_id") == i and e.get("event") == "provider-completed"]
        ended = bool(done_at) and any(e.get("event") == "run-ended" and i in (e.get("batch_ids") or [])
                                      for e in ev[done_at[0]:])
        out[i] = dict(t=_ts(r.get("t")), finished=("fetched" in kinds or "abandoned" in kinds)
                      or (ended and "failed" not in kinds) or i.startswith("nobatch-"))
    return out


def oracle_unsettled(c) -> dict:
    """Bounds of unsettled oracle batches beyond what the ledger already holds for them (DD-127). For every approved
    oracle approval row: unused and < APPROVAL_MAX_AGE_H old -> its whole bound; used (ledger/used_approvals.jsonl) and
    not settled -> max(0, bound - held), held = the ledger rows of that use (estimates of the batch ids the run recorded
    from the use on, plus settlement rows `settle-<task>-...-<sub-run>-<run hash>-<n>` from the use on). Settled = a
    settlement row after the use and every batch id of the use finished in the run dir. A use with no batch id and no
    settlement counts for BATCH_MAX_H after the use (in flight before its first id), then no more."""
    t_now = _aware(now())
    rows = ledger_rows()
    used = _jsonl(OPS / USED_APPROVALS)
    out = dict(usd=0.0, rows=[])
    for d in APPROVAL_DIRS:
        if not (OPS / d).is_dir():
            continue
        for p in sorted((OPS / d).glob("*.json")):
            try:
                raw = p.read_bytes()
                a = json.loads(raw.decode("utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(a, dict) or a.get("workspace") != ORACLE_WORKSPACE or a.get("approved") is not True:
                continue
            t_ap = _ts(a.get("approved_at"))
            if t_ap is None:
                continue
            sha = hashlib.sha256(raw).hexdigest()
            for it in [x for x in a.get("items") or [] if isinstance(x, dict)]:
                try:
                    bound, basis = item_bound(c, it)
                except (KeyError, TypeError, ValueError):
                    bound, basis = float(it.get("est_usd") or 0.0), "approved estimate (row not priceable)"
                uses = [u for u in used if (u.get("approval_sha256") == sha
                                            or Path(str(u.get("approval_file") or "")).name == p.name)
                        and u.get("subrun") == it.get("subrun") and u.get("model") == it.get("model")]
                base = dict(approval=p.name, task=a.get("task"), subrun=it.get("subrun"), bound_usd=bound,
                            bound_basis=basis)
                if not uses:
                    if (t_now - t_ap).total_seconds() <= APPROVAL_MAX_AGE_H * 3600:
                        out["rows"].append(dict(base, state="approved, not used", held_usd=0.0, counted_usd=bound))
                    continue
                u = max(uses, key=lambda x: _ts(x.get("t")) or t_ap)
                tu = _ts(u.get("t")) or t_ap
                run_id = str(u.get("run_id") or "")
                key = hashlib.sha256(run_id.encode()).hexdigest()[:8]
                pat = re.compile(rf"^settle-{re.escape(str(a.get('task')))}-.+-{re.escape(str(it.get('subrun')))}-"
                                 rf"{key}-\d+$")
                state = run_batch_state(Path(run_id)) if run_id else {}
                mine = {i for i, s in state.items() if s["t"] is None or s["t"] >= tu}
                settles = [r for r in rows if pat.match(str(r.get("batch_id", ""))) and (_ts(r.get("t")) or tu) >= tu]
                open_ids = [i for i in mine if not state[i]["finished"]]
                if settles and not open_ids:
                    continue                                    # settled: the ledger holds its measured cost
                if not mine and not settles and (t_now - tu).total_seconds() > BATCH_MAX_H * 3600:
                    continue                                    # never sent anything within a day of its use
                held = sum(float(r.get("estimated_usd") or 0.0) for r in rows
                           if r.get("batch_id") in mine and (_ts(r.get("t")) or tu) >= tu)
                held += sum(float(r.get("actual_usd") or 0.0) for r in settles)
                counted = round(max(0.0, bound - held), 6)
                out["rows"].append(dict(base, state="used, not settled", held_usd=round(held, 6), counted_usd=counted))
    out["usd"] = round(float(sum(r["counted_usd"] for r in out["rows"])), 6)
    return out


def oracle_ledger_ceiling_usd(c) -> float:
    """DD-127's C for the budget config `c`: the oracle cap_usd, rounded to 6 decimals (CACHEWRITE-FIX: 1:1, 170.0 at
    a cap of 170). It follows the cap: no other number is frozen."""
    return round(float(c["workspaces"][ORACLE_WORKSPACE]["cap_usd"]), 6)


def oracle_ceiling(c) -> dict:
    """DD-127: money left under the oracle ledger ceiling = C - oracle ledger spend - unsettled bounds (0 if negative).
    The same difference is the expected-cost limit an exploratory step hands to the planner's allocate()."""
    C = oracle_ledger_ceiling_usd(c)
    s = spent(ORACLE_WORKSPACE)
    un = oracle_unsettled(c)
    left = round(max(0.0, C - s - un["usd"]), 6)
    return dict(ref=ORACLE_CEILING_REF, ceiling_usd=C, ledger_spent_usd=s,
                unsettled_bound_usd=un["usd"], unsettled=un["rows"], left_usd=left)


def plan_check(c, plan: dict) -> dict:
    """plan = {task, workspace, task_cap_usd, items:[{model,n,in_tok,out_tok,batch}]}"""
    why = check_study_record(plan)
    if why:
        raise ValueError(why)
    items = plan["items"]
    for it in items:
        it["est_usd"] = estimate(c, it["model"], it["n"], it["in_tok"], it["out_tok"], it.get("batch", True), tier=it.get("price_tier"))
        it["priced_tier"] = price_tier(c["models"][it["model"]], it["in_tok"], it.get("price_tier"))[2]
    total = round(sum(i["est_usd"] for i in items), 6)
    ws = plan["workspace"]
    cap = c["workspaces"][ws]["cap_usd"]
    already = round(spent(ws) + committed(ws), 6)
    # MODEL-V2-REV (review finding 1): the task cap is cumulative, over the task's recorded spend and the committed arms
    # of its fresh approvals, as the repository gate's first-use check is over the ledger
    # (the other project's study-record tasks only; every other task keeps the plan's own task_cap_usd as its limit, as before)
    study_task = plan["task"] in STUDY_RECORD_TASKS
    task_already = round(spent(ws, plan["task"]) + committed(ws, task=plan["task"]), 6) if study_task else 0.0
    limit = cap - already
    if plan.get("task_cap_usd") is not None:
        limit = min(limit, plan["task_cap_usd"] - task_already)
    ceil = None
    if ws == ORACLE_WORKSPACE:   # DD-127: the plan's bound under C - oracle ledger spend - unsettled bounds
        ceil = oracle_ceiling(c)
        for it in items:
            it["bound_usd"], it["bound_basis"] = item_bound(c, it)
        ceil["plan_bound_usd"] = plan_bound(c, items)
        ceil["fits"] = ceil["plan_bound_usd"] <= ceil["left_usd"] + CEILING_TOL
        limit = min(limit, ceil["left_usd"])   # the expected-cost limit is the same difference
    res = {"task": plan["task"], "workspace": ws, "estimate_usd": total, "workspace_cap": cap, "workspace_spent": already, "task_cap": plan.get("task_cap_usd"), "limit_usd": round(limit, 6), "items": items}
    if study_task:
        res["task_spent"] = task_already
    if ceil is not None:
        res["oracle_ceiling"] = ceil
        if not ceil["fits"]:     # refuse only: never a shrink proposal (a registered step is refused whole)
            res["ok"] = False
            res["ceiling_refused"] = (f"{ORACLE_CEILING_REF}: the plan's bound US${ceil['plan_bound_usd']} does not fit "
                                      f"under the oracle ledger ceiling: US${ceil['left_usd']} left of "
                                      f"US${ceil['ceiling_usd']} (ledger US${ceil['ledger_spent_usd']}, unsettled "
                                      f"bounds US${ceil['unsettled_bound_usd']}); refused whole, never shrunk here")
            return res
    if total <= limit:
        res["ok"] = True
        return res
    res["ok"] = False
    if plan.get("task") in NO_SHRINK_TASKS:  # owner Q11: the study collection is never shrunk to fit
        res["shrink_refused"] = ("no shrink proposal: a budget shrink is never applied to the study collection (owner 2026-11-16 "
                                 "~19:28 item 2, Q11); the approval covers the full accepted P at the hard ceiling or collection "
                                 "does not start; raising the cap is an owner decision")
        return res
    # shrink: lowest shrink_rank first, halve n repeatedly down to floor 20, Fable last
    shr = [dict(i) for i in items]
    order = sorted(range(len(shr)), key=lambda k: c["models"][shr[k]["model"]]["shrink_rank"])
    for k in order:
        while sum(estimate(c, i["model"], i["n"], i["in_tok"], i["out_tok"], i.get("batch", True), tier=i.get("price_tier")) for i in shr) > limit and shr[k]["n"] > 20:
            shr[k]["n"] = max(20, shr[k]["n"] // 2)
    tot2 = round(sum(estimate(c, i["model"], i["n"], i["in_tok"], i["out_tok"], i.get("batch", True), tier=i.get("price_tier")) for i in shr), 6)
    res["proposed_shrunk_items"] = [{k: v for k, v in i.items() if k not in ("est_usd", "priced_tier", "bound_usd", "bound_basis")} for i in shr]
    res["proposed_estimate_usd"] = tot2
    res["shrink_feasible"] = tot2 <= limit
    return res


def write_new_approval(ap_dir: Path, stem: str, text: str) -> Path:
    """Write one approval as a new file and return its path (DD-048). The name is <stem>.json, as before; when that
    name is taken (another approval of the task in the same second), <stem>_2.json, then _3, ... The file is created
    exclusively (mode "x": O_CREAT | O_EXCL), so an approving check never writes over another approval, whether the
    other check ran in this process or in another one. The first nine names of one second sort in the order they were
    written ("_" sorts after "."), and every name still matches <task>-*.json. Nothing here decides whether a check
    approves."""
    n = 1
    while True:
        path = ap_dir / (f"{stem}.json" if n == 1 else f"{stem}_{n}.json")
        try:
            with path.open("x", encoding="utf-8") as fh:
                fh.write(text)
            return path
        except FileExistsError:
            n += 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("check")
    p.add_argument("plan", help="JSON file with task/workspace/items")
    p.add_argument("--dry-run", action="store_true", help="estimate only; ignore date/prerequisite gate; never approves")
    p = sp.add_parser("record")
    p.add_argument("--batch-id", required=True); p.add_argument("--task", required=True); p.add_argument("--workspace", required=True)
    p.add_argument("--estimated-usd", type=float, required=True); p.add_argument("--actual-usd", type=float)
    # MODEL-V2-REV: which arm (study-record digest) the batch belongs to and which approval paid for it
    p.add_argument("--study-record-sha256"); p.add_argument("--approval", help="approval file name (budget_approvals/)")
    p = sp.add_parser("abandon", help="release an unused arm of a fresh approval (MODEL-V2-REV); it can no longer pay")
    p.add_argument("--approval", required=True, help="approval file name (budget_approvals/)")
    p.add_argument("--study-record-sha256", help="the arm to release; omitted = every arm of the approval")
    sp.add_parser("spent")
    sp.add_parser("ceiling", help="DD-127: money left under the oracle ledger ceiling (the limit for allocate())")
    a = ap.parse_args(argv)
    c = cfg()
    if a.cmd == "spent":
        print(json.dumps({w: spent(w) for w in c["workspaces"]}))
        return 0
    if a.cmd == "ceiling":
        print(json.dumps(oracle_ceiling(c), indent=1))
        return 0
    if a.cmd in ("record", "abandon"):
        bad = None
        if a.study_record_sha256 is not None and a.study_record_sha256 not in STUDY_RECORDS:
            bad = f"unknown study_record_sha256 {a.study_record_sha256}"
        elif a.approval is not None and (Path(a.approval).name != a.approval or approval_file(a.approval) is None):
            bad = f"no approval file budget_approvals/{a.approval}"
        if bad:
            print(json.dumps({"ok": False, "error": f"bad input: {bad}"}))
            return 4
    if a.cmd == "abandon":
        appr = json.loads(approval_file(a.approval).read_text(encoding="utf-8"))
        if appr.get("task") not in STUDY_RECORD_TASKS:   # only the study-record gate honours an abandoned arm
            print(json.dumps({"ok": False, "error": f"bad input: abandon applies to COMP971 study-record tasks only, not "
                                                    f"{appr.get('task')}"}))
            return 4
        if a.study_record_sha256 is not None and a.study_record_sha256 not in approval_arms(appr):
            print(json.dumps({"ok": False, "error": f"bad input: approval {a.approval} has no arm {a.study_record_sha256}"}))
            return 4
        (OPS / "ledger").mkdir(exist_ok=True)
        row = {"t": now().isoformat(timespec="seconds"), "approval": a.approval, "task": appr.get("task"),
               "study_record_sha256": a.study_record_sha256}
        with (OPS / "ledger" / "abandoned.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(json.dumps({"abandoned": True, **row}))
        return 0
    if a.cmd == "record":
        rows = ledger_rows()
        if any(r["batch_id"] == a.batch_id for r in rows):
            print(json.dumps({"recorded": False, "reason": "duplicate batch id"}))
            return 3
        (OPS / "ledger").mkdir(exist_ok=True)
        row = {"t": now().isoformat(timespec="seconds"), "batch_id": a.batch_id, "task": a.task, "workspace": a.workspace, "estimated_usd": a.estimated_usd}
        if a.actual_usd is not None:
            row["actual_usd"] = a.actual_usd
        if a.study_record_sha256 is not None:
            row["study_record_sha256"] = a.study_record_sha256
        if a.approval is not None:
            row["approval"] = a.approval
        with (OPS / "ledger" / "batches.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(json.dumps({"recorded": True, **row}))
        return 0
    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        why = check_study_record(plan)   # MODEL-V2-REV (finding 8): a missing or unknown digest is reported as such
        if not why and not a.dry_run:
            why = check_study_model(plan) or check_study_arm(plan)
        if why:
            raise ValueError(why)
        res = plan_check(c, plan)
    except (KeyError, ValueError) as e:
        print(json.dumps({"ok": False, "error": f"bad input: {e}"}))
        return 4
    gates = gate_reasons(c, plan)   # DD-050: the layer-2 run's own gate for that run only; else the global gate
    res["gate_reasons"] = gates
    res["gate"] = LAYER2_GATE_KEY if layer2_gate_reasons(c, plan) is not None else "global"
    if a.dry_run:
        res["approved"] = False
        print(json.dumps(res, indent=1))
        return 0 if res["ok"] else 1
    if gates:
        res["approved"] = False
        print(json.dumps(res, indent=1))
        return 2
    if not res["ok"]:
        res["approved"] = False
        print(json.dumps(res, indent=1))
        return 1
    ap_dir = approvals_dir(plan)   # DD-050: task LAYER2-RUN in its own directory, never in budget_approvals/
    ap_dir.mkdir(exist_ok=True)
    stamp = now().strftime("%Y%m%dT%H%M%S")
    res["approved"] = True
    res["approved_at"] = now().isoformat(timespec="seconds")
    if plan.get("task") in STUDY_RECORD_TASKS:  # MODEL-V2: the record(s) the items name; record 2 first when both
        digests = sorted({it["study_record_sha256"] for it in plan["items"]}, key=lambda d: d != STUDY_RECORD_V2_SHA256)
        res["study_record_sha256"] = digests[0]
        res["study_records"] = digests
    path = write_new_approval(ap_dir, f"{plan['task']}-{stamp}", json.dumps(res, indent=1))   # DD-048: never an overwrite
    res["approval_file"] = str(path)
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
