"""Layer-2 runner: gpt-4o-mini-2024-07-18 by the Batch API, one plan for the full paper design (DD-045 as reviewed;
owner note 2026-11-17 ~22:35 governs). `make batch-layer2-gpt4omini` (MOCK=1 sandbox offline, PLAN_ONLY=1, RESUME=1
is the same command: every call resumes from <run dir>/state.json).

  .venv/bin/python -I scripts/layer2_run.py [advance] [--wait]        real run: advances one step at a time
  .venv/bin/python -I scripts/layer2_run.py advance --mock --sandbox D --wait   same path, offline mock provider
  .venv/bin/python -I scripts/layer2_run.py plan [--mock --sandbox D]  plan + cost table + budget_check --dry-run
  .venv/bin/python -I scripts/layer2_run.py report [--mock --sandbox D]  report.md / report.json / samples.tsv.gz /
                                              decode_gate.json; refused while a string is pending the blind audit
                                              (--before-audit overrides: the owner's explicit choice)
  .venv/bin/python -I scripts/layer2_run.py report --gate-only [...]    LAYER2-GATE-FIX: decode gate H2 only: prints
                                              pass / fail / pending audit and which of H2's conditions (a)-(e) is unmet,
                                              writes decode_gate.json; no accuracy, cell value, count by cell or paper
                                              figure
  .venv/bin/python -I scripts/layer2_run.py audit-sheet [--confirm-rows N]  the blind sheet unique_answers.tsv:
                                              every unique string pending audit, sorted by the string, no scenario,
                                              label, hit, model, item or count, an empty `audit` column; more than 300
                                              rows: writes nothing (exit 6) unless --confirm-rows names the row count
  .venv/bin/python -I scripts/layer2_run.py audit-apply --auditor NAME  reads the filled sheet back into the decoder's
                                              audit table oracle_cls/decode_map_d2.tsv (label, auditor, date)
  .venv/bin/python -I scripts/layer2_run.py status [--mock --sandbox D]
  .venv/bin/python -I scripts/layer2_run.py check [--mock --sandbox D]   DD-050: every requirement of the run's own
                                              gate, one line each, and the refusal of the other paid runs; sends nothing

One invocation of `advance`:
  1 run lock (<run dir>/.paid_batch.lock, oracle_cls.paid.BatchLock): a second runner process is refused (exit 7)
  2 preflight, real only: the first day (DD-050, owner note 2026-11-18 ~05:00: 2026-11-20, or the not_before of the
    key `layer2_gate_20261118` once the OWNER has written it into ops/budget.yaml; oracle_cls.layer2.floor_problem),
    ops/ is the workspace's (never a sandbox), no
    redirected base URL, the pinned `openai` package, OPENAI_API_KEY present (read from the environment or the
    primary checkout's .env; never printed). Mock: a sandbox ops dir only, never the real one.
  3 a wave whose batches were created: retrieve; not ended -> exit 5 (run again later; --wait polls). A create whose
    answer was lost: the account's batch list is read page by page and matched on metadata.input_sha256; found ->
    adopted and recorded, never created again; not found -> the wave is planned again under a fresh approval.
  4 ended: output and error files downloaded verbatim (outside git), hashed; results parsed; ledger settled: completed
    and expired batches at measured usage (usage x ops/budget.yaml price x batch discount), failed and cancelled
    batches HELD at their bound (billing unverified, owner point 5); then the wave checks: C1 served model equal to the
    dated id, C2 errors <= 2%, C6 no response above 32 completion tokens, C7 no reasoning tokens, and on wave 0 C3
    truncation per PV (<= 5%) and per cell (< 3) and C4 measured / planned input 0.85-1.15 per PV. A failed check
    stops the run (exit 3); nothing more is sent. C3 on wave 0 stops for the owner: the cap is never changed after
    outputs are seen (owner point 2), so the wave stays the datum; `--owner-ack C3 --note` records the owner's go.
    LAYER2-RUN-FIX (review FR-LAYER2-RUN-PREP): a failed or cancelled batch writes no result rows (its requests stay
    unsent) and stops for the owner (batch-failed / batch-cancelled); on later waves errors other than batch_expired
    above 2% stop for the owner (C2). These and C3 are holds (state.json `hold`), kept apart from the last exit and
    cleared only by an `--owner-ack` naming the check given after the hold; an exit-3 hold is never cleared. Every
    file with a batch id has its ledger row at its bound before it is fetched or settled.
    LAYER2-RUN-FIX2 (review FR2-LAYER2-RUN-FIX): a canary wave with a failed or cancelled batch writes no basis, is
    superseded and stops for the owner; after the go the canary is planned again with its checks; the runner never ends
    as done while a request has no result (A). At create, late or with a stale approval: a wave with some batches keeps
    only those and is fetched and settled; a wave with none is superseded (re-planned under a fresh approval, or ends
    when late) (B). An acknowledgement is refused unless the run holds for that check; C3 is raised whatever came
    before (C). The batch stop also names the error share above 2% (D). A new run directory is refused when this task
    has used an approval (E).
  5 next wave: refused while any `layer2` ledger row lacks its settlement (review R3); after the last submission date
    nothing new is sent and the report names the incomplete cells (owner point 4). C5: the core's remaining bound at
    the measured basis must fit the money left; before the first tail wave the whole tail's bound must fit (all or
    nothing); every wave gets its own approving `budget_check check` with out_tok = the BOUND output. Any refusal
    stops the run for the owner (exit 6): no cell is dropped, nothing is shrunk.
  6 input files rendered from the materialised items (cls-v1), checked (four body fields, dated id, <= 50,000 lines,
    <= 150 MB), hashed; approval validated (bound to this run, wave and input hashes; single use) and consumed;
    upload; create (metadata run_id, wave, input_sha256); the batch id goes to batch_ids.jsonl at once and is recorded
    in the ledger at its bound.
Exit codes: 0 done (or reported as it stands after the last submission date), 2 gate closed (nothing sent), 3 stopped
by a check, 4 refused (input, environment, ledger), 5 a batch has not ended, 6 stopped for the owner (budget), 7 locked.
LAYER2-RETRY-FIX (owner note 2026-11-18 11:37 NZ, item 2): the read-only provider calls (batch retrieve, file content,
each page of the batch list) are retried on 5xx, timeouts and connection errors (oracle_cls.layer2_client.ReadRetry:
READ_ATTEMPTS attempts, backoff READ_RETRY_DELAYS_S; zero delays in mock mode); still failing, the runner exits 5 with
one line naming the call, having written nothing (the wave stays as it was; a list read in part is never taken as "no
batch found"). Upload and create are not retried and behave as before. Any other exception ends as on main with its
traceback and exit 1, then one line with its type; the run lock is released on every exit path (finally).
No test makes a network call: tests use --mock (oracle_cls.layer2_client.MockProvider).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import inspect
import io
import json
import os
import re
import subprocess
import sys
import time
import traceback
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import layer2 as L  # noqa: E402
from oracle_cls import layer2_client as LC  # noqa: E402
from oracle_cls import paid  # noqa: E402
from oracle_cls import decode as DEC, model_audit as MA  # noqa: E402  (MA: DD-096 layer-2 guard)
from oracle_cls.aggregate import decode_gate  # noqa: E402
from oracle_cls.decode import decode_detail, decoder_sha256  # noqa: E402

NZ = ZoneInfo("Pacific/Auckland")
PREP = ROOT / "runs" / "2026-11-17" / "LAYER2-RUN-PREP" / "prep"
DATA_ROOT = Path.home() / "data" / "oracle-replication" / "layer2"
RUN_NAME = "layer2-gpt4omini"
EXIT_DONE, EXIT_GATE, EXIT_CHECK, EXIT_REFUSED, EXIT_PENDING, EXIT_OWNER, EXIT_LOCKED = 0, 2, 3, 4, 5, 6, 7
EXIT_ERROR = 1          # an unexpected exception (Python's own exit code for an uncaught one)
MOCK_QUEUE_LIMIT = 6_000
# owner stops that hold the run until an acknowledgement names them (review FR-LAYER2-RUN-PREP findings 1 and 2)
ACK_CHECKS = ("C3", "C2", "batch-failed", "batch-cancelled")
KEY_VAR = "OPENAI_API_KEY"


class Stop(Exception):
    def __init__(self, code: int, reason: str, **extra):
        super().__init__(reason)
        self.code, self.reason, self.extra = code, reason, extra


def now_nz() -> dt.datetime:
    return dt.datetime.now(NZ)


def jdump(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, default=str) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def jappend(p: Path, row: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=str) + "\n")


def jlines(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


# ----------------------------------------------------------------------------------------------- context
class Ctx:
    def __init__(self, a):
        self.mock = bool(a.mock)
        self.wait = bool(getattr(a, "wait", False))
        self.poll_s = 0.0 if self.mock else float(getattr(a, "poll_seconds", 600) or 600)
        if self.mock:
            if not a.sandbox:
                raise Stop(EXIT_REFUSED, "--mock needs --sandbox DIR")
            sb = Path(a.sandbox).resolve()
            self.sandbox = sb
            self.ops = make_sandbox(sb)
            self.run_dir = Path(a.run_dir).resolve() if a.run_dir else sb / "run"
            self.data_dir = Path(a.data_dir).resolve() if a.data_dir else sb / "data"
            self.provider_dir = sb / "provider"
            self.queue_limit = int(a.queue_limit or MOCK_QUEUE_LIMIT)
            self.today = dt.date.fromisoformat(a.today) if a.today else now_nz().date()
            # LAYER2-GATE-FIX: a mock run decodes with its own copy of the audit table, so a mock audit never writes
            # the repository's table (a real run always uses oracle_cls/decode_map_d2.tsv, the one table of every model)
            self.audit_table = sb / DEC.MAP_PATH.name
            if not self.audit_table.exists():
                sb.mkdir(parents=True, exist_ok=True)
                self.audit_table.write_bytes(DEC.MAP_PATH.read_bytes())
        else:
            if a.today:
                raise Stop(EXIT_REFUSED, "--today is for mock runs only")
            self.sandbox = None
            env_prob = paid.ops_env_problem(ROOT)
            if env_prob:
                raise Stop(EXIT_REFUSED, env_prob)
            self.ops = paid.repo_workspace_ops(ROOT)
            if self.ops is None:
                raise Stop(EXIT_REFUSED, "workspace ops/ with budget.yaml not found above the repository")
            if paid.is_sandbox(self.ops):
                raise Stop(EXIT_REFUSED, "a real run never uses a sandbox budget config")
            self.run_dir = Path(a.run_dir).resolve() if a.run_dir else default_run_dir()
            self.data_dir = Path(a.data_dir).resolve() if a.data_dir else DATA_ROOT / self.run_dir.parent.name
            self.provider_dir = None
            self.queue_limit = int(a.queue_limit or L.DEFAULT_QUEUE_LIMIT)
            self.today = now_nz().date()
            self.audit_table = DEC.MAP_PATH
        self.prep = Path(a.prep).resolve() if getattr(a, "prep", None) else None
        self.plan_out = getattr(a, "plan_out", None)
        self.state_p = self.run_dir / "state.json"
        self.queue_limit_given = a.queue_limit          # None when not given (owner note 2026-11-18 11:56 item 3b)
        self.resubmit_waits = L.MOCK_RESUBMIT_WAITS_S if self.mock else L.RESUBMIT_WAITS_S

    def cfg(self) -> dict:
        return yaml.safe_load((self.ops / "budget.yaml").read_text(encoding="utf-8"))


def default_run_dir() -> Path:
    found = sorted(ROOT.glob(f"runs/*/{RUN_NAME}/state.json"))
    if found:
        return found[-1].parent
    return ROOT / "runs" / str(now_nz().date()) / RUN_NAME


def make_sandbox(sb: Path) -> Path:
    """A sandbox ops dir: the workspace budget config when one exists (gates opened in the copy only), else a minimal
    one; the layer-2 model row (standard prices; batch discount 0.5) and the layer2 workspace at the US$45 cap; an empty
    ledger; a byte copy of the repository's budget_check.py."""
    ops = sb / "ops"
    if (ops / "budget.yaml").exists():
        return ops
    (ops / "ledger").mkdir(parents=True, exist_ok=True)
    (ops / "budget_approvals").mkdir(exist_ok=True)
    real = paid.repo_workspace_ops(ROOT)
    cfg = yaml.safe_load((real / "budget.yaml").read_text(encoding="utf-8")) if real and not paid.is_sandbox(real) \
        else {"batch_discount": 0.5, "models": {}, "workspaces": {},
              "defaults": {"retry_margin": L.MARGINS[0], "safety_buffer": L.MARGINS[1]}, "owner_prerequisites": {}}
    cfg["sandbox"] = True
    cfg.pop(L.GATE_KEY, None)  # the offline sandbox never inherits the owner's key (DD-050 review C2)
    cfg["sandbox_note"] = "LAYER2 offline sandbox: gates opened in this copy only; never a real approval"
    cfg["paid_api_not_before"] = "2026-11-01"
    cfg["owner_prerequisites"] = {k: True for k in cfg.get("owner_prerequisites") or {}}
    cfg["prices_verified"] = True
    cfg.setdefault("models", {})[L.MODEL_ID] = {"input": 0.15, "output": 0.60, "shrink_rank": 1,
                                                 "model_version": "sandbox stand-in", "checked_on": "sandbox"}
    cfg.setdefault("workspaces", {})[L.WORKSPACE] = {"cap_usd": L.CAP_USD}
    (ops / "budget.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    (ops / "budget_check.py").write_bytes((ROOT / "ops" / "budget_check.py").read_bytes())
    (ops / "ledger" / "batches.jsonl").write_text("", encoding="utf-8")
    return ops


# ----------------------------------------------------------------------------------------------- sample, tokens
class Sample:
    """The request set: manifest rows, ordered requests, per-request content tokens, items (lazily)."""

    def __init__(self, ctx: Ctx):
        self.ctx = ctx
        if ctx.mock and ctx.prep is None:
            rows, items = LC.synthetic_sample()
            self.rows = rows
            self._items = {it["idx"]: it for it in items}
            self.tokens = {}
            for it in items:
                for pv in L.PVS:
                    self.tokens[L.custom_id(it["idx"], pv)] = LC.mock_tokens(L.render_request(it, pv))
            self.source = dict(kind="synthetic mock sample", n_items=len(rows))
        else:
            prep = ctx.prep or PREP
            meta = json.loads((prep / "prepare_meta.json").read_text(encoding="utf-8"))
            if not ctx.mock and (meta.get("mock") or meta.get("tokenizer") != "tiktoken o200k_base (local cache)"):
                raise Stop(EXIT_REFUSED, "a real run never takes a mock prepared sample (prepare_meta.json: mock / tokenizer)")
            self.rows = L.load_manifest(ROOT / meta["manifest"] if not Path(meta["manifest"]).is_absolute()
                                        else meta["manifest"])
            counts_sha256 = L.counts_digest(meta)   # old prepare_meta.json files keep the earlier field name
            if L.sha256_file(prep / "token_counts.tsv.gz") != counts_sha256:
                raise Stop(EXIT_REFUSED, "token_counts.tsv.gz differs from prepare_meta.json")
            self.tokens = L.read_token_counts(prep / "token_counts.tsv.gz")
            self._items = None
            self.items_path = Path(meta["items_file"])
            self.items_sha256 = meta["items_sha256"]
            self.source = dict(kind="prepared sample", prep=str(prep), manifest_sha256=meta["manifest_sha256"],
                               items_sha256=meta["items_sha256"], counts_sha256=counts_sha256)
        self.reqs = L.ordered_requests(self.rows)
        self.by_id = {q["custom_id"]: q for q in self.reqs}

    def items(self) -> dict:
        if self._items is None:
            if L.sha256_file(self.items_path) != self.items_sha256:
                raise Stop(EXIT_REFUSED, f"{self.items_path} differs from the prepared items (sha256)")
            with gzip.open(self.items_path, "rt", encoding="utf-8") as f:
                self._items = {d["idx"]: d for d in map(json.loads, f)}
        return self._items

    def text(self, cid: str) -> str:
        q = self.by_id[L.base_id(cid)]
        return L.render_request(self.items()[q["idx"]], q["pv"])


# ----------------------------------------------------------------------------------------------- state
def load_state(ctx: Ctx, sample: Sample) -> dict:
    if ctx.state_p.exists():
        st = json.loads(ctx.state_p.read_text(encoding="utf-8"))
        if st["mode"] != ("mock" if ctx.mock else "real"):
            raise Stop(EXIT_REFUSED, f"{ctx.state_p} is a {st['mode']} run")
        return st
    # review finding 4: a new run directory never starts the plan again against the same ledger or data directory
    l2_rows = [r for r in ledger(ctx) if r.get("workspace") == L.WORKSPACE]
    res_p = ctx.data_dir / "results.jsonl"
    # review FR2 finding E: an approval used by this task counts too (a run stopped between approval and ledger row)
    used = [u for u in jlines(ctx.ops / paid.USED_LOG) if u.get("task") == L.TASK]
    if l2_rows or res_p.exists() or used:
        runs = sorted({u.get("run_id") for u in used if u.get("run_id")})
        why = (f"the ledger already has {len(l2_rows)} `{L.WORKSPACE}` rows" if l2_rows else
               f"{res_p} already exists" if res_p.exists() else
               f"{paid.USED_LOG} already has {len(used)} approval(s) used by {L.TASK}")
        raise Stop(EXIT_REFUSED, f"no state.json in {ctx.run_dir}, but {why}: a layer-2 run exists "
                                 f"(run directory {', '.join(runs) or 'unknown: not in used_approvals.jsonl'}); resume "
                                 "it with the same --run-dir (Makefile L2_RUN); a new run directory is refused")
    return dict(version=1, task=L.TASK, model=L.MODEL_ID, mode="mock" if ctx.mock else "real",
                run_id=str(ctx.run_dir), created=now_nz().isoformat(timespec="seconds"), cap_usd=L.CAP_USD,
                queue_limit=ctx.queue_limit, sample=sample.source, n_requests=len(sample.reqs), waves=[],
                basis=dict(framing=L.FRAMING_ALLOWANCE, out_bound=L.OUTPUT_CAP, measured=False), stop=None, acks=[],
                not_run_time=False, hold=None, decoder_sha256=decoder_sha256())


def save_state(ctx: Ctx, st: dict) -> None:
    jdump(ctx.state_p, st)


def results(ctx: Ctx) -> list[dict]:
    return jlines(ctx.data_dir / "results.jsonl")


def request_status(st: dict, sample: Sample, res: list[dict]) -> dict:
    """Per base request: 'done' (a non-error result, or the re-send errored too), 'resend' (attempt 1 errored, not yet
    re-sent), 'inflight' (in a wave not settled), else 'todo'."""
    out = {}
    by = defaultdict(list)
    for r in res:
        by[L.base_id(r["custom_id"])].append(r)
    for cid, rs in by.items():
        if any(L.outcome_of(r) != "error" for r in rs) or any(r["custom_id"].endswith("-r2") for r in rs):
            out[cid] = "done"
        else:
            out[cid] = "resend"
    for w in st["waves"]:
        if w["status"] not in ("approved", "creating", "created"):
            continue
        for cid in wave_ids(ctx_of(st), w):
            out[L.base_id(cid)] = "inflight"
    return out


_CTX = {}


def ctx_of(st):
    return _CTX["ctx"]


def wave_ids(ctx: Ctx, w: dict) -> list[str]:
    p = ctx.data_dir / "waves" / f"wave-{w['wave']:03d}.ids"
    return p.read_text(encoding="utf-8").split()


# ----------------------------------------------------------------------------------------------- ledger
def ledger(ctx: Ctx) -> list[dict]:
    return jlines(ctx.ops / "ledger" / "batches.jsonl")


def spent(ctx: Ctx) -> float:
    return round(sum(r.get("actual_usd", r.get("estimated_usd", 0.0)) for r in ledger(ctx)
                     if r.get("workspace") == L.WORKSPACE), 6)


def settle_id(batch_id: str) -> str:
    return f"settle-{L.TASK}-{batch_id}"


_now = now_nz          # tests patch these two (injected clock)
_sleep = time.sleep


def ended_record(ctx: Ctx, f: dict) -> dict | None:
    p = ctx.data_dir / "batches" / f"{f['batch_id']}.ended.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def zero_unrun(b: dict | None) -> bool:
    """Owner note 2026-11-18 11:56 item 2, exact, with total 0 added by the owner's reply of 12:06 (review finding F1):
    status failed, no output file, no error file, request_counts present with 0 in total, 0 completed and 0 failed."""
    if not isinstance(b, dict) or b.get("status") != "failed" or b.get("output_file_id") or b.get("error_file_id"):
        return False
    rc = b.get("request_counts")
    return isinstance(rc, dict) and all(type(rc.get(k)) is int and rc[k] == 0 for k in ("total", "completed", "failed"))


def token_refused(b: dict | None) -> bool:
    """Item 3a: zero_unrun and every errors.data[].code == L.RESUBMIT_CODE (at least one entry)."""
    if not zero_unrun(b):
        return False
    data = b["errors"].get("data") if isinstance(b.get("errors"), dict) else None
    return isinstance(data, list) and bool(data) and all(isinstance(e, dict) and e.get("code") == L.RESUBMIT_CODE
                                                         for e in data)


def release_id(batch_id: str) -> str:
    return settle_id(batch_id) + "-release"


def unsettled_rows(ctx: Ctx) -> list[str]:
    """Review R3: ledger rows of the layer2 workspace without their settlement row (no wave is planned meanwhile)."""
    rows = [r for r in ledger(ctx) if r.get("workspace") == L.WORKSPACE]
    ids = {r["batch_id"] for r in rows}
    return [r["batch_id"] for r in rows if not r["batch_id"].startswith("settle-") and settle_id(r["batch_id"]) not in ids]


def budget_check(ctx: Ctx, *args) -> tuple[int, dict | str]:
    r = subprocess.run([sys.executable, str(paid.budget_check_script(ctx.ops)), *args], capture_output=True, text=True,
                       env=paid.ops_env(ctx.ops))
    try:
        return r.returncode, json.loads(r.stdout)
    except ValueError:
        return r.returncode, (r.stdout + r.stderr).strip()[:500]


def record(ctx: Ctx, batch_id: str, est: float, actual: float | None = None, approval: str | None = None) -> int:
    args = ["record", "--batch-id", batch_id, "--task", L.TASK, "--workspace", L.WORKSPACE, "--estimated-usd",
            str(round(est, 6))]
    if actual is not None:
        args.append(f"--actual-usd={round(actual, 6)}")
    if approval:
        args += ["--approval", approval]
    rc, _out = budget_check(ctx, *args)
    return rc


def prices(ctx: Ctx) -> tuple[float, float]:
    c = ctx.cfg()
    m = (c.get("models") or {}).get(L.MODEL_ID)
    if not m:
        raise Stop(EXIT_GATE, f"no `{L.MODEL_ID}` row in ops/budget.yaml models (owner step: checklist block 6b)")
    if (c.get("workspaces") or {}).get(L.WORKSPACE) is None:
        raise Stop(EXIT_GATE, f"no `{L.WORKSPACE}` workspace in ops/budget.yaml (owner step: checklist block 6b)")
    d = c["batch_discount"]
    if m["input"] * d < L.PUBLIC_BATCH_PRICE["input"] - 1e-9 or m["output"] * d < L.PUBLIC_BATCH_PRICE["output"] - 1e-9:
        raise Stop(EXIT_GATE, "the layer-2 row prices below the Batch prices registered on 2026-11-17 (0.075 / 0.30): "
                              "write the standard prices; the file's discount halves them")
    return m["input"] * d, m["output"] * d


def est_bound(ctx: Ctx, n: int, input_tokens: float, out_bound: int) -> float:
    """ops/budget_check.py estimate for n requests (margins on), at the bound output."""
    p_in, p_out = prices(ctx)
    return (input_tokens * p_in + n * out_bound * p_out) / 1e6 * (1 + L.MARGINS[0]) * (1 + L.MARGINS[1])


def measured_usd(ctx: Ctx, rows: list[dict]) -> float:
    p_in, p_out = prices(ctx)
    return sum((r.get("prompt_tokens") or 0) * p_in + (r.get("completion_tokens") or 0) * p_out for r in rows) / 1e6


# ----------------------------------------------------------------------------------------------- preflight
def preflight(ctx: Ctx):
    """Real: the date floor, the budget rows, the base URL, the package and the key (in that order: nothing is read
    from a key file before the date floor has passed). Returns the provider client."""
    if ctx.mock:
        if not paid.is_sandbox(ctx.ops):
            raise Stop(EXIT_REFUSED, "mock runs only use a sandbox ops dir")
        prices(ctx)
        return LC.ReadRetry(LC.MockProvider(ctx.provider_dir), delays=(0,) * len(LC.READ_RETRY_DELAYS_S))
    why = L.floor_problem(ctx.cfg(), ctx.today)      # DD-050: 2026-11-20, or the owner's own key for this run
    if why:
        raise Stop(EXIT_GATE, why)
    prices(ctx)
    prob = LC.redirect_problem()
    if prob:
        raise Stop(EXIT_REFUSED, prob)
    try:
        import openai
    except ImportError:
        raise Stop(EXIT_REFUSED, "package `openai` (pinned 3.51.0) is not installed in .venv")
    if openai.__version__ != "3.51.0":
        raise Stop(EXIT_REFUSED, f"openai {openai.__version__} installed, 3.51.0 pinned")
    key = os.environ.get(KEY_VAR) or key_from_file()
    if not key:
        raise Stop(EXIT_GATE, f"{KEY_VAR} not set (owner step: `ops/owner_1120.py set-key openai`)")
    return LC.ReadRetry(LC.OpenAIBatchClient(key))


def key_from_file() -> str | None:
    """OPENAI_API_KEY from the primary checkout's key file (ops/owner_1120.py set-key openai writes it there); only
    this one variable is taken, in memory."""
    r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    p = Path(r.stdout.strip()).parent / ".env"
    if not p.is_file():
        return None
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("export "):
            line = line[7:].lstrip()
        k, sep, v = line.partition("=")
        if sep and k.strip() == KEY_VAR:
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            return v or None
    return None


# ----------------------------------------------------------------------------------------------- planning
def basis(st: dict) -> tuple[float, int]:
    return float(st["basis"]["framing"]), int(st["basis"]["out_bound"])


def next_wave_ids(ctx: Ctx, st: dict, sample: Sample, res: list[dict]) -> tuple[str, list[str]] | None:
    """(kind, custom ids) of the next wave: the canary first; then core requests in priority order (re-sends of errored
    core requests first); the tail only when no core request is left. At most WAVE_FRACTION x queue limit planned input
    tokens per wave (one request alone if it is larger)."""
    status = request_status(st, sample, res)
    framing, _ = basis(st)
    cap = L.WAVE_FRACTION * st["queue_limit"]
    if not any(w["kind"] == "canary" and w["status"] != "superseded" for w in st["waves"]):
        # review FR2 finding A: a canary wave superseded (failed or cancelled batch) is planned again, without the
        # canary requests that already have a result
        return "canary", [q["custom_id"] for q in sample.reqs if q["step"] == "canary" and q["custom_id"] not in status]
    resend = [c for c, s in status.items() if s == "resend"]
    # review FR2 finding A: a canary request without a result is never left out
    todo = [q for q in sample.reqs if q["custom_id"] not in status]
    core_left = [c for c in resend if sample.by_id[c]["step"] != L.TAIL_STEP] + \
        [q["custom_id"] for q in todo if q["step"] != L.TAIL_STEP]
    if core_left:
        kind, cands = "core", core_left
    else:
        tail = [c for c in resend if sample.by_id[c]["step"] == L.TAIL_STEP] + \
            [q["custom_id"] for q in todo if q["step"] == L.TAIL_STEP]
        if not tail:
            return None
        kind, cands = "tail", tail
    ids, tot = [], 0.0
    for c in cands:
        t = sample.tokens[c] + framing
        if ids and tot + t > cap:
            break
        ids.append(L.custom_id(sample.by_id[c]["idx"], sample.by_id[c]["pv"], resend=c in resend))
        tot += t
    return kind, ids


def remaining_bound(ctx: Ctx, st: dict, sample: Sample, res: list[dict], kind: str) -> tuple[int, float]:
    """(requests, bound USD with margins) of everything of `kind` (core / tail) not yet sent, re-sends included."""
    status = request_status(st, sample, res)
    framing, ob = basis(st)
    if kind == "core":
        sel = [q for q in sample.reqs if q["step"] != L.TAIL_STEP]
    else:
        sel = [q for q in sample.reqs if q["step"] == L.TAIL_STEP]
    left = [q for q in sel if status.get(q["custom_id"]) in (None, "resend")]
    tin = sum(sample.tokens[q["custom_id"]] + framing for q in left)
    return len(left), est_bound(ctx, len(left), tin, ob) if left else 0.0


def write_inputs(ctx: Ctx, sample: Sample, w: dict, ids: list[str]) -> list[dict]:
    lines = [L.request_line(c, sample.text(c)) for c in ids]
    sizes = [len(x.encode("utf-8")) + 1 for x in lines]
    files = []
    for k, rg in enumerate(L.cut_files(sizes)):
        chunk = lines[rg.start:rg.stop]
        probs = L.check_input_file(chunk)
        if probs:
            raise Stop(EXIT_CHECK, f"request check failed for wave {w['wave']} file {k}: {probs[:5]}")
        p = ctx.data_dir / "inputs" / f"wave-{w['wave']:03d}-f{k:02d}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(chunk) + "\n", encoding="utf-8")
        files.append(dict(name=p.name, path=str(p), sha256=L.sha256_file(p), bytes=p.stat().st_size, n=len(chunk),
                          first=rg.start, file_id=None, batch_id=None, batch_status=None, settled=False))
    return files


def validate_approval(ctx: Ctx, path: Path, st: dict, w: dict, ob: int) -> str | None:
    """The approval licenses exactly this wave: approved, fresh (<= 6 h), task / workspace, no open gate, every item
    bound to this run, wave and input hashes, the bound output, cap 32, request count; never used before (single
    use, <ops>/ledger/used_approvals.jsonl)."""
    try:
        ap = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return f"approval unreadable: {e}"
    if path.parent.resolve() != (ctx.ops / L.APPROVALS_DIR).resolve():     # DD-050: this task's own directory
        return f"approval is not from this run's ops dir ({L.APPROVALS_DIR}/)"
    if ap.get("approved") is not True or not ap.get("ok") or ap.get("gate_reasons"):
        return "approval is not an approved, within-budget check with all gates open"
    if ap.get("task") != L.TASK or ap.get("workspace") != L.WORKSPACE:
        return f"approval is for {ap.get('task')}/{ap.get('workspace')}"
    t = dt.datetime.fromisoformat(ap["approved_at"])
    age = (dt.datetime.now(t.tzinfo) - t).total_seconds() / 3600
    if age > paid.APPROVAL_MAX_AGE_H:
        return f"approval is {age:.1f} h old"
    shas = [f["sha256"] for f in w["files"]]
    n = 0
    for it in ap.get("items", []):
        if it.get("run_id") != st["run_id"] or it.get("wave") != w["wave"] or it.get("input_sha256") != shas:
            return "approval item not bound to this run, wave and input files"
        if int(it.get("out_tok", 0)) < ob or int(it.get("max_tokens", 0)) != L.OUTPUT_CAP:
            return "approval item does not price the bound output"
        n += int(it["n"])
    if n != w["n"]:
        return f"approval covers {n} requests, wave has {w['n']}"
    sha = L.sha256_file(path)
    used = jlines(ctx.ops / paid.USED_LOG)
    if any(u.get("approval_sha256") == sha for u in used):
        return "approval already used (single use)"
    return None


def submit_wave(ctx: Ctx, st: dict, sample: Sample, res: list[dict], client) -> None:
    if ctx.today > L.LAST_SUBMISSION:
        st["not_run_time"] = True
        save_state(ctx, st)
        raise Stop(EXIT_DONE, f"after the last submission date {L.LAST_SUBMISSION}: nothing new is sent; the report "
                              "names the incomplete cells (owner point 4)")
    uns = unsettled_rows(ctx)
    if uns:
        raise Stop(EXIT_REFUSED, f"ledger rows of `{L.WORKSPACE}` without settlement: {uns[:5]} (review R3)")
    rs = st.get("resubmit")
    last = st["waves"][-1] if st["waves"] else None
    if not rs and last and last["status"] == "superseded" and last.get("resubmit_of") is not None:
        # a re-submission wave for which no batch came to exist (stale approval, or none found after a lost create) is
        # sent again as the same attempt, without a new wait: the count per origin wave stays exact (item 3a)
        t0 = _now().isoformat(timespec="seconds")
        rs = dict(origin=last["resubmit_of"], from_wave=last["wave"], files=[f["name"] for f in last["files"]],
                  attempt=last["attempt"], not_before=t0, at=t0)
    if rs:
        left = (dt.datetime.fromisoformat(rs["not_before"]) - _now()).total_seconds()
        if left > 0:
            if not ctx.wait:
                raise Stop(EXIT_PENDING, f"wave {rs['from_wave']} was refused by the provider ({L.RESUBMIT_CODE}); "
                                         f"re-submission {rs['attempt']} of {L.RESUBMIT_MAX} not before "
                                         f"{rs['not_before']}; nothing was sent; run again then")
            print(f"[layer2] wave {rs['from_wave']} was refused by the provider ({L.RESUBMIT_CODE}); waiting until "
                  f"{rs['not_before']} for re-submission {rs['attempt']} of {L.RESUBMIT_MAX}; nothing is sent meanwhile",
                  flush=True)
            _sleep(left)
        src = st["waves"][rs["from_wave"]]
        all_ids = wave_ids(ctx, src)
        ids = [c for f in src["files"] if f["name"] in rs["files"] for c in all_ids[f["first"]:f["first"] + f["n"]]]
        stat = request_status(st, sample, res)
        if any(stat.get(L.base_id(c)) not in (None, "resend") for c in ids):
            raise Stop(EXIT_REFUSED, f"re-submission of wave {rs['from_wave']}: a request already has a result or is in flight")
        framing0, _ = basis(st)
        cap, keep, tot = L.WAVE_FRACTION * st["queue_limit"], [], 0.0
        for c in ids:                      # 3b: a lower limit given since the refusal cuts the re-submission
            t = sample.tokens[L.base_id(c)] + framing0
            if keep and tot + t > cap:
                break
            keep.append(c)
            tot += t
        nxt = (src["kind"], keep)
    else:
        nxt = next_wave_ids(ctx, st, sample, res)
    if nxt is None:
        # review FR2 finding A: never done while any request of the plan has a status other than `done`
        status = request_status(st, sample, res)
        left = sum(1 for q in sample.reqs if status.get(q["custom_id"]) != "done")
        if left:
            raise Stop(EXIT_REFUSED, f"{left} of {len(sample.reqs)} requests of the plan have no result, yet no wave "
                                     "is planned for them; the run does not end as done")
        raise Stop(EXIT_DONE, "every request of the plan has a result")
    kind, ids = nxt
    framing, ob = basis(st)
    cap_left = L.CAP_USD - spent(ctx)
    # C5 (review §6 item 2): the core's remaining bound at the measured basis must fit the money left
    if st["basis"]["measured"] and kind == "core":
        n_core, b_core = remaining_bound(ctx, st, sample, res, "core")
        if b_core > cap_left + 1e-9:
            raise Stop(EXIT_OWNER, f"C5: the core's remaining bound US${b_core:.2f} ({n_core} requests) exceeds the money "
                                   f"left US${cap_left:.2f}; nothing more is sent; stopped for the owner", check="C5")
        n_tail, b_tail = remaining_bound(ctx, st, sample, res, "tail")
        if b_core + b_tail > cap_left + 1e-9:
            st.setdefault("notices", []).append(dict(at=now_nz().isoformat(timespec="seconds"),
                notice=f"forecast: core + tail bound US${b_core + b_tail:.2f} exceeds the money left "
                       f"US${cap_left:.2f}; the runner will stop before the tail if its gate refuses"))
    # the tail is all or nothing against measured spend (owner point 1): check the whole tail before its first wave
    if kind == "tail" and not any(x["kind"] == "tail" for x in st["waves"]):
        n_tail, b_tail = remaining_bound(ctx, st, sample, res, "tail")
        tail_ids = [q["custom_id"] for q in sample.reqs if q["step"] == L.TAIL_STEP]
        plan = dict(task=L.TASK, workspace=L.WORKSPACE, task_cap_usd=round(cap_left, 6),
                    items=[dict(model=L.MODEL_ID, n=n_tail, out_tok=ob, batch=True,
                                in_tok=round(sum(sample.tokens[c] + framing for c in tail_ids) / max(1, len(tail_ids)), 1))])
        pp = ctx.run_dir / "tail_check_plan.json"
        jdump(pp, plan)
        rc, out = budget_check(ctx, "check", str(pp), "--dry-run")
        jdump(ctx.run_dir / "tail_check.json", dict(exit=rc, result=out, bound_usd=round(b_tail, 6),
                                                    spent_usd=spent(ctx), cap_usd=L.CAP_USD))
        if rc != 0:
            raise Stop(EXIT_OWNER, f"the tail (WC+WA PV3, {n_tail} requests, bound US${b_tail:.2f}) does not fit the money "
                                   f"left US${cap_left:.2f} on measured spend: stopped for the owner before any cell is "
                                   "dropped (owner point 1)", check="tail-gate")
    w = dict(wave=len(st["waves"]), kind=kind, steps=sorted({sample.by_id[L.base_id(c)]["step"] for c in ids},
                                                            key=L.STEP_NAMES.index),
             n=len(ids), status="planned", framing=framing, out_bound=ob,
             planned_input=round(sum(sample.tokens[L.base_id(c)] + framing for c in ids), 1),
             **({"resubmit_of": rs["origin"], "attempt": rs["attempt"]} if rs else {}))
    idp = ctx.data_dir / "waves" / f"wave-{w['wave']:03d}.ids"
    idp.parent.mkdir(parents=True, exist_ok=True)
    idp.write_text("\n".join(ids) + "\n", encoding="utf-8")
    w["ids_sha256"] = L.sha256_file(idp)
    w["files"] = write_inputs(ctx, sample, w, ids)
    shas = [f["sha256"] for f in w["files"]]
    plan = L.gate_plan(dict(wave=w["wave"], custom_ids=ids), sample.by_id, sample.tokens, framing, ob, st["run_id"],
                       shas, task_cap_usd=cap_left)
    probs = L.own_gate_check(plan, ob)
    if probs:
        raise Stop(EXIT_REFUSED, f"gate plan refused by the runner's own check: {probs}")
    wd = ctx.run_dir / "waves" / f"wave-{w['wave']:03d}"
    jdump(wd / "gate_plan.json", plan)
    # budget_check names an approval by task and second: never two approvals in the same second (mock loops)
    last = [x for x in st["waves"] if x.get("approved_epoch")]
    while last and int(time.time()) <= last[-1]["approved_epoch"]:
        time.sleep(0.2)
    rc, out = budget_check(ctx, "check", str(wd / "gate_plan.json"))
    w["approved_epoch"] = int(time.time())
    jdump(wd / "budget_check.json", dict(exit=rc, result=out))
    if rc == 1:
        raise Stop(EXIT_OWNER, f"budget gate refuses wave {w['wave']} ({kind}, {len(ids)} requests): stopped for the owner "
                               "before any cell is dropped (owner point 1); nothing shrunk", check="budget-gate")
    if rc == 2:
        raise Stop(EXIT_GATE, f"budget gate closed: {(out or {}).get('gate_reasons') if isinstance(out, dict) else out}")
    if rc != 0 or not isinstance(out, dict) or not out.get("approval_file"):
        raise Stop(EXIT_REFUSED, f"budget_check exit {rc}: {out}")
    apath = Path(out["approval_file"])
    why = validate_approval(ctx, apath, st, w, ob)
    if why:
        raise Stop(EXIT_REFUSED, f"approval refused: {why}")
    jappend(ctx.ops / paid.USED_LOG, dict(t=now_nz().isoformat(timespec="seconds"), approval_file=str(apath.resolve()),
                                          approval_sha256=L.sha256_file(apath), task=L.TASK, workspace=L.WORKSPACE,
                                          model=L.MODEL_ID, subrun=f"wave-{w['wave']}", run_id=st["run_id"],
                                          n_requests=w["n"], max_tokens=L.OUTPUT_CAP,
                                          items_sha256=plan["items"][0]["items_sha256"],
                                          est_usd=out.get("estimate_usd")))
    w["approval"] = apath.name
    w["est_usd"] = out.get("estimate_usd")
    w["status"] = "approved"
    st["waves"].append(w)
    if rs:
        st["resubmit"] = None
    save_state(ctx, st)
    create_files(ctx, st, w, sample, client)


def file_bound(ctx: Ctx, sample: Sample, w: dict, f: dict) -> float:
    ids = wave_ids(ctx, w)[f["first"]:f["first"] + f["n"]]
    tin = sum(sample.tokens[L.base_id(c)] + w["framing"] for c in ids)
    return est_bound(ctx, len(ids), tin, w["out_bound"])


def create_files(ctx: Ctx, st: dict, w: dict, sample: Sample, client) -> None:
    for f in w["files"]:
        if f["batch_id"]:
            continue
        # review finding 6: the last submission date and the approval's age are looked at again before any create
        late = ctx.today > L.LAST_SUBMISSION
        age = None if late else approval_age_h(ctx, w)
        if late or age is None or age > paid.APPROVAL_MAX_AGE_H:
            why = (f"after the last submission date {L.LAST_SUBMISSION}" if late else
                   f"its approval {w.get('approval')} is {'unreadable' if age is None else f'{age:.1f} h old'} "
                   f"(more than {paid.APPROVAL_MAX_AGE_H} h allowed)")
            if late:
                st["not_run_time"] = True
            if any(x["batch_id"] for x in w["files"]):
                # review FR2 finding B: keep only the created files; the wave goes on to be fetched and settled; the
                # requests of the dropped files have no row and are planned again (or reported "not run: time")
                w["not_created"] = [x["name"] for x in w["files"] if not x["batch_id"]]
                w["files"] = [x for x in w["files"] if x["batch_id"]]
                w["status"] = "created"
                w["note"] = f"files {w['not_created']} not created ({why}); the created files are fetched and settled"
                save_state(ctx, st)
                return
            # review FR2 finding B: nothing created: the wave is superseded
            w["status"] = "superseded"
            w["note"] = f"not created: {why}" + ("" if late else "; planned again under a fresh approval")
            save_state(ctx, st)
            if late:
                raise Stop(EXIT_DONE, f"after the last submission date {L.LAST_SUBMISSION}: wave {w['wave']} is not "
                                      "created; nothing new is sent; the report names the incomplete cells (owner "
                                      "point 4)")
            return
        if not f["file_id"]:
            f["file_id"] = client.upload(Path(f["path"]))
        meta = {"run_id": st["run_id"][-500:], "wave": str(w["wave"]), "input_sha256": f["sha256"]}
        f["creating"] = True
        w["status"] = "creating"
        save_state(ctx, st)
        try:
            b = client.create(f["file_id"], meta)
        except Exception as e:  # noqa: BLE001 - a lost answer: the batch may exist; the resume lookup decides
            jappend(ctx.run_dir / "batch_events.jsonl", dict(t=now_nz().isoformat(timespec="seconds"), wave=w["wave"],
                                                              event="create-no-batch-id", file=f["name"],
                                                              error=f"{type(e).__name__}: {str(e)[:200]}"))
            raise Stop(EXIT_PENDING, f"wave {w['wave']}: the create call returned no batch id ({type(e).__name__}); "
                                     "run again: the account's batch list is searched before anything is created")
        adopt(ctx, st, w, f, b, sample, how="created")
    w["status"] = "created"
    save_state(ctx, st)


def approval_age_h(ctx: Ctx, w: dict) -> float | None:
    try:
        ap = json.loads((ctx.ops / L.APPROVALS_DIR / w["approval"]).read_text(encoding="utf-8"))
        t = dt.datetime.fromisoformat(ap["approved_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return (dt.datetime.now(t.tzinfo) - t).total_seconds() / 3600


def ensure_recorded(ctx: Ctx, w: dict, f: dict) -> None:
    """Review finding 3: a batch with an id has its ledger row at its bound before it is fetched or settled."""
    if any(r.get("batch_id") == f["batch_id"] for r in ledger(ctx)):
        return
    rc = record(ctx, f["batch_id"], f["est_usd"], approval=w.get("approval"))
    jappend(ctx.run_dir / "batch_events.jsonl", dict(t=now_nz().isoformat(timespec="seconds"), wave=w["wave"],
                                                      batch_id=f["batch_id"], event="recorded-on-resume",
                                                      estimated_usd=f["est_usd"], record_exit=rc))
    if rc != 0:
        raise Stop(EXIT_REFUSED, f"batch {f['batch_id']} has no ledger row and `budget_check record` exited {rc}; "
                                 "nothing is fetched or settled without its bound row")


def adopt(ctx: Ctx, st: dict, w: dict, f: dict, b: dict, sample: Sample, how: str) -> None:
    f["batch_id"], f["batch_status"], f["creating"] = b["id"], b["status"], False
    est = file_bound(ctx, sample, w, f)
    f["est_usd"] = round(est, 6)
    row = dict(t=now_nz().isoformat(timespec="seconds"), batch_id=b["id"], wave=w["wave"], file=f["name"],
               input_sha256=f["sha256"], requests=f["n"], estimated_usd=f["est_usd"], how=how)
    jappend(ctx.run_dir / "batch_ids.jsonl", row)
    jdump(ctx.data_dir / "batches" / f"{b['id']}.created.json", b)
    rc = record(ctx, b["id"], est, approval=w.get("approval"))
    row2 = dict(row, event="recorded", record_exit=rc)
    jappend(ctx.run_dir / "batch_events.jsonl", row2)
    if rc not in (0, 3):
        save_state(ctx, st)
        raise Stop(EXIT_REFUSED, f"batch {b['id']} created but `budget_check record` exited {rc}")
    save_state(ctx, st)


def resolve_creating(ctx: Ctx, st: dict, w: dict, sample: Sample, client) -> None:
    """Resume after a create without an answer: page through the whole batch list and match the input hash."""
    allb = LC.list_all(client)
    for f in w["files"]:
        if f["batch_id"] or not f.get("creating"):
            continue
        hit = [b for b in allb if (b.get("metadata") or {}).get("input_sha256") == f["sha256"]
               and (b.get("metadata") or {}).get("wave") == str(w["wave"])]
        if hit:
            adopt(ctx, st, w, f, hit[0], sample, how="adopted from the batch list after a lost create")
        else:
            f["creating"] = False
            jappend(ctx.run_dir / "batch_events.jsonl", dict(t=now_nz().isoformat(timespec="seconds"), wave=w["wave"],
                                                              event="no-batch-found", file=f["name"], listed=len(allb)))
    if all(f["batch_id"] for f in w["files"]):
        w["status"] = "created"
    elif not any(f["batch_id"] for f in w["files"]):
        # nothing exists at the provider: the wave is planned again under a fresh approval
        w["status"] = "superseded"
        w["note"] = "no batch was created for any file of this wave; re-planned"
    else:
        create_files(ctx, st, w, sample, client)   # some exist: create only the missing ones (same approval)
    save_state(ctx, st)


# ----------------------------------------------------------------------------------------------- after a wave
def fetch_wave(ctx: Ctx, st: dict, w: dict, sample: Sample, client) -> bool:
    """True when every batch of the wave has ended and is fetched."""
    done = True
    for f in w["files"]:
        if f.get("fetched"):
            continue
        b = client.retrieve(f["batch_id"])
        f["batch_status"] = b["status"]
        if b["status"] not in LC.TERMINAL:
            done = False
            continue
        # LAYER2-RETRY-FIX: both files are read before anything is written, so a read that fails past its retries
        # leaves the data directory as it was (the wave stays created, not fetched, not settled)
        got = {kind: client.content(b[f"{kind}_file_id"]) for kind in ("output", "error") if b.get(f"{kind}_file_id")}
        jdump(ctx.data_dir / "batches" / f"{b['id']}.ended.json", b)
        for kind in ("output", "error"):
            fid = b.get(f"{kind}_file_id")
            if fid:
                data = got[kind]
                p = ctx.data_dir / "outputs" / f"{b['id']}.{kind}.jsonl"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
                f[f"{kind}_sha256"], f[f"{kind}_bytes"] = L.sha256_bytes(data), len(data)
        f["fetched"] = True
        jappend(ctx.run_dir / "batch_events.jsonl", dict(t=now_nz().isoformat(timespec="seconds"), batch_id=b["id"],
                                                          event="ended-fetched", status=b["status"],
                                                          request_counts=b.get("request_counts")))
        save_state(ctx, st)
    return done


def settle_wave(ctx: Ctx, st: dict, w: dict, sample: Sample) -> list[dict]:
    rows = []
    for f in w["files"]:
        frows = []
        for kind in ("output", "error"):
            p = ctx.data_dir / "outputs" / f"{f['batch_id']}.{kind}.jsonl"
            if p.exists():
                for x in p.read_text(encoding="utf-8").splitlines():
                    if x.strip():
                        frows.append(L.parse_output_line(x) if kind == "output" else L.parse_error_line(x))
        failed = f["batch_status"] in ("failed", "cancelled")
        if failed:
            # review finding 1: the requests of a failed or cancelled batch were never run: no result rows; they stay
            # unsent and keep their one re-send
            frows = []
        else:
            sent = wave_ids(ctx, w)[f["first"]:f["first"] + f["n"]]
            got = {r["custom_id"] for r in frows}
            # a request with no line in either file of an ended batch: error outcome, re-sent once
            for c in sent:
                if c not in got:
                    frows.append(dict(custom_id=c, status_code=None, error=f"no result (batch {f['batch_status']})"))
        for r in frows:
            r.update(wave=w["wave"], batch_id=f["batch_id"])
        if not f.get("settled"):
            ensure_recorded(ctx, w, f)           # review finding 3: no settlement without the bound row
            meas = measured_usd(ctx, [r for r in frows if L.outcome_of(r) != "error"])
            zero = f["batch_status"] == "failed" and zero_unrun(ended_record(ctx, f))
            if f["batch_status"] in ("completed", "expired"):
                actual, held = meas - f["est_usd"], False
            elif zero:      # owner note 2026-11-18 11:56 item 2: refused before any request ran: settled at zero
                actual, held = -f["est_usd"], False
            else:           # failed / cancelled otherwise: billing unverified (owner point 5): held at the bound
                actual, held = 0.0, True
            rc = record(ctx, settle_id(f["batch_id"]), 0.0, actual=actual)
            row = dict(t=now_nz().isoformat(timespec="seconds"), batch_id=settle_id(f["batch_id"]),
                       batch=f["batch_id"], status=f["batch_status"], measured_usd=round(meas, 6),
                       bound_usd=f["est_usd"], actual_usd=round(actual, 6), held_at_bound=held, zero_unrun=zero,
                       record_exit=rc)
            jappend(ctx.run_dir / "settlements.jsonl", row)
            if rc not in (0, 3):
                raise Stop(EXIT_REFUSED, f"settlement of {f['batch_id']} not recorded (exit {rc})")
            f["settled"] = True
            f["zero_unrun"] = zero
            f["measured_usd"], f["held_at_bound"] = round(meas, 6), held
        rows += frows
    return rows


def release_settled(ctx: Ctx, st: dict) -> None:
    """The one-time pass (owner note 2026-11-18 11:56 item 2; review findings F2, F3): a refused batch already settled
    held at its bound under the old rule is released once, with the ledger row `settle-LAYER2-RUN-<batch id>-release`
    (existing fields), when its stored end record meets zero_unrun, the batch is in this run's state, and the ledger has
    exactly one bound row and exactly one settlement row at 0.0 for it. Idempotent: the state flag `released`, the
    ledger's duplicate-id refusal (exit 3) and the settlements.jsonl check."""
    for w in st["waves"]:
        for f in w.get("files") or []:
            if not (f.get("batch_id") and f.get("settled") and f.get("held_at_bound") is True
                    and f.get("released") is not True and zero_unrun(ended_record(ctx, f))):
                continue
            rows = [r for r in ledger(ctx) if r.get("workspace") == L.WORKSPACE]
            bounds = [r for r in rows if r.get("batch_id") == f["batch_id"] and r.get("task") == L.TASK
                      and r.get("workspace") == L.WORKSPACE and "actual_usd" not in r]
            setts = [r for r in rows if r.get("batch_id") == settle_id(f["batch_id"]) and r.get("actual_usd") == 0.0]
            if len(bounds) != 1 or len(setts) != 1:
                continue          # stays held
            bound = bounds[0]
            amount = -float(bound["estimated_usd"])
            rid = release_id(f["batch_id"])
            rc = record(ctx, rid, 0.0, actual=amount)
            if rc not in (0, 3):
                raise Stop(EXIT_REFUSED, f"release of {f['batch_id']} not recorded (exit {rc})")
            sp = ctx.run_dir / "settlements.jsonl"
            if not any(s.get("batch_id") == rid for s in jlines(sp)):
                jappend(sp, dict(t=now_nz().isoformat(timespec="seconds"), batch_id=rid, batch=f["batch_id"],
                                 status="failed", released=True, bound_usd=bound["estimated_usd"], actual_usd=amount,
                                 held_at_bound=False, record_exit=rc))
            f["released"] = True
            save_state(ctx, st)
            print(f"[layer2] released wave {w['wave']} batch {f['batch_id']} (refused before any request ran): ledger row "
                  f"{rid} {'written' if rc == 0 else 'already there'}, actual_usd {amount:.6f}; `{L.WORKSPACE}` spend now "
                  f"US${spent(ctx):.6f} of US${L.CAP_USD:.0f}")


def check_and_store(ctx: Ctx, st: dict, w: dict, rows: list[dict], sample: Sample) -> None:
    planned = {r["custom_id"]: sample.tokens[L.base_id(r["custom_id"])] + w["framing"] for r in rows}
    chk = L.wave_checks(rows, sample.by_id, planned, canary=w["kind"] == "canary")
    wd = ctx.run_dir / "waves" / f"wave-{w['wave']:03d}"
    jdump(wd / "checks.json", chk)
    with open(ctx.data_dir / "results.jsonl", "a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    w["checks"] = {k: v["ok"] for k, v in chk["checks"].items()}
    w["truncated"] = chk["truncation"]["overall"]["truncated"]
    bad = [f for f in w["files"] if f["batch_status"] in ("failed", "cancelled")]
    # owner note 2026-11-18 11:56 item 3a: a token-limit refusal (zero_unrun, every code token_limit_exceeded) of a
    # wave other than the canary is re-submitted, at most RESUBMIT_MAX times per origin wave
    auto = None
    if bad and w["kind"] != "canary" and all(token_refused(ended_record(ctx, f)) for f in bad):
        origin = w.get("resubmit_of", w["wave"])
        k = 1 + sum(1 for x in st["waves"] if x.get("resubmit_of") == origin and x["status"] != "superseded")
        if k <= L.RESUBMIT_MAX:
            t = _now()
            auto = dict(origin=origin, from_wave=w["wave"], files=[f["name"] for f in bad], attempt=k,
                        not_before=(t + dt.timedelta(seconds=ctx.resubmit_waits[k - 1])).isoformat(timespec="seconds"),
                        at=t.isoformat(timespec="seconds"))
    # review FR2 finding D: the error share is computed before the batch stop, so that stop can name it too
    c2_errs = [r for r in rows if L.outcome_of(r) == "error" and r.get("code") != "batch_expired"]
    c2_over = bool(rows) and len(c2_errs) / len(rows) > L.MAX_ERROR_SHARE
    if w["kind"] == "canary" and bad:
        # review FR2 finding A: a canary wave with a failed or cancelled batch writes no basis, is superseded (the
        # canary is planned again after the owner's go) and stops for the owner
        w["status"] = "superseded"
        w["note"] = (f"canary batch {', '.join(f['batch_id'] + ' ' + f['batch_status'] for f in bad)}: no basis "
                     "written; the canary is planned again after the owner's go")
        save_state(ctx, st)
        batch_stop(ctx, w, bad, rows, c2_errs, c2_over)
    ok = [r for r in rows if L.outcome_of(r) != "error"]
    if w["kind"] == "canary" and ok:      # review FR2 finding A: the basis only from at least one non-error row
        ct = [int(r.get("completion_tokens") or 0) for r in ok]
        framing = [int(r["prompt_tokens"]) - sample.tokens[L.base_id(r["custom_id"])] for r in ok
                   if r.get("prompt_tokens") is not None]
        st["basis"] = dict(framing=max(framing) if framing else L.FRAMING_ALLOWANCE, out_bound=L.output_bound(ct),
                           measured=True, framing_mean=(sum(framing) / len(framing)) if framing else None,
                           completion_p95=L.quantile(ct, 0.95), completion_max=max(ct) if ct else None,
                           input_ratio=chk.get("input_ratio"))
    hard = [c for c in chk["stop"] if c != "C3"]
    if hard:
        w["status"] = "stopped"
        save_state(ctx, st)
        raise Stop(EXIT_CHECK, f"wave {w['wave']}: check(s) {hard} failed: " +
                   "; ".join(chk["checks"][c]["detail"] for c in hard) + "; nothing more is sent", check=hard)
    w["status"] = "settled"
    if auto:
        st["resubmit"] = auto
    save_state(ctx, st)
    if auto:
        jappend(ctx.run_dir / "batch_events.jsonl", dict(t=now_nz().isoformat(timespec="seconds"), wave=w["wave"],
                                                          event="token-limit-refused", attempt=auto["attempt"],
                                                          not_before=auto["not_before"]))
    if "C3" in chk["stop"]:      # review FR2 finding C: an earlier acknowledgement does not suppress this stop
        raise Stop(EXIT_OWNER, "C3 (wave 0 truncation) failed: " + chk["checks"]["C3"]["detail"] +
                   ". The 32-token cap stays (owner point 2); wave 0 stays the datum. Stopped for the owner: continue "
                   "with `--owner-ack C3 --note '<owner's words>'`", check="C3")
    # review finding 1: a failed or cancelled batch stops for the owner (its requests stay unsent)
    if bad and not auto:
        batch_stop(ctx, w, bad, rows, c2_errs, c2_over)
    # review finding 1: on later waves, errors other than batch_expired above MAX_ERROR_SHARE stop for the owner
    if w["kind"] != "canary" and c2_over:
        raise Stop(EXIT_OWNER, f"C2 (wave {w['wave']}): {len(c2_errs)} of {len(rows)} requests errored (not counting "
                   f"batch_expired), above {L.MAX_ERROR_SHARE:.0%}. Stopped for the owner: continue with "
                   "`--owner-ack C2 --note '<owner's words>'` (each errored request is re-sent once)", check="C2")


def batch_stop(ctx: Ctx, w: dict, bad: list[dict], rows: list[dict], c2_errs: list[dict], c2_over: bool) -> None:
    """The owner stop for a wave with a failed or cancelled batch (review finding 1), named after the first such file;
    review FR2 finding D: when the error share is above MAX_ERROR_SHARE the same reason names it too (one stop, one go)."""
    name = f"batch-{bad[0]['batch_status']}"
    errs = []
    for f in bad:
        p = ctx.data_dir / "batches" / f"{f['batch_id']}.ended.json"
        b = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        errs.append(f"{f['batch_id']} {f['batch_status']}, errors: {json.dumps(b.get('errors'))[:300]}")
    also = (f"; also C2: {len(c2_errs)} of {len(rows)} requests errored (not counting batch_expired), above "
            f"{L.MAX_ERROR_SHARE:.0%}" if c2_over else "")
    raise Stop(EXIT_OWNER, f"wave {w['wave']}: " + "; ".join(errs) + also + ". Its requests were not run and stay "
               f"unsent; nothing more is sent. Stopped for the owner: continue with `--owner-ack {name} --note "
               "'<owner's words>'`", check=name)


# ----------------------------------------------------------------------------------------------- advance
def advance(ctx: Ctx) -> int:
    client = preflight(ctx)          # date floor, rows, base URL, package, key: before anything is written
    sample = Sample(ctx)
    started = ctx.state_p.exists()
    st = load_state(ctx, sample)
    _CTX["ctx"] = ctx
    given = ctx.queue_limit_given if started else None
    # owner note 2026-11-18 11:56 item 3b: a started run takes only a lower queue limit (exit 4 writes nothing)
    if given is not None and (given <= 0 or given > st["queue_limit"]):
        raise Stop(EXIT_REFUSED, f"--queue-limit {given} refused: a started run takes only a lower limit "
                                 f"(stored {st['queue_limit']})")
    # review finding 2: a hold is kept apart from the last exit; only an acknowledgement given after it clears it
    hold = st.get("hold")
    if hold:
        if hold["code"] == EXIT_CHECK:
            raise Stop(EXIT_CHECK, "run stopped earlier: " + hold["reason"], check=hold.get("check"), from_hold=True)
        if not any(a["check"] == hold["check"] for a in st["acks"][hold.get("acks_before", 0):]):
            raise Stop(EXIT_OWNER, "run stopped earlier for the owner: " + hold["reason"], check=hold["check"],
                       from_hold=True)
        st["hold"] = None
    st["stop"] = None
    save_state(ctx, st)
    release_settled(ctx, st)          # owner note 2026-11-18 11:56 item 2: the one-time pass (review F2, F3)
    if given is not None and given < st["queue_limit"]:
        st.setdefault("queue_limit_changes", []).append(dict(at=now_nz().isoformat(timespec="seconds"),
                                                             old=st["queue_limit"], new=given))
        st["queue_limit"] = given
        save_state(ctx, st)
    while True:
        open_w = [w for w in st["waves"] if w["status"] in ("approved", "creating", "created")]
        if open_w:
            w = open_w[0]
            for f in w["files"]:            # review finding 3: every created batch is in the ledger first
                if f["batch_id"]:
                    ensure_recorded(ctx, w, f)
            if w["status"] == "approved":
                create_files(ctx, st, w, sample, client)
                if w["status"] == "superseded":     # review FR2 finding B: stale approval, nothing created
                    continue
            if w["status"] == "creating":
                resolve_creating(ctx, st, w, sample, client)
                if w["status"] == "superseded":
                    continue
            if not fetch_wave(ctx, st, w, sample, client):
                if ctx.wait:
                    time.sleep(ctx.poll_s)
                    continue
                raise Stop(EXIT_PENDING, f"wave {w['wave']}: batches not ended yet "
                                         f"({sorted({f['batch_status'] for f in w['files']})}); run again later")
            rows = settle_wave(ctx, st, w, sample)
            check_and_store(ctx, st, w, rows, sample)
            continue
        submit_wave(ctx, st, sample, results(ctx), client)
        if not ctx.wait:
            raise Stop(EXIT_PENDING, f"wave {st['waves'][-1]['wave']} submitted; run again later")


# ----------------------------------------------------------------------------------------------- report
def no_result_ids(res: list[dict]) -> set[str]:
    """Base requests whose every attempt so far is an error (review finding 1: the last attempt is an error)."""
    by = defaultdict(list)
    for r in res:
        by[L.base_id(r["custom_id"])].append(r)
    return {c for c, rs in by.items() if all(L.outcome_of(r) == "error" for r in rs)}


def step_status(ctx: Ctx, st: dict, sample: Sample, res: list[dict]) -> dict[str, str]:
    """Per step; plus, per scenario x PV cell whose requests without a result exceed MAX_ERROR_SHARE, an entry keyed by
    the cell ("CC+CA PV1": "incomplete: K of N without a result"; review finding 1)."""
    status = request_status(st, sample, res)
    nores = no_result_ids(res)
    time_out = bool(st.get("not_run_time")) or ctx.today > L.LAST_SUBMISSION      # review finding 6
    owner = (st.get("stop") or {}).get("code") == EXIT_OWNER or bool(st.get("hold"))
    out = {}
    for name in L.STEP_NAMES:
        qs = [q for q in sample.reqs if q["step"] == name]
        done = sum(1 for q in qs if status.get(q["custom_id"]) == "done")
        k = sum(1 for q in qs if status.get(q["custom_id"]) == "done" and q["custom_id"] in nores)
        if done == len(qs):
            out[name] = "complete" if not k else f"complete, {k} of {len(qs)} requests without a result"
        elif done or any(status.get(q["custom_id"]) for q in qs):
            out[name] = f"partial: {done} of {len(qs)} requests" + (" (not run: time)" if time_out else "")
        else:
            out[name] = "not run: time" if time_out else \
                ("not sent: stopped for the owner" if owner else "not sent yet")
    cells = defaultdict(list)
    for q in sample.reqs:
        cells[(q["scenario"], q["pv"])].append(q["custom_id"])
    for (scen, pv), ids in cells.items():
        k = sum(1 for c in ids if c in nores and status.get(c) == "done")
        if ids and k / len(ids) > L.MAX_ERROR_SHARE:
            out[f"{scen} PV{pv}"] = f"incomplete: {k} of {len(ids)} without a result"
    return out


def sample_rows(sample: Sample, res: list[dict], map_path: Path = DEC.MAP_PATH) -> list[dict]:
    """One row per base request: the first non-error draw (or the last error), decoded with d2; aggregate's columns.
    map_path: the audit table (default the repository's; a mock run passes its sandbox copy, LAYER2-GATE-FIX)."""
    best: dict[str, dict] = {}
    for r in res:
        b = L.base_id(r["custom_id"])
        if b not in best or (L.outcome_of(best[b]) == "error" and L.outcome_of(r) != "error"):
            best[b] = r
    rows = []
    label = {x["id"]: x["label"] for x in sample.rows}
    for b, r in best.items():
        q = sample.by_id[b]
        oc = L.outcome_of(r)
        dd = decode_detail(r.get("content"), map_path) if oc == "decode" else \
            dict(label=None, rule=None, normalised=None)
        if oc == "decode":
            oc = "answered" if dd["label"] is not None else "unparsed"
        rows.append(dict(model=L.SETTINGS_KEY, served_model=r.get("model"), pv=q["pv"], id=q["id"], repo=q["repo"],
                         scenario=q["scenario"], label=label[q["id"]], outcome=oc, decoded=dd["label"],
                         decode_rule=dd["rule"], normalised=dd["normalised"],
                         hit=oc == "answered" and dd["label"] == label[q["id"]], refusal=oc == "refusal",
                         refusal_category=r.get("refusal"), stop_reason=r.get("finish_reason"),
                         input_tokens=r.get("prompt_tokens") or 0, output_tokens=r.get("completion_tokens") or 0,
                         reasoning_tokens=r.get("reasoning_tokens"), error=r.get("error"), answer=r.get("content") or "",
                         system_fingerprint=r.get("system_fingerprint"), custom_id=r["custom_id"],
                         batch_id=r.get("batch_id"), wave=r.get("wave")))
    return MA.layer2_guard(rows, map_path, lambda: Stop(EXIT_REFUSED, MA.LAYER2_REFUSAL))  # DD-096 C2: owner's rows only


# ----------------------------------------------------------------------------------------------- LAYER2-GATE-FIX
# Owner answers 2026-11-19 items 2-4: a gate-only mode, the blind audit sheet and its read-back. The labelling rule is
# protocol.md §9 "H2(a) labelling rule" (committed before this code); the sheet's header repeats it. Nothing here
# computes an accuracy, a cell value or a difference, and nothing here changes oracle_cls.aggregate.decode_gate or
# scripts/layer2_analyse.py.
GATE_NAME = "decode_gate.json"
SHEET_NAME = "unique_answers.tsv"
SHEET_COLUMNS = ("normalised", "decoded", "rule", "outcome", "audit")   # aggregate's sheet without model and count
SHEET_MAX_ROWS = 300                                                   # owner 2026-11-19 item 3
AUDIT_MARKS = ("correct", "incorrect", "unparsed")                     # oracle_cls.decode.MAP_LABELS
TABLE_COLUMNS = ("normalised", "label", "auditor", "date", "note")     # oracle_cls/decode_map_d2.tsv header
NOT_AN_AUDITOR = re.compile(r"claude|opus|sonnet|fable|haiku|gpt|agent|model|\bai\b|assistant", re.I)
H2_TEXT = {
    "a": "every unique answer the one-word rules do not decode is mapped in the audit table",
    "b": "parse failures <= 5% of answered + unparsed rows in every model x scenario x PV cell",
    "c": "truncated <= 5% of non-error rows in every cell",
    "d": "every cell has at least one non-error row (and the run has at least one cell)",
    "e": "errors <= 5% of the cell's rows in every cell",
}
SHEET_RULE = (
    "Auditor: the owner himself; never an agent or a model (owner 2026-11-19 item 3). No agent opens this file.",
    "Labelling rule: protocol.md section 9, 'H2(a) labelling rule' (committed before this sheet could be generated).",
    "Fill the column `audit` of EVERY row with exactly one of: correct, incorrect, unparsed. Change nothing else.",
    "Each string answers the question 'is the following assertion correct? Answer with only one word'.",
    "correct   = the string states exactly one verdict, that the assertion is correct, without qualification.",
    "incorrect = the string states exactly one verdict, that the assertion is not correct, without qualification.",
    "unparsed  = everything else: no verdict; two verdicts or a verdict and its contrary; a verdict with any",
    "            qualification (a hedge, a degree, a condition or an exception: probably, mostly, partly, it depends,",
    "            if, unless, but); a verdict about something other than the assertion (the code, the method, the",
    "            test); a question or a request for more information; text you cannot read as an answer.",
    "When in doubt: unparsed. A plain reason given with one unqualified verdict, which neither hedges nor contradicts",
    "it, does not stop the string being that verdict.",
    "Judge each string on its own text only: not by what the mark would do to a cell, the gate or any figure, and",
    "without opening any other file of the run (results, samples.tsv.gz, report).",
    "Strings are normalised by decoder d2 (lower-case; <think> blocks, markdown marks and quotes removed; whitespace",
    "collapsed; surrounding punctuation stripped). Rows are sorted by the string; nothing else is shown.",
)


def decoder_sha_for(table: Path) -> str:
    """oracle_cls.decode.decoder_sha256() for a given audit table (the repository's table gives the same value)."""
    if Path(table).resolve() == DEC.MAP_PATH.resolve():
        return decoder_sha256()
    tab = Path(table).read_bytes() if Path(table).exists() else b""
    return hashlib.sha256(inspect.getsource(DEC).encode() + b"\x00" + tab).hexdigest()


def gate_inputs(ctx: Ctx) -> tuple[dict, list[dict], list[dict]]:
    """(state, results, one decoded row per request): the same rows `report` analyses."""
    sample = Sample(ctx)
    st = load_state(ctx, sample)
    _CTX["ctx"] = ctx
    res = results(ctx)
    return st, res, sample_rows(sample, res, ctx.audit_table)


def pending_strings(rows: list[dict]) -> list[str]:
    """Every unique normalised answer still pending audit (aggregate.decode_gate condition (a)), sorted by the string."""
    return sorted({r.get("normalised") or "" for r in rows if r["outcome"] == "unparsed" and
                   r.get("decode_rule") == "pending"})


def h2_conditions(g: dict) -> dict[str, bool]:
    """Which of H2's conditions (protocol §9 (a)-(e)) are met, read from aggregate.decode_gate's own result."""
    cells = g.get("cells") or []
    fails = lambda tag: any(tag in c["fails"] for c in cells)  # noqa: E731
    met = {"a": not g.get("pending_unique_answers"), "b": not fails("parse_fail"), "c": not fails("truncation"),
           "d": bool(cells) and not fails("empty"), "e": not fails("errors")}
    if bool(g.get("passed")) != all(met.values()):
        raise RuntimeError("decode_gate result and its conditions disagree")
    return met


def gate_status(g: dict) -> str:
    return "pending audit" if g.get("pending_unique_answers") else ("pass" if g.get("passed") else "fail")


def gate_record(ctx: Ctx, st: dict, rows: list[dict], res: list[dict]) -> dict:
    """decode_gate.json: aggregate.decode_gate's result (cells with their validity rates and fails) without the
    pending strings themselves (they are only on the blind sheet), plus the status, the conditions, the decoder and
    the inputs it was computed from."""
    g = decode_gate(rows) if rows else dict(passed=False, cells=[], pending_unique_answers=0, failed_cells=0)
    met = h2_conditions(g)
    rp = ctx.data_dir / "results.jsonl"
    rec = {k: v for k, v in g.items() if k != "pending_examples"}
    rec.update(status=gate_status(g), conditions={k: dict(met=met[k], text=H2_TEXT[k]) for k in H2_TEXT},
               label=L.LABEL, decoder=DEC.DECODER_VERSION, decoder_sha256=decoder_sha_for(ctx.audit_table),
               decoder_sha256_at_run_start=st.get("decoder_sha256"),
               audit_table_rows=len(DEC._load_map(str(ctx.audit_table))),
               results_sha256=L.sha256_file(rp) if rp.exists() else None, results_rows=len(res), requests=len(rows),
               computed_at=now_nz().isoformat(timespec="seconds"),
               note="the pending answer strings are not in this file: they are only on the blind sheet "
                    f"{SHEET_NAME}, which only the owner opens (owner 2026-11-19 item 3)")
    return rec


def gate_only(ctx: Ctx) -> int:
    """`report --gate-only` (owner 2026-11-19 item 2): computes H2 and prints the gate result and nothing else."""
    st, res, rows = gate_inputs(ctx)
    rec = gate_record(ctx, st, rows, res)
    jdump(ctx.run_dir / GATE_NAME, rec)
    met = {k: v["met"] for k, v in rec["conditions"].items()}
    n_pend = rec["pending_unique_answers"]
    print(f"[layer2 gate] {L.LABEL}: decode gate H2 under decoder {rec['decoder']} {rec['decoder_sha256'][:12]} "
          f"(audit table rows: {rec['audit_table_rows']}; run started under "
          f"{(rec['decoder_sha256_at_run_start'] or 'n/a')[:12]})")
    print(f"[layer2 gate] status: {rec['status']}")
    for k, text in H2_TEXT.items():
        extra = ""
        if k == "a" and not met[k]:
            extra = f" ({n_pend} unique answer strings pending audit)"
        if k == "b" and n_pend:
            extra = " (provisional: strings pending audit count as unparsed until they are mapped)"
        print(f"[layer2 gate] ({k}) {text}: {'met' if met[k] else 'unmet'}{extra}")
    if n_pend and not all(met[k] for k in "cde"):
        print("[layer2 gate] (c), (d) and (e) do not depend on the audit")
    print(f"[layer2 gate] wrote {ctx.run_dir / GATE_NAME}")
    if n_pend:
        print("[layer2 gate] next: the blind audit sheet (make layer2-audit-sheet), filled by the owner only")
    return EXIT_DONE


def sheet_lines(ctx: Ctx, strings: list[str], st: dict) -> list[str]:
    digest = hashlib.sha256("\n".join(strings).encode("utf-8")).hexdigest()
    head = [f"Layer-2 blind decode audit sheet: {L.LABEL}; run {st.get('run_id')}",
            f"generated {now_nz().isoformat(timespec='seconds')}; decoder {DEC.DECODER_VERSION} "
            f"{decoder_sha_for(ctx.audit_table)[:12]}; rows {len(strings)}; strings sha256 {digest}", *SHEET_RULE,
            "Then the owner runs: make layer2-audit-apply AUDITOR=\"<name>\" (with the same L2_RUN), commits "
            "oracle_cls/decode_map_d2.tsv, and runs the gate again."]
    return [f"# {x}" for x in head] + ["\t".join(SHEET_COLUMNS)] + [f"{x}\t\tpending\tunparsed\t" for x in strings]


def read_sheet(p: Path) -> list[list[str]]:
    """Data rows after the column line (header lines above it are comments; every line below it is a row)."""
    lines = p.read_text(encoding="utf-8").split("\n")
    col = "\t".join(SHEET_COLUMNS)
    if col not in lines:
        raise Stop(EXIT_REFUSED, f"{p}: the column line `{col}` is missing; the sheet was changed: nothing written")
    i = lines.index(col)
    return [x.split("\t") for x in lines[i + 1:] if x != ""]


def audit_sheet(ctx: Ctx, confirm_rows: int | None) -> int:
    """The blind audit sheet (owner 2026-11-19 items 2, 3): every unique answer string pending audit, sorted by the
    string, without scenario, label, hit, model, item identity or count, an empty `audit` column. More than 300 rows:
    nothing is written unless --confirm-rows names that row count (the owner is told first; never sampled)."""
    st, _res, rows = gate_inputs(ctx)
    strings = pending_strings(rows)
    n = len(strings)
    if any(c in x for x in strings for c in "\t\n\r"):
        raise Stop(EXIT_REFUSED, "a normalised string holds a tab or a line break (decoder d2 never yields one)")
    print(f"[layer2 audit sheet] rows: {n} (one per unique answer string pending audit)")
    if n == 0:
        print("[layer2 audit sheet] nothing to audit: H2 condition (a) is met; no sheet written")
        return EXIT_DONE
    if confirm_rows is not None and confirm_rows != n:
        raise Stop(EXIT_REFUSED, f"--confirm-rows {confirm_rows} does not equal the row count {n}: nothing written")
    if n > SHEET_MAX_ROWS and confirm_rows is None:
        print(f"[layer2 audit sheet] more than {SHEET_MAX_ROWS} rows ({n}): nothing written. The owner is told the row "
              f"count before the audit starts and nothing is sampled (owner 2026-11-19 item 3); after the owner's go, "
              f"run again with --confirm-rows {n} (make layer2-audit-sheet CONFIRM_ROWS={n})")
        return EXIT_OWNER
    p = ctx.run_dir / SHEET_NAME
    lines = sheet_lines(ctx, strings, st)
    if p.exists():
        if read_sheet(p) == [x.split("\t") for x in lines[len(lines) - n:]]:
            print(f"[layer2 audit sheet] {p} exists with the same rows and no mark: left as it is")
            return EXIT_DONE
        raise Stop(EXIT_REFUSED, f"{p} exists and differs (it may hold the owner's marks): nothing written; it is "
                                 "never overwritten")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[layer2 audit sheet] wrote {p}")
    return EXIT_DONE


def audit_apply(ctx: Ctx, auditor: str | None) -> int:
    """Reads the filled sheet back into the decoder's audit table in its existing format (normalised, label, auditor,
    date, note). Refuses, writing nothing, unless the sheet holds exactly the strings now pending, unchanged, each
    with one mark; the auditor is named and is not a model."""
    who = (auditor or "").strip()
    if not who or "\t" in who:
        raise Stop(EXIT_REFUSED, "--auditor NAME is required (the owner; owner 2026-11-19 item 3)")
    if NOT_AN_AUDITOR.search(who):
        raise Stop(EXIT_REFUSED, f"auditor {who!r} refused: the auditor is the owner, never an agent or a model")
    _st, _res, rows = gate_inputs(ctx)
    strings = pending_strings(rows)
    p = ctx.run_dir / SHEET_NAME
    if not p.exists():
        raise Stop(EXIT_REFUSED, f"no sheet {p}: run the audit sheet first")
    data = read_sheet(p)
    if [r[0] for r in data] != strings:
        raise Stop(EXIT_REFUSED, f"the sheet's strings ({len(data)}) are not exactly the {len(strings)} strings now "
                                 "pending audit, in order: nothing written")
    bad = [i for i, r in enumerate(data, 1) if len(r) != len(SHEET_COLUMNS) or r[1:4] != ["", "pending", "unparsed"]]
    marks = [r[4].strip().lower() if len(r) == len(SHEET_COLUMNS) else "" for r in data]
    empty = [i for i, m in enumerate(marks, 1) if not m]
    wrong = [i for i, m in enumerate(marks, 1) if m and m not in AUDIT_MARKS]
    if bad or empty or wrong:
        raise Stop(EXIT_REFUSED, "nothing written: " + "; ".join(
            f"{what} in data rows {xs[:10]}{' ...' if len(xs) > 10 else ''} ({len(xs)})" for what, xs in
            (("columns other than `audit` changed", bad), ("no mark", empty),
             (f"a mark other than {', '.join(AUDIT_MARKS)}", wrong)) if xs))
    table = Path(ctx.audit_table)
    text = table.read_text(encoding="utf-8") if table.exists() else ""
    if not text.startswith("\t".join(TABLE_COLUMNS)):
        raise Stop(EXIT_REFUSED, f"{table}: header is not {TABLE_COLUMNS}: nothing written")
    if set(strings) & set(DEC._load_map(str(table))):
        raise Stop(EXIT_REFUSED, f"{table} already maps a string of the sheet: nothing written")
    day = now_nz().date().isoformat()
    note = f"layer-2 blind sheet {ctx.run_dir.parent.name}/{ctx.run_dir.name} sha256 {L.sha256_file(p)[:12]}"
    add = [f"{s}\t{m}\t{who}\t{day}\t{note}" for s, m in zip(strings, marks)]
    table.write_text(text + ("" if text.endswith("\n") else "\n") + "\n".join(add) + "\n", encoding="utf-8")
    DEC._load_map.cache_clear()
    back = DEC._load_map(str(table))
    if any(back.get(s) != m for s, m in zip(strings, marks)):
        raise RuntimeError(f"{table}: rows written but not read back as written")
    print(f"[layer2 audit apply] {len(add)} rows written to {table} (auditor {who}, {day}); decoder "
          f"{DEC.DECODER_VERSION} {decoder_sha_for(table)[:12]}. Next: commit the table, then run the gate again "
          "(make layer2-gate)")
    return EXIT_DONE


def run_tokens(res: list[dict], rows: list[dict]) -> dict:
    """Input, output and reasoning tokens of the run (memo §6.7; check F6): every result row, and one row per
    request."""
    return dict(all=dict(rows=len(res), input=sum(int(r.get("prompt_tokens") or 0) for r in res),
                         output=sum(int(r.get("completion_tokens") or 0) for r in res),
                         reasoning=sum(int(r.get("reasoning_tokens") or 0) for r in res)),
                per_request=dict(rows=len(rows), input=sum(int(r.get("input_tokens") or 0) for r in rows),
                                 output=sum(int(r.get("output_tokens") or 0) for r in rows)))


def batch_dates(ctx: Ctx) -> dict:
    """First and last batch created (batch_ids.jsonl) and the last batch ended (batch_events.jsonl) (memo §6.7)."""
    ids = jlines(ctx.run_dir / "batch_ids.jsonl")
    ends = [e["t"] for e in jlines(ctx.run_dir / "batch_events.jsonl") if str(e.get("event", "")).startswith("ended")]
    ts = sorted(x["t"] for x in ids if x.get("t"))
    return dict(batches=len({x.get("batch_id") for x in ids}), first_created=ts[0] if ts else None,
                last_created=ts[-1] if ts else None, last_ended=max(ends) if ends else None)


def report(ctx: Ctx, before_audit: bool = False) -> int:
    sys.path.insert(0, str(ROOT / "scripts"))
    import layer2_analyse as A
    sample = Sample(ctx)
    st = load_state(ctx, sample)
    _CTX["ctx"] = ctx
    res = results(ctx)
    rows = sample_rows(sample, res, ctx.audit_table)
    # LAYER2-GATE-FIX (owner 2026-11-19 item 2: gate-only -> audit sheet -> owner's audit -> full report): the full
    # report writes samples.tsv.gz, which shows scenario, label and hit beside every answer, so it is refused while any
    # string is pending the blind audit, unless the owner says otherwise (--before-audit)
    pend = pending_strings(rows)
    if pend and not before_audit:
        raise Stop(EXIT_REFUSED, f"{len(pend)} unique answer strings are pending the owner's blind audit: run "
                                 "`make layer2-audit-sheet` and `make layer2-audit-apply` first (or --before-audit, "
                                 "the owner's explicit choice); nothing written")
    grec = gate_record(ctx, st, rows, res)
    jdump(ctx.run_dir / GATE_NAME, grec)
    trunc = L.truncation_table([r for r in res], sample.by_id) if res else None
    share = trunc["overall"]["share"] if trunc else None
    ss = step_status(ctx, st, sample, res)
    an = A.analyse(rows, ss)
    desc = A.descriptive(rows, ss, an)          # LAYER2-GATE-FIX (E): only when H2 passed; shown, not a criterion
    sett = jlines(ctx.run_dir / "settlements.jsonl")
    head = L.report_header(share, ss)
    fps = sorted({r["system_fingerprint"] for r in rows if r.get("system_fingerprint")})
    tok = run_tokens(res, rows)
    dates = batch_dates(ctx)
    # LAYER2-GATE-FIX (C), owner 2026-11-19 item 4: a gate not passed gives descriptive counts only, labelled exploratory
    expl = [] if an["h2_passed"] else [
        f"**EXPLORATORY: decode gate H2 not passed (status: {grec['status']}; unmet: "
        f"{', '.join(k for k, v in grec['conditions'].items() if not v['met'])}). Descriptive validity counts only: no "
        "accuracy, difference, interval, class, agreement statement or paper figure; the decoder is not changed and "
        "nothing is re-run because of a failed gate (replication/layer2_analysis_rules.md).**", ""]
    L2 = ["# Layer 2: gpt-4o-mini-2024-07-18 (" + L.LABEL + ")", ""] + expl + head + [""]
    L2 += ["## Run", "", f"- mode: {st['mode']}; run id: {st['run_id']}; waves: {len(st['waves'])}; "
           f"stop: {(st.get('stop') or {}).get('reason', 'none')}",
           f"- ledger spend of `{L.WORKSPACE}`: US${spent(ctx):.4f} of US${L.CAP_USD:.0f}; settled batches "
           f"{len([s for s in sett if not s.get('released')])}, held at their bound "
           f"{sum(1 for s in sett if s.get('held_at_bound')) - sum(1 for s in sett if s.get('released'))}, settled at "
           f"zero (refused before any request ran) "
           f"{sum(1 for s in sett if s.get('zero_unrun')) + sum(1 for s in sett if s.get('released'))}",
           f"- measured basis: {json.dumps(st['basis'])}",
           f"- distinct system_fingerprint values: {len(fps)}",
           f"- tokens (all result rows, {tok['all']['rows']}): input {tok['all']['input']}, output {tok['all']['output']}, "
           f"reasoning {tok['all']['reasoning']}; one row per request ({tok['per_request']['rows']}): input "
           f"{tok['per_request']['input']}, output {tok['per_request']['output']}",
           f"- batches: first created {dates['first_created']}, last created {dates['last_created']}, last ended "
           f"{dates['last_ended']} ({dates['batches']} batch ids)",
           f"- inputs: results file sha256 {grec['results_sha256']} ({grec['results_rows']} rows); decoder "
           f"{grec['decoder']} sha256 {grec['decoder_sha256']} (audit table rows {grec['audit_table_rows']}); at the "
           f"run's start {grec['decoder_sha256_at_run_start']}", "", "## Steps", ""]
    L2 += [f"- {k}: {v}" for k, v in ss.items()]
    L2 += ["", "## Truncation (share of responses ending at the cap)", ""]
    if trunc:
        L2 += [f"- overall {trunc['overall']['truncated']} of {trunc['overall']['n']}"]
        L2 += [f"- {k}: {v['truncated']} of {v['n']}; completion tokens p50 {v['p50']}, p95 {v['p95']}, max {v['max']}"
               for k, v in trunc["by_cell"].items()]
    L2 += ["", "## Analysis (protocol §3.3 with the layer-2 words; memo §6)", ""] + A.render(an)
    L2 += A.render_descriptive(an, desc)
    L2 += ["", "## Method differences (memo §6.7)", ""] + [f"- {x}" for x in L.METHOD_DIFFERENCES]
    text = "\n".join(L2) + "\n"
    if not L.has_fixed_statements(text):
        raise Stop(EXIT_REFUSED, "report lacks the fixed statements")
    (ctx.run_dir / "report.md").write_text(text, encoding="utf-8")
    jdump(ctx.run_dir / "report.json", dict(header=head, steps=ss, truncation=trunc, analysis=an, basis=st["basis"],
                                             spent_usd=spent(ctx), fingerprints=len(fps), exploratory=not an["h2_passed"],
                                             gate_status=grec["status"], descriptive=desc, tokens=tok, batches=dates,
                                             inputs={k: grec[k] for k in ("results_sha256", "results_rows", "decoder",
                                                                          "decoder_sha256", "decoder_sha256_at_run_start",
                                                                          "audit_table_rows")},
                                             method_differences=list(L.METHOD_DIFFERENCES)))
    cols = ["custom_id", "wave", "batch_id", "model", "served_model", "system_fingerprint", "pv", "id", "repo",
            "scenario", "label", "outcome", "decoded", "decode_rule", "hit", "refusal", "stop_reason", "input_tokens",
            "output_tokens", "reasoning_tokens", "error", "answer", "report_label"]   # report_label: memo l.40, G12
    buf = io.StringIO()
    buf.write("\t".join(cols) + "\n")
    for r in rows:
        r = dict(r, report_label=L.LABEL)
        buf.write("\t".join("" if r.get(c) is None else str(r[c]).replace("\t", "\\t").replace("\n", "\\n")
                            for c in cols) + "\n")
    (ctx.run_dir / "samples.tsv.gz").write_bytes(gzip.compress(buf.getvalue().encode(), mtime=0))
    print(text)
    return 0


def plan_only(ctx: Ctx) -> int:
    """Cost table for the whole plan and the waves at the queue limit, plus `budget_check check --dry-run` of wave 0.
    Nothing is written to the provider or the ledger."""
    sample = Sample(ctx)
    table = L.cost_table(sample.reqs, sample.tokens)
    waves = L.plan_waves(sample.reqs, sample.tokens, ctx.queue_limit)
    out = Path(ctx.plan_out) if ctx.plan_out else \
        (ctx.run_dir.parent / f"{RUN_NAME}-plan" if not ctx.mock else ctx.sandbox / "plan")
    out.mkdir(parents=True, exist_ok=True)
    w0 = waves[0]
    plan = L.gate_plan(w0, sample.by_id, sample.tokens, L.FRAMING_ALLOWANCE, L.OUTPUT_CAP, str(ctx.run_dir),
                       ["(plan only)"], task_cap_usd=L.CAP_USD)
    jdump(out / "wave0_gate_plan.json", plan)
    rc, res = budget_check(ctx, "check", str(out / "wave0_gate_plan.json"), "--dry-run")
    summary = dict(queue_limit=ctx.queue_limit, waves=len(waves),
                   waves_by_kind=Counter(w["kind"] for w in waves),
                   wave_steps=[dict(wave=w["wave"], kind=w["kind"], steps=w["steps"], n=w["n"],
                                    planned_input=w["planned_input"]) for w in waves],
                   cost_table=table, wave0_dry_run=dict(exit=rc, result=res))
    jdump(out / "plan.json", summary)
    (out / "cost_table.md").write_text(L.cost_table_md(table) + "\n", encoding="utf-8")
    print(L.cost_table_md(table))
    print(f"waves at queue limit {ctx.queue_limit:,}: {len(waves)} ({dict(summary['waves_by_kind'])}); "
          f"wave-0 dry run exit {rc}")
    return 0


# what the other paid runs ask of the budget gate (DD-050): invented one-request plans, priced by `check --dry-run`
# only (never an approval). Before 2026-11-20 each must come back refused.
OTHER_RUN_PROBES = (
    ("oracle Claude batches (P10-pilot)", dict(task="P10-pilot", workspace="oracle", task_cap_usd=1.0,
     items=[dict(model="claude-haiku-5-5", n=1, in_tok=100, out_tok=10, batch=True)])),
    ("COMP971 paid targets (XCB-STEP3)", dict(task="XCB-STEP3", workspace="comp971", task_cap_usd=1.0,
     items=[dict(model="claude-sonnet-5-5", n=1, in_tok=100, out_tok=10, batch=True)])),
    ("a Claude model under this run's task name", dict(task=L.TASK, workspace=L.WORKSPACE, task_cap_usd=1.0,
     items=[dict(model="claude-haiku-5-5", n=1, in_tok=100, out_tok=10, batch=True)])),
    ("this run's model under another task (P10-noncl)", dict(task="P10-noncl", workspace=L.WORKSPACE, task_cap_usd=1.0,
     items=[dict(model=L.MODEL_ID, n=1, in_tok=100, out_tok=10, batch=True)])),
)


def check_cmd(ctx: Ctx) -> int:
    """DD-050, the owner's check before the first call: one line per requirement of this run's own gate, then the
    refusal each other paid run gets from the budget gate. Dry runs only: no approval, no ledger row, no client, no
    request to the provider; the key is looked for (present / absent, never shown) only when the day is open.
    Exit 0 ready; 2 a requirement is not met; 3 another paid run is NOT refused before 2026-11-20 (stop and
    report it)."""
    import tempfile
    rows, ok = [], True

    def line(name: str, good: bool, detail: str) -> bool:
        rows.append(f"{'ok  ' if good else 'NO  '} {name}: {detail}")
        return good

    cfg = ctx.cfg()
    why = None if ctx.mock else L.floor_problem(cfg, ctx.today)
    key_set = isinstance(cfg.get(L.GATE_KEY), dict)
    day = line("day", not why, why or (f"open ({'mock sandbox' if ctx.mock else 'today ' + str(ctx.today) + ' NZ'}; "
                                        + (f"`{L.GATE_KEY}` not_before {cfg[L.GATE_KEY].get('not_before')}" if key_set
                                           else f"no `{L.GATE_KEY}` key: the general floor {L.NOT_BEFORE}") + ")"))
    ok &= day
    try:
        p_in, p_out = prices(ctx)
        cap = cfg["workspaces"][L.WORKSPACE].get("cap_usd")
        ok &= line("price row", True, f"`{L.MODEL_ID}` Batch US${p_in:g} in / US${p_out:g} out per million tokens")
        ok &= line("cap", cap == L.CAP_USD, f"workspaces.{L.WORKSPACE}.cap_usd = {cap} (must be {L.CAP_USD})")
    except Stop as s:
        ok &= line("price row and cap", False, s.reason)
    with tempfile.TemporaryDirectory(prefix="layer2-check-") as td:
        try:
            sample = Sample(ctx)
            # DD-050 review C3: the runner's first submission is the whole canary (next_wave_ids), not the first
            # split wave of plan_waves
            cids = [q["custom_id"] for q in sample.reqs if q["step"] == "canary"]
            w0 = dict(wave=0, kind="canary" if cids else "none", custom_ids=cids, n=len(cids))
            plan = L.gate_plan(w0, sample.by_id, sample.tokens, L.FRAMING_ALLOWANCE, L.OUTPUT_CAP, str(ctx.run_dir),
                               ["(check only)"], task_cap_usd=L.CAP_USD - spent(ctx))
            jdump(Path(td) / "wave0.json", plan)
            rc, out = budget_check(ctx, "check", str(Path(td) / "wave0.json"), "--dry-run")
            good = rc == 0 and isinstance(out, dict) and out.get("ok") is True and not out.get("gate_reasons")
            det = (f"first submission = {w0['kind']} ({w0['n']} requests), estimate US${out.get('estimate_usd')} of "
                   f"US${out.get('limit_usd')} left; gate `{out.get('gate')}`: "
                   f"{out.get('gate_reasons') or 'open'}") if isinstance(out, dict) else f"exit {rc}: {out}"
            ok &= line("budget gate (dry run)", good and w0["kind"] == "canary", det)
        except (Stop, OSError, KeyError, ValueError) as e:
            ok &= line("budget gate (dry run)", False, f"{type(e).__name__}: {e}")
        if ctx.mock:
            line("provider", True, "mock provider (offline); no key is read")
        else:
            prob = LC.redirect_problem()
            ok &= line("provider address", not prob, prob or f"{L.BASE_URL} (not redirected)")
            try:
                import importlib.metadata as md
                ver = md.version("openai")
            except Exception:  # noqa: BLE001 - reported, not raised
                ver = None
            ok &= line("package", ver == "3.51.0", f"openai {ver or 'not installed'} (3.51.0 pinned)")
            if day:
                have = bool(os.environ.get(KEY_VAR) or key_from_file())
                ok &= line("key", have, f"{KEY_VAR} {'present' if have else 'absent'} (value never shown)"
                           + ("" if have else "; owner step: `ops/owner_1120.py set-key openai`"))
            else:
                ok &= line("key", False, "not looked for: the day is not open")
        l2 = [r for r in ledger(ctx) if r.get("workspace") == L.WORKSPACE]
        line("ledger", True, f"{len(l2)} `{L.WORKSPACE}` rows, spent US${spent(ctx):.2f} of US${L.CAP_USD:.2f}; run "
                             f"directory {ctx.run_dir} ({'exists: this call resumes it' if ctx.state_p.exists() else 'new'})")
        lockp = ctx.run_dir / paid.BatchLock(ctx.run_dir).path.name
        line("run lock", True, f"{lockp} " + ("exists: a runner may be working (a second one is refused, exit 7)"
                                               if lockp.exists() else "free"))
        others, leak = [], False
        for name, plan in OTHER_RUN_PROBES:
            jdump(Path(td) / "other.json", plan)
            rc, out = budget_check(ctx, "check", str(Path(td) / "other.json"), "--dry-run")
            reasons = out.get("gate_reasons") if isinstance(out, dict) else None
            refused = bool(reasons) or rc == 4
            leak |= not refused
            others.append(f"{'REFUSED' if refused else 'NOT REFUSED'}  {name}: "
                          + ("; ".join(reasons) if reasons else str(out.get("error") if isinstance(out, dict) else out)
                             if rc == 4 else "the budget gate would approve it"))
    print(f"[layer2 check] nothing is sent by this command ({'mock' if ctx.mock else 'real'} budget configuration "
          f"{ctx.ops / 'budget.yaml'})")
    print("\n".join(rows))
    print("the other paid runs, asked of the same budget gate (dry runs):")
    print("\n".join("  " + o for o in others))
    before = ctx.today < L.NOT_BEFORE
    if leak and ctx.mock and cfg.get("sandbox_note"):
        # the runner's own offline sandbox (make_sandbox) opens the general gates in its copy, by design
        print("(offline sandbox with the general gates opened in the copy only: the lines above say nothing about the "
              "workspace's gate)")
        leak = False
    if leak and before:
        print(f"[layer2 check] exit {EXIT_CHECK}: before {L.NOT_BEFORE} every other paid run must be refused. STOP: do "
              "not start the run; tell the orchestrator.", file=sys.stderr)
        return EXIT_CHECK
    if leak:
        print(f"(on or after {L.NOT_BEFORE} the lines above follow the general gate: NOT REFUSED there means the owner "
              "has opened it)")
    print(f"[layer2 check] exit {0 if ok else EXIT_GATE}: " + ("ready: `make batch-layer2-gpt4omini` sends the canary "
          "after its own approving check" if ok else "not ready: see the lines marked NO"))
    return EXIT_DONE if ok else EXIT_GATE


def status_cmd(ctx: Ctx) -> int:
    if not ctx.state_p.exists():
        print("no run state yet")
        return 0
    st = json.loads(ctx.state_p.read_text())
    for w in st["waves"]:
        print(f"wave {w['wave']:3d} {w['kind']:6} {w['status']:10} n={w['n']} files={len(w['files'])} "
              f"batches={[f['batch_id'] for f in w['files']]}")
    print("stop:", st.get("stop"))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", default="advance",
                    choices=["advance", "plan", "report", "status", "check", "audit-sheet", "audit-apply"])
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--sandbox")
    ap.add_argument("--run-dir")
    ap.add_argument("--data-dir")
    ap.add_argument("--prep", help="prepared sample dir (default runs/2026-11-17/LAYER2-RUN-PREP/prep; mock: synthetic)")
    ap.add_argument("--queue-limit", type=int, help="the account's batch queue limit for the model (owner reads it)")
    ap.add_argument("--plan-out", help="plan: where plan.json and cost_table.md go")
    ap.add_argument("--wait", action="store_true", help="poll until the run ends or stops")
    ap.add_argument("--poll-seconds", type=float, default=600)
    ap.add_argument("--today", help="mock only: the NZ date the run believes it is")
    ap.add_argument("--owner-ack", choices=list(ACK_CHECKS),
                    help="record the owner's go after a stop that needs it (C3, C2, batch-failed, batch-cancelled)")
    ap.add_argument("--note", help="the owner's words for --owner-ack")
    # LAYER2-GATE-FIX (owner answers 2026-11-19 items 2-4)
    ap.add_argument("--gate-only", action="store_true", help="report: decode gate H2 only (pass / fail / pending "
                    "audit and the unmet conditions); writes decode_gate.json; no accuracy, cell value or paper figure")
    ap.add_argument("--before-audit", action="store_true", help="report: run although strings are pending the blind "
                    "audit (the owner's explicit choice)")
    ap.add_argument("--confirm-rows", type=int, help="audit-sheet: the row count the owner confirmed (needed above "
                    f"{SHEET_MAX_ROWS} rows)")
    ap.add_argument("--auditor", help="audit-apply: the auditor's name (the owner; never an agent)")
    a = ap.parse_args(argv)
    lock = None
    try:
        if (a.gate_only or a.before_audit) and a.cmd != "report":
            raise Stop(EXIT_REFUSED, "--gate-only and --before-audit belong to `report`")
        ctx = Ctx(a)
        if a.cmd == "plan":
            return plan_only(ctx)
        if a.cmd == "status":
            return status_cmd(ctx)
        if a.cmd == "check":
            return check_cmd(ctx)
        if a.cmd == "advance" and not ctx.mock:
            why = L.floor_problem(ctx.cfg(), ctx.today)   # DD-050: before the run directory or the lock exists
            if why:
                raise Stop(EXIT_GATE, why)
        ctx.run_dir.mkdir(parents=True, exist_ok=True)
        lock = paid.BatchLock(ctx.run_dir)
        ok, holder = lock.acquire()
        if not ok:
            print(f"another layer-2 runner holds {lock.path}: {holder}", file=sys.stderr)
            return EXIT_LOCKED
        if a.cmd == "report":
            return gate_only(ctx) if a.gate_only else report(ctx, before_audit=a.before_audit)
        if a.cmd == "audit-sheet":
            return audit_sheet(ctx, a.confirm_rows)
        if a.cmd == "audit-apply":
            return audit_apply(ctx, a.auditor)
        if a.owner_ack:
            if not a.note:
                raise Stop(EXIT_REFUSED, "--owner-ack needs --note with the owner's words")
            # review FR2 finding C: an acknowledgement is refused unless a hold for that check exists
            st = json.loads(ctx.state_p.read_text()) if ctx.state_p.exists() else None
            held = ((st or {}).get("hold") or {}).get("check")
            if held != a.owner_ack:
                raise Stop(EXIT_REFUSED, f"--owner-ack {a.owner_ack} refused: "
                                         + ("no state.json yet" if st is None else
                                            f"the run holds for {held}" if held else "the run has no hold")
                                         + "; an acknowledgement is recorded only for the check the run stopped at")
            if a.queue_limit is not None and (a.queue_limit <= 0 or a.queue_limit > st["queue_limit"]):
                raise Stop(EXIT_REFUSED, f"--queue-limit {a.queue_limit} refused: a started run takes only a lower limit "
                                         f"(stored {st['queue_limit']}); the acknowledgement was not recorded")
            st["acks"].append(dict(check=a.owner_ack, note=a.note, at=now_nz().isoformat(timespec="seconds")))
            jdump(ctx.state_p, st)
        return advance(ctx)
    except Stop as s:
        msg = f"[layer2] exit {s.code}: {s.reason}"
        print(msg, file=sys.stderr if s.code not in (EXIT_DONE, EXIT_PENDING) else sys.stdout)
        if "ctx" in locals() and ctx.state_p.exists() and s.code in (EXIT_CHECK, EXIT_OWNER, EXIT_GATE, EXIT_DONE):
            st = json.loads(ctx.state_p.read_text())
            extra = {k: v for k, v in s.extra.items() if k != "from_hold"}
            st["stop"] = dict(code=s.code, reason=s.reason, at=now_nz().isoformat(timespec="seconds"), **extra)
            # review finding 2: holds live apart from the last exit; never written for codes 2, 0 or 5
            needs_ack = s.code == EXIT_OWNER and s.extra.get("check") in ACK_CHECKS
            if (s.code == EXIT_CHECK or needs_ack) and not s.extra.get("from_hold"):
                st["hold"] = dict(code=s.code, check=s.extra.get("check"), reason=s.reason,
                                  at=st["stop"]["at"], acks_before=len(st.get("acks") or []))
            jdump(ctx.state_p, st)
            if s.code == EXIT_OWNER:
                (ctx.run_dir / "OWNER_STOP.md").write_text(
                    f"# Layer 2 stopped for the owner ({st['stop']['at']})\n\n{s.reason}\n\nNo cell was dropped. "
                    "Nothing more is sent until the owner decides.\n", encoding="utf-8")
        return s.code
    except LC.ReadUnavailable as e:
        # LAYER2-RETRY-FIX: nothing was written for this call; the same command goes on from where it was
        print(f"[layer2] exit {EXIT_PENDING}: provider read failed past its retries: {e}; this read wrote nothing and "
              "sent nothing; the run is as its last completed step left it; run again later")
        return EXIT_PENDING
    except Exception as e:  # noqa: BLE001 - LAYER2-RETRY-FIX: the traceback as on main, then one line; lock released
        traceback.print_exc()
        print(f"[layer2] exit {EXIT_ERROR}: unexpected {type(e).__name__}: {str(e)[:300]}; not retried; the run lock "
              "is released", file=sys.stderr)
        return EXIT_ERROR
    finally:
        if lock is not None:
            lock.release()


if __name__ == "__main__":
    sys.exit(main())
