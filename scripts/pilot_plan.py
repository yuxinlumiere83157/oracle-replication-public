"""B-LADDER pilot plan (PLAN P10 step 2; protocol §5.2, §6): budget-plan JSON + budget_check dry run + exact commands.

No model is constructed or called. For each pilot model this asks `scripts/run_classification.py --dry-run` for the
exact command of the real run and its budget-plan item, assembles the plan in the format of ops/budget_check.py,
and runs `ops/budget_check.py check --dry-run` (workspace ops/, via P15_OPS) on
  plan.json            expected case: thinking tiers bill ASSUMED_THINKING_OUTPUT (2,000) output tokens per request
  plan_worstcase.json  every request bills its full max_tokens (8,192 for Opus 5.5 / Fable 5.2, 256 for Haiku 5.5)
Outputs in --out: plan.json, plan_worstcase.json, check_dryrun.json, check_dryrun_worstcase.json, commands.txt,
summary.md. The check's exit code (0 = within budget, 1 = over) is recorded, not raised; gate reasons (date,
owner prerequisites, prices_verified) are listed by budget_check even in a dry run.

  .venv/bin/python -I scripts/pilot_plan.py --out runs/<date>/pilot-plan
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import paid  # noqa: E402

# protocol §5.2: pilot = Opus 5.5, Haiku 5.5, Fable 5.2 on the pilot stage (52 items); PV0 control for Haiku only
PILOT = [("anthropic/claude-opus-5-5", "1,2,3"), ("anthropic/claude-haiku-5-5", "0,1,2,3"),
         ("anthropic/claude-fable-5-2", "1,2,3")]
TASK, WORKSPACE, TASK_CAP = "P10-pilot", "oracle", 25.0  # ops/tasks.yaml P10-pilot budget_usd


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", default="runs/2026-11-13/pilot_paired_items.jsonl")
    ap.add_argument("--out", required=True)
    ap.add_argument("--run-date", default="<run-date>", help="date dir used in the printed commands")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    entries, worst, cmds = [], [], []
    from oracle_cls.data import load_items
    items = load_items(ROOT / a.items)
    for model, pvs in PILOT:
        short = paid.short_name(model)
        argv = [py, "-I", str(ROOT / "scripts" / "run_classification.py"), "--items", a.items, "--model", model,
                "--pvs", pvs, "--out", f"runs/{a.run_date}/pilot-{short}", "--log-dir", f"logs/pilot/{short}",
                "--task-id", TASK, "--split", "exploratory", "--workspace", WORKSPACE, "--dry-run"]
        r = subprocess.run(argv, capture_output=True, text=True, cwd=ROOT)
        if r.returncode != 0:
            print(r.stdout, r.stderr, file=sys.stderr)
            return r.returncode
        d = json.loads(r.stdout)
        entries.append(d["plan_item"])
        worst.append(paid.plan_item(model, items, [int(x) for x in pvs.split(",")], worst_case=True))
        cmds.append(d["command"])
    plans = {"plan.json": paid.budget_plan(TASK, WORKSPACE, TASK_CAP, entries),
             "plan_worstcase.json": paid.budget_plan(TASK, WORKSPACE, TASK_CAP, worst)}
    ops = paid.workspace_ops(ROOT)
    checks = {}
    for name, plan in plans.items():
        (out / name).write_text(json.dumps(plan, indent=1) + "\n")
        if ops is None:
            checks[name] = dict(error="workspace ops/ with budget.yaml not found")
            continue
        r = subprocess.run([py, str(paid.budget_check_script(ops)), "check", str((out / name).resolve()), "--dry-run"],
                           capture_output=True, text=True, env=paid.ops_env(ops))
        res = json.loads(r.stdout) if r.stdout.strip().startswith("{") else dict(raw=r.stdout, stderr=r.stderr)
        res["exit_code"] = r.returncode
        res["budget_check_ops_dir"] = str(ops)
        checks[name] = res
        (out / name.replace("plan", "check_dryrun")).write_text(json.dumps(res, indent=1) + "\n")
    (out / "commands.txt").write_text(
        "# Real pilot runs (one per model). Do NOT run before: owner prerequisites true, prices verified,\n"
        "# `ops/budget_check.py check plan.json` (no --dry-run) exit 0 -> approval file; replace the placeholder.\n"
        + "\n".join(cmds) + "\n")
    md = ["# B-LADDER pilot plan (dry run, no model call)", "",
          f"Task {TASK}, workspace {WORKSPACE}, task cap ${TASK_CAP:.0f}; items {a.items} ({len(items)} items).", "",
          "| model | PVs | requests | in_tok/request (est.) | out_tok/request expected | est. USD expected | out_tok worst | est. USD worst |",
          "|---|---|---|---|---|---|---|---|"]
    ce, cw = checks.get("plan.json", {}), checks.get("plan_worstcase.json", {})
    for e, w, ie, iw in zip(entries, worst, ce.get("items", entries), cw.get("items", worst)):
        md.append(f"| {e['model']} | {','.join(map(str, e['pvs']))} | {e['n']} | {e['in_tok']} | {e['out_tok']} | "
                  f"{ie.get('est_usd', '')} | {w['out_tok']} | {iw.get('est_usd', '')} |")
    for nm, c in (("expected", ce), ("worst case", cw)):
        md += ["", f"**{nm}:** estimate ${c.get('estimate_usd')} vs limit ${c.get('limit_usd')} -> ok={c.get('ok')} "
               f"(budget_check --dry-run exit {c.get('exit_code')}); approved={c.get('approved')}"]
        if c.get("proposed_shrunk_items"):
            md.append("proposed shrink: " + ", ".join(f"{i['model']} n={i['n']}" for i in c["proposed_shrunk_items"])
                      + f" -> ${c.get('proposed_estimate_usd')} (feasible {c.get('shrink_feasible')})")
    md += ["", "Gate reasons reported by budget_check (must all clear before a real check approves):"]
    md += [f"- {g}" for g in ce.get("gate_reasons", [])] or ["- none"]
    md += ["", "Commands (see commands.txt):", "", "```"] + cmds + ["```", ""]
    (out / "summary.md").write_text("\n".join(md))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
