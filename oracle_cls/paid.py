"""Paid-provider plumbing for B-LADDER (PLAN P10; protocol §6, §9 H3). No network access in this module.

  budget plan   per-model request counts and per-request token assumptions in the format of
                ops/budget_check.py (`{task, workspace, task_cap_usd, items: [{model, n, in_tok, out_tok, batch}]}`)
  approval gate a paid run starts only with a fresh approval file written by `ops/budget_check.py check` (not
                --dry-run) that names this task, this model and at least this many requests, whose row is bound to
                this run (run id, items file hash, max_tokens ceiling, PVs, effort) and has not been used before:
                every approval row is single use, consumption is appended to <ops>/ledger/used_approvals.jsonl
                before any model is constructed (XR-ORACLE F3)
  ops dir       the real workspace ops/ is found by walking up from the repository only; $P15_OPS / $P15_NOW are
                honoured only for a sandbox config (`sandbox: true`), never for the real one (XR-ORACLE F2)
  committed     approval rows that are approved but not yet backed by a recorded batch count as committed spend
                when a batch is planned (`committed`; XR-ORACLE F7)
  batch ids     Inspect prints "Created batch <id> with <n> requests"; we capture it, append it to
                <out>/batch_ids.jsonl at once (survives a crash) and optionally `record` it in the workspace ledger
  cost          measured tokens x ops/budget.yaml prices x batch discount (labelled with prices_verified), priced per
                request so the Haiku long-context tier applies (READY-ORACLE-REV, FR-READY-ORACLE finding 8);
                CACHEWRITE-FIX (D30): base input, cache writes and cache reads priced apart, per request
                (`cache_multipliers`, `request_tokens`)
  batch events  every Inspect batch-log line about a batch (created / provider completed / failed / create retried)
                goes to <out>/batch_events.jsonl; a created id counts as finished only once the run that created it
                saw the provider complete it and then returned normally, or its results were fetched
                (scripts/batch_fetch.py), or the operator marked it abandoned (finding 4)
  settlement    after a sub-run, one ledger row with actual_usd = (cost computed from the run's measured tokens +
                fetched batches) - (what the ledger already holds for that run dir), so the ledger converges to the
                measured cost instead of keeping estimates for ever (finding 3)

READY-ORACLE-REV2 (FR2-READY-ORACLE round-2 review):
  fetched       results of a fetched batch are scored into sample rows (`source` fetched, oracle_cls.fetched) and count
                as done in `remaining_requests`: a resume never re-sends a request whose first draw was fetched; the
                first draw is the datum (finding 1). A fetched batch with succeeded results that could not be scored
                into rows refuses the resume (`fetched_problems`).
  settlement    keeps the recorded estimate of every batch id that is not finished (in flight, failed, orphaned), as
                for abandoned ids, until a fetch finishes it (finding 3).
  served model  the requested id or the requested id plus a -YYYYMMDD snapshot suffix; a missing id is a mismatch
                (`served_model_ok`, finding 8).
  lock          one exclusive lock file per batch dir for the whole life of scripts/paid_batch.py (`BatchLock`,
                finding 6).

Token assumptions (plan only; the pilot replaces them with measured tokens):
  input   rendered prompt characters / calibrated Qwen chars-per-token per PV (docs/budget.md §2) x CLAUDE_DRIFT
          (1.3 = the high end in ops/budget.yaml notes; Claude's tokenizer is not available offline)
  output  non-thinking tiers: 5 billed tokens (one word); always-thinking tiers (Opus 5.5, Fable 5.2 at effort
          low): ASSUMED_THINKING_OUTPUT billed tokens (PLAN: Fable thinking +1-2K); worst case = max_tokens
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .prompt import render
from .settings import THINKING_MODELS, settings_for

CHARS_PER_TOKEN = {0: 4.26, 1: 4.26, 2: 4.22, 3: 4.94}
CLAUDE_DRIFT = 1.3
NON_THINKING_OUTPUT = 5
ASSUMED_THINKING_OUTPUT = 2000
APPROVAL_MAX_AGE_H = 6.0
BATCH_MAX_H = 24.0  # Message Batches finish (or expire) within 24 h: a consumed approval row stays committed that long
USED_LOG = Path("ledger") / "used_approvals.jsonl"
BIND_FIELDS = ("run_id", "items_sha256", "max_tokens")  # an approval row without these cannot authorise a run
BATCH_RE = re.compile(r"Created batch (\S+) with (\d+) requests")
DONE_RE = re.compile(r"^Batch (\S+) completed")
FAILED_RE = re.compile(r"^Batch (\S+) failed \((.*?)\)")
CREATE_FAIL_RE = re.compile(r"^Error creating batch")
RETRY_RE = re.compile(r"^-> Batch (\S+) last outcome: (.*) retry (\d+)")
EVENTS_LOG = "batch_events.jsonl"
SETTLE_LOG = "settlements.jsonl"
# READY-ORACLE-REV (FR-READY-ORACLE finding 1a): a run in which more than this share of the requests errored (or a
# model x PV x scenario cell has no non-error sample, or samples are missing) is "partial": exit 2, never verified,
# and `RESUME=1` re-sends the errored samples. Inspect's own fail_on_error gets the same fraction (with
# continue_on_fail), so a log over it ends with status "error" and eval_set re-runs exactly its errored samples.
MAX_RUN_ERROR_SHARE = 0.02
PAID_PREFIXES = ("anthropic/", "openai/", "deepseek/", "openrouter/", "google/", "mistral/", "grok/", "together/")


def is_paid(model: str) -> bool:
    return model.startswith(PAID_PREFIXES)


SNAPSHOT_SUFFIX = re.compile(r"-\d{8}")


def served_model_ok(served: str | None, want: str) -> bool:
    """READY-ORACLE-REV2 finding 8: a served model id is acceptable only if it is the requested id (short name) or the
    requested id followed by a -YYYYMMDD snapshot suffix. A missing id (None, "", "None") is a mismatch: the rule "no
    model substitution" must not depend on the provider always reporting one.

    OpenAI's date form is -YYYY-MM-DD (`gpt-4o-mini-2024-07-18`): it does NOT match SNAPSHOT_SUFFIX (written for Claude
    ids), so an alias request served by a dated snapshot is refused here, and a dated id is matched by equality only.
    The layer-2 runner does not use this function: it requires exact equality with the dated id it sends
    (oracle_cls.layer2.served_ok; DD-045 memo §3.3)."""
    s = "" if served is None else str(served)
    if s in ("", "None"):
        return False
    return s == want or (s.startswith(want) and SNAPSHOT_SUFFIX.fullmatch(s[len(want):]) is not None)


def short_name(model: str) -> str:
    """'anthropic/claude-opus-5-5' -> 'claude-opus-5-5' (the key used in ops/budget.yaml)."""
    return model.split("/", 1)[1] if "/" in model else model


def repo_workspace_ops(start: Path) -> Path | None:
    """The real workspace ops/ directory (the one holding budget.yaml), searched upwards from `start` ONLY.

    Never read from the environment. A repo's own ops/ is a byte copy of the scripts without budget.yaml, so it is
    skipped.
    """
    for d in [start, *start.parents]:
        if (d / "ops" / "budget.yaml").exists():
            return d / "ops"
    return None


def workspace_ops(start: Path) -> Path | None:
    """The ops/ directory a run uses: $P15_OPS if (and only if) its budget.yaml says `sandbox: true` (offline mock
    runs), else the real workspace ops/ found upwards from `start` (XR-ORACLE F2). An environment variable can never
    point a run at a non-sandbox config: such a $P15_OPS is ignored here and reported by `ops_env_problem`."""
    env = os.environ.get("P15_OPS")
    if env and is_sandbox(Path(env)):
        return Path(env)
    return repo_workspace_ops(start)


def ops_env_problem(start: Path) -> str | None:
    """Why the environment tries to steer the budget config of a real run (None = nothing to refuse).

    $P15_OPS is acceptable only if it is a sandbox (then a real run refuses it anyway) or the very workspace ops/
    found from the repository (scripts/paid_batch.py passes that one to its sub-runs). Anything else is a
    non-sandbox config chosen through the environment: real runs refuse it (exit 4 / 5) instead of using it.
    """
    env = os.environ.get("P15_OPS")
    if not env or is_sandbox(Path(env)):
        return None
    real = repo_workspace_ops(start)
    if real is not None and Path(env).resolve() == real.resolve():
        return None
    return (f"P15_OPS={env} is not a sandbox config (no `sandbox: true`) and not the workspace ops dir {real}; "
            "real runs resolve ops/ from the repository only (XR-ORACLE F2)")


def ops_env(ops_dir: Path) -> dict:
    """Environment for ops/budget_check.py calls against `ops_dir`: P15_OPS = that dir; P15_NOW (the date-gate test
    hook) is passed through only for a sandbox config and removed for the real one (XR-ORACLE F2)."""
    env = {**os.environ, "P15_OPS": str(ops_dir)}
    if not is_sandbox(ops_dir):
        env.pop("P15_NOW", None)
    return env


def budget_check_script(ops_dir: Path) -> Path:
    """The budget_check.py to run against `ops_dir`: the one stored in that dir, next to its budget.yaml.

    Since the workspace budget_check.py treats its own directory as the canonical ops/ and refuses a $P15_OPS that
    names any other non-sandbox config (XR-ORACLE F2, workspace side), the repo's byte copy (ROOT/ops) can no longer
    be pointed at the real workspace ops/. Real checks therefore run the workspace's own script; sandbox and test ops
    dirs carry a byte copy of the repo's copy (scripts/paid_batch.py, tests), as `record` already does
    (COPY-SYNC-ORACLE)."""
    return Path(ops_dir) / "budget_check.py"


def est_input_tokens(item: dict, pv: int, drift: float = CLAUDE_DRIFT) -> float:
    return len(render(item, pv)) / CHARS_PER_TOKEN[pv] * drift


def plan_item(model: str, items: list[dict], pvs: list[int], worst_case: bool = False,
              thinking_output: int = ASSUMED_THINKING_OUTPUT, run_id: str | None = None,
              items_sha256: str | None = None) -> dict:
    """One budget-plan row. With run_id and items_sha256 the row (and the approval budget_check copies it into)
    is bound to exactly one run (XR-ORACLE F3); max_tokens is the approved ceiling."""
    cfg = settings_for(model)
    n = len(items) * len(pvs)
    tin = sum(est_input_tokens(it, pv) for it in items for pv in pvs) / max(1, n)
    if worst_case:
        tout = cfg["max_tokens"]
    else:
        tout = thinking_output if model in THINKING_MODELS else NON_THINKING_OUTPUT
    row = dict(model=short_name(model), n=n, in_tok=round(tin, 1), out_tok=int(tout), batch=True,
               pvs=pvs, items=len(items), effort=cfg["effort"], thinking=cfg["thinking"],
               max_tokens=cfg["max_tokens"])
    if run_id is not None:
        row["run_id"] = run_id
    if items_sha256 is not None:
        row["items_sha256"] = items_sha256
    return row


def run_id_for(out: str | Path) -> str:
    """Run id an approval row is bound to: the resolved absolute path of the run's --out directory (run directories
    are never reused; only `--resume` continues the same one, and that needs a fresh approval)."""
    return str(Path(out).resolve())


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def budget_plan(task: str, workspace: str, task_cap_usd: float, entries: list[dict]) -> dict:
    return dict(task=task, workspace=workspace, task_cap_usd=task_cap_usd, items=entries)


def approval_rows(ap: dict | None, model: str, subrun: str | None = None) -> list[dict]:
    rows = [i for i in (ap or {}).get("items", []) if i.get("model") == short_name(model)]
    return [i for i in rows if i.get("subrun") == subrun] if subrun else rows


def check_approval(path: str | Path | None, task: str, model: str, n_requests: int,
                   now: dt.datetime | None = None, subrun: str | None = None,
                   run: dict | None = None) -> tuple[bool, str, dict | None]:
    """Validate an ops/budget_check.py approval for this run. Returns (ok, reason, approval).

    subrun: the approval row of one sub-run of a multi-run batch (scripts/paid_batch.py plans carry `subrun`);
    exactly one row of the model must be selected, and the request count is checked against it (a ceiling).
    run: the run being started (run_id, items_sha256, max_tokens, pvs, effort; scripts/run_classification.py always
    passes it). The row must be bound to it (`bind_check`) and must not have been used before (`approval_used`):
    approvals are single use (XR-ORACLE F3)."""
    if not path:
        return False, "no --approval file given (run ops/budget_check.py check <plan> first)", None
    p = Path(path)
    if not p.exists():
        return False, f"approval file {p} does not exist", None
    if p.parent.name != "budget_approvals":
        return False, f"approval file must live in <workspace>/ops/budget_approvals/, got {p.parent}", None
    try:
        ap = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        return False, f"approval file unreadable: {e}", None
    if ap.get("approved") is not True or not ap.get("ok"):
        return False, "approval file is not an approved, within-budget check", ap
    if ap.get("task") != task:
        return False, f"approval is for task {ap.get('task')!r}, run is {task!r}", ap
    if ap.get("gate_reasons"):
        return False, f"approval lists open gates: {ap['gate_reasons']}", ap
    try:
        t = dt.datetime.fromisoformat(ap["approved_at"])
    except (KeyError, ValueError):
        return False, "approval has no valid approved_at", ap
    now = now or dt.datetime.now(t.tzinfo)
    age_h = (now - t).total_seconds() / 3600
    if age_h > APPROVAL_MAX_AGE_H or age_h < -0.1:
        return False, f"approval is {age_h:.1f} h old (max {APPROVAL_MAX_AGE_H} h)", ap
    rows = approval_rows(ap, model, subrun)
    if not rows:
        return False, f"approval has no item for {short_name(model)}" + (f" sub-run {subrun}" if subrun else ""), ap
    if len(rows) > 1:
        return False, (f"approval has {len(rows)} rows for {short_name(model)}"
                       + (f" sub-run {subrun}" if subrun else "") + "; name exactly one with --approval-item"), ap
    row = rows[0]
    if int(row["n"]) < n_requests:
        return False, f"approval covers {int(row['n'])} requests of {short_name(model)}, run needs {n_requests}", ap
    if run is not None:
        ok, why = bind_check(row, run)
        if not ok:
            return False, why, ap
        used = approval_used(p, model, row.get("subrun"))
        if used:
            return False, (f"approval row already used (single use) by run {used.get('run_id')} at {used.get('t')}; "
                           "run ops/budget_check.py check again for a fresh approval"), ap
    return True, "ok", ap


def bind_check(row: dict, run: dict) -> tuple[bool, str]:
    """The approval row licenses exactly this run: same run id and items file, max_tokens at most the approved
    ceiling, same PVs and effort (when the row names them). XR-ORACLE F3."""
    missing = [k for k in BIND_FIELDS if row.get(k) in (None, "")]
    if missing:
        return False, (f"approval row is not bound to a run (missing {', '.join(missing)}); plan with "
                       "scripts/paid_batch.py or run_classification.py --dry-run and check again")
    if row["run_id"] != run["run_id"]:
        return False, f"approval row is for run {row['run_id']}, this run is {run['run_id']}"
    if row["items_sha256"] != run["items_sha256"]:
        return False, (f"items file differs from the approved one (sha256 {run['items_sha256'][:12]}… vs approved "
                       f"{str(row['items_sha256'])[:12]}…)")
    if int(run["max_tokens"]) > int(row["max_tokens"]):
        return False, f"max_tokens {run['max_tokens']} exceeds the approved ceiling {row['max_tokens']}"
    if row.get("pvs") is not None and sorted(int(x) for x in row["pvs"]) != sorted(int(x) for x in run["pvs"]):
        return False, f"PVs {run['pvs']} differ from the approved {row['pvs']}"
    if "effort" in row and row["effort"] != run.get("effort"):
        return False, f"effort {run.get('effort')!r} differs from the approved {row['effort']!r}"
    return True, "ok"


def used_log(approval_path: str | Path) -> Path:
    """<ops>/ledger/used_approvals.jsonl of the ops dir that issued the approval (not budget_approvals/: the workspace
    guard treats every *.json there as an approval)."""
    return Path(approval_path).resolve().parent.parent / USED_LOG


def used_rows(log: Path) -> list[dict]:
    if not log.exists():
        return []
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]


def approval_used(approval_path: str | Path, model: str, subrun: str | None) -> dict | None:
    """The used-approvals row that consumed this approval row (same file or same content; same model and sub-run),
    else None."""
    p = Path(approval_path).resolve()
    sha = sha256_bytes(p.read_bytes())
    for r in used_rows(used_log(p)):
        if r.get("model") == short_name(model) and r.get("subrun") == subrun and \
                (r.get("approval_sha256") == sha or r.get("approval_file") == str(p)):
            return r
    return None


def consume_approval(approval_path: str | Path, ap: dict, model: str, subrun: str | None, run: dict,
                     n_requests: int) -> dict:
    """Mark one approval row as used by this run (append-only log, written before any model is constructed)."""
    p = Path(approval_path).resolve()
    row = approval_rows(ap, model, subrun)[0]
    rec = dict(t=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), approval_file=str(p),
               approval_sha256=sha256_bytes(p.read_bytes()), task=ap.get("task"), workspace=ap.get("workspace"),
               model=short_name(model), subrun=row.get("subrun"), run_id=run["run_id"], n_requests=n_requests,
               max_tokens=run["max_tokens"], approved_max_tokens=row.get("max_tokens"),
               items_sha256=run["items_sha256"], est_usd=row.get("est_usd"))
    log = used_log(p)
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def _aware(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo is not None else t.astimezone()  # naive = local time


def _recorded_batches(run_id: str) -> int:
    f = Path(run_id) / "batch_ids.jsonl"
    if not f.exists():
        return 0
    return sum(1 for x in f.read_text(encoding="utf-8").splitlines() if x.strip() and json.loads(x).get("recorded"))


def committed(ops_dir: Path | None, workspace: str, task: str | None = None, now: dt.datetime | None = None,
              exclude_prefix: str | None = None) -> dict:
    """Approved-but-unrecorded spend of `workspace` (optionally one task): est_usd of approval rows in
    <ops>/budget_approvals/*.json that are approved and
      (a) unused and still valid (<= APPROVAL_MAX_AGE_H): they can start a run at any moment; or
      (b) used by a run that has no recorded batch id and no run_manifest.json yet (in flight), for BATCH_MAX_H
          after use.
    Rows of a run that recorded a batch id are in the ledger already (spent) and are not counted again.
    exclude_prefix: skip rows bound to runs under this directory (a --resume re-plans them). XR-ORACLE F7: the
    workspace budget_check counts only the ledger; scripts/paid_batch.py subtracts this from the batch's limit."""
    out = dict(usd=0.0, rows=[])
    if ops_dir is None or not (Path(ops_dir) / "budget_approvals").exists():
        return out
    now = _aware(now) if now else dt.datetime.now(dt.timezone.utc)
    used = used_rows(Path(ops_dir) / USED_LOG)
    for f in sorted((Path(ops_dir) / "budget_approvals").glob("*.json")):
        try:
            ap = json.loads(f.read_text(encoding="utf-8"))
            t = _aware(dt.datetime.fromisoformat(ap["approved_at"]))
        except (ValueError, KeyError, TypeError):
            continue
        if ap.get("approved") is not True or ap.get("workspace") != workspace or (task and ap.get("task") != task):
            continue
        sha = sha256_bytes(f.read_bytes())
        age_h = (now - t).total_seconds() / 3600
        for row in ap.get("items", []):
            rid = row.get("run_id")
            if exclude_prefix and rid and str(rid).startswith(exclude_prefix):
                continue
            u = next((r for r in used if r.get("subrun") == row.get("subrun") and r.get("model") == row.get("model")
                      and (r.get("approval_sha256") == sha or r.get("approval_file") == str(f.resolve()))), None)
            if u is None:
                state = "unused" if age_h <= APPROVAL_MAX_AGE_H else None
            else:
                tu = _aware(dt.datetime.fromisoformat(u["t"]))
                run = Path(u["run_id"])
                done = _recorded_batches(u["run_id"]) > 0 or (run / "run_manifest.json").exists()
                state = "in flight" if not done and (now - tu).total_seconds() / 3600 <= BATCH_MAX_H else None
            if state:
                out["rows"].append(dict(approval=f.name, task=ap.get("task"), model=row.get("model"),
                                        subrun=row.get("subrun"), est_usd=float(row.get("est_usd", 0.0)), state=state))
    out["usd"] = round(sum(r["est_usd"] for r in out["rows"]), 6)
    return out


def approved_estimate(ap: dict | None, model: str, subrun: str | None = None) -> float:
    if not ap:
        return 0.0
    return round(sum(float(i.get("est_usd", 0.0)) for i in approval_rows(ap, model, subrun)), 6)


def is_sandbox(ops_dir: Path | None) -> bool:
    """A sandbox ops dir (ready-check mocks) has `sandbox: true` in its budget.yaml; the workspace one never does."""
    if ops_dir is None or not (Path(ops_dir) / "budget.yaml").exists():
        return False
    import yaml
    return bool((yaml.safe_load((Path(ops_dir) / "budget.yaml").read_text(encoding="utf-8")) or {}).get("sandbox"))


def approval_scope_ok(path: str | Path, real: bool, ops_dir: Path | None) -> tuple[bool, str]:
    """A real paid run only accepts an approval issued by the workspace ops/ it records into (never a sandbox one);
    an offline mock run only accepts a sandbox approval (so mocks never consume or touch real approvals)."""
    a_ops = Path(path).resolve().parent.parent
    if real:
        if ops_dir is None or a_ops != Path(ops_dir).resolve():
            return False, f"approval must come from the workspace ops dir {ops_dir}, not {a_ops}"
        if is_sandbox(a_ops):
            return False, "a sandbox (mock) approval cannot authorise a paid run"
        return True, "ok"
    if not is_sandbox(a_ops):
        return False, f"mock runs only take sandbox approvals; {a_ops} is not a sandbox ops dir"
    return True, "ok"


class BatchRecorder:
    """Callback for inspect's batch log: keeps batch ids, writes them at once, optionally records them, and logs every
    batch lifecycle line (created / provider completed / failed / create retried) to <out>/batch_events.jsonl
    (READY-ORACLE-REV finding 4)."""

    def __init__(self, out: Path, task: str, workspace: str, est_usd_per_request: float,
                 ops_dir: Path | None, record: bool, python: str = sys.executable):
        self.out, self.task, self.workspace = out, task, workspace
        self.per_req, self.ops_dir, self.record, self.python = est_usd_per_request, ops_dir, record, python
        self.batches: list[dict] = []
        self.create_retries = 0

    def __call__(self, message: str) -> None:
        print(message, flush=True)
        m = BATCH_RE.search(message)
        if m:
            self.note(m.group(1), int(m.group(2)))
            return
        msg = message.strip()
        if (d := DONE_RE.match(msg)):
            append_event(self.out, batch_id=d.group(1), event="provider-completed", message=msg[:300])
        elif (f := FAILED_RE.match(msg)):
            append_event(self.out, batch_id=f.group(1), event="failed", message=msg[:300])
        elif CREATE_FAIL_RE.match(msg):
            append_event(self.out, batch_id=None, event="create-failed", message=msg[:300])
        elif (r := RETRY_RE.match(msg)):
            if r.group(1).startswith("_create_batch"):
                self.create_retries += 1
            append_event(self.out, batch_id=None, event="retry", operation=r.group(1), message=msg[:300])

    def finish(self) -> None:
        """The run returned normally: every batch it created and saw completed has its results in the logs."""
        append_event(self.out, batch_id=None, event="run-ended", batch_ids=[b["batch_id"] for b in self.batches])

    def note(self, batch_id: str, requests: int) -> None:
        """Append one submission (a provider batch id, or `nobatch-...` for a paid run without a batch API)."""
        row = dict(t=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), batch_id=batch_id,
                   requests=requests, estimated_usd=round(self.per_req * requests, 6), recorded=None)
        if self.record and self.ops_dir is not None:
            r = subprocess.run([self.python, str(self.ops_dir / "budget_check.py"), "record", "--batch-id", row["batch_id"],
                                "--task", self.task, "--workspace", self.workspace,
                                "--estimated-usd", str(row["estimated_usd"])],
                               capture_output=True, text=True, env=ops_env(self.ops_dir))
            # 3 = duplicate id: already in the ledger (a resumed run re-announcing its batch); counted once
            row["recorded"] = r.returncode in (0, 3)
            row["record_exit"] = r.returncode
            row["record_output"] = (r.stdout or r.stderr).strip()[:300]
        self.batches.append(row)
        with open(self.out / "batch_ids.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        append_event(self.out, batch_id=batch_id, event="created", requests=requests, recorded=row["recorded"])


def load_prices(ops_dir: Path | None) -> dict | None:
    if ops_dir is None:
        return None
    import yaml
    return yaml.safe_load((ops_dir / "budget.yaml").read_text(encoding="utf-8"))


def price_tier(m: dict, tin: float) -> tuple[float, float, str]:
    """(input $/M, output $/M, tier) of one request: the same rule as ops/budget_check.py price_tier (owner decision
    2026-11-14 E1: a model with `long_context` is billed at that tier for a request above `above_input_tokens`)."""
    lc = m.get("long_context")
    if lc and tin > lc["above_input_tokens"]:
        return lc["input"], lc["output"], "long_context"
    return m["input"], m["output"], "base"


def cache_multipliers(prices: dict | None, model: str) -> tuple[float, float]:
    """(cache-write, cache-read) multipliers of the base input price for `model` (CACHEWRITE-FIX, D30): ops/budget.yaml
    `cache_write_multiplier` (1.25: 5-minute cache write) and `cache_read_multiplier[model]` (0.025 Fable 5.2, 0.05 Opus
    and Sonnet 5.5, 0.1 Haiku 5.5). A model with no `cache_read_multiplier` row, or a config without the keys, is not
    prompt-cached: (1.0, 1.0), its input at the base price as before. The same keys and rule as ops/budget_check.py
    cache_write_multiplier."""
    reads = (prices or {}).get("cache_read_multiplier") or {}
    if short_name(model) not in reads:
        return 1.0, 1.0
    return float(prices["cache_write_multiplier"]), float(reads[short_name(model)])


CACHE_FIELDS = ("input_tokens_cache_write", "input_tokens_cache_read")


def sample_request_tokens(sample) -> tuple[int, int, int, int]:
    """(all input, billed output, cache writes, cache reads) of one Inspect sample, summed over its model_usage entries:
    all input = input_tokens + cache reads + cache writes and output = output_tokens, the same sums as the input_tokens
    and output_tokens of aggregate.sample_rows (a registered, hash-pinned file this fix leaves untouched). Reads
    model_usage only (CACHEWRITE-FIX, D30)."""
    tin = tout = cw = cr = 0
    for u in (getattr(sample, "model_usage", None) or {}).values():
        w, r = int(u.input_tokens_cache_write or 0), int(u.input_tokens_cache_read or 0)
        tin += int(u.input_tokens or 0) + r + w
        tout += int(u.output_tokens or 0)
        cw += w
        cr += r
    return tin, tout, cw, cr


def log_request_tokens(log_path) -> list[tuple[int, int, int, int]]:
    """`sample_request_tokens` of every sample of one Inspect log, in log order (token counts only)."""
    from inspect_ai.log import read_eval_log
    return [sample_request_tokens(s) for s in read_eval_log(str(log_path)).samples or []]


def with_cache_parts(reader):
    """A row reader (aggregate.sample_rows, xfmt.sample_rows_x: one row per log sample, in log order) whose rows also
    carry the cache parts of their input_tokens, `input_tokens_cache_write` and `input_tokens_cache_read`, read from the
    same log's model_usage (CACHEWRITE-FIX, D30). They are used for the cost only (`request_tokens`): samples.tsv and
    every other registered output keep their fixed columns, and input_tokens keeps all input. A log whose samples do not
    match the reader's rows one to one (count, id, input and output tokens) raises instead of pricing a guess."""
    def read(log_path):
        from inspect_ai.log import read_eval_log
        rows = reader(log_path)
        samples = read_eval_log(str(log_path)).samples or []
        if len(samples) != len(rows):
            raise ValueError(f"{log_path}: {len(rows)} rows for {len(samples)} samples")
        for r, s in zip(rows, samples):
            tin, tout, cw, cr = sample_request_tokens(s)
            if str(s.id) != str(r.get("id")) or tin != r.get("input_tokens") or tout != r.get("output_tokens"):
                raise ValueError(f"{log_path}: row {r.get('id')} does not match sample {s.id}")
            r.update(zip(CACHE_FIELDS, (cw, cr)))
        return rows
    read.__name__ = f"with_cache_parts({getattr(reader, '__name__', 'reader')})"
    return read


def request_tokens(row: dict) -> tuple[int, int, int, int]:
    """(input, billed output, cache-write input, cache-read input) of one sample row, for `cost_from_tokens`. `input`
    is the row's `input_tokens` (all input: base + cache writes + cache reads, the samples.tsv column); the two cache
    parts are the row's `input_tokens_cache_write` / `input_tokens_cache_read` (`with_cache_parts`; 0 for a row
    without them, whose input is then priced at base)."""
    return (int(row.get("input_tokens") or 0), int(row.get("output_tokens") or 0),
            int(row.get(CACHE_FIELDS[0]) or 0), int(row.get(CACHE_FIELDS[1]) or 0))


def cost_from_tokens(prices: dict | None, model: str, input_tokens: int, billed_output: int, batch: bool,
                     per_request: list[tuple] | None = None) -> dict | None:
    """Cost of measured tokens. per_request = [(input, billed output), ...] or [(input, billed output, cache-write
    input, cache-read input), ...] (`request_tokens`) prices every request at its own tier (READY-ORACLE-REV finding 8),
    the tier chosen on all its input (cache reads and writes included); CACHEWRITE-FIX (D30): of a request's input,
    the cache writes cost `cache_write_multiplier` x and the cache reads the model's `cache_read_multiplier` x the base
    input price (`cache_multipliers`), the rest the base price; a 2-tuple has no cache part. Without per_request the
    totals are priced at the base tier with no cache part (old behaviour)."""
    if not prices or short_name(model) not in prices.get("models", {}):
        return None
    m = prices["models"][short_name(model)]
    disc = prices["batch_discount"] if batch else 1.0
    cw_mult, cr_mult = cache_multipliers(prices, model)
    tiers: dict[str, int] = {}
    cw_tok = cr_tok = 0
    if per_request is not None:
        usd = 0.0
        for req in per_request:
            tin, tout = req[0], req[1]
            cw, cr = (req[2], req[3]) if len(req) > 2 else (0, 0)
            if cw < 0 or cr < 0 or cw + cr > tin:
                raise ValueError(f"request tokens {tuple(req)}: cache writes + reads must lie within the input")
            p_in, p_out, tier = price_tier(m, tin)
            usd += ((tin - cw - cr) * p_in + cw * p_in * cw_mult + cr * p_in * cr_mult + tout * p_out) / 1e6
            tiers[tier] = tiers.get(tier, 0) + 1
            cw_tok += cw
            cr_tok += cr
        usd *= disc
    else:
        usd = (input_tokens * m["input"] + billed_output * m["output"]) / 1e6 * disc
    return dict(usd=round(usd, 6), prices_verified=bool(prices.get("prices_verified")),
                price_in=m["input"], price_out=m["output"], batch_discount=disc,
                **({"requests_by_tier": tiers, "cache_write_tokens": cw_tok, "cache_read_tokens": cr_tok,
                    "cache_write_multiplier": cw_mult, "cache_read_multiplier": cr_mult}
                   if per_request is not None else {}))


# ----------------------------------------------------------------------------- READY-ORACLE-REV: resume, settlement
def remaining_requests(run_dir: str | Path, n_total: int) -> int:
    """Requests a (resumed) run still has to send: the samples without a non-error result, where a result is a
    non-error row of the run's samples.tsv (an earlier invocation finished its aggregation) OR a non-error row scored
    from a fetched batch (READY-ORACLE-REV2 finding 1: a fetched first draw is the datum and is never re-sent). A
    crash before samples.tsv with nothing fetched leaves the conservative full count."""
    from .fetched import done_keys
    return max(0, n_total - len(done_keys(run_dir)))


def fetched_problems(run_dir: str | Path) -> dict:
    """Why a resume of this run dir must stop because of what a fetch returned (READY-ORACLE-REV2 findings 1, 8):
      unscored        succeeded results that are not sample rows (fetched by an older batch_fetch.py, or results whose
                      custom id is not in the run's request map): re-sending their requests would draw them twice, so
                      the resume is refused (exit 4) until they are scored
      served_mismatch a fetched result served by another model than the requested one (no substitution: exit 3)"""
    out = dict(unscored=[], served_mismatch=[])
    for f in sorted((Path(run_dir) / "fetched_batches").glob("*.summary.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        ok = int((s.get("by_type") or {}).get("succeeded", 0))
        if ok and not s.get("rows_file"):
            out["unscored"].append(f"{s.get('batch_id')}: {ok} succeeded results fetched without sample rows "
                                   "(re-fetch with the current scripts/batch_fetch.py)")
        elif int(s.get("unmapped_succeeded") or 0):
            out["unscored"].append(f"{s.get('batch_id')}: {s['unmapped_succeeded']} succeeded results not attributable "
                                   "to a sample (custom id not in batch_requests.jsonl)")
        if s.get("served_mismatch"):
            out["served_mismatch"].append(f"{s.get('batch_id')}: served by {s['served_mismatch']} "
                                          f"(requested {s.get('requested')})")
    return out


def batch_events(run_dir: str | Path) -> list[dict]:
    p = Path(run_dir) / EVENTS_LOG
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def append_event(run_dir: str | Path, **row) -> dict:
    row = dict(t=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **row)
    with open(Path(run_dir) / EVENTS_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def batch_state(run_dir: str | Path) -> dict[str, dict]:
    """Per created batch id of a run dir: its events and whether it is finished. Finished = (the provider completed it
    AND the run that created it returned normally after that, with no `failed` event) OR its results were fetched OR
    the operator marked it abandoned. Anything else is in flight (or orphaned by a crash): its results are billed but
    not in the run's logs, so a resume must not re-send its requests before they are fetched."""
    ids = []
    bid = Path(run_dir) / "batch_ids.jsonl"
    if bid.exists():
        ids = [json.loads(x)["batch_id"] for x in bid.read_text(encoding="utf-8").splitlines() if x.strip()]
    ev = batch_events(run_dir)
    out: dict[str, dict] = {}
    for i in dict.fromkeys(ids):
        mine = [e for e in ev if e.get("batch_id") == i]
        kinds = [e["event"] for e in mine]
        done_at = [k for k, e in enumerate(ev) if e.get("batch_id") == i and e["event"] == "provider-completed"]
        ended_after = bool(done_at) and any(e["event"] == "run-ended" and i in e.get("batch_ids", [])
                                            for e in ev[done_at[0]:])
        finished = ("fetched" in kinds or "abandoned" in kinds) or (ended_after and "failed" not in kinds)
        out[i] = dict(events=kinds, finished=finished, nobatch=i.startswith("nobatch-"))
        if i.startswith("nobatch-"):  # no provider batch: one ledger row per run dir, nothing to fetch
            out[i]["finished"] = True
    return out


def unfinished_batches(run_dir: str | Path) -> list[str]:
    return [i for i, st in batch_state(run_dir).items() if not st["finished"]]


def settle_id(task: str, batch: str, subrun: str, run_dir: str | Path, n: int) -> str:
    """Ledger id of a settlement row: names the task, batch and sub-run (so the shared ledger says which batches ran,
    finding 2) plus a hash of the run dir (which checkout) and a counter (a resumed sub-run settles again)."""
    key = hashlib.sha256(str(Path(run_dir).resolve()).encode()).hexdigest()[:8]
    return f"settle-{task}-{batch}-{subrun}-{key}-{n}"


def settlements(run_dir: str | Path) -> list[dict]:
    p = Path(run_dir) / SETTLE_LOG
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def fetched_cost(run_dir: str | Path) -> float:
    """Computed cost of batches fetched by scripts/batch_fetch.py into <run>/fetched_batches/ (orphaned batches whose
    results never reached the run's logs: billed, so they count)."""
    tot = 0.0
    for f in sorted((Path(run_dir) / "fetched_batches").glob("*.summary.json")):
        tot += float((json.loads(f.read_text(encoding="utf-8")).get("computed") or {}).get("usd") or 0.0)
    return round(tot, 6)


def settle(run_dir: str | Path, task: str, workspace: str, batch: str, subrun: str, ops_dir: Path,
           python: str = sys.executable) -> dict | None:
    """Append one settlement row for a finished (or partial) sub-run: actual_usd = measured cost of everything the run
    dir paid for (run_manifest cost.computed_from_tokens + fetched batches + the recorded estimate of batches marked
    abandoned, whose cost is unknown, and of batches that are not finished: READY-ORACLE-REV2 finding 3) minus what the
    ledger already holds for it (recorded batch estimates + earlier settlements). Negative when the estimate was high.
    None if the run has no manifest or no computed cost (nothing measurable yet: the reserve in task_limit keeps
    covering it)."""
    run_dir = Path(run_dir)
    man = run_dir / "run_manifest.json"
    if not man.exists():
        return None
    comp = (json.loads(man.read_text(encoding="utf-8")).get("cost") or {}).get("computed_from_tokens") or {}
    if comp.get("usd") is None:
        return None
    bid = run_dir / "batch_ids.jsonl"
    rows = [json.loads(x) for x in bid.read_text(encoding="utf-8").splitlines() if x.strip()] if bid.exists() else []
    # an id marked abandoned (never fetched) keeps its recorded estimate: its cost is unknown, not zero; so does an id
    # that is not finished (in flight, failed, orphaned): the provider bills it in full while its results are not in
    # the logs; the settlement that follows its fetch releases the estimate (finding 3)
    abandoned = {e["batch_id"] for e in batch_events(run_dir) if e.get("event") == "abandoned"}
    unfinished = set(unfinished_batches(run_dir))
    kept = sum(float(r.get("estimated_usd") or 0.0) for r in rows
               if r.get("recorded") and (r["batch_id"] in abandoned or r["batch_id"] in unfinished))
    measured = round(float(comp["usd"]) + fetched_cost(run_dir) + kept, 6)
    held = sum(float(r.get("estimated_usd") or 0.0) for r in rows if r.get("recorded"))
    prev = settlements(run_dir)
    held += sum(float(r.get("actual_usd") or 0.0) for r in prev if r.get("recorded"))
    delta = round(measured - held, 6)
    row = dict(t=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               batch_id=settle_id(task, batch, subrun, run_dir, len(prev) + 1), measured_usd=measured,
               ledger_before_usd=round(held, 6), actual_usd=delta, prices_verified=comp.get("prices_verified"),
               recorded=None)
    r = subprocess.run([python, str(Path(ops_dir) / "budget_check.py"), "record", "--batch-id", row["batch_id"],
                        "--task", task, "--workspace", workspace, "--estimated-usd", "0",
                        f"--actual-usd={delta}"], capture_output=True, text=True, env=ops_env(Path(ops_dir)))
    row["recorded"] = r.returncode == 0
    row["record_exit"] = r.returncode
    row["record_output"] = (r.stdout or r.stderr).strip()[:300]
    row["kept_unfinished_usd"] = round(sum(float(x.get("estimated_usd") or 0.0) for x in rows
                                           if x.get("recorded") and x["batch_id"] in unfinished), 6)
    with open(run_dir / SETTLE_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


# ----------------------------------------------------------------------------- READY-ORACLE-REV2 finding 6: lock
LOCK_NAME = ".paid_batch.lock"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # exists, owned by someone else
        return True
    return True


class BatchLock:
    """Exclusive lock file <batch dir>/.paid_batch.lock (O_CREAT | O_EXCL; pid, host and start time inside) held for
    the whole life of one scripts/paid_batch.py invocation, so two submissions or two RESUME=1 of the same batch
    started close together cannot both send (finding 6). A lock whose pid is no longer alive on this host is stale and
    is taken over (the takeover is recorded in the new lock file)."""

    def __init__(self, batch_dir: Path):
        self.path = Path(batch_dir) / LOCK_NAME
        self.held = False
        self.info: dict = {}

    def acquire(self) -> tuple[bool, dict | None]:
        """(True, None) when acquired; (False, holder) while another live process holds it."""
        import socket
        self.path.parent.mkdir(parents=True, exist_ok=True)
        info = dict(pid=os.getpid(), host=socket.gethostname(),
                    started=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
        for _ in range(3):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                try:
                    holder = json.loads(self.path.read_text(encoding="utf-8") or "{}")
                except (OSError, ValueError):
                    holder = {}
                pid = int(holder.get("pid") or 0)
                if pid and (holder.get("host") not in (None, info["host"]) or _pid_alive(pid)):
                    return False, holder
                # stale (dead pid on this host, or unreadable): move it aside (kept readable) and try again
                try:
                    os.replace(self.path, self.path.with_name(f"{LOCK_NAME}.stale-{os.getpid()}"))
                except FileNotFoundError:
                    pass
                info["took_over"] = holder
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(info) + "\n")
            self.held, self.info = True, info
            return True, None
        return False, {"reason": "could not take over a stale lock"}

    def release(self) -> None:
        if not self.held:
            return
        try:
            cur = json.loads(self.path.read_text(encoding="utf-8") or "{}")
            if int(cur.get("pid") or 0) == os.getpid():
                released = self.path.with_name(f"{LOCK_NAME}.released")
                os.replace(self.path, released)  # never deleted: the last holder stays readable
        except (OSError, ValueError):
            pass
        self.held = False
