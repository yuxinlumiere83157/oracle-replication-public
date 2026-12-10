"""`make ready-check` (READY-ORACLE): is every paid batch ready to go as one command, and are the gates open?

1. Gate status from the workspace ops/budget.yaml (read only): today (NZ) vs paid_api_not_before, each
   owner_prerequisite, prices_verified (+ the Haiku price flag), ledger spend per workspace.
2. Per batch, real configuration, plan only: `scripts/paid_batch.py <batch> --plan-only` -> allocation, expected /
   worst USD, `budget_check check --dry-run` exit and gate reasons. Never the real submit path, never an approval.
3. Per batch, end to end offline: `scripts/paid_batch.py <batch> --mock` in a fresh sandbox (a copy of the budget
   config with the gates opened in the copy only): budget_check check -> approval (sandbox) -> run_classification on
   mockllm with the batch's model settings -> simulated batch ids recorded in the sandbox ledger -> verified.
   Batches run in submission order at their allocated sizes, so later batches are sized from the earlier (mock)
   pilot measurements, exactly as the real sequence would be (about 5 minutes for all ten). The sandbox ledger is the
   workspace ledger WITHOUT the rows of the tasks this sequence replays (RQ2-READY-FIX: they were counted twice, once
   as real spend and once as the mock re-run; `sandbox_ledger_left_out` in ready_check.json).
4. Whether the generated tables of docs/paid_batches.md are current.
Writes runs/<date>/ready-check-<time>/: ready_check.{json,md}, logs, the plan-only files and, per mock batch, its
batch_result.json, run_manifest.json and batch_ids.jsonl (evidence). The mock run directories themselves (.eval logs,
~250 MB for a full check) stay in a temporary sandbox outside the repository (--sandbox-dir; they are pipeline checks,
not research outputs). Exit 0 iff every mock batch ended with exit 0 and every plan-only call returned (the gate
status is reported, not part of the exit code).
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import batches as B  # noqa: E402
from oracle_cls import paid  # noqa: E402

NZ = ZoneInfo("Pacific/Auckland")
# PAID-FORMAT (DD-103): the cls-v2 pilots open the sequence; the superseded cls-v1 pilots are never planned or sent
# again (already submitted) and are listed in ready_check.json as superseded, with no plan-only or mock call
SUPERSEDED = [n for n, b in B.BATCHES.items() if b.superseded_by]
# PAID-PERMODEL (D24): batches of a model recorded as not measured (expand-fable) are never planned or sent; listed
# in ready_check.json under not_measured (name and reason), with no plan-only and no mock call
NOT_MEASURED = [n for n, b in B.BATCHES.items() if B.not_measured(b)]
# SONNET-NM-ORACLE (2026-12-02, D24 / DD-114): expand-sonnet and fresh-sonnet left RUN_ORDER for not_measured
RUN_ORDER = ["pilot2-haiku", "pilot2-opus", "pilot2-fable", "pilot2-sonnet", "expand-haiku",
             "expand-opus", "expand-effort", "rq2-anon", "rq2-anon-rest", "noncl-comparator", "fresh-haiku", "fresh-opus",
             B.U1_FIRST]
# U1-BUILD (DD-126, D28): sub-run 1 of U1 is planned and mocked here like every batch; sub-runs 2-31 are planned and
# mocked as one set by scripts/u1_set.py (`make u1-check`, `make u1-mock`: after sub-run 1, back to back), not one by
# one here (30 more mock sub-runs of about 4,200 requests each)
U1_REST = [n for n in B.U1_NAMES if n != B.U1_FIRST]
# B2-BUILD (D27): the mock sequence runs rq2-anon at the registered first-part size, so rq2-anon-rest (which requires
# rq2-anon final at k = 101) follows it as on the real path; other batches run at their allocated mock sizes
MOCK_ARGS = {"rq2-anon": ["--k", str(B.RQ2_FIRST_K)]}


def prepare_sandbox(sandbox: Path, real_ops: Path, names: list[str]) -> dict:
    """RQ2-READY-FIX (2026-12-02): create the mock sandbox before the first mock batch, with the ledger rows of the
    tasks whose batches this sequence replays left out (paid_batch.make_sandbox leave_out_tasks). The mock sequence
    re-runs those batches from their start; a copied ledger also holding their real spend counted it twice, so the
    money left in the sandbox shrank by the real spend of batches it was re-running. That broke the fixed-size
    rq2-anon mock (k = RQ2_FIRST_K, D27): its bound ($14.83) exceeded the double-counted money left ($11.47), exit 1,
    and rq2-anon-rest then exited 4 (no final first part). Rows of other tasks (and other workspaces) are copied as
    before. Returns <sandbox>/ops/ledger/left_out.json ({} when an existing sandbox was kept as it is)."""
    spec = importlib.util.spec_from_file_location("paid_batch_ready", ROOT / "scripts" / "paid_batch.py")
    pb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pb)
    existed = (sandbox / "ops" / "budget.yaml").exists()
    ops = pb.make_sandbox(sandbox, real_ops, leave_out_tasks=tuple(sorted({B.BATCHES[n].task for n in names})))
    lo = ops / "ledger" / "left_out.json"
    return {} if existed or not lo.exists() else json.loads(lo.read_text(encoding="utf-8"))


def sh(args: list[str], log: Path) -> tuple[int, float]:
    t = time.time()
    with open(log, "w", encoding="utf-8") as fh:
        r = subprocess.run([sys.executable, "-I", *args], stdout=fh, stderr=subprocess.STDOUT, cwd=ROOT)
    return r.returncode, round(time.time() - t, 1)


def plan_entry(d: dict, rc: int, secs: float) -> dict:
    """One plan-only entry of ready_check.json. PAID-H2 (DD-096, memo B4): `est_bound` is the planner's enforced
    worst figure (every request at the pilot quantile bound for a measured row, at max_tokens for an unmeasured one),
    carried next to `est_expected` and `est_worst` (every request at max_tokens) so `owner_1120.py verify` can print
    expected / worst = est_bound per step."""
    return dict(exit=rc, seconds=secs, status=d.get("status"), k=d.get("k"), est_expected=d.get("est_expected"),
                est_worst=d.get("est_worst"), est_bound=d.get("est_bound"), reason=d.get("reason"),
                dry_run=d.get("budget_check_dry_run"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--batches", default=",".join(RUN_ORDER))
    ap.add_argument("--sandbox-dir", default=None, help="where the mock sandbox goes (default: a new temp dir)")
    a = ap.parse_args()
    assert set(RUN_ORDER) | set(SUPERSEDED) | set(NOT_MEASURED) | set(U1_REST) == set(B.BATCHES) and \
        not set(RUN_ORDER) & (set(SUPERSEDED) | set(NOT_MEASURED)) and not set(SUPERSEDED) & set(NOT_MEASURED), \
        "RUN_ORDER must list every batch that is neither superseded nor not measured"
    now = dt.datetime.now(NZ)
    out = Path(a.out) if a.out else ROOT / "runs" / str(now.date()) / f"ready-check-{now:%H%M%S}"
    out = out if out.is_absolute() else ROOT / out
    out.mkdir(parents=True, exist_ok=False)
    ops = paid.repo_workspace_ops(ROOT)  # the real config, never from the environment (XR-ORACLE F2)
    cfg = yaml.safe_load((ops / "budget.yaml").read_text(encoding="utf-8"))
    rows = B.ledger_rows(ops)
    gates = dict(date_nz=str(now.date()), paid_api_not_before=cfg["paid_api_not_before"],
                 date_ok=now.date() >= dt.date.fromisoformat(cfg["paid_api_not_before"]),
                 owner_prerequisites=cfg["owner_prerequisites"], prices_verified=bool(cfg.get("prices_verified")),
                 ledger_spent={w: B.spent(rows, w) for w in cfg["workspaces"]},
                 haiku_price_flag=cfg["models"]["claude-haiku-5-5"]["input"] < 0.25 * cfg["models"]["claude-sonnet-5-5"]["input"])
    closed = ([] if gates["date_ok"] else [f"date: paid API not before {cfg['paid_api_not_before']}"]) + \
        [f"owner prerequisite not confirmed: {k}" for k, v in cfg["owner_prerequisites"].items() if not v] + \
        ([] if gates["prices_verified"] else ["prices_verified is false"])
    gates["closed"] = closed
    names = [n for n in RUN_ORDER if n in a.batches.split(",")]
    plans, mocks = {}, {}
    for n in names:
        rc, secs = sh(["scripts/paid_batch.py", n, "--plan-only", "--out-root", str(out / "plan")], out / f"plan-{n}.log")
        pr = out / "plan" / n / "plan_result.json"
        d = json.loads(pr.read_text()) if pr.exists() else {}
        plans[n] = plan_entry(d, rc, secs)
    sandbox = Path(a.sandbox_dir) if a.sandbox_dir else Path(tempfile.mkdtemp(prefix="oracle-ready-check-"))
    left_out = prepare_sandbox(sandbox, ops, names) if names else {}
    for n in names:
        args = ["scripts/paid_batch.py", n, "--mock", "--sandbox", str(sandbox)] + MOCK_ARGS.get(n, [])
        rc, secs = sh(args, out / f"mock-{n}.log")
        br = sandbox / "paid" / n / "batch_result.json"
        d = json.loads(br.read_text()) if br.exists() else {}
        ev = out / "mock" / n
        ev.mkdir(parents=True, exist_ok=True)
        # (ORACLE-NONCL-PREP: the comparator's documented-version reads and C3 version record, when the batch has them)
        for f in [br, br.with_name("plan.json"), br.with_name("allocation.json"), *sorted(br.parent.glob("plan-*.json")),
                  br.with_name("version_reads.jsonl"), br.with_name("version_record.json")]:
            if f.exists():
                shutil.copy2(f, ev / f.name)
        for s in d.get("subruns", []):
            for f in ("run_manifest.json", "batch_ids.jsonl", "batch_events.jsonl", "settlements.jsonl", "summary.txt",
                      "decode_gate.json"):
                src = B.absp(s["out"]) / f
                if src.exists():
                    (ev / s["name"]).mkdir(exist_ok=True)
                    shutil.copy2(src, ev / s["name"] / f)
        mocks[n] = dict(exit=rc, seconds=secs, status=d.get("status"), k=d.get("k"),
                        requests=sum(s.get("requests", 0) for s in d.get("subruns", [])),
                        batch_ids=[i for s in d.get("subruns", []) for i in s.get("batch_ids", [])],
                        sub_exits={s["name"]: s["exit"] for s in d.get("subruns", [])},
                        verify_ok=all(s.get("verify_ok") for s in d.get("subruns", [])) if d.get("subruns") else False,
                        approval=(d.get("budget_check") or {}).get("approval_file"),
                        approvals=len(d.get("approvals", [])),
                        settled_usd=round(sum(float(x) for s in d.get("subruns", [])
                                              for x in [(s.get("settlement") or {}).get("actual_usd") or 0.0]), 6),
                        worst_case_bound_ok=(d.get("worst_case_bound") or {}).get("ok"))
    rc_doc, _ = sh(["scripts/paid_batches_doc.py", "--check"], out / "doc-check.log")
    # LAYER2-RUN-PREP: the layer-2 runner (its own path, not an Inspect batch): plan only on the real config and the
    # prepared sample, then the whole run on the mock provider in the sandbox, then its report
    l2 = {}
    rc, secs = sh(["scripts/layer2_run.py", "plan", "--plan-out", str(out / "plan" / "layer2-gpt4omini")],
                  out / "plan-layer2.log")
    l2["plan_exit"] = rc
    rc, secs = sh(["scripts/layer2_run.py", "advance", "--mock", "--sandbox", str(sandbox / "layer2"), "--wait"],
                  out / "mock-layer2.log")
    rc2, _ = sh(["scripts/layer2_run.py", "report", "--mock", "--sandbox", str(sandbox / "layer2")],
                out / "mock-layer2-report.log")
    l2.update(mock_exit=rc, report_exit=rc2, seconds=secs)
    for f in ("state.json", "report.md", "settlements.jsonl", "batch_ids.jsonl"):
        src = sandbox / "layer2" / "run" / f
        if src.exists():
            (out / "mock" / "layer2-gpt4omini").mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, out / "mock" / "layer2-gpt4omini" / f)
    ok = all(m["exit"] == 0 for m in mocks.values()) and all(p["exit"] in (0, 1, 2) for p in plans.values()) and \
        l2["plan_exit"] == 0 and l2["mock_exit"] == 0 and l2["report_exit"] == 0
    for f in ("budget.yaml",):
        shutil.copy2(sandbox / "ops" / f, out / "mock" / f"sandbox_{f}")
    shutil.copy2(sandbox / "ops" / "ledger" / "batches.jsonl", out / "mock" / "sandbox_ledger.jsonl")
    rep = dict(generated=now.isoformat(timespec="seconds"), sandbox=str(sandbox), gates=gates,
               sandbox_ledger_left_out=left_out, plan_only=plans, mock=mocks, layer2=l2,
               superseded={n: B.BATCHES[n].superseded_by for n in SUPERSEDED},
               not_measured={n: B.not_measured(B.BATCHES[n]) for n in NOT_MEASURED},
               doc_current=rc_doc == 0, pipeline_ok=ok)
    (out / "ready_check.json").write_text(json.dumps(rep, indent=1, default=str) + "\n")
    L = [f"# ready-check {now:%Y-%m-%d %H:%M} NZ (mock batches at their allocated sizes)", "",
         f"GATE: {'OPEN' if not closed else 'CLOSED'}" + ("" if not closed else " — " + "; ".join(closed)),
         f"- date {gates['date_nz']} (paid API not before {gates['paid_api_not_before']}): {'ok' if gates['date_ok'] else 'not yet'}",
         "- owner_prerequisites: " + ", ".join(f"{k}={v}" for k, v in gates["owner_prerequisites"].items()),
         f"- prices_verified: {gates['prices_verified']}" + ("; Haiku 5.5 price looks too low (flag, verify)" if gates["haiku_price_flag"] else ""),
         f"- ledger spent: {gates['ledger_spent']}", "",
         f"PIPELINE: {'verified on mocks' if ok else 'NOT verified'} ({sum(m['exit'] == 0 for m in mocks.values())}/{len(mocks)} batches exit 0); "
         f"docs/paid_batches.md generated block {'current' if rc_doc == 0 else 'STALE (make paid-batches-doc)'}", "",
         "| batch | plan-only exit | k (real plan) | USD expected / at max_tokens / bound | dry-run (ok, gates) | mock exit | mock k | mock requests | batch ids | approvals | settled Δ USD | verified | s |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n in names:
        p, m = plans[n], mocks[n]
        dr = p["dry_run"] or {}
        drs = f"ok={dr.get('ok')}, {len(dr.get('gate_reasons') or [])} closed" if dr else (p["reason"] or p["status"] or "")
        L.append(f"| {n} | {p['exit']} | {p['k']} | {p['est_expected']} / {p['est_worst']} / {p['est_bound']} | {drs} | {m['exit']} | {m['k']} | "
                 f"{m['requests']} | {len(m['batch_ids'])} | {m['approvals']} | {m['settled_usd']} | {m['verify_ok']} | "
                 f"{m['seconds']} |")
    L += ["", "Superseded (never planned or sent again; template cls-v2, D23): "
          + ", ".join(f"{n} -> {B.BATCHES[n].superseded_by}" for n in SUPERSEDED)]
    L += ["", "Not run, not measured (never planned or sent; D24): "
          + (", ".join(NOT_MEASURED) if NOT_MEASURED else "none")]
    L += ["", "Mock sandbox ledger: real rows of the replayed tasks left out (RQ2-READY-FIX; no double count): "
          + (", ".join(f"{t} {v['rows']} rows ${v['usd']}" for t, v in sorted((left_out.get("left_out") or {}).items()))
             or "none") + (f"; {left_out['rows_copied']} rows copied" if left_out else "; existing sandbox kept")]
    L += ["", f"layer2-gpt4omini (scripts/layer2_run.py): plan-only exit {l2['plan_exit']}, mock end to end exit "
          f"{l2['mock_exit']}, report exit {l2['report_exit']} ({l2['seconds']} s)"]
    L += ["", f"Report: {B.rel(out)}/ready_check.json; logs plan-*.log, mock-*.log; per-batch mock evidence in "
          f"mock/<batch>/ (batch_result, run_manifest, batch_ids; sandbox budget.yaml and ledger); mock runs: {sandbox}"]
    (out / "ready_check.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
