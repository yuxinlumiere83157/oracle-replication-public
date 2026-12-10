"""One command for the registered X-FORMAT confirmation sample `xconf-fable` (DD-137; docs/deviations.md D31).

Registered follow-up with an adjusted answer format (cls-x1); an internal memo (as revised after
XC-CHECK C1-C4), Sections 4 and 7. Facade over scripts/paid_batch.py: its run_subrun (one runner invocation per step,
`--only-keys`, settlement, verification), budget_check, sandbox and lock helpers are used unchanged, with
oracle_cls.xconf.XCFacade as its batch module (the XC item list) and `--template cls-x1` for the runner. The step loop
is new: canary first, then tranches, each sized and checked right before its approval.

  .venv/bin/python -I scripts/xconf_batch.py --plan-only --mock --sandbox <dir>  # plan + budget_check --dry-run only
  .venv/bin/python -I scripts/xconf_batch.py --mock --sandbox <dir> [--today D] [--mock-output-price P]
                                             [--mock-spend-before T=USD]       # offline end to end
  .venv/bin/python -I scripts/xconf_batch.py [--run-date D]                     # real run
  .venv/bin/python -I scripts/xconf_batch.py --resume                           # continue a submitted sample
  (make batch-xconf-fable [MOCK=1|PLAN_ONLY=1|RESUME=1]; make xconf-mock)

Steps (memo Section 4): size n (largest n <= 288 pairs whose priced cost 6n x P_F fits the money limits; floor 110;
below it "not run (cost)") -> canary (111 main + 61 ext1000 keys at 288) -> settle -> stop rule -> tranche 1, 2, ...
(each after the previous one settled and its ledger row is written; s = the largest size whose W fits R - 2.00 and
whose priced cost fits the limits; no size -> refused tranche -> "partial (cost)") -> settle -> stop rule -> ... ->
every key answered: "complete". Before planning and before every approval (real runs): checks (a)-(g) of
oracle_cls/xconf.py. (a) failing: "not run (time)" before the canary, "partial (time)" after it (final); (b), (c):
refused (exit 4); (d), (f), (g): paused (exit 2, nothing approved; run again later). A stop under the stop rule, a
refused tranche or the date gives a final "partial (...)": validity counts only (scripts/xconf_analyse.py), never
resumed, no re-sizing, no further batch. A step whose requests errored leaves those keys unanswered: the next tranche
sends them again (a retry batch is a tranche).
Exit codes: 0 complete (or plan-only ok); 1 not run / partial (cost); 2 a check or gate not met (paused); 3
verification failed (served model, fallbacks: final); 4 bad input, final record, time, lock, in flight, budget_check
input problem (paused); 5 approval refused by the runner; 6 a step failed (RESUME=1).
XC-BUILD-CHECK C1-C8: the NZ date is read before every check (C1); the stop rule also runs before any further step of a
submitted sample, so a resume after exit 6 compares first (C2); "verification failed" is final (C3); a failed ceiling
check, a budget_check exit other than 1 and the checks before the first sizing only pause (C4); approved unused
non-oracle approvals pause (f) and come off R - 2 (C5); HEAD is pinned at the first submission and later steps need the
same XC registration commit and no change in oracle_cls/, scripts/, Makefile (C6); SUPERSEDES_EXPLORATORY.md (C8).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import paid_batch as PB  # noqa: E402

from oracle_cls import batches as RB  # noqa: E402
from oracle_cls import fetched as F  # noqa: E402
from oracle_cls import paid  # noqa: E402
from oracle_cls import xconf as C  # noqa: E402
from oracle_cls import xfmt as X  # noqa: E402

NZ = PB.NZ
B = C.XC_BATCH
SUB = B.subruns[0]


def now_s() -> str:
    return dt.datetime.now(NZ).isoformat(timespec="seconds")


def log(s: str) -> None:
    print(s, flush=True)


def current_day(a) -> str:
    """XC-BUILD-CHECK C1: the NZ date, read again before every planning step and every approval (`--today`: mock only)."""
    return a.today or C.today_nz()


def write_mds(out: Path, commit: str | None, n: int) -> None:
    """REGISTERED_FOLLOWUP.md (L1-L4) and, XC-BUILD-CHECK C8, SUPERSEDES_EXPLORATORY.md in every XC folder."""
    ext = bool(C.stage_items(n)["ext1000"]) if n else False
    for d in (out, out / SUB.name, out / SUB.name / "run"):
        if d.exists():
            C.write_registered_md(d, commit, ext)


def set_mock_price(ops: Path, price: float) -> None:
    """--mock-output-price (mock only): the sandbox copy's Fable output price (the stop rule then sees a higher measured
    cost per request; P_F stays the constant)."""
    p = ops / "budget.yaml"
    cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
    if not cfg.get("sandbox"):
        raise SystemExit("refusing: --mock-output-price on a non-sandbox config")
    cfg["models"][paid.short_name(C.XC_MODEL)]["output"] = float(price)
    p.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")


def mock_spend(ops: Path, step: str, usd: float) -> None:
    """--mock-spend-before (mock only): one settled oracle ledger row in the sandbox (other spending of the credit)."""
    row = dict(t=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), workspace="oracle", task="MOCK-SPEND",
               batch_id=f"mock-spend-{step}", actual_usd=float(usd), note="xconf mock: credit spent elsewhere")
    with open(ops / "ledger" / "batches.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def main(argv=None) -> int:
    locks: list = []
    try:
        return _main(argv, locks)
    finally:
        for lk in locks:
            lk.release()


def _main(argv, locks: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--sandbox", default=None)
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--out-root", default=None)
    ap.add_argument("--run-date", default=None)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--today", default=None, help=argparse.SUPPRESS)              # mock only (date logic)
    ap.add_argument("--mock-output-price", type=float, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--mock-spend-before", action="append", default=[], help=argparse.SUPPRESS)  # step=USD
    ap.add_argument("--mock-x-answers", default="clean", choices=["clean", "mixed"], help=argparse.SUPPRESS)
    ap.add_argument("--mock-pause-after", default=None, help=argparse.SUPPRESS)   # step label: pause there (exit 2)
    a = ap.parse_args(argv)
    if (a.today or a.mock_output_price is not None or a.mock_spend_before or a.mock_pause_after
            or a.mock_x_answers != "clean") and not a.mock:
        print("refusing: --today / --mock-* need --mock", file=sys.stderr)
        return 4
    spend = {k: float(v) for k, v in (s.split("=", 1) for s in a.mock_spend_before)}
    today = current_day(a)   # folder names only; the date checks read the clock again (C1)
    real_ops = paid.repo_workspace_ops(ROOT)
    if real_ops is None:
        print("workspace ops/ with budget.yaml not found", file=sys.stderr)
        return 4
    x_roots = X.x_roots(ROOT)   # the X discovery records (read: state fields and manifests only)
    if a.mock:
        sandbox = Path(a.sandbox) if a.sandbox else Path("/tmp") / f"oracle-xconf-sandbox-{today}"
        if not sandbox.is_absolute():
            sandbox = ROOT / sandbox
        ops = PB.make_sandbox(sandbox, real_ops)
        if a.mock_output_price is not None:
            set_mock_price(ops, a.mock_output_price)
        out_root = Path(a.out_root) if a.out_root else sandbox / C.XC_DIR
        roots = [out_root]
        mode = "plan-only (mock)" if a.plan_only else "mock"
    else:
        prob = paid.ops_env_problem(ROOT)
        if prob:
            print(f"refusing: {prob}", file=sys.stderr)
            return 4
        ops = paid.workspace_ops(ROOT)
        if paid.is_sandbox(ops):
            print(f"refusing: {ops} is a sandbox config; real runs use the workspace ops/", file=sys.stderr)
            return 4
        run_date = a.run_date or today
        if a.out_root:
            out_root = Path(a.out_root)
        elif a.plan_only:   # never read as an XC record
            out_root = ROOT / "runs" / run_date / f"{C.XC_DIR}-plan-{dt.datetime.now(NZ).strftime('%H%M%S')}"
        else:
            out_root = ROOT / "runs" / run_date / C.XC_DIR
        roots = C.xc_roots(ROOT) + ([out_root] if out_root not in C.xc_roots(ROOT) else [])
        mode = "plan-only" if a.plan_only else "real"
    if not out_root.is_absolute():
        out_root = ROOT / out_root
    if any(p.name == "exploratory" for p in [out_root, *out_root.parents]):
        print("refusing: an XC sample is never written under exploratory/", file=sys.stderr)
        return 4
    cfg = PB.load_cfg(ops)
    if a.mock and not cfg.get("sandbox"):
        print("refusing: --mock needs a sandbox budget config", file=sys.stderr)
        return 4
    rp, prior = C.xc_result(roots)
    if prior.get("xc_status") in C.FINAL_STATES:
        print(f"refusing: {C.XC_NAME} is recorded '{prior['xc_status']}' ({RB.rel(rp)}): final, never run or resumed",
              file=sys.stderr)
        return 4
    submitted = bool(prior.get("submitted"))
    if submitted and not a.plan_only and not a.resume:
        print(f"refusing: {C.XC_NAME} was submitted ({RB.rel(rp)}); use --resume to continue it", file=sys.stderr)
        return 4
    out = RB.absp(Path(rp).parent) if submitted else out_root / C.XC_NAME
    if not a.plan_only and not PB.take_lock(out, locks, log):
        return 4
    shared = RB.shared_submissions(B, ops, ledger=not a.mock)
    away = [h for h in shared if Path(h.get("batch_dir") or out).resolve() != out.resolve()]
    if away and not a.plan_only:
        print(f"refusing: {C.XC_NAME} has traces outside {out} in the shared ops state: {away}", file=sys.stderr)
        return 4
    commit = C.registration_commit()
    run = out / SUB.name / "run"
    result = dict(prior) if submitted else dict(
        batch=C.XC_NAME, task=C.XC_TASK, workspace=C.XC_WORKSPACE, model=C.XC_MODEL, mode=mode, out=RB.rel(out),
        ops_dir=str(ops), started=now_s(), submitted=False, label=C.l1(commit), registration_commit=commit,
        dd=C.XC_DD, deviation=C.XC_DEVIATION, template=X.X_VERSION, decode_rule=X.X_DECODE_RULE, steps=[],
        pins=dict(full=C.XC_IDS_SHA256, floor=C.XC_FLOOR_SHA256), p_f=C.P_F, m_f=round(C.M_F, 9))
    if submitted:
        result["resumed"] = int(prior.get("resumed", 0)) + 1
    rpath = out / ("plan_result.json" if a.plan_only else "batch_result.json")

    def save() -> None:
        PB.write_json(rpath, result)

    def final(status: str, why: str, code: int) -> int:
        result.update(xc_status=status, xc_reason=why, finished=now_s(), exit=code)
        if not result.get("submitted"):
            result["status"] = status
        save()
        write_mds(out, commit, int(result.get("n") or 0))
        log(f"[{C.XC_NAME}] {why if why.startswith(status) else status + ': ' + why} ({RB.rel(rpath)})")
        return code

    def pause(why: str, code: int) -> int:
        result.update(status=f"paused: {why}", exit=code)
        save()
        log(f"[{C.XC_NAME}] paused (exit {code}): {why}")
        return code

    def checks(n: int) -> tuple[str | None, list[str], dict]:
        """(a) date -> its outcome; (b), (c) -> refused; (d), (f), (g) -> paused. Returns (date, problems, ceiling)."""
        rec: dict = {}
        now_day = current_day(a)                                         # C1: read on every call
        dp = C.date_problem(now_day, bool(result.get("submitted"))) if (not a.mock or a.today) else None
        rec["a_date"] = dp or f"ok ({now_day} <= {C.XC_LAST_DAY})"
        hard = [p for p in (C.pin_problem(n), C.template_problem(x_roots)) if p]
        rec["b_c"] = hard or "ok"
        ceil = X.budget_ceiling(ops)
        soft = C.discovery_problem(x_roots, run) + C.in_flight_problem(ops, ceil, cfg)   # C5: cfg's workspaces
        if not ceil.get("ok"):                                           # C4 (ii): a failed ceiling only pauses
            soft.append(f"ops/budget_check.py ceiling failed: {ceil.get('error')}")
        if not a.mock and not a.plan_only:
            g = C.registration_problem()
            if g:
                soft.append(f"registration (check (g)): {g}")
            if result.get("submitted"):                                  # C6: same code as the first submission
                cp = C.code_change_problem(result)
                if cp:
                    soft.append(f"code pinned at the first submission (C6): {cp}")
        elif a.mock:
            rec["g"] = "skipped in mock"
        rec["d_f_g"] = soft or "ok"
        result.setdefault("checks", []).append(dict(t=now_s(), **rec))
        return dp, hard + [f"pause: {p}" for p in soft], ceil

    def submitted_priced() -> float:
        return round(sum(float(s.get("xc_priced_usd") or 0.0) for s in result.get("steps", []) if s.get("approved")), 6)

    def unsettled_priced() -> float:
        return round(sum(float(s.get("xc_priced_usd") or 0.0) for s in result.get("steps", [])
                         if s.get("approved") and not s.get("settled")), 6)

    # ---- size (only before the canary; never grows)
    rows = RB.ledger_rows(ops)
    if submitted:
        n = int(prior["n"])
    else:
        if not a.plan_only:   # C4 (i): date, hard and pause outcomes before any sizing can record a final outcome
            dp, probs, ceil0 = checks(C.K_FULL)   # C10: sizing reuses this ceiling result (no second call)
            if dp:
                return final(C.NOT_RUN_TIME, dp, 4)
            hard = [p for p in probs if not p.startswith("pause: ")]
            if hard:
                return pause("; ".join(hard), 4)
            if probs:
                return pause("; ".join(probs), 2)
        else:
            ceil0 = X.budget_ceiling(ops)
            if not ceil0.get("ok"):   # C10: a failed ceiling never sizes to 0
                return pause(f"ops/budget_check.py ceiling failed: {ceil0.get('error')}", 2)
        lim0 = C.money_limits(cfg, rows, ops, 0.0, 0.0, ceil0)
        n = C.initial_size(lim0["limit_usd"])
        result.update(n=n, sizing=dict(limits=lim0, rule="largest n <= 288 whose priced cost 6n x P_F fits; floor 110"))
        if n == 0:
            if a.plan_only:
                result.update(status="plan only: not run (cost)", exit=1)
                save()
                return 1
            return final(C.NOT_RUN_COST, f"priced cost of the floor ({C.priced_usd(6 * C.K_MIN)}) exceeds the money "
                         f"limit {lim0['limit_usd']} ({lim0})", 1)
    facade = C.XCFacade(n)
    PB.B = facade
    PB.RUNNER_EXTRA_ARGS = ["--template", X.X_VERSION] + (["--mock-x-answers", a.mock_x_answers] if a.mock else [])

    # ---- plan-only: the plan, the canary, the expected schedule and budget_check --dry-run of the full plan
    if a.plan_only:
        dp, probs, ceil = checks(n)
        o = C.full_orders(n)
        full = C.plan_row(cfg, o["main"] + o["ext1000"], "full", n)
        can = C.plan_row(cfg, C.canary(n), "canary", n)
        R = C.credit_left(cfg, rows, None)
        lim = C.money_limits(cfg, rows, ops, 0.0, 0.0, ceil)
        out.mkdir(parents=True, exist_ok=True)
        plan = paid.budget_plan(C.XC_TASK, C.XC_WORKSPACE, lim["limit_usd"], [full])
        ppath = out / "plan-full.json"
        PB.write_json(ppath, plan)
        rc, dry = PB.budget_check(ops, ppath.resolve(), dry=True)
        result.update(status="plan only", n=n, plan_rows=dict(full=full, canary=can), R=R, limits=lim,
                      canary_fits=dict(W=can["xc_w_usd"], R_minus_margin=R["R_minus_margin"],
                                       ok=can["xc_w_usd"] <= R["R_minus_margin"] + 1e-9
                                       and can["xc_priced_usd"] <= lim["limit_usd"] + 1e-9),
                      expected_schedule=C.expected_schedule(n), check_problems=probs, date=dp,
                      budget_check_dry_run=dict(exit=rc, ok=dry.get("ok"), estimate_usd=dry.get("estimate_usd"),
                                                limit_usd=dry.get("limit_usd"), gate_reasons=dry.get("gate_reasons"),
                                                ceiling=(dry.get("oracle_ceiling") or {}).get("left_usd"),
                                                bound_usd=(dry.get("oracle_ceiling") or {}).get("plan_bound_usd")))
        result["exit"] = rc if rc else (0 if result["canary_fits"]["ok"] else 1)
        save()
        log(f"[{C.XC_NAME}] plan only: n={n} pairs, {full['n']} requests, priced {full['xc_priced_usd']}, expected "
            f"{RB.est_usd(cfg, [full])}; canary {can['n']} ({can['stage_counts']}) W {can['xc_w_usd']} vs R-2 "
            f"{R['R_minus_margin']}; limit {lim['limit_usd']}; budget_check --dry-run exit {rc} ok={dry.get('ok')} "
            f"bound {result['budget_check_dry_run']['bound_usd']} <= ceiling {result['budget_check_dry_run']['ceiling']}; "
            f"checks: {probs or 'ok'}")
        return result["exit"]

    state = dict(last=0.0)
    mock_opts: list[str] = []

    def approve(row: dict, label: str, cap: float) -> tuple[str | None, int, dict]:
        """budget_check check of one step row -> (approval file, 0) or (None, budget_check exit)."""
        row = dict(row, run_id=paid.run_id_for(run), items_sha256=paid.sha256_bytes(PB.items_bytes(C.items(n))))
        plan = paid.budget_plan(C.XC_TASK, C.XC_WORKSPACE, cap, [row])
        ppath = out / f"plan-{label}.json"
        PB.write_json(ppath, plan)
        while time.time() - state["last"] < 1.05:   # approval files are named by the second
            time.sleep(0.2)
        rc, chk = PB.budget_check(ops, ppath.resolve(), dry=False)
        state["last"] = time.time()
        return (chk.get("approval_file") if rc == 0 else None), rc, chk

    # ---- the step loop: canary, then tranches
    while True:
        rows = RB.ledger_rows(ops)
        steps = result.setdefault("steps", [])
        canary_done = any(s.get("step") == "canary" and s.get("settled") for s in steps)
        label = "canary" if not canary_done else f"tranche-{sum(1 for s in steps if s.get('step') != 'canary') + 1}"
        if label in spend:
            mock_spend(ops, label, spend[label])
            rows = RB.ledger_rows(ops)
        done = F.done_keys(run) if run.exists() else set()
        if canary_done:
            M, E = C.remainder_lists(n, done)
            if not M and not E:
                break
        dp, probs, ceil = checks(n)
        if dp:
            return final(C.PARTIAL_TIME if result.get("submitted") else C.NOT_RUN_TIME, dp, 4)
        hard = [p for p in probs if not p.startswith("pause: ")]
        if hard:
            return pause("; ".join(hard), 4)
        if any("unfinished batch id" in p for p in probs):
            return pause("; ".join(probs) + " (scripts/batch_fetch.py, then RESUME=1)", 4)
        if probs:
            return pause("; ".join(probs), 2)
        if result.get("submitted") and run.exists():   # C2: the stop rule before any further step (also on resume)
            rr = C.run_rows(run)
            if rr:
                sr0 = C.stop_rule(cfg, rr)
                result.setdefault("stop_rule_checks", []).append(dict(t=now_s(), before=label, **sr0))
                if sr0["stop"]:
                    return final(C.PARTIAL_COST, f"stop rule before {label}: cumulative cost per answered request "
                                 f"{sr0['per_request_usd']} > P_F {C.P_F}", 1)
        R = C.credit_left(cfg, rows, run)
        lim = C.money_limits(cfg, rows, ops, submitted_priced(), unsettled_priced(), ceil)
        rmm = round(R["R_minus_margin"] - lim["other_workspaces_committed_usd"], 6)   # C5
        R["R_minus_margin_less_committed"] = rmm
        if not canary_done:
            keys = [k for k in C.canary(n) if k not in done]
            ok = C.w_usd(keys) <= rmm + 1e-9 and C.priced_usd(len(keys)) <= lim["limit_usd"] + 1e-9
            if not ok and not result.get("submitted"):
                return final(C.NOT_RUN_COST, f"canary W {C.w_usd(keys)} > R - 2 = {rmm} or priced "
                             f"{C.priced_usd(len(keys))} > limit {lim['limit_usd']}", 1)
            if not ok:
                return final(C.PARTIAL_COST, f"canary retry does not fit (W {C.w_usd(keys)}, R - 2 "
                             f"{rmm}, limit {lim['limit_usd']})", 1)
            a_main = sum(1 for k in keys if k in set(C.canary_parts(n)["main"]))
        else:
            s, keys, a_main = C.size_step(M, E, rmm, lim["limit_usd"])
            if s == 0:
                return final(C.PARTIAL_COST, f"{label} refused: no size fits (one request W "
                             f"{C.w_usd((M + E)[:1])} vs R - 2 = {rmm}; priced {C.P_F} vs limit "
                             f"{lim['limit_usd']})", 1)
        row = C.plan_row(cfg, keys, label, n)
        step = dict(step=label if label == "canary" else "tranche", label=label, t=now_s(), requests=len(keys),
                    main=a_main, ext1000=len(keys) - a_main, W=row["xc_w_usd"], R=R, limits=lim,
                    xc_priced_usd=row["xc_priced_usd"], out_tok_bound=row["out_tok_bound"], in_tok=row["in_tok"])
        appr, rc, chk = approve(row, label, lim["limit_usd"])
        step.update(budget_check=dict(exit=rc, approved=chk.get("approved"), approval_file=chk.get("approval_file"),
                                      estimate_usd=chk.get("estimate_usd"), limit_usd=chk.get("limit_usd"),
                                      gate_reasons=chk.get("gate_reasons"),
                                      bound_usd=(chk.get("oracle_ceiling") or {}).get("plan_bound_usd")))
        if appr is None:
            steps.append(step)
            if rc == 2:
                return pause(f"budget_check gate closed before {label}: {chk.get('gate_reasons')}", 2)
            if rc != 1:   # C4 (iii): only a cost refusal (exit 1) is final; bad input or anything else pauses
                return pause(f"budget_check exit {rc} before {label} (not a cost refusal): {chk.get('error') or chk}", 4)
            st = C.PARTIAL_COST if result.get("submitted") else C.NOT_RUN_COST
            return final(st, f"budget_check refused {label} (exit {rc}): {chk.get('ceiling_refused') or chk.get('limit_usd')}",
                         1)
        step["approved"] = True
        steps.append(step)
        kfile = out / SUB.name / f"keys-{label}.json"
        PB.write_json(kfile, [list(k) for k in keys])
        step["keys_file"] = RB.rel(kfile)
        if not result.get("submitted"):
            result["submitted"] = True
            result["first_started"] = now_s()
            result["code_head"] = C.head_commit()   # C6: later steps run on this code only
        save()   # before the first request of the step: no second submission
        write_mds(out, commit, n)
        before = len(done)
        res = PB.run_subrun(B, SUB, n, out, ops, appr, a.mock, run.exists(), log, mock_opts, only_keys=kfile)
        write_mds(out, commit, n)   # C8: the run folder now exists; supersede the runner's exploratory labels
        res["tranche"] = label
        step["result"] = {k: v for k, v in res.items() if k not in ("batch_state",)}
        step["settled"] = bool(res.get("settlement")) and not paid.unfinished_batches(run)
        result["subruns"] = [dict(res, name=SUB.name)]
        save()
        hardp = [p for p in res.get("problems", []) if p.startswith(PB.HARD_PROBLEMS)]
        if hardp:
            return final(C.VERIFY_FAILED, f"{C.VERIFY_FAILED} at {label}: {hardp}", 3)   # C3: final
        if res["exit"] == 5:
            return pause(f"{label}: approval refused by the runner ({res.get('problems')})", 5)
        if res["exit"] not in (0, 2) or not step["settled"]:
            return pause(f"{label}: runner exit {res['exit']}, settled {step['settled']} ({res.get('problems')}); "
                         "RESUME=1", 6)
        sr = C.stop_rule(cfg, C.run_rows(run))
        step["stop_rule"] = sr
        save()
        log(f"[{C.XC_NAME}] {label}: {len(keys)} requests ({a_main} main) W {row['xc_w_usd']} R-2 "
            f"{R['R_minus_margin']} priced {row['xc_priced_usd']}; cumulative cost per answered request "
            f"{sr['per_request_usd']} vs P_F {C.P_F}")
        if sr["stop"]:
            return final(C.PARTIAL_COST, f"stop rule after {label}: cumulative cost per answered request "
                         f"{sr['per_request_usd']} > P_F {C.P_F}", 1)
        if a.mock_pause_after == label:
            return pause(f"mock pause after {label} (--mock-pause-after)", 2)
        if len(F.done_keys(run)) <= before:
            return pause(f"{label} answered no new request; RESUME=1 later", 6)
    # ---- every key answered
    sr = C.stop_rule(cfg, C.run_rows(run))   # C9: also when a resume finds every key answered after an exit 6
    result.setdefault("stop_rule_checks", []).append(dict(t=now_s(), before="completion", **sr))
    if sr["stop"]:
        return final(C.PARTIAL_COST, f"stop rule at completion: {sr['per_request_usd']} > P_F {C.P_F}", 1)
    man = run / "run_manifest.json"
    m = json.loads(man.read_text(encoding="utf-8")) if man.exists() else {}
    v = PB.verify_subrun(run, ops, B)
    result["subruns"] = [dict((result.get("subruns") or [{}])[-1], name=SUB.name, exit=0 if v["verify_ok"] else 3,
                              verify_ok=v["verify_ok"], problems=v["problems"], status=m.get("status"))]
    result["subruns"][0].pop("tranche", None)
    if not v["verify_ok"] or m.get("status") != "completed":
        return final(C.VERIFY_FAILED, f"{C.VERIFY_FAILED} after the last tranche: {v['problems']}", 3)   # C3
    led = RB.ledger_rows(ops)
    result.update(ledger_spent_task=RB.spent(led, C.XC_WORKSPACE, C.XC_TASK), status="submitted and verified")
    return final(C.COMPLETE, f"every key of {n} pairs answered and verified in {len(result['steps'])} steps", 0)


if __name__ == "__main__":
    sys.exit(main())
