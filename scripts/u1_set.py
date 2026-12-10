"""U1 set checks and the remainder launcher (U1-BUILD; DD-126 C4, DD-127; deviation D28). No model call here; the
launcher only starts `scripts/paid_batch.py` for each remainder batch, which does every plan, check, approval,
submission and verification itself.

  .venv/bin/python -I scripts/u1_set.py check [--mock --sandbox DIR] [--at ISO]     # make u1-check
  .venv/bin/python -I scripts/u1_set.py rest  [--mock --sandbox DIR] [--run-date D]  # make batch-unpaired-haiku-rest
  .venv/bin/python -I scripts/u1_set.py status [--mock --sandbox DIR]               # make u1-status

check   before sub-run 1 (DD-126 C4 (i)): the planner's bound of every U1 batch not yet submitted, per sub-run and in
        total, against the planner's hard limit, which for U1 is min(workspace cap, the DD-127 ceiling C = the oracle
        cap, 1:1 since CACHEWRITE-FIX) minus the oracle ledger spend, the committed approval rows
        and the bounds of unfinished batches (oracle_cls.batches.task_limit); and the queue-time check below. Exit 0
        both pass; 1 the bound does not fit ("not run (cost)"); 2 the queue-time check fails ("not run (time)"). After
        sub-run 1 has settled, `check` plans the remainder on the merged basis (C4 (ii)) and is the whole-remainder
        check of C4 (iii).
rest    after sub-run 1 is final (exit 0) and settled: first every submitted, unfinished remainder batch is resumed
        (paid_batch.py --resume; also after the last day, U1-BUILD-CHECK C2); then the whole-remainder check of the
        batches not yet submitted (C4 (iii)); if it fails nothing is
        sent and U1 is "partial (cost)" (exit 1); after 6 December 2026 NZ nothing is sent, "partial (time)" (exit 2).
        Else every remainder batch not yet submitted is started back to back: the next `paid_batch.py` starts as soon as
        the previous one has recorded a batch id (or ended), without waiting for settlements; each is still checked at
        its own bound against the ceiling with the unsettled bounds counted (paid_batch.py / ops/budget_check.py). A
        child refused before it sent anything stops the launch of the rest ("partial (cost)" or its own reason). Then it
        waits for every child and writes the set status. Live children: --max-live N (mock only: 0 = all 30 at once;
        real mode refuses 0 or above 15, U1-BUILD-CHECK C4); default auto = the smallest of LIVE_STEPS (10, 15) whose
        local waves still pass the queue-time check, because each
        live child keeps its sub-run in memory until its batch ends (U1-BUILD mock: about 1.7 GB peak per child).
        Exit 0 complete; 1 partial (cost); 2 partial (time); 4 refused; 6 not every child final with exit 0.
status  per U1 batch: submitted / finished / exit / status line (no outcome), and the set label: "complete",
        "partial (cost)", "partial (time)", "not run (...)" or "open". Nothing from any answer is read.

Queue-time check (DD-126 C4 (i), second check): documented provider limits (read 2026-12-02 22:19 and 22:32 NZDT):
  - a Message Batch holds at most 100,000 requests or 256 MB (PROVIDER["batch_processing_url"]);
  - a batch expires if processing does not complete within 24 hours (same page);
  - batch requests in the processing queue, per organisation: Start 200,000, Build 300,000, Scale 500,000
    (PROVIDER["rate_limits_url"], Message Batches API section); the Evaluation tier may be lower and is not tabulated.
  With the lowest tabulated queue limit, the remainder goes in W = number of queue waves (sub-runs packed in order);
  wave w (1-based) is submitted at the latest 24 h x w after sub-run 1's submission (each earlier wave and sub-run 1
  taking the documented maximum), and also the local launcher's waves (--max-live) are counted. Pass iff the last
  wave's latest submission time is not after the end of 6 December 2026 NZ. The organisation's tier is not visible
  here (Console only): an organisation below the queue limit used fails this check in reality although it passes here.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import batches as B  # noqa: E402
from oracle_cls import paid  # noqa: E402

NZ = ZoneInfo("Pacific/Auckland")
PROVIDER = dict(
    batch_processing_url="https://platform.claude.com/docs/en/build-with-claude/batch-processing",
    rate_limits_url="https://platform.claude.com/docs/en/api/rate-limits",
    read_at="2026-12-02 22:19 NZDT (first read) and 22:32 NZDT (re-read)",
    max_requests_per_batch=100_000, max_bytes_per_batch=256 * 1024 * 1024, max_hours_per_batch=24,
    results_days=29, queue_limit_by_tier={"Start": 200_000, "Build": 300_000, "Scale": 500_000},
    note="queue limits are per organisation; the Evaluation tier may be lower and is not tabulated; the tier is not "
         "visible to agents",
)
QUEUE_LIMIT = min(PROVIDER["queue_limit_by_tier"].values())   # lowest tabulated tier (Start)
LIVE_STEPS = (10, 15)   # U1-BUILD-CHECK C4: at most 15 live paid_batch children on the 16 GB machine (mock: 1.1-1.8 GB
                        # peak per child, about 1.0-1.3 GB per live child on average); 30 at once is not offered
MAX_LIVE_REAL = 15
LAST_SUBMISSION = dt.datetime.fromisoformat(B.U1_LAST_DAY).replace(tzinfo=NZ) + dt.timedelta(days=1)  # end of 6 Dec


def load_pb():
    spec = importlib.util.spec_from_file_location("paid_batch_u1", ROOT / "scripts" / "paid_batch.py")
    pb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pb)
    return pb


def setup(a) -> tuple[Path, dict, list[Path], Path]:
    pb = load_pb()
    real_ops = paid.repo_workspace_ops(ROOT)
    if real_ops is None:
        raise SystemExit("workspace ops/ with budget.yaml not found")
    if a.mock:
        sandbox = Path(a.sandbox) if a.sandbox else Path("/tmp") / f"oracle-ready-sandbox-{dt.datetime.now(NZ).date()}"
        ops = pb.make_sandbox(sandbox, real_ops)
        out_root = sandbox / "paid"
        roots = [out_root]
    else:
        ops = paid.workspace_ops(ROOT)
        if paid.is_sandbox(ops):
            raise SystemExit(f"refusing: {ops} is a sandbox config; real runs use the workspace ops/")
        out_root = ROOT / "runs" / (a.run_date or str(dt.datetime.now(NZ).date())) / "paid"
        roots = B.workspace_roots(ROOT) + ([out_root] if out_root not in B.workspace_roots(ROOT) else [])
    return ops, pb.load_cfg(ops), roots, out_root


def pending(roots: list[Path]) -> list[str]:
    return [n for n in B.U1_NAMES if not B.submitted(n, roots)]


def plan_set(cfg: dict, ops: Path, roots: list[Path], mock: bool, names: list[str]) -> dict:
    """Planner figures of the named U1 batches at full size, and the limit they must fit under together."""
    meas = B.measured_runs(roots, mock)
    basis_note = (meas.get(B.HAIKU) or {}).get("basis") or "assumptions"
    rec = None
    if B.u1_first_status(roots).get("settled"):
        mb, rec = B.u1_remainder_basis(meas.get(B.HAIKU), roots)
        if mb is None:
            return dict(problem=rec.get("problem"))
        meas[B.HAIKU], basis_note = mb, mb["basis"]
    rows = B.ledger_rows(ops)
    lim = B.task_limit(B.U1_TASK, "oracle", cfg, rows, roots, ops_dir=ops)
    subs = {}
    for n in names:
        b = B.BATCHES[n]
        items = B.batch_plan(b, b.k_full, meas)
        subs[n] = dict(requests=sum(i["n"] for i in items), in_tok=items[0]["in_tok"], out_tok=items[0]["out_tok"],
                       out_tok_bound=items[0].get("out_tok_bound"), measured=B.row_measured(items[0]),
                       expected=B.est_usd(cfg, items), worst=B.est_usd(cfg, items, worst=True),
                       bound=B.est_bound(cfg, items))
    tot = {k: round(sum(s[k] for s in subs.values()), 6) for k in ("requests", "expected", "worst", "bound")}
    reqs = max(1, tot["requests"])
    return dict(names=names, basis=basis_note, subruns=subs, total=tot,
                mean_in_tok=round(sum(s["requests"] * s["in_tok"] for s in subs.values()) / reqs, 1),
                hard_limit=lim["hard_limit"], ceiling=lim.get("ceiling"), ws_spent=lim["ws_spent"],
                committed_ws=lim["committed_ws"], unfinished=lim["unfinished"]["bound"],
                fits=tot["bound"] <= lim["hard_limit"] + 1e-9, remainder_basis=rec)


def queue_check(names: list[str], first_at: dt.datetime, max_live: int | None, queue_limit: int = QUEUE_LIMIT) -> dict:
    """Latest submission time of the last remainder wave if every queue wave takes the documented 24 hours."""
    rest = [n for n in names if n != B.U1_FIRST]
    sizes = [3 * B.BATCHES[n].k_full for n in rest]
    waves, cur = 0, queue_limit + 1
    for s in sizes:  # pack sub-runs in order into queue waves
        if s > queue_limit:
            return dict(passes=False, reason=f"a sub-run of {s} requests exceeds the queue limit {queue_limit}")
        if cur + s > queue_limit:
            waves, cur = waves + 1, 0
        cur += s
    local = math.ceil(len(rest) / max_live) if (max_live and rest) else (1 if rest else 0)
    w = max(waves, local)
    hrs = PROVIDER["max_hours_per_batch"]
    first_in_set = B.U1_FIRST in names
    last = first_at + dt.timedelta(hours=hrs * (w if first_in_set else max(0, w - 1)))
    per_batch_ok = all(s <= PROVIDER["max_requests_per_batch"] for s in sizes + [3 * B.U1_SIZES[0]])
    return dict(queue_limit=queue_limit, remainder_requests=sum(sizes), remainder_subruns=len(rest),
                queue_waves=waves, local_waves=local, waves=w, first_submission_at=first_at.isoformat(),
                last_wave_latest=last.isoformat(), deadline=LAST_SUBMISSION.isoformat(),
                per_batch_limits_ok=per_batch_ok, passes=bool(per_batch_ok and last <= LAST_SUBMISSION),
                provider=PROVIDER)


def choose_live(names: list[str], at: dt.datetime, max_live: int | None, queue_limit: int,
                mock: bool = False) -> tuple[int | None, dict]:
    """--max-live auto (default): the smallest number of live paid_batch children, from LIVE_STEPS, whose local waves
    still pass the queue-time check. Each child holds its sub-run in memory until its batch ends (U1-BUILD mock: about
    1.7 GB peak resident per sub-run process on a 16 GB machine), so fewer at once is safer when time allows."""
    if max_live is not None and (max_live == 0 or max_live > MAX_LIVE_REAL) and not mock:
        # the refusal keeps the queue figures for the printout, with passes False (U1-FIX)
        q = queue_check(names, at, max_live or None, queue_limit)
        q.update(passes=False, refused=True, reason=f"--max-live {max_live}: more than {MAX_LIVE_REAL} live children "
                 "is refused in real mode (memory; U1-BUILD-CHECK C4)")
        return None, q
    if max_live is not None:
        return (max_live or None), queue_check(names, at, max_live or None, queue_limit)
    for k in LIVE_STEPS:
        q = queue_check(names, at, k, queue_limit)
        if q["passes"]:
            return k, q
    return LIVE_STEPS[-1], q   # no step passes: the largest offered step and its failing check (never all at once)


def write(out_root: Path, kind: str, d: dict) -> Path:
    p = out_root.parent / "u1-set" / f"{kind}-{dt.datetime.now(NZ):%Y%m%dT%H%M%S}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, default=str) + "\n", encoding="utf-8")
    return p


def show(pl: dict) -> None:
    for n, s in pl["subruns"].items():
        print(f"  {n}: {s['requests']} requests; expected ${s['expected']:.6f}, worst ${s['worst']:.6f}, "
              f"bound ${s['bound']:.6f} ({'measured' if s['measured'] else 'unmeasured: worst'})")
    t = pl["total"]
    print(f"  total {len(pl['subruns'])} sub-runs, {t['requests']} requests: expected ${t['expected']:.6f}, worst "
          f"${t['worst']:.6f}, bound ${t['bound']:.6f}; mean planned input tokens {pl['mean_in_tok']}; basis "
          f"{pl['basis']}")
    print(f"  hard limit ${pl['hard_limit']:.6f} (ceiling {json.dumps(pl['ceiling'])}; ledger ${pl['ws_spent']}, "
          f"committed ${pl['committed_ws']}, unfinished bounds ${pl['unfinished']}): bound "
          f"{'FITS' if pl['fits'] else 'DOES NOT FIT'}")


def cmd_check(a) -> int:
    ops, cfg, roots, out_root = setup(a)
    names = pending(roots)
    if not names:
        print("no U1 batch left to submit")
        return 0
    pins = B.u1_pin_problem()
    if pins:
        print(f"refusing: {pins}", file=sys.stderr)
        return 4
    pl = plan_set(cfg, ops, roots, a.mock, names)
    if pl.get("problem"):
        print(f"refusing: {pl['problem']}", file=sys.stderr)
        return 4
    at = dt.datetime.fromisoformat(a.at).astimezone(NZ) if a.at else dt.datetime.now(NZ)
    live, q = choose_live(names, at, a.max_live, a.queue_limit, a.mock)
    if q.get("refused"):
        print(f"refusing: {q['reason']}; nothing checked or sent", file=sys.stderr)
        return 4
    q["max_live"] = live
    which = "whole set (before sub-run 1)" if B.U1_FIRST in names else "remainder (after sub-run 1)"
    print(f"U1 {which}: {len(names)} batches not yet submitted")
    show(pl)
    print(f"  queue-time check: {q['waves']} wave(s) of the remainder at queue limit {q['queue_limit']} "
          f"({q['remainder_requests']} requests, {q['remainder_subruns']} sub-runs; {q['local_waves']} local wave(s) at "
          f"max-live {q['max_live'] or 'all'}); first submission "
          f"{q['first_submission_at']}, last wave at the latest {q['last_wave_latest']} vs {q['deadline']}: "
          f"{'PASS' if q['passes'] else 'FAIL'}" + (f" ({q['reason']})" if q.get("reason") else ""))
    rc = 0 if pl["fits"] and q["passes"] else (1 if not pl["fits"] else 2)
    label = {0: "checks pass", 1: "not run (cost)" if B.U1_FIRST in names else "partial (cost)",
             2: "not run (time)" if B.U1_FIRST in names else "partial (time)"}[rc]
    p = write(out_root, "check", dict(kind=which, mode="mock" if a.mock else "real", plan=pl, queue=q, label=label,
                                      exit=rc))
    print(f"  {label}; record {B.rel(p)}")
    return rc


def batch_id_recorded(out_root: Path, name: str) -> bool:
    f = out_root / name / B.U1_SUBRUN / "run" / "batch_ids.jsonl"
    return f.exists() and any(x.strip() for x in f.read_text(encoding="utf-8").splitlines())


def cmd_rest(a) -> int:
    ops, cfg, roots, out_root = setup(a)
    st = B.u1_first_status(roots)
    if not (st["final"] and st["settled"]):
        print(f"refusing: {B.U1_FIRST} is not final with exit 0 and settled ({st}); nothing sent", file=sys.stderr)
        return 4
    names = [n for n in pending(roots) if n != B.U1_FIRST]
    rec = dict(mode="mock" if a.mock else "real", started=dt.datetime.now(NZ).isoformat(timespec="seconds"))
    # U1-BUILD-CHECK C2: an interrupted set. Every remainder batch that is submitted and not finished is continued with
    # RESUME first (fetched results are scored; only errored or missing samples are re-sent, each new approval still
    # checked at its own bound and the last NZ day inside paid_batch.approve); a batch whose request is still in flight
    # refuses (exit 4) until owner_1120's fetch-before-resume has fetched it
    reopen = [n for n in B.U1_NAMES if n != B.U1_FIRST and (d := B.submitted(n, roots)) and not d.get("finished")]
    rec["resumed"] = {}
    for n in reopen:
        args = [sys.executable, "-I", str(ROOT / "scripts" / "paid_batch.py"), n, "--resume"] + \
            (["--mock", "--sandbox", str(out_root.parent)] if a.mock else [])
        rec["resumed"][n] = subprocess.run(args, cwd=ROOT).returncode
        print(f"[u1-rest] resumed {n}: exit {rec['resumed'][n]}", flush=True)
    if not names:
        print("no remainder batch left to submit")
        s = set_status(roots)
        rec.update(label=s["label"], exit=0 if s["label"] == "complete" else 6)
        print(f"[u1-rest] {s['label']}; record {B.rel(write(out_root, 'rest', rec))}")
        return rec["exit"]
    now = dt.datetime.now(NZ)
    if not a.mock and now >= LAST_SUBMISSION:
        rec.update(label="partial (time)", exit=2, reason=f"after {B.U1_LAST_DAY} NZ: nothing sent (DD-126 C4 (iv))")
        print(f"{rec['label']}: {rec['reason']}; record {B.rel(write(out_root, 'rest', rec))}")
        return 2
    pl = plan_set(cfg, ops, roots, a.mock, names)
    if pl.get("problem"):
        print(f"refusing: {pl['problem']}", file=sys.stderr)
        return 4
    live, q = choose_live(names, now, a.max_live, a.queue_limit, a.mock)
    if q.get("refused"):
        print(f"refusing: {q['reason']}; nothing sent", file=sys.stderr)
        return 4
    q["max_live"] = live
    rec.update(plan=pl, queue=q)
    show(pl)
    if not pl["fits"]:
        rec.update(label="partial (cost)", exit=1, reason="the whole remainder does not fit under the hard limit: "
                   "none of it is sent (DD-126 C4 (iii))")
        print(f"{rec['label']}: {rec['reason']}; record {B.rel(write(out_root, 'rest', rec))}")
        return 1
    if not a.mock and not q["passes"]:
        rec.update(label="partial (time)", exit=2, reason=(q.get("reason") or "the remainder's queue waves cannot "
                   f"all be submitted by {B.U1_LAST_DAY} NZ") + ": none of it is sent")
        print(f"{rec['label']}: {rec['reason']}; record {B.rel(write(out_root, 'rest', rec))}")
        return 2
    logs = out_root.parent / "u1-set" / f"logs-{now:%Y%m%dT%H%M%S}"
    logs.mkdir(parents=True, exist_ok=True)
    procs: dict[str, subprocess.Popen] = {}
    launched, stopped = [], None
    for n in names:
        while live and sum(p.poll() is None for p in procs.values()) >= live:
            time.sleep(a.poll)
        args = [sys.executable, "-I", str(ROOT / "scripts" / "paid_batch.py"), n] + \
            (["--mock", "--sandbox", str(out_root.parent)] if a.mock else
             (["--run-date", a.run_date] if a.run_date else []))
        fh = open(logs / f"{n}.log", "w", encoding="utf-8")
        procs[n] = subprocess.Popen(args, stdout=fh, stderr=subprocess.STDOUT, cwd=ROOT)
        launched.append(n)
        print(f"[u1-rest] started {n} ({B.rel(logs / (n + '.log'))})", flush=True)
        while procs[n].poll() is None and not batch_id_recorded(out_root, n):
            time.sleep(a.poll)
        if procs[n].poll() not in (None, 0) and not batch_id_recorded(out_root, n):
            stopped = f"{n} ended with exit {procs[n].returncode} before any batch id was recorded"
            print(f"[u1-rest] stop: {stopped}; no further remainder batch is started", flush=True)
            break
    exits = {n: p.wait() for n, p in procs.items()}
    rec.update(launched=launched, exits=exits, stopped=stopped,
               finished=dt.datetime.now(NZ).isoformat(timespec="seconds"))
    s = set_status(roots)
    rec.update(label=s["label"], exit=0 if s["label"] == "complete" else 6)
    print(f"[u1-rest] {s['label']}; record {B.rel(write(out_root, 'rest', rec))}")
    return rec["exit"]


def set_status(roots: list[Path]) -> dict:
    per = {}
    for n in B.U1_NAMES:
        d = B.submitted(n, roots)
        tried = None
        for r in roots:
            p = B.result_path(r, n)
            if p.exists():
                tried = json.loads(p.read_text(encoding="utf-8"))
        d = d or tried
        per[n] = dict(submitted=bool(d and d.get("submitted")), finished=bool(d and d.get("finished")),
                      exit=(d or {}).get("exit"), status=(d or {}).get("status"))
    done = [n for n, v in per.items() if v["submitted"] and v["finished"] and v["exit"] == 0]
    sub = [n for n, v in per.items() if v["submitted"]]
    if len(done) == len(B.U1_NAMES):
        label = "complete"
    elif not sub:
        label = "not run"
    elif len(sub) < len(B.U1_NAMES):
        label = "partial (cost or time): see the set records under runs/*/u1-set/"
    else:
        label = "open (every sub-run submitted; not every one final with exit 0)"
    return dict(label=label, done=len(done), submitted=len(sub), batches=per)


def cmd_status(a) -> int:
    _ops, _cfg, roots, _out = setup(a)
    s = set_status(roots)
    for n, v in s["batches"].items():
        print(f"  {n}: submitted {v['submitted']}, finished {v['finished']}, exit {v['exit']}, {v['status']}")
    print(f"U1: {s['label']} ({s['done']} of {len(B.U1_NAMES)} final with exit 0; {s['submitted']} submitted)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    for c in ("check", "rest", "status"):
        p = sp.add_parser(c)
        p.add_argument("--mock", action="store_true")
        p.add_argument("--sandbox", default=None)
        p.add_argument("--run-date", default=None)
        p.add_argument("--max-live", type=int, default=None, help="at most this many live paid_batch children "
                       "(mock only: 0 = all at once; real mode refuses 0 or above 15; default auto: the smallest of LIVE_STEPS "
                       "that passes the queue-time check); "
                       "counted as local waves in the queue-time check")
        p.add_argument("--queue-limit", type=int, default=QUEUE_LIMIT)
        p.add_argument("--poll", type=float, default=5.0)
        p.add_argument("--at", default=None, help="check: sub-run 1's submission time (ISO; default now)")
    a = ap.parse_args()
    return {"check": cmd_check, "rest": cmd_rest, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
