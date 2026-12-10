"""One command per paid batch (READY-ORACLE): plan -> ops/budget_check.py check -> submit -> record batch ids -> verify.

  .venv/bin/python -I scripts/paid_batch.py <batch> [--run-date D]   # real run (make batch-<batch>)
  .venv/bin/python -I scripts/paid_batch.py <batch> --mock --sandbox <dir>  # same path offline (make batch-<batch> MOCK=1)
  .venv/bin/python -I scripts/paid_batch.py <batch> --plan-only --out-root <dir>  # plan + budget_check --dry-run only

Batches are defined in oracle_cls/batches.py (BATCHES). Steps of a run:
 1. budget config: the workspace ops/ found by walking up from the repository (real; must not be a sandbox; a
    $P15_OPS naming any other non-sandbox config is refused with exit 4, and $P15_NOW never reaches budget_check for
    the real config: XR-ORACLE F2) or a sandbox copy (--mock; created by `make_sandbox`, gates opened ONLY in the
    copy, ledger copied, real files never written).
 2. already submitted? This checkout's runs/*/paid/<batch>/batch_result.json, and (READY-ORACLE-REV, FR-READY-ORACLE
    finding 2) the SHARED ops state: used approvals bound to <...>/paid/<batch>/<sub-run>/run and settlement rows of the
    batch in the ledger. A trace outside this command's batch dir (another worktree, another --out-root) -> exit 4.
 3. size: measured pilot tokens (only usable measurements: <= 5% errors, >= 100 non-error requests; finding 1) ->
    allocation over the task's batches that have not been submitted yet, inside min(task cap - task spent - task
    committed - unfinished reserve, workspace cap - spent - committed - caps of other reserved tasks - unfinished
    reserve) (oracle_cls.batches.allocate: shrink order of the task, whole units, floors; grow back what is unused).
    Committed = approved-but-unrecorded approval rows (oracle_cls.paid.committed; XR-ORACLE F7); unfinished reserve =
    not-yet-paid rows of other submitted batches whose batch_result.json is not final (finding 6). Rows whose output
    basis is not their model's own measurement are bounded by their WORST case against the money actually left in
    the workspace (finding 3). A request above a model's long-context threshold -> exit 4 (finding 8).
 4. order prerequisites (oracle_cls.batches.prerequisites): e.g. pilot-fable after pilot-opus; every expansion
    batch and rq2-anon only after the pilot batches finished AND passed the decode gate H2 (human audit +
    `make rescore`; runbook §6, §8). Unmet -> exit 2, nothing submitted (mock runs check the order only).
    plan.json in ops/budget_check.py format (one row per sub-run, `subrun` field, bound to its run: `run_id` = the
    sub-run's run dir, `items_sha256`, `max_tokens` ceiling, PVs, effort; XR-ORACLE F3) with task_cap_usd = this batch's
    share; `budget_check check --dry-run` of the whole batch first: any closed gate (date, owner prerequisites,
    prices_verified) or a missing price/workspace stops here with exit 2 and NO approval file is written; over -> 1.
 5. per sub-run (finding 6): re-plan the remaining rows with the current ledger, then `budget_check check` of THIS
    sub-run's row only (task_cap_usd = batch share - expected cost of the later rows) -> its own approval file,
    issued right before the sub-run starts (no 6-hour window spanning sequential Batches jobs).
 6. one `scripts/run_classification.py` per sub-run with --approval/--approval-item (the runner re-validates it:
    fresh, same task, model, sub-run row, request count ceiling, run id, items hash, max_tokens ceiling, not used
    before, issued by the same ops dir; a sandbox approval can never authorise a paid run; the row is marked used in
    <ops>/ledger/used_approvals.jsonl before the model exists), Message Batches, fixed settings, no fallbacks; batch
    ids are written to <sub-run>/run/batch_ids.jsonl and recorded with `budget_check record` the moment Inspect
    creates them; every batch lifecycle line goes to <sub-run>/run/batch_events.jsonl (finding 4).
 7. settlement (finding 3): after each sub-run that wrote a run_manifest, one ledger row `settle-<task>-<batch>-
    <sub-run>-<run hash>-<n>` with actual_usd = measured cost of the run dir - what the ledger already holds for it.
 8. verify: every sub-run exit 0 (a run with >= 2% errored requests, an empty cell or missing samples is "partial":
    exit 2 from the runner, finding 1), >= 1 batch id per sub-run, every id recorded and present in the ledger, every
    id finished, run_manifest batch ids = recorded ids, fallbacks disabled (read from the run), served model ids of
    non-error samples = the requested model (finding 5), settlement recorded. Result: <out>/batch_result.json
    (written before the first submission, updated after each sub-run, paths relative to the repository; so a crash
    cannot lead to a second submission without --resume).
 RESUME (--resume): re-plans only the sub-runs that did not finish with exit 0, and inside a sub-run only the
    requests without a non-error result (errored or missing samples are re-sent, completed ones never); refused
    (exit 4) while a batch id of such a sub-run is not finished (in flight or orphaned by a crash) until its results
    were fetched or it was marked abandoned (`scripts/batch_fetch.py`, finding 4).
 READY-ORACLE-REV2 (FR2-READY-ORACLE round-2 review):
  F1 fetched results are data: scripts/batch_fetch.py scores them into sample rows (source=fetched) that count as done;
     RESUME never re-sends a fetched request (runner keyed mode); when nothing is left to send, the sub-run is only
     re-aggregated (no approval, no model). A fetched batch with succeeded results that are not scored into rows
     refuses the resume (exit 4); a fetched result served by another model stops the batch (exit 3, final).
  F2 measured rows are bounded by the basis run's quantile bound (oracle_cls.batches.est_bound); a measured row of an
     always-thinking tier with >= 100 requests is sent in two tranches: a stratified canary (<= 10%, own approval,
     `--only-keys`), settlement, then a compare step: canary cost per request > the row's bound per request -> exit 1
     (paused, nothing more sent); else the remainder is re-planned with max(basis, canary) tokens and must fit the
     money left (else exit 1), then sent under its own approval.
  F3 settlement keeps the estimate of every unfinished batch id (oracle_cls.paid.settle).
  F4 the shared already-submitted guard sees used approvals under every out-root.
  F5 RESUME of a batch whose earlier sub-run attempts were run from another checkout (used approvals bound to another
     run dir) exits 4 before any check or approval: finish or abandon a partial batch before integrating its branch.
  F6 one exclusive lock file per batch dir (<batch dir>/.paid_batch.lock) for the whole invocation; held by a live
     process -> exit 4.
  F7 a size the batch does not allow (--k below the fresh floor) -> exit 4 with plan_result.json / batch_result.json.
  F8 served model = the requested id or id-YYYYMMDD; a missing id is a mismatch; fetched results are checked too.
 B2-BUILD (DD-121; docs/deviations.md D27): `rq2-anon-rest` (records 102-400 per variant of the frozen RQ2 file)
  re-hashes that file (file and ids SHA-256 pinned in oracle_cls/batches.py) and requires the settled `rq2-anon`
  result to be final with k = 101 (only `finished`, `exit` and `k` are read) before planning (also plan-only and mock)
  and again before each submission; any difference -> exit 4, nothing approved or sent. Its plan rows record both
  hashes and the slice bounds.
 U1-BUILD (DD-126, DD-127; docs/deviations.md D28): the 31 batches `unpaired-haiku-NN` (protocol §3.4 paid tier, Haiku
  5.5) re-hash their frozen items files against the pinned meta file (sub-run 1: all 31 files) before planning and
  before each submission; a remainder batch needs `unpaired-haiku-01` final with exit 0 and settled (not for a
  plan-only call) and is planned on the larger, per scenario x PV cell, of the basis and sub-run 1's settled tokens
  (oracle_cls.batches.u1_remainder_basis); real runs refuse sub-run 1 after 5 Dec 2026 NZ and every U1 batch after
  6 Dec 2026 NZ (exit 4; a resume of an already submitted U1 batch is exempt from that early check, approve() still
  refuses any new approval after the day: U1-BUILD-CHECK C2). The planner's hard limit of a U1 batch is capped by the
  DD-127 ceiling (task_limit). Before sub-run 1's first submission this script runs `scripts/u1_set.py check` itself
  (the whole-set bound and the queue-time check; a failure is "not run (cost)" / "not run (time)", exit 4, nothing
  planned or sent: U1-BUILD-CHECK C1). scripts/u1_set.py runs the set checks and starts the remainder back to back.
 ORACLE-NONCL-PREP (DD-006 as applied after DD-006-REV; oracle_cls/noncl.py):
  V  a batch with a `version_doc` (the non-Claude comparator) reads the documented MODEL VERSION of the id sent before
     and after every sub-run (<batch dir>/version_reads.jsonl; URL, UTC time, SHA-256, no body stored; --mock: an
     offline reader). A failed read BEFORE a sub-run stops the batch before that sub-run is approved or sends
     anything (exit 2; RESUME=1 re-reads); a failed read after it is recorded and named in the label. After each
     sub-run the C3 rule is applied to the reads and the per-response markers: <batch dir>/version_record.json (label,
     "crossing versions", fingerprint counts, the prespecified per-version split and whether it runs). Nothing in it
     reads accuracy.
  R  a comparator sub-run whose logged requests differ from the fixed request (oracle_cls/noncl.py request_problems)
     fails verification like a served-model mismatch (exit 3, final).
Exit codes: 0 ok; 1 over budget (cannot shrink further: pause this task, never top up) / canary over its bound;
2 gate closed / owner action missing; 3 verification failed (incl. served-model mismatch, also in fetched results,
fallbacks); 4 bad input (incl. a size below the batch's floor) / already submitted (here or from another checkout) /
resume refused while a batch is in flight, while a fetched batch holds unscored results, or from another checkout /
batch locked by another live invocation / $P15_OPS names a non-sandbox config; 5 approval refused by the runner;
6 a sub-run failed or is partial (RESUME=1 re-sends its errored samples).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import batches as B  # noqa: E402
from oracle_cls import fetched as F  # noqa: E402
from oracle_cls import noncl  # noqa: E402
from oracle_cls import paid  # noqa: E402

NZ = ZoneInfo("Pacific/Auckland")
# sandbox-only stand-ins for things the owner has not set up yet (never written to the workspace budget.yaml)
# (ORACLE-NONCL-PREP: the comparator's id is deepseek-flash per DD-006, priced at the documented peak rate)
SANDBOX_EXTRA_MODELS = dict(noncl.PRICE_ASSUMED)
SANDBOX_EXTRA_WORKSPACES = {"noncl": {"cap_usd": 1_000_000.0, "note": "sandbox placeholder: owner sets the real cap"}}
# verification problems that stop the batch at once: the run is complete but not usable (no substitution, ever)
HARD_PROBLEMS = ("served model mismatch", "fallbacks not disabled", "request settings not as fixed")
# X-FORMAT-BUILD (DD-122, D29): extra runner arguments appended to every run_classification call. Empty for every
# registered batch (unchanged); scripts/xfmt_batch.py sets it to the exploratory template (`--template cls-x1`).
RUNNER_EXTRA_ARGS: list[str] = []


def load_cfg(ops: Path) -> dict:
    return yaml.safe_load((ops / "budget.yaml").read_text(encoding="utf-8"))


def gate_status(cfg: dict) -> dict:
    today = dt.datetime.now(NZ).date()
    return dict(today_nz=str(today), paid_api_not_before=cfg["paid_api_not_before"],
                date_ok=today >= dt.date.fromisoformat(cfg["paid_api_not_before"]),
                owner_prerequisites=cfg["owner_prerequisites"], prices_verified=bool(cfg.get("prices_verified")),
                sandbox=bool(cfg.get("sandbox")))


def make_sandbox(sandbox: Path, real_ops: Path, leave_out_tasks: tuple[str, ...] = ()) -> Path:
    """Copy of the workspace budget config with the gates opened, for offline end-to-end checks only.
    leave_out_tasks (RQ2-READY-FIX, 2026-12-02; only `scripts/ready_check.py` passes it): ledger rows of these tasks are
    not copied, because the ready-check mock sequence replays every batch of them from its start in the sandbox, so
    their real spend would otherwise be counted twice (the real rows and the mock re-run of the same batches). What was
    left out (rows and USD per task) is written to <sandbox>/ops/ledger/left_out.json. Default (every `--mock` call of
    this script): the whole ledger is copied, as before. An existing sandbox is kept as it is."""
    ops = sandbox / "ops"
    if (ops / "budget.yaml").exists():
        return ops
    (ops / "ledger").mkdir(parents=True, exist_ok=True)
    (ops / "budget_approvals").mkdir(exist_ok=True)
    cfg = load_cfg(real_ops)
    cfg["sandbox"] = True
    cfg["sandbox_note"] = ("READY-ORACLE offline sandbox: gates opened in this copy only; prices as in the workspace "
                           f"budget.yaml (prices_verified there: {cfg.get('prices_verified')}); never a real approval")
    cfg["paid_api_not_before"] = str(dt.datetime.now(NZ).date())
    cfg["owner_prerequisites"] = {k: True for k in cfg["owner_prerequisites"]}
    cfg["prices_verified"] = True
    for k, v in SANDBOX_EXTRA_MODELS.items():
        cfg["models"].setdefault(k, v)
    for k, v in SANDBOX_EXTRA_WORKSPACES.items():
        cfg["workspaces"].setdefault(k, v)
    (ops / "budget.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    # the recorder calls <ops>/budget_check.py record, as in the workspace: byte copy of the repo's copy
    (ops / "budget_check.py").write_bytes((ROOT / "ops" / "budget_check.py").read_bytes())
    led = real_ops / "ledger" / "batches.jsonl"
    text = led.read_text(encoding="utf-8") if led.exists() else ""
    if leave_out_tasks:
        kept, left = [], {}
        for line in text.splitlines(keepends=True):
            row = json.loads(line) if line.strip() else None
            if row is not None and row.get("task") in leave_out_tasks:
                t = left.setdefault(row["task"], dict(workspace=row.get("workspace"), rows=0, usd=0.0))
                t["rows"] += 1
                t["usd"] = round(t["usd"] + float(row.get("actual_usd", row.get("estimated_usd", 0.0)) or 0.0), 6)
            else:
                kept.append(line)
        text = "".join(kept)
        write_json(ops / "ledger" / "left_out.json",
                   dict(rule="ready-check replay: ledger rows of the tasks whose batches the mock sequence re-runs "
                             "from the start are not copied (RQ2-READY-FIX)", leave_out_tasks=sorted(leave_out_tasks),
                        left_out=left, rows_copied=sum(1 for x in kept if x.strip())))
    (ops / "ledger" / "batches.jsonl").write_text(text, encoding="utf-8")
    return ops


def items_bytes(items: list[dict]) -> bytes:
    """Exact bytes of a sub-run's items.jsonl (hashed into the approval row: XR-ORACLE F3)."""
    return "".join(json.dumps(it, ensure_ascii=False) + "\n" for it in items).encode("utf-8")


def bind_plan(b: B.Batch, plan: dict, k: int, out: Path) -> None:
    """Bind every plan row to its sub-run: run id (the sub-run's run dir) and the sha256 of its items file."""
    subs = {s.name: s for s in b.subruns}
    for it in plan["items"]:
        sub = subs[it["subrun"]]
        it["run_id"] = paid.run_id_for(out / sub.name / "run")
        it["items_sha256"] = paid.sha256_bytes(items_bytes(B.request_items(b, sub, k)))


def budget_check(ops: Path, plan: Path, dry: bool) -> tuple[int, dict]:
    args = [sys.executable, str(paid.budget_check_script(ops)), "check", str(plan)] + (["--dry-run"] if dry else [])
    r = subprocess.run(args, capture_output=True, text=True, env=B.env_ops(ops))
    try:
        return r.returncode, json.loads(r.stdout)
    except ValueError:
        return r.returncode, dict(raw=r.stdout, stderr=r.stderr)


def write_json(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, default=str) + "\n", encoding="utf-8")



def rel_cmd(args: list[str]) -> str:
    """Command line as stored in batch_result.json: paths inside the repository relative to it (finding 2)."""
    root = str(ROOT.resolve()) + "/"
    return " ".join((a if " " not in a else repr(a)).replace(root, "") for a in args)


def plan_batch(b: B.Batch, cfg: dict, ops: Path, roots: list[Path], mock: bool, k_fixed: int | None,
               floors: dict, done: set, measured_extra: dict, out: Path | None = None,
               committed_batch: bool = False) -> dict:
    """Plan the batch's remaining sub-runs (all but `done`). k_fixed: size of a batch that is already sized (resume,
    later sub-runs, --k). committed_batch: the batch holds an approval already (second sub-run onwards, resume): its
    remaining rows come first and the task's other pending batches are sized in what is left, so a batch sized to its
    share is not starved by its own earlier spending (finding 6). On a resume, a sub-run whose run dir has samples is
    priced for the requests it still has to send (paid.remaining_requests)."""
    rows = B.ledger_rows(ops)
    meas = B.measured_runs(roots, mock)
    meas.update(measured_extra)
    if b.model.split("/", 1)[-1] not in cfg["models"] or b.workspace not in cfg["workspaces"]:
        return dict(blocked=True, reason=b.owner_block or "model or workspace missing in budget config", meas=meas)
    excl = (str(out.resolve()) + "/") if out is not None else None
    lim = B.task_limit(b.task, b.workspace, cfg, rows, roots, ops_dir=ops, exclude_prefix=excl, exclude_batch=b.name)
    pending = B.pending_of(b.task, roots, include=b.name)
    alloc = B.allocate(b.task, cfg, lim["limit"], meas, pending, floors, hard_limit=lim["hard_limit"])
    k = k_fixed if k_fixed is not None else alloc["k"][b.name]
    full = B.batch_plan(b, k, meas)
    items = [dict(i) for i in full if i["subrun"] not in done]
    if out is not None:
        for it in items:
            run = out / it["subrun"] / "run"
            if run.exists():
                it["n_total"] = it["n"]
                it["n"] = paid.remaining_requests(run, it["n"])
    mine, mine_bound = B.est_usd(cfg, items) or 0.0, B.est_bound(cfg, items) or 0.0
    others_names = [n for n in pending if n != b.name]
    if committed_batch:
        oth = B.allocate(b.task, cfg, max(0.0, lim["limit"] - mine), meas, others_names, floors,
                         hard_limit=max(0.0, lim["hard_limit"] - mine_bound)) if others_names else \
            dict(cost={}, bound={}, k={}, total=0.0, bound_total=0.0)
        others = sum(v for v in oth["cost"].values() if v is not None)
        others_bound = sum(v for v in oth.get("bound", {}).values() if v is not None)
    else:
        others = sum(v for n, v in alloc["cost"].items() if n != b.name and v is not None)
        others_bound = sum(v for n, v in (alloc.get("bound") or {}).items() if n != b.name and v is not None)
    share = round(lim["limit"] - others, 6)
    bound_share = round(lim["hard_limit"] - others_bound, 6)
    plan = paid.budget_plan(b.task, b.workspace, share, items)
    if out is not None:
        bind_plan(b, plan, k, out)
    subs = {s.name: s for s in b.subruns}
    plan_rows = {i["subrun"]: dict(n=i["n"], est_expected=B.est_usd(cfg, [i]), est_worst=B.est_usd(cfg, [i], worst=True),
                                   est_bound=B.est_bound(cfg, [i]), measured=B.row_measured(i), src_out=i["src_out"],
                                   out_tok=i["out_tok"], out_tok_bound=i.get("out_tok_bound"),
                                   canary=bool(i.get("canary")), **B.current_template(),
                                   # B2 (D27): the top-up's rows record both pins and the slice bounds
                                   **(B.rq2_rest_record(k) if subs[i["subrun"]].items == "rq2rest" else {}),
                                   # U1 (D28): the pinned meta hash and the file's hashes
                                   **(B.u1_record(subs[i["subrun"]].items) if B.is_u1(b) else {}))
                 for i in full}
    return dict(blocked=False, meas={m: {kk: vv for kk, vv in v.items() if kk != "outcomes"} for m, v in meas.items()},
                measurement_problems={m: v["problem"] for m, v in meas.items() if v.get("problem")},
                measured_sources={m: v.get("run") for m, v in meas.items() if not v.get("problem")},
                limit=lim, allocation=alloc, k=k, plan=plan, plan_rows=plan_rows, share=share,
                bound_share=bound_share, est_expected=B.est_usd(cfg, items),
                est_worst=B.est_usd(cfg, items, worst=True), est_bound=B.est_bound(cfg, items),
                long_context=B.long_context_rows(cfg, items))


def run_subrun(b: B.Batch, sub: B.SubRun, k: int, out: Path, ops: Path, approval: str | None, mock: bool,
               resume: bool, log, mock_opts: list[str] | dict | None = None, only_keys: Path | None = None) -> dict:
    """One runner invocation of a sub-run. approval None: nothing is left to send (every remaining request has a
    fetched result; READY-ORACLE-REV2 finding 1), the runner only re-aggregates. only_keys: a canary tranche.
    mock_opts: runner test hooks, or {sub-run name: hooks} (ORACLE-NONCL-PREP: the comparator mock's fingerprint is
    set per sub-run)."""
    if isinstance(mock_opts, dict):
        mock_opts = mock_opts.get(sub.name, [])
    sdir = out / sub.name
    sdir.mkdir(parents=True, exist_ok=True)
    items = B.request_items(b, sub, k)
    ipath = sdir / "items.jsonl"
    if not ipath.exists():  # the approval binds its sha256: written once per sub-run, never rewritten
        ipath.write_bytes(items_bytes(items))
    run = sdir / "run"
    args = [sys.executable, "-I", str(ROOT / "scripts" / "run_classification.py"), "--items", str(ipath),
            "--pvs", ",".join(map(str, sub.pvs)), "--out", str(run), "--task-id", b.task, "--workspace", b.workspace,
            "--split", b.split] + (["--approval", approval, "--approval-item", sub.name] if approval else []) + \
        ["--record-batches",
         "--notes", f"paid batch {b.name} sub-run {sub.name}, size k={k} ({b.unit}); exploratory, contemporary model"]
    if only_keys is not None:
        args += ["--only-keys", str(only_keys)]
    args += ["--model", "mock", "--mock-as", b.model] + (mock_opts or []) if mock else ["--model", b.model]
    if sub.effort:
        args += ["--effort-profile", sub.effort]
    args += ["--eval-set"]  # paid runs always use Inspect eval_set, and the mock takes the same path
    args += RUNNER_EXTRA_ARGS
    if not b.batch_api:
        args += ["--no-batch"]
    if resume and run.exists():
        args += ["--resume"]
    env = {**B.env_ops(ops), "INSPECT_DISPLAY": "plain"}
    if mock:
        env.update(HF_HUB_OFFLINE="1")
    log(f"[{b.name}/{sub.name}] {len(items)} items x PV{sub.pvs} -> {run}")
    t0 = dt.datetime.now().timestamp()
    with open(sdir / "run.log", "a", encoding="utf-8") as fh:
        r = subprocess.run(args, stdout=fh, stderr=subprocess.STDOUT, env=env, cwd=ROOT)
    res = dict(name=sub.name, out=B.rel(run), items=len(items), pvs=list(sub.pvs), requests=len(items) * len(sub.pvs),
               exit=r.returncode, command=rel_cmd(args[1:]))
    man = run / "run_manifest.json"
    # settle only on a manifest written by THIS invocation (a crash leaves the previous one: settling against it would
    # cancel the estimate of a batch that is still in flight)
    if r.returncode in (0, 2, 3, 4) and man.exists() and man.stat().st_mtime >= t0 - 1:
        res["settlement"] = paid.settle(run, b.task, b.workspace, b.name, sub.name, ops)
    if only_keys is not None:
        res["tranche"] = "canary"  # not a finished sub-run even with exit 0 (oracle_cls.batches.subrun_done)
    if approval is None:
        res["finalized_without_sending"] = True
    res.update(verify_subrun(run, ops, b, allow_pending=only_keys is not None))
    return res


def canary_rows(run: Path, keys: list) -> list[dict]:
    """Non-error rows of the canary keys: the run's samples.tsv, plus rows of fetched batches not in it yet (a canary
    invocation that crashed and was fetched has not been re-aggregated); both are billed draws."""
    ks = {(str(i), int(pv)) for i, pv in keys}
    by: dict = {}
    for r in F.samples_tsv_rows(run):
        k = (str(r["id"]), int(r["pv"])) if r.get("pv") else None
        if k in ks and r["outcome"] != "error":
            by[k] = r
    for r in F.fetched_rows(run):
        k = (str(r["id"]), int(r["pv"]))
        if k in ks and r["outcome"] != "error" and k not in by:
            by[k] = r
    return list(by.values())


def canary_check(cfg: dict, b: B.Batch, run: Path, keys: list, plan_row: dict) -> dict:
    """READY-ORACLE-REV2 finding 2b, the compare step after the canary tranche was settled: the canary's measured cost
    per answered request (ops/budget.yaml prices, Batches discount, per request tier, no margins) against the row's
    bound per request (est_bound of the full sub-run row / its requests: quantile bound of the basis run, margins
    on). passed = cost per request <= bound per request. CACHEWRITE-FIX (D30): the canary's input is priced as the
    bound prices it, all as cache writes (samples.tsv rows carry no cache split; cache_multipliers gives 1.0 for a
    model that is not prompt-cached)."""
    rows = canary_rows(run, keys)
    per = [(int(r["input_tokens"] or 0), int(r["output_tokens"] or 0), int(r["input_tokens"] or 0), 0) for r in rows]
    c = paid.cost_from_tokens(cfg, b.model, 0, 0, b.batch_api, per_request=per) if per else None
    n_full = max(1, int(plan_row.get("n") or 1))
    bound_pr = float(plan_row.get("est_bound") or 0.0) / n_full
    exp_pr = float(plan_row.get("est_expected") or 0.0) / n_full
    pr = (c["usd"] / len(per)) if c and per else None
    m = B.measure_rows(rows) if rows else {}
    return dict(keys=len(keys), answered=len(rows), cost_usd=c["usd"] if c else None,
                per_request_usd=None if pr is None else round(pr, 8), bound_per_request_usd=round(bound_pr, 8),
                expected_per_request_usd=round(exp_pr, 8), mean_billed_output=m.get("mean_billed_output"),
                p95_billed_output=m.get("p95_billed_output"), max_billed_output=m.get("max_billed_output"),
                plan_out_tok=plan_row.get("out_tok"), plan_out_tok_bound=plan_row.get("out_tok_bound"),
                passed=pr is not None and pr <= bound_pr + 1e-12, measurement=m)


def merged_basis(basis: dict | None, canary: dict) -> dict | None:
    """The remainder's token basis after a passed canary: the larger of the basis run's and the canary's figures
    (tokens per character per PV, mean, p95, maximum of billed output); request counts and error rate of the basis
    (so the merged measurement stays usable even when the canary alone has < 100 requests)."""
    if not basis or not canary:
        return None
    tpc = {int(pv): max(float((basis.get("tokens_per_char") or {}).get(pv) or (basis.get("tokens_per_char") or {}).get(str(pv)) or 0.0),
                        float((canary.get("tokens_per_char") or {}).get(pv) or 0.0))
           for pv in set(map(int, basis.get("tokens_per_char") or {})) | set(canary.get("tokens_per_char") or {})}
    mx = lambda k: max(float(basis.get(k) or 0.0), float(canary.get(k) or 0.0))  # noqa: E731
    return dict(basis, tokens_per_char=tpc, mean_billed_output=mx("mean_billed_output"),
                p95_billed_output=mx("p95_billed_output"), max_billed_output=mx("max_billed_output"),
                basis=f"{basis.get('basis') or 'pilot'} + canary", canary_run=canary.get("run"))


def verify_subrun(run: Path, ops: Path, b: B.Batch, allow_pending: bool = False) -> dict:
    bid = run / "batch_ids.jsonl"
    rows = [json.loads(x) for x in bid.read_text().splitlines() if x.strip()] if bid.exists() else []
    ledger = {r["batch_id"] for r in B.ledger_rows(ops)}
    man = run / "run_manifest.json"
    m = json.loads(man.read_text()) if man.exists() else {}
    ids = [r["batch_id"] for r in rows]
    problems, warnings = [], []
    if not ids:
        problems.append("no batch id captured")
    if any(not r.get("recorded") for r in rows):
        problems.append("batch id not recorded: " + ", ".join(r["batch_id"] for r in rows if not r.get("recorded")))
    if any(i not in ledger for i in ids):
        problems.append("batch id missing from ledger")
    if m and sorted(m.get("batch_ids", [])) != sorted(ids):
        problems.append("run_manifest batch_ids differ from batch_ids.jsonl")
    if m and m.get("model", {}).get("fallbacks_enabled") is not False:
        problems.append("fallbacks not disabled: " + json.dumps({k: m.get("model", {}).get(k) for k in
                        ("fallbacks_enabled", "fallback_models_configured", "fallback_samples")}))
    mism = (m.get("model") or {}).get("served_mismatch") or []
    if mism:  # READY-ORACLE-REV finding 5: never "verified" when another model served non-error samples
        problems.append(f"served model mismatch: requested {b.model}, non-error samples served by {mism}")
    fmism = paid.fetched_problems(run)["served_mismatch"]
    if fmism:  # READY-ORACLE-REV2 finding 8: fetched results are checked too
        problems.append(f"served model mismatch in fetched batches: {fmism}")
    rchk = (m.get("model") or {}).get("request_check") or {}
    if rchk.get("problems"):  # ORACLE-NONCL-PREP (review §6): the comparator's requests must be the fixed request
        problems.append(f"request settings not as fixed: {rchk['problems']}")
    samp = m.get("samples") or {}
    pending_ok = allow_pending and m.get("status") == "partial" and not samp.get("partial_reasons") \
        and samp.get("pending_by_design")
    if m and m.get("status") != "completed" and not pending_ok:
        problems.append(f"run status {m.get('status')}: " + ("; ".join(samp.get("partial_reasons") or [])
                                                             or ("served model mismatch" if mism else "see run.log")))
    if samp.get("error_share") is not None and samp["error_share"] >= paid.MAX_RUN_ERROR_SHARE and samp.get("errors"):
        problems.append(f"error share {samp['error_share']:.1%} >= {paid.MAX_RUN_ERROR_SHARE:.0%}")
    if not m:
        problems.append("no run_manifest.json")
    state = paid.batch_state(run)
    unfinished = [i for i, st in state.items() if not st["finished"]]
    if unfinished:
        problems.append("batch ids not finished (in flight, failed or orphaned; fetch with scripts/batch_fetch.py): "
                        + ", ".join(unfinished))
    retries = [e for e in paid.batch_events(run) if e["event"] == "retry" and str(e.get("operation", "")).startswith(
        "_create_batch")]
    if retries:
        warnings.append(f"batch creation was retried {len(retries)} time(s): a lost create response can leave a "
                        "billed batch whose id was never logged; compare the provider's batch list for this workspace "
                        "key with batch_ids.jsonl and the ledger (docs/paid_batches.md §3)")
    sets = paid.settlements(run)
    if sets and not sets[-1].get("recorded"):
        problems.append(f"settlement row {sets[-1]['batch_id']} not recorded: {sets[-1].get('record_output')}")
    held = sum(float(r.get("estimated_usd") or 0.0) for r in rows if r.get("recorded")) + \
        sum(float(s.get("actual_usd") or 0.0) for s in sets if s.get("recorded"))
    return dict(batch_ids=ids, recorded=bool(ids) and not any(not r.get("recorded") for r in rows),
                estimated_usd_recorded=round(sum(r.get("estimated_usd", 0.0) for r in rows), 6),
                ledger_usd=round(held, 6), settlements=[s["batch_id"] for s in sets],
                tokens=m.get("tokens"), refusals=m.get("refusals"), status=m.get("status"),
                errors=samp.get("errors"), error_share=samp.get("error_share"), served_mismatch=mism + fmism,
                rows_fetched=samp.get("rows_fetched"), pending_by_design=samp.get("pending_by_design"),
                batch_state={i: st["events"] for i, st in state.items()},
                verify_ok=not problems, problems=problems, warnings=warnings)


def elsewhere(shared: list[dict], b: B.Batch, out: Path) -> list[dict]:
    """Shared-state traces of this batch that do not belong to this command's batch dir `out` (finding 2)."""
    keys = {paid.settle_id(b.task, b.name, s.name, out / s.name / "run", 0).rsplit("-", 2)[1] for s in b.subruns}
    hits = []
    for h in shared:
        if h["source"] == "used_approvals":
            if Path(h["batch_dir"]).resolve() != out.resolve():
                hits.append(h)
        elif h["batch_id"].rsplit("-", 2)[1] not in keys:
            hits.append(h)
    return hits


def main(argv=None) -> int:
    """Run one batch command; every lock taken on the way (finding 6) is released however it ends."""
    locks: list[paid.BatchLock] = []
    try:
        return _main(argv, locks)
    finally:
        for lk in locks:
            lk.release()


def take_lock(batch_dir: Path, locks: list, log) -> bool:
    """READY-ORACLE-REV2 finding 6: exclusive lock of one batch dir (refused while a live invocation holds it)."""
    if any(lk.path.parent.resolve() == batch_dir.resolve() for lk in locks):
        return True
    lk = paid.BatchLock(batch_dir)
    ok, holder = lk.acquire()
    if not ok:
        print(f"refusing: {batch_dir} is locked by another live invocation ({holder}); wait for it to end "
              f"(a stale lock of a dead process is taken over automatically)", file=sys.stderr)
        return False
    if lk.info.get("took_over"):
        log(f"[lock] took over a stale lock of a dead process: {lk.info['took_over']}")
    locks.append(lk)
    return True


def u1_early_date_problem(b: B.Batch, a, roots: list[Path], today: str) -> str | None:
    """U1-BUILD-CHECK C2 (i): the early (pre-plan) U1 date check, real runs only, and only for a batch not yet submitted
    (a resume of a submitted batch after the last day can only fetch and re-aggregate; approve() still refuses any new
    approval or submission after the day)."""
    if a.mock or a.plan_only or (a.resume and B.submitted(b.name, roots)):
        return None
    return B.u1_date_problem(b, today)


def _main(argv, locks: list) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("batch", choices=sorted(B.BATCHES))
    ap.add_argument("--mock", action="store_true", help="offline: mockllm as the batch's model, sandbox budget config")
    ap.add_argument("--sandbox", default=None, help="sandbox dir for --mock (default /tmp/oracle-ready-sandbox-<today>)")
    ap.add_argument("--plan-only", action="store_true", help="plan + budget_check --dry-run; no approval, no run")
    ap.add_argument("--out-root", default=None, help="where batch dirs go (default runs/<run-date>/paid; mock: "
                    "<sandbox>/paid)")
    ap.add_argument("--run-date", default=None, help="date dir for real runs (default: today, NZ)")
    ap.add_argument("--resume", action="store_true", help="continue an interrupted submission of this batch")
    ap.add_argument("--k", type=int, default=None, help="override the allocated size (units of the batch)")
    ap.add_argument("--floor", action="append", default=[], help="batch=k floor override for the allocation")
    ap.add_argument("--measured", action="append", default=[], help="model=run_dir: use this run's measured tokens "
                    "(checked: same model, not a mock in a real plan, usable measurement)")
    # offline test hooks, passed to the mock runner (--mock only)
    ap.add_argument("--mock-errors", type=float, default=0.0, help=argparse.SUPPRESS)
    ap.add_argument("--mock-served", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--mock-crash-after-create", action="store_true", help=argparse.SUPPRESS)
    # ORACLE-NONCL-PREP test hooks (--mock only): documented versions the offline reader returns, in read order
    # (comma list; FAIL = a failed read); system_fingerprint per sub-run ("main=fp-a,repeat=fp-b" or one value for
    # all); share of the comparator's requests answered after three simulated 429s
    ap.add_argument("--mock-version-reads", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--mock-fingerprints", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--mock-rate-limit", type=float, default=0.0, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    b = B.BATCHES[a.batch]
    nm = B.not_measured(b)
    if nm:  # PAID-PERMODEL (D24): refused in real, plan-only and mock mode alike, before any config, sandbox or output
        print(f"refusing: {b.name} is not run: {nm}; nothing planned, checked, approved or sent", file=sys.stderr)
        return 4
    log = lambda s: print(s, flush=True)  # noqa: E731
    if not a.mock and (a.mock_errors or a.mock_served or a.mock_crash_after_create or a.mock_version_reads
                       or a.mock_fingerprints or a.mock_rate_limit):
        print("refusing: the --mock-* test hooks need --mock", file=sys.stderr)
        return 4
    mock_opts = (["--mock-errors", str(a.mock_errors)] if a.mock_errors else []) + \
        (["--mock-served", a.mock_served] if a.mock_served else []) + \
        (["--mock-crash-after-create"] if a.mock_crash_after_create else [])
    if noncl.capture_for(b.model):  # the comparator's mock (mockcompat): fingerprint per sub-run, simulated 429s
        fps = dict(x.split("=", 1) if "=" in x else ("*", x) for x in (a.mock_fingerprints or "").split(",") if x)
        mock_opts = {s.name: mock_opts + ["--mock-fingerprint", fps.get(s.name, fps.get("*", "mock-fp-0"))]
                     + (["--mock-rate-limit", str(a.mock_rate_limit)] if a.mock_rate_limit else [])
                     for s in b.subruns}
    # DD-006 C3: documented-version reads of a batch with a version_doc (network for real runs, offline for --mock)
    version_reader = None
    if b.version_doc:
        version_reader = (noncl.MockVersionReader([x.strip() for x in (a.mock_version_reads or "").split(",")])
                          if a.mock else noncl.read_documented_version)
    if b.superseded_by and not a.mock and not a.plan_only:  # PAID-FORMAT (DD-103): a cls-v1 pilot is never sent again
        print(f"refusing: {b.name} is superseded by {b.superseded_by} (template cls-v2, docs/deviations.md D23); "
              "it is never sent again", file=sys.stderr)
        return 4
    real_ops = paid.repo_workspace_ops(ROOT)  # never from the environment (XR-ORACLE F2)
    if real_ops is None:
        print("workspace ops/ with budget.yaml not found", file=sys.stderr)
        return 4
    if a.mock:
        sandbox = Path(a.sandbox) if a.sandbox else Path("/tmp") / f"oracle-ready-sandbox-{dt.datetime.now(NZ).date()}"
        if not sandbox.is_absolute():
            sandbox = ROOT / sandbox
        ops = make_sandbox(sandbox, real_ops)
        out_root = Path(a.out_root) if a.out_root else sandbox / "paid"
        roots = [out_root]
    else:
        prob = paid.ops_env_problem(ROOT)
        if prob:
            print(f"refusing: {prob}", file=sys.stderr)
            return 4
        ops = paid.workspace_ops(ROOT)  # the workspace ops/, or a sandbox $P15_OPS (refused just below)
        if paid.is_sandbox(ops):
            print(f"refusing: {ops} is a sandbox config; real runs use the workspace ops/", file=sys.stderr)
            return 4
        run_date = a.run_date or str(dt.datetime.now(NZ).date())
        out_root = Path(a.out_root) if a.out_root else ROOT / "runs" / run_date / "paid"
        roots = B.workspace_roots(ROOT) + ([out_root] if out_root not in B.workspace_roots(ROOT) else [])
    if not out_root.is_absolute():
        out_root = ROOT / out_root
    cfg = load_cfg(ops)
    if a.mock and not cfg.get("sandbox"):
        print("refusing: --mock needs a sandbox budget config", file=sys.stderr)
        return 4
    gates = gate_status(cfg)
    out = out_root / b.name
    # B2-BUILD (DD-121, D27; memo §7 item 3): the RQ2 top-up re-hashes the frozen items file and reads two non-outcome
    # fields of the first run (final, k) before planning; again before each submission (approve below). Exit 4.
    if b.name == "rq2-anon-rest":
        prob = B.rq2_rest_problem(roots)
        if prob:
            print(f"refusing: {b.name}: {prob}; nothing planned, checked, approved or sent", file=sys.stderr)
            return 4
    # U1-BUILD (DD-126, D28): pins of the U1 files (sub-run 1: all 31 files), sub-run 1 final and settled before a
    # remainder batch (not for a plan-only call), and the last NZ days of DD-126 C4 (i)/(iv) (real runs); exit 4. A
    # remainder batch is planned on the larger, per cell, of the basis and sub-run 1's settled tokens (C4 (ii)).
    u1_extra: dict = {}
    if B.is_u1(b):
        prob = B.u1_problem(b, roots, need_first=not a.plan_only)
        # U1-BUILD-CHECK C2 (i): the early date check only for a batch not yet submitted; a resume after the day can
        # only fetch and re-aggregate (approve() still refuses any new approval or submission after the day)
        if not prob:
            prob = u1_early_date_problem(b, a, roots, str(dt.datetime.now(NZ).date()))
        # U1-BUILD-CHECK C1 (DD-126 C4 (i)): before sub-run 1 is first submitted, on every start path, the whole-set
        # bound check and the queue-time check (scripts/u1_set.py check) must pass; else nothing is planned or sent.
        # U1-FIX: keyed on "not yet submitted" alone (a --resume of a never-submitted batch is a first submission here,
        # so it is checked too); a resume of a submitted sub-run 1 skips it
        if not prob and b.name == B.U1_FIRST and not a.plan_only and not B.submitted(b.name, roots):
            chk = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "u1_set.py"), "check"]
                                 + (["--mock", "--sandbox", str(sandbox)] if a.mock else []), cwd=ROOT)
            if chk.returncode != 0:
                why = {1: "not run (cost)", 2: "not run (time)"}.get(chk.returncode, "refused")
                prob = f"{why}: scripts/u1_set.py check exit {chk.returncode} (DD-126 C4 (i))"
        if prob:
            print(f"refusing: {b.name}: {prob}; nothing planned, checked, approved or sent", file=sys.stderr)
            return 4
        if b.name != B.U1_FIRST and B.u1_first_status(roots)["settled"]:
            mb, rec = B.u1_remainder_basis(B.measured_runs(roots, a.mock).get(b.model), roots)
            if mb is None:
                print(f"refusing: {b.name}: {rec.get('problem')}; nothing planned, checked, approved or sent",
                      file=sys.stderr)
                return 4
            u1_extra = {b.model: mb}
            log(f"[{b.name}] remainder basis: {mb['basis']} (DD-126 C4 (ii))")
    # finding 6: one invocation per batch dir at a time (the lock is taken before the already-submitted check, so two
    # submissions or two RESUME=1 started together cannot both pass it)
    if not a.plan_only and not take_lock(out, locks, log):
        return 4
    prior = B.submitted(b.name, roots)
    if prior and not a.plan_only:
        if not a.resume:
            print(f"refusing: {b.name} was already submitted ({prior.get('out')}); use --resume to continue it",
                  file=sys.stderr)
            return 4
        out = B.absp(prior["out"])
        if not take_lock(out, locks, log):  # the submitted batch dir lives under another out-root
            return 4
        prior = B.submitted(b.name, roots)  # re-read under the lock
        if prior.get("finished"):  # a final result is never rebuilt by a resume
            if prior.get("exit") == 0:
                print(f"{b.name}: already submitted and verified ({prior.get('out')}); nothing to resume")
                return 0
            print(f"refusing: {b.name} ended with '{prior.get('status')}' (exit {prior.get('exit')}); a batch stopped by a "
                  "verification failure (served model, fallbacks) is not resumed: investigate first (C-level for a "
                  "model substitution)", file=sys.stderr)
            return 4
    # finding 2: the shared ops state knows about submissions this checkout cannot see (mock: used approvals only,
    # because a sandbox ledger starts as a copy of the real one)
    shared = B.shared_submissions(b, ops, ledger=not a.mock)
    away = elsewhere(shared, b, out)
    if away and not prior and not a.plan_only:
        print(f"refusing: {b.name} was already submitted outside {out} (shared ops state {ops}): "
              + "; ".join(h.get("run_id") or h.get("batch_id") for h in away)
              + ". Integrate that branch (or continue it there with RESUME=1); never submit it twice.", file=sys.stderr)
        return 4
    resume = bool(prior and a.resume and not a.plan_only)
    if resume:
        # finding 5: a sub-run attempted from another checkout (its used approval is bound to another run dir) can only
        # be continued there (Inspect refuses the copied log dir after the approval was consumed); refuse before any
        # check or approval
        done0 = {s["name"] for s in prior.get("subruns", []) if B.subrun_done(s)}
        foreign = sorted({h["run_id"] for h in shared if h["source"] == "used_approvals"
                          and Path(h["run_id"]).parent.name not in done0
                          and Path(h["run_id"]).resolve() != (out / Path(h["run_id"]).parent.name / "run").resolve()})
        if foreign:
            print(f"refusing: {b.name} has sub-run attempts bound to another checkout: {foreign}. Resume it in that "
                  "checkout (RESUME=1 there) or abandon it there; finish or abandon a partial batch before integrating "
                  "its branch (docs/paid_batches.md §3). Nothing was checked, approved or sent.", file=sys.stderr)
            return 4
        # PAID-FORMAT (DD-103, review C2): a sub-run is continued only by a checkout that renders the template recorded
        # for it (plan row, else its run_manifest.json); refuse before any check or approval
        tmpl = {s.name: B.subrun_template_problem((prior.get("plan_rows") or {}).get(s.name), out / s.name / "run")
                for s in b.subruns if s.name not in done0}
        tmpl = {k: v for k, v in tmpl.items() if v}
        if tmpl:
            print(f"refusing: {b.name}: resume from a checkout rendering another template: "
                  + "; ".join(f"{k}: {v}" for k, v in tmpl.items()) + ". Nothing was checked, approved or sent.",
                  file=sys.stderr)
            return 4
    floors = {k: int(v) for k, v in (f.split("=", 1) for f in a.floor)}
    extra = dict(u1_extra)
    for s in a.measured:
        model, run = s.split("=", 1)
        meas, why = B.check_measured_run(run, model, a.mock)
        if why:
            print(f"refusing --measured {s}: {why}", file=sys.stderr)
            return 4
        extra[model] = meas
    done = {s["name"] for s in prior.get("subruns", []) if B.subrun_done(s)} if resume else set()
    k_fixed = prior["k"] if resume else a.k
    pdir = out if not a.plan_only else out_root / b.name
    try:
        pl = plan_batch(b, cfg, ops, roots, a.mock, k_fixed, floors, done, extra, out=out, committed_batch=resume)
    except ValueError as e:  # finding 7: e.g. --k below the batch's floor (FRESH-AMEND amendment 9)
        bad = dict(batch=b.name, task=b.task, workspace=b.workspace, model=b.model, out=B.rel(out), submitted=False,
                   mode="mock" if a.mock else ("plan-only" if a.plan_only else "real"), gates=gates, k=k_fixed,
                   started=dt.datetime.now(NZ).isoformat(timespec="seconds"), status=f"bad input: {e}", exit=4)
        if resume:  # never overwrite the record of a submitted batch
            print(f"refusing: {e}", file=sys.stderr)
            return 4
        write_json(pdir / ("plan_result.json" if a.plan_only else "batch_result.json"), bad)
        print(f"refusing: {e}", file=sys.stderr)
        return 4
    result = dict(batch=b.name, task=b.task, workspace=b.workspace, model=b.model, mode="mock" if a.mock else
                  ("plan-only" if a.plan_only else "real"), ops_dir=str(ops), out=B.rel(out), gates=gates,
                  started=dt.datetime.now(NZ).isoformat(timespec="seconds"), submitted=False,
                  shared_submissions=shared)
    if resume:
        result.update(submitted=True, subruns=list(prior.get("subruns", [])), approvals=list(prior.get("approvals", [])),
                      first_started=prior.get("first_started") or prior.get("started"),
                      resumed=int(prior.get("resumed", 0)) + 1)
    if pl["blocked"]:
        result.update(status="blocked (owner)", reason=pl["reason"], exit=2)
        write_json(pdir / ("plan_result.json" if a.plan_only else "batch_result.json"), result)
        log(f"[{b.name}] BLOCKED: {pl['reason']}")
        return 2
    result.update({k: pl[k] for k in ("k", "limit", "allocation", "est_expected", "est_worst", "est_bound",
                                      "bound_share", "plan_rows", "measurement_problems", "measured_sources")})
    result["worst_case_bound"] = dict(
        rule="rows without their model's own usable measurement are bounded by every request at max_tokens; "
             "measured rows by every request at min(max_tokens, max(1.5 x p95, maximum)) billed output of their basis "
             "run (FR-READY-ORACLE finding 3; FR2-READY-ORACLE finding 2a)",
        unmeasured_subruns=[s for s, r in pl["plan_rows"].items() if not r["measured"]],
        bound_usd=pl["est_bound"], money_left_usd=pl["bound_share"],
        ok=pl["est_bound"] is not None and pl["est_bound"] <= pl["bound_share"] + 1e-9)
    tag = "" if not resume else f"-resume{result['resumed']}"
    plan_whole = dict(pl["plan"], measured_sources=pl["measured_sources"])
    write_json(pdir / f"plan{tag}.json", plan_whole)
    write_json(pdir / f"allocation{tag}.json", dict(limit=pl["limit"], allocation=pl["allocation"],
                                                    measured=pl["meas"], measurement_problems=pl["measurement_problems"]))
    plan_path = (pdir / f"plan{tag}.json").resolve()
    log(f"[{b.name}] task {b.task} workspace {b.workspace} k={pl['k']} ({b.unit}); expected ${pl['est_expected']} "
        f"worst ${pl['est_worst']} bound ${pl['est_bound']} (money left ${pl['bound_share']}); share "
        f"${pl['plan']['task_cap_usd']} of limit ${pl['limit']['limit']}")
    for m, why in pl["measurement_problems"].items():
        log(f"[{b.name}] measurement of {m} not used: {why}")
    for h in away:
        log(f"[{b.name}] note: shared ops state has a submission outside this batch dir: {h}")
    remaining = pl["plan"]["items"]
    if not resume and (pl["k"] <= 0 or not remaining):
        result.update(status="not run: allocated size 0 (budget kept for the task's other batches)", exit=1)
        write_json(pdir / ("plan_result.json" if a.plan_only else "batch_result.json"), result)
        log(f"[{b.name}] allocated size 0 -> not run")
        return 1
    if pl["long_context"]:
        result.update(status="bad input: request above the long-context threshold (split it into its own plan row "
                      "priced at the long-context tier first)", long_context=pl["long_context"], exit=4)
        write_json(pdir / ("plan_result.json" if a.plan_only else "batch_result.json"), result)
        log(f"[{b.name}] LONG CONTEXT: {pl['long_context']}")
        return 4
    unmet = B.prerequisites(b, roots, a.mock)
    result["prerequisites_unmet"] = unmet
    if unmet:
        log(f"[{b.name}] prerequisites not met: {unmet}")
    rc, dry = (0, {}) if not remaining else budget_check(ops, plan_path, dry=True)
    result["budget_check_dry_run"] = dict(exit=rc, ok=dry.get("ok"), estimate_usd=dry.get("estimate_usd"),
                                          limit_usd=dry.get("limit_usd"), gate_reasons=dry.get("gate_reasons"),
                                          proposed_shrunk_items=dry.get("proposed_shrunk_items"))
    bound_ok = result["worst_case_bound"]["ok"]
    if a.plan_only:
        result.update(status="plan only", exit=rc if rc else (0 if bound_ok else 1))
        write_json(pdir / "plan_result.json", result)
        log(f"[{b.name}] budget_check --dry-run exit {rc}: ok={dry.get('ok')} estimate ${dry.get('estimate_usd')} "
            f"limit ${dry.get('limit_usd')}; gates: {dry.get('gate_reasons') or 'open'}; worst-case bound "
            f"{'ok' if bound_ok else 'EXCEEDS the money left'}")
        return result["exit"]
    if unmet:
        result.update(status="prerequisite not met: nothing submitted, no approval written", exit=2)
        write_json(out / "batch_result.json", result)
        return 2
    if dry.get("gate_reasons"):
        result.update(status="gate closed: nothing submitted, no approval written", exit=2)
        write_json(out / "batch_result.json", result)
        log(f"[{b.name}] GATE CLOSED: {dry['gate_reasons']}")
        return 2
    if rc != 0:
        result.update(status="over budget after allocation (pause this task; never top up)", exit=1)
        write_json(out / "batch_result.json", result)
        return 1
    if remaining and not bound_ok:
        result.update(status=f"worst case of the unmeasured rows (${pl['est_bound']}) exceeds the money left in the "
                      f"workspace (${pl['bound_share']}): pause this task; never top up", exit=1)
        write_json(out / "batch_result.json", result)
        log(f"[{b.name}] {result['status']}")
        return 1
    if resume:  # finding 4: never re-send the requests of a batch whose results are billed but not fetched
        infl = {s.name: paid.unfinished_batches(out / s.name / "run") for s in b.subruns
                if s.name not in done and (out / s.name / "run").exists()}
        infl = {k: v for k, v in infl.items() if v}
        if infl:
            result.update(status="resume refused: batch ids still in flight or orphaned (results billed, not in the "
                          "logs): " + json.dumps(infl), in_flight=infl, exit=4)
            write_json(out / "batch_result.json", result)
            for sname, ids in infl.items():
                for i in ids:
                    log(f"[{b.name}/{sname}] batch {i} not finished: after it ends at the provider run "
                        f"`scripts/batch_fetch.py {B.rel(out / sname / 'run')} --batch-id {i}` (free retrieval), or "
                        f"`--abandon '<reason>'` if it was never created / cannot be fetched; then RESUME=1")
            return 4
        # READY-ORACLE-REV2 findings 1 and 8: what the fetches returned
        fp = {s.name: paid.fetched_problems(out / s.name / "run") for s in b.subruns
              if s.name not in done and (out / s.name / "run").exists()}
        mism = {k: v["served_mismatch"] for k, v in fp.items() if v["served_mismatch"]}
        if mism:
            result.update(status="verification failed: fetched results served by another model than requested "
                          f"(no substitution): {json.dumps(mism)}", exit=3,
                          finished=dt.datetime.now(NZ).isoformat(timespec="seconds"))
            write_json(out / "batch_result.json", result)
            log(f"[{b.name}] {result['status']}")
            return 3
        uns = {k: v["unscored"] for k, v in fp.items() if v["unscored"]}
        if uns:
            result.update(status="resume refused: a fetched batch holds succeeded results that are not scored into "
                          "sample rows; re-sending would draw those requests twice (the first draw is the datum): "
                          + json.dumps(uns), unscored_fetched=uns, exit=4)
            write_json(out / "batch_result.json", result)
            log(f"[{b.name}] {result['status']}")
            return 4
    state = dict(last_check=0.0)

    def approve(sub: B.SubRun, row: dict, rows_left: list[dict], tranche: str | None) -> str | None:
        """budget_check check of one row (finding 6) -> its approval file, or None (result written, exit set)."""
        if b.name == "rq2-anon-rest":  # B2 (D27): pins and first-run status again, right before this submission
            prob = B.rq2_rest_problem(roots)
            if prob:
                result.update(status=f"refused before sub-run {sub.name}"
                              f"{' (' + tranche + ' tranche)' if tranche else ''}: {prob}; nothing approved or sent",
                              exit=4)
                write_json(out / "batch_result.json", result)
                log(f"[{b.name}] {result['status']}")
                return None
        if B.is_u1(b):  # U1 (DD-126, D28): pins, sub-run 1 status and the last NZ days again, right before submission
            prob = B.u1_problem(b, roots) or (None if a.mock else B.u1_date_problem(b, str(dt.datetime.now(NZ).date())))
            if prob:
                result.update(status=f"refused before sub-run {sub.name}: {prob}; nothing approved or sent", exit=4)
                write_json(out / "batch_result.json", result)
                log(f"[{b.name}] {result['status']}")
                return None
        later = [r for r in rows_left if r["subrun"] != sub.name]
        cap_i = round(pl["share"] - (B.est_usd(cfg, later) or 0.0), 6)
        plan_i = dict(paid.budget_plan(b.task, b.workspace, cap_i, [row]), measured_sources=pl["measured_sources"])
        n_att = len(list(out.glob(f"plan-{sub.name}-*.json"))) + 1
        ppath = out / f"plan-{sub.name}-{n_att}.json"
        write_json(ppath, plan_i)
        # budget_check names approval files <task>-<YYYYmmddTHHMMSS>.json: never two checks in the same second (a
        # second approval would overwrite the first, already used one)
        while time.time() - state["last_check"] < 1.05:
            time.sleep(0.2)
        rc, chk = budget_check(ops, ppath.resolve(), dry=False)
        state["last_check"] = time.time()
        if chk.get("approval_file") and chk["approval_file"] in {x.get("approval_file") for x in
                                                                  result.get("approvals", [])}:
            result.update(status=f"approval file {chk['approval_file']} was issued twice (same second): stop", exit=4)
            write_json(out / "batch_result.json", result)
            return None
        appr = dict(subrun=sub.name, plan=B.rel(ppath), exit=rc, approved=chk.get("approved"),
                    approval_file=chk.get("approval_file"), estimate_usd=chk.get("estimate_usd"),
                    limit_usd=chk.get("limit_usd"), gate_reasons=chk.get("gate_reasons"), requests=row["n"],
                    **({"tranche": tranche} if tranche else {}))
        result.setdefault("approvals", []).append(appr)
        result["budget_check"] = appr
        if rc != 0 or not chk.get("approval_file"):
            result.update(status=f"{'paused before' if result['submitted'] else 'not submitted:'} sub-run {sub.name}"
                          f"{' (' + tranche + ' tranche)' if tranche else ''}: budget_check refused (exit {rc})"
                          + ("; RESUME=1 later" if result["submitted"] else ""), exit={1: 1, 2: 2}.get(rc, 4))
            write_json(out / "batch_result.json", result)
            return None
        if not result["submitted"]:
            result["submitted"] = True
            result.setdefault("subruns", [])
            write_json(out / "batch_result.json", result)  # before the first request: no second submission
        return chk["approval_file"]

    def record(sub: B.SubRun, res: dict, canary: dict | None) -> int | None:
        """Store one invocation's result; an exit code if the batch stops here, else None."""
        if canary:
            res["canary"] = canary
        result["subruns"] = [s for s in result.get("subruns", []) if s["name"] != sub.name] + [res]
        write_json(out / "batch_result.json", result)
        log(f"[{b.name}/{sub.name}]{' canary tranche:' if res.get('tranche') else ''} exit {res['exit']} batch_ids "
            f"{res['batch_ids']} recorded {res['recorded']} settled "
            f"{(res.get('settlement') or {}).get('actual_usd', 'n/a')} "
            f"verify {'ok' if res['verify_ok'] else res['problems']}")
        for w in res.get("warnings", []):
            log(f"[{b.name}/{sub.name}] WARNING: {w}")
        hard = [p for p in res["problems"] if p.startswith(HARD_PROBLEMS)]
        if hard:
            result.update(status=f"verification failed at sub-run {sub.name}: {hard}", exit=3,
                          finished=dt.datetime.now(NZ).isoformat(timespec="seconds"))
            write_json(out / "batch_result.json", result)
            log(f"[{b.name}] {result['status']}")
            return 3
        if res["exit"] != 0:
            kind = "partial" if res["exit"] == 2 else "failed"
            result.update(status=f"sub-run {sub.name}{' (canary tranche)' if res.get('tranche') else ''} {kind} "
                          f"(exit {res['exit']}): {res['problems']}"
                          + ("; RESUME=1 re-sends its errored / missing samples (fresh approval for those only)"
                             if res["exit"] == 2 else ""), exit=5 if res["exit"] == 5 else 6)
            write_json(out / "batch_result.json", result)
            log(f"[{b.name}] {result['status']}")
            return result["exit"]
        return None

    # ---- ORACLE-NONCL-PREP (DD-006 C3): documented-version reads and the version record
    vlog = out / "version_reads.jsonl"

    def version_read(point: str) -> dict:
        rd = version_reader(point)
        vlog.parent.mkdir(parents=True, exist_ok=True)
        with open(vlog, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rd) + "\n")
        log(f"[{b.name}] documented version ({point}): "
            + (rd["version"] if rd.get("version") else f"NOT READ ({rd.get('problem')})"))
        return rd

    def version_update() -> None:
        reads = [json.loads(x) for x in vlog.read_text(encoding="utf-8").splitlines() if x.strip()] \
            if vlog.exists() else []
        subrows = {s.name: F.samples_tsv_rows(out / s.name / "run") for s in b.subruns
                   if (out / s.name / "run" / "samples.tsv").exists()}
        rec = noncl.version_record(reads, subrows, B._design()[1])
        write_json(out / "version_record.json", rec)
        result["version_record"] = dict(file=B.rel(out / "version_record.json"), label=rec["label"],
                                        crossing_versions=rec["crossing_versions"],
                                        sensitivity_runs=rec["sensitivity"]["runs"])
        log(f"[{b.name}] version record: {rec['label']}; per-version split "
            + ("runs (prespecified sensitivity analysis)" if rec["sensitivity"]["runs"]
               else f"not run ({rec['sensitivity'].get('reason')})"))

    first = True
    for sub in b.subruns:
        if sub.name in done:
            continue
        if not first:  # re-plan the remaining rows with the current ledger (finding 6)
            pl = plan_batch(b, cfg, ops, roots, a.mock, pl["k"], floors, done, extra, out=out, committed_batch=True)
            result["plan_rows"] = pl["plan_rows"]
            if pl["est_bound"] is not None and pl["est_bound"] > pl["bound_share"] + 1e-9:
                result.update(status=f"paused before sub-run {sub.name}: worst case of the unmeasured rows "
                              f"(${pl['est_bound']}) exceeds the money left (${pl['bound_share']}); RESUME=1 later",
                              exit=1)
                write_json(out / "batch_result.json", result)
                return 1
        first = False
        if version_reader is not None:  # DD-006 C3: read before the sub-run's first request; unread -> nothing is sent
            if not version_read(f"before {sub.name}").get("version"):
                result.update(status=f"stopped before sub-run {sub.name}: the documented model version could not be "
                              "read (DD-006 C3, oracle_cls/noncl.py); nothing of this sub-run was approved or sent"
                              + ("; RESUME=1 re-reads" if result["submitted"] else "; run the command again"), exit=2)
                version_update()
                write_json(out / "batch_result.json", result)
                log(f"[{b.name}] {result['status']}")
                return 2
        rows_left = pl["plan"]["items"]
        row = next(r for r in rows_left if r["subrun"] == sub.name)
        run = out / sub.name / "run"
        prev_entry = next((s for s in result.get("subruns", []) if s["name"] == sub.name), {})
        canary = dict(prev_entry.get("canary") or {})
        # ---- READY-ORACLE-REV2 finding 2b: canary tranche, settle, compare, then the remainder. A canary that was
        # started is always completed and compared first, even if a later re-plan no longer asks for one (the compare
        # then uses that plan's bound: the worst case for an unmeasured row)
        if (row.get("canary") or canary.get("keys")) and not canary.get("passed"):
            kfile = out / sub.name / "canary_keys.json"
            if kfile.exists():  # fixed at the first attempt (a resume completes the same tranche)
                keys = F.load_keys(kfile)
            else:
                keys = B.canary_keys(b, sub, pl["k"])
                write_json(kfile, [list(k) for k in keys])
            have = F.done_keys(run) if run.exists() else set()
            todo = [k for k in keys if k not in have]
            canary.update(keys=len(keys), file=B.rel(kfile), share=B.CANARY_SHARE, passed=False)
            if todo:
                crow = dict(row, n=len(todo), n_total=row.get("n_total", row["n"]), tranche="canary")
                appr_file = approve(sub, crow, rows_left, "canary")
                if appr_file is None:
                    return result["exit"]
                res = run_subrun(b, sub, pl["k"], out, ops, appr_file, a.mock, run.exists(), log, mock_opts,
                                 only_keys=kfile)
                stop = record(sub, res, canary)
                if stop is not None:
                    return stop
            chk = canary_check(cfg, b, run, keys, pl["plan_rows"][sub.name])
            canary.update({k: v for k, v in chk.items() if k != "measurement"})
            entry = next(s for s in result["subruns"] if s["name"] == sub.name)
            entry["canary"] = canary
            if not chk["passed"]:
                result.update(status=f"paused after the canary tranche of sub-run {sub.name}: measured cost per "
                              f"request ${chk['per_request_usd']} exceeds the row's bound per request "
                              f"${chk['bound_per_request_usd']} (quantile bound of the basis run); nothing more is "
                              "sent. Re-plan before any RESUME (orchestrator / owner decision); never top up", exit=1)
                write_json(out / "batch_result.json", result)
                log(f"[{b.name}] {result['status']}")
                return 1
            log(f"[{b.name}/{sub.name}] canary passed: ${chk['per_request_usd']} per request <= bound "
                f"${chk['bound_per_request_usd']} (mean billed output {chk['mean_billed_output']}, plan "
                f"{chk['plan_out_tok']}); re-planning the remainder with max(basis, canary)")
            mb = merged_basis((pl.get("meas") or {}).get(b.model), chk["measurement"])
            if mb is not None:
                extra = dict(extra, **{b.model: mb})
            pl = plan_batch(b, cfg, ops, roots, a.mock, pl["k"], floors, done, extra, out=out, committed_batch=True)
            result["plan_rows"] = pl["plan_rows"]
            canary["remainder_est_expected"], canary["remainder_est_bound"] = pl["est_expected"], pl["est_bound"]
            entry["canary"] = canary
            write_json(out / "batch_result.json", result)
            if pl["est_bound"] is not None and pl["est_bound"] > pl["bound_share"] + 1e-9:
                result.update(status=f"paused after the canary tranche of sub-run {sub.name}: re-planned with the "
                              f"canary the remainder's bound ${pl['est_bound']} exceeds the money left "
                              f"${pl['bound_share']}; never top up", exit=1)
                write_json(out / "batch_result.json", result)
                log(f"[{b.name}] {result['status']}")
                return 1
            canary["passed"] = True
            rows_left = pl["plan"]["items"]
            row = next(r for r in rows_left if r["subrun"] == sub.name)
        if row["n"] == 0:
            if run.exists() and (F.fetched_rows(run) or F.keyed_log_dirs(run / "logs")):
                # READY-ORACLE-REV2 finding 1: every remaining request has a fetched result: re-aggregate only (no
                # approval, no model, nothing sent)
                res = run_subrun(b, sub, pl["k"], out, ops, None, a.mock, True, log, mock_opts)
                stop = record(sub, res, canary or None)
                if stop is not None:
                    return stop
                done.add(sub.name)
                continue
            prev = next((s for s in result.get("subruns", []) if s["name"] == sub.name), {})
            result.update(status=f"sub-run {sub.name} cannot be resumed: no request left to send (last exit "
                          f"{prev.get('exit')}: {prev.get('problems')}); see its run.log", exit=6)
            write_json(out / "batch_result.json", result)
            return 6
        appr_file = approve(sub, row, rows_left, "remainder" if canary.get("passed") else None)
        if appr_file is None:
            return result["exit"]
        res = run_subrun(b, sub, pl["k"], out, ops, appr_file, a.mock, run.exists(), log, mock_opts)
        if version_reader is not None:  # DD-006 C3: read after the sub-run's last request, then apply the rule
            version_read(f"after {sub.name}")
            version_update()
        stop = record(sub, res, canary or None)
        if stop is not None:
            return stop
        done.add(sub.name)
    ok = all(s["verify_ok"] for s in result.get("subruns", []))
    led = B.ledger_rows(ops)
    result.update(status="submitted and verified" if ok else "verification failed", exit=0 if ok else 3,
                  ledger_spent_workspace=B.spent(led, b.workspace), ledger_spent_task=B.spent(led, b.workspace, b.task),
                  finished=dt.datetime.now(NZ).isoformat(timespec="seconds"))
    write_json(out / "batch_result.json", result)
    log(f"[{b.name}] {result['status']}; ledger spent {b.workspace} ${result['ledger_spent_workspace']} "
        f"(task {b.task} ${result['ledger_spent_task']})")
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
