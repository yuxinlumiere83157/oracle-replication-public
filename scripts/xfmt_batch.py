"""One command per exploratory X-FORMAT batch (DD-122, DD-127, DD-128, DD-134..DD-136; docs/deviations.md D29).

Exploratory (X-FORMAT, template cls-x1, decode rule x1; written after the cls-v2 pilot gates failed): outside the
registered analysis. Sonnet 5.5 and Fable 5.2 remain not measured (D24).

  .venv/bin/python -I scripts/xfmt_batch.py <X batch> --plan-only            # plan + budget_check --dry-run only
  .venv/bin/python -I scripts/xfmt_batch.py <X batch> --mock --sandbox <dir> [--empty-ledger] [--mock-x-answers mixed]
  .venv/bin/python -I scripts/xfmt_batch.py <X batch> [--run-date D]          # real run
  .venv/bin/python -I scripts/xfmt_batch.py <X batch> --resume               # continue a submitted X batch
  .venv/bin/python -I scripts/xfmt_batch.py <X batch> --record-not-run "<reason>"   # final "not run (<reason>)"
  (make batch-xfmt-<...> [MOCK=1] [PLAN_ONLY=1] [RESUME=1] [NOT_RUN='<reason>'])

X batches (oracle_cls/xfmt.py X_BATCHES): xfmt-pilot-sonnet, xfmt-pilot-fable (X1), xfmt-main-sonnet,
xfmt-main-fable (X2), xfmt-ext-sonnet (DD-128), xfmt-main2-fable and xfmt-ext2-sonnet (X3, DD-134). The registered single-batch runner scripts/paid_batch.py runs them
unchanged: this script hands it oracle_cls.xfmt.XFacade as its batch module (the X registry, the cls-x1 planner, the X
money limit, the X roots runs/<date>/exploratory, the X order and the X pre-start checks) and `--template cls-x1` for
the runner (paid_batch.RUNNER_EXTRA_ARGS). Every step of the registered path stays: plan -> budget_check --dry-run ->
per sub-run budget_check check -> canary tranche (X2, extension) -> settle -> compare -> remainder -> verify.

Before the registered path (real runs; plan-only and mock as noted):
  date     X1 may be submitted until 2026-12-08 NZ, X2 and the extension until 2026-12-09 NZ; nothing of these
           after 2026-12-09 (owner 2026-12-02 13:49; DD-122). X3 (xfmt-main2-fable, xfmt-ext2-sonnet) until
           2026-12-14 NZ (owner 2026-12-03 16:51 item 2; DD-134); each batch is checked against its own last day. A real call after the day records "not run (time)" (final) for a
           batch never submitted; approve() refuses any approval after the day (a submitted batch with a canary only
           is then recorded "canary-only (time)").
  gate     an X2 batch whose own X1 did not pass its X-gate (or was not run) records "not run (X-gate not passed)";
           the extension records "not run (...)" when X2 Sonnet did not settle with its X-gate passed, or (path B) when
           X2 Fable ran (DD-128); an X3 batch records "not run (...)" when its prerequisite (xfmt-main-fable for
           xfmt-main2-fable, xfmt-ext-sonnet for xfmt-ext2-sonnet) is recorded not run or canary-only (X3-CHECK C7).
           Also in mock mode (inside the sandbox).
  first    registered work first (X-REV C4), real runs only: no registered oracle batch submitted and unfinished;
           fresh-opus, rq2-anon-rest and the 31 U1 batches settled or recorded not run; no unsettled registered
           approval in `ops/budget_check.py ceiling`; the other workspace's ranks 3-4 submitted and settled in the workspace ledger.
  build    real runs only: the last commit that changed an X module is an ancestor of main and the X path modules are
           clean (X-MEMO B0).
After the registered path: EXPLORATORY.md in the batch folder, every sub-run folder and run folder; a batch that was
not submitted because of money (allocated size below the floor, over the limit, worst case over the money left)
records "not run (cost)" (final); a submitted batch that stopped after its canary tranche (canary over its bound,
remainder over the money left, or the date) records "canary-only (cost)" / "canary-only (time)" (final: never
resumed). `--k` and `--floor` are refused (the size is the planner's, whole pairs per repository down to the floor).
Exit codes: as scripts/paid_batch.py; a recorded "not run" / "canary-only" exits 1 (cost), 2 (gate) or 4 (time).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import paid_batch as PB  # noqa: E402

from oracle_cls import batches as RB  # noqa: E402
from oracle_cls import paid  # noqa: E402
from oracle_cls import xfmt as X  # noqa: E402

NZ = PB.NZ


def now_s() -> str:
    return dt.datetime.now(NZ).isoformat(timespec="seconds")


def batch_dir_of(name: str, out_root: Path, roots: list[Path]) -> Path:
    """The X batch's folder: where it was submitted (any X root), else <out_root>/<name>."""
    d = RB.submitted(name, roots)
    return RB.absp(Path(d["_result_path"]).parent) if d else out_root / name


def md_flags(name: str) -> tuple[bool, bool]:
    """(EXT_SENTENCE, X3_SENTENCE) for a batch's EXPLORATORY.md: the ext sentence for every batch on the ext1000 items
    (X3-CHECK C7: by stage, not by name), the X3 sentence for the two X3 batches."""
    b = X.X_BATCHES[name]
    return "ext1000" in b.stages, X.is_x3(b)


def write_md(bdir: Path, name: str) -> None:
    ext, x3 = md_flags(name)
    X.write_exploratory_md(bdir, ext, x3)
    for sub in X.X_BATCHES[name].subruns:
        sd = bdir / sub.name
        if sd.exists():
            X.write_exploratory_md(sd, ext, x3)
            if (sd / "run").exists():
                X.write_exploratory_md(sd / "run", ext, x3)


def cost_reason(d: dict, status: str) -> str:
    """X-FORMAT-CHECK N1: name the DD-127 ceiling when the worst-case bound is over the money left (the numbers are in
    the record); otherwise keep the runner's status."""
    w = d.get("worst_case_bound") or {}
    if w.get("ok") is False and w.get("bound_usd") is not None:
        return (f"DD-127 ceiling: bound {w['bound_usd']} > left_usd {w.get('money_left_usd')} "
                "(the step cannot shrink below its floor; final, never resumed)")
    return status or "allocation below the floor"


def record_final(bdir: Path, name: str, x_status: str, why: str, exit_code: int, mode: str, extra: dict | None = None):
    """Write (or complete) the batch's batch_result.json with a final X status. A submitted batch keeps its record and
    gains x_status / finished; an unsubmitted one gets a record with submitted false."""
    p = bdir / "batch_result.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    b = X.X_BATCHES[name]
    if not d:
        d = dict(batch=name, task=b.task, workspace=b.workspace, model=b.model, mode=mode, out=RB.rel(bdir),
                 submitted=False, started=now_s())
    d.update(x_status=x_status, x_reason=why, finished=d.get("finished") or now_s(), exit=d.get("exit", exit_code)
             if d.get("submitted") else exit_code, label=X.FIXED_SENTENCE, template=X.X_VERSION, **(extra or {}))
    if not d.get("submitted"):
        d["status"] = x_status
    PB.write_json(p, d)
    write_md(bdir, name)
    print(f"[{name}] {why if why.startswith(x_status) else x_status + ': ' + why} ({RB.rel(p)})", flush=True)
    return d


def definitive_not_run(b, roots: list[Path], reg_roots: list[Path], path_b: bool | None) -> str | None:
    """A reason the X batch can never run (recorded final), or None. Ordering waits (not yet resolved) are not here."""
    if b.name in X.X_MAIN_OF.values():
        p = X.x_state(X.X_PILOT_OF[b.model], roots)
        if str(p["state"] or "").startswith("not run"):
            return f"not run (X1 not run): its X1 {X.X_PILOT_OF[b.model]} is recorded '{p['state']}'"
        if p["state"] == "settled":
            ok, why = X.batch_gate(p)
            if not ok:
                return f"not run (X-gate not passed): {X.X_PILOT_OF[b.model]}: {why}"
    if X.is_x3(b):  # X3-CHECK C7: a prerequisite recorded not run or canary-only means not run, recorded
        pre = X.X3_PREREQ[b.name]
        p = str(X.x_state(pre, roots)["state"] or "")
        if p.startswith(("not run", "canary-only")):
            return f"not run (prerequisite not complete): {pre} is recorded '{p}' (DD-134)"
    if b.name == X.X_EXT:
        s = X.x_state("xfmt-main-sonnet", roots)
        st = str(s["state"] or "")
        if st.startswith(("not run", "canary-only")):
            return f"not run (X2 Sonnet not complete): xfmt-main-sonnet is recorded '{st}' (DD-128)"
        if s["state"] == "settled":
            ok, why = X.batch_gate(s)
            if not ok:
                return f"not run (X-gate not passed): xfmt-main-sonnet: {why} (DD-128)"
        if X._x2_impossible(SONNET_, roots):
            return "not run (X2 Sonnet not run): its X1 did not pass or was not run (DD-128)"
        f = X.x_state("xfmt-main-fable", roots)
        if X.path_of(reg_roots, path_b) and f["state"] == "settled":
            return "not run (path B): U1 was not run and X2 Fable ran (DD-128: the extension only if X2 Fable is not run)"
    return None


SONNET_ = X.SONNET


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("batch", choices=sorted(X.X_BATCHES))
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--sandbox", default=None)
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--out-root", default=None)
    ap.add_argument("--run-date", default=None)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--measured", action="append", default=[])
    ap.add_argument("--empty-ledger", action="store_true", help="mock only: a NEW sandbox starts with an empty ledger")
    ap.add_argument("--mock-x-answers", default="clean", choices=["clean", "mixed"])
    ap.add_argument("--mock-errors", type=float, default=0.0, help=argparse.SUPPRESS)
    ap.add_argument("--today", default=None, help=argparse.SUPPRESS)  # tests only, with --mock (date logic)
    ap.add_argument("--mock-path", default="a", choices=["a", "b"], help="mock only: DD-126 path of the sandbox "
                    "(a: U1 ran, as in the workspace; b: U1 not run)")
    ap.add_argument("--record-not-run", default=None, metavar="REASON")
    ap.add_argument("--k", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--floor", action="append", default=[], help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    b = X.X_BATCHES[a.batch]
    if a.k is not None or a.floor:
        print("refusing: --k / --floor are not used for an X batch (allocate() sizes it in whole pairs per repository "
              "down to its floor; below it: not run (cost))", file=sys.stderr)
        return 4
    if (a.empty_ledger or a.mock_errors or a.today or a.mock_path != "a") and not a.mock:
        print("refusing: --empty-ledger / --mock-errors / --today / --mock-path need --mock", file=sys.stderr)
        return 4
    path_b = (a.mock_path == "b") if a.mock else None  # real runs read the path from the registered U1 record
    today = a.today or str(dt.datetime.now(NZ).date())
    real_ops = paid.repo_workspace_ops(ROOT)
    if real_ops is None:
        print("workspace ops/ with budget.yaml not found", file=sys.stderr)
        return 4
    sandbox = None
    if a.mock:
        sandbox = Path(a.sandbox) if a.sandbox else Path("/tmp") / f"oracle-xfmt-sandbox-{today}"
        if not sandbox.is_absolute():
            sandbox = ROOT / sandbox
        fresh = not (sandbox / "ops" / "budget.yaml").exists()
        PB.make_sandbox(sandbox, real_ops)
        if fresh and a.empty_ledger:  # the empty_ledger_sandbox pattern (a5cb929): no real spend in the mock
            (sandbox / "ops" / "ledger" / "batches.jsonl").write_text("", encoding="utf-8")
        out_root = Path(a.out_root) if a.out_root else sandbox / "exploratory"
        roots = [out_root]
        reg_roots = [sandbox / "paid"]
        ops = sandbox / "ops"
        mode = "mock"
    else:
        run_date = a.run_date or today
        if a.out_root:
            out_root = Path(a.out_root)
        elif a.plan_only:  # outside runs/*/exploratory: a plan is never read as an X record
            out_root = ROOT / "runs" / run_date / f"exploratory-plan-{dt.datetime.now(NZ).strftime('%H%M%S')}"
        else:
            out_root = ROOT / "runs" / run_date / "exploratory"
        roots = X.x_roots(ROOT) + ([out_root] if out_root not in X.x_roots(ROOT) else [])
        reg_roots = RB.workspace_roots(ROOT)
        ops = paid.workspace_ops(ROOT)
        mode = "plan-only" if a.plan_only else "real"
    if not out_root.is_absolute():
        out_root = ROOT / out_root
    bdir = batch_dir_of(b.name, out_root, roots)
    st = X.x_state(b.name, roots)
    if str(st["state"] or "").startswith(("not run", "canary-only")):
        print(f"refusing: {b.name} is already recorded '{st['state']}' ({st['path']}): final, never run or resumed",
              file=sys.stderr)
        return 4
    if a.record_not_run is not None:
        if a.plan_only:
            print("refusing: --record-not-run with --plan-only", file=sys.stderr)
            return 4
        if st["state"] in ("settled", "open"):
            print(f"refusing: {b.name} was submitted ({st['path']}); a submitted batch is not recorded not run",
                  file=sys.stderr)
            return 4
        if not a.record_not_run.strip():
            print("refusing: --record-not-run needs a reason", file=sys.stderr)
            return 4
        record_final(bdir, b.name, f"not run ({a.record_not_run.strip()})", "recorded by the orchestrator", 1, mode)
        return 0
    if not a.plan_only:
        submitted_before = st["state"] in ("settled", "open")
        if not a.mock or a.today:
            dp = X.x_date_problem(b, today)
            if dp and not submitted_before:
                record_final(bdir, b.name, "not run (time)", dp, 4, mode)
                return 4
        why = definitive_not_run(b, roots, reg_roots, path_b)
        if why and not submitted_before:
            record_final(bdir, b.name, why.split(":", 1)[0], why, 2, mode)
            return 2
    # ---- the registered runner, with the X facade as its batch module
    fac = X.XFacade(mock=a.mock, reg_roots=reg_roots, path_b=path_b)
    fac.ops = ops
    if a.mock and a.today:
        fac.u1_date_problem = lambda bb, _t: X.x_date_problem(bb, a.today)  # noqa: E731
    PB.B = fac
    PB.RUNNER_EXTRA_ARGS = ["--template", X.X_VERSION] + (["--mock-x-answers", a.mock_x_answers] if a.mock else [])
    pargs = [b.name, "--out-root", str(out_root)]
    if a.mock:
        pargs += ["--mock", "--sandbox", str(sandbox)]
        if a.mock_errors:
            pargs += ["--mock-errors", str(a.mock_errors)]
    if a.plan_only:
        pargs += ["--plan-only"]
    if a.run_date and not a.mock:
        pargs += ["--run-date", a.run_date]
    if a.resume:
        pargs += ["--resume"]
    for m in a.measured:
        pargs += ["--measured", m]
    rc = PB.main(pargs)
    if a.plan_only:
        pdir = out_root / b.name
        if pdir.exists():
            X.write_exploratory_md(pdir, *md_flags(b.name))
        return rc
    # ---- post-processing (final X records)
    bdir = batch_dir_of(b.name, out_root, roots)
    if not (bdir / "batch_result.json").exists():
        return rc
    d = json.loads((bdir / "batch_result.json").read_text(encoding="utf-8"))
    write_md(bdir, b.name)
    status = str(d.get("status") or "")
    canary = any(s.get("tranche") == "canary" or s.get("canary") for s in d.get("subruns") or [])
    if d.get("submitted"):
        done_all = d.get("finished") and d.get("exit") == 0
        if not done_all and canary and rc == 1:
            record_final(bdir, b.name, "canary-only (cost)", status, 1, mode)
        elif not done_all and "not run (time)" in status:
            record_final(bdir, b.name, "canary-only (time)" if canary else "partial (time)", status, 4, mode)
    else:
        if rc == 1:
            record_final(bdir, b.name, "not run (cost)", cost_reason(d, status), 1, mode)
        elif "not run (time)" in status:
            record_final(bdir, b.name, "not run (time)", status, 4, mode)
    return rc


if __name__ == "__main__":
    sys.exit(main())
