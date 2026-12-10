"""Recompute the B-LADDER main-stage budget from MEASURED pilot tokens (PLAN P10 step 2 -> 3; protocol §5.2, §9 H3).

For every pilot run (one per model) it measures, per PV, Claude input tokens per prompt character and the mean
billed output tokens per request (thinking included), plus refusal / truncation / error rates; then sizes the
main-stage request sets of protocol §5.2 with those rates, writes an ops/budget_check.py plan, runs
`check --dry-run` on it, and writes a markdown report (default results/budget.md).

Request sets (protocol §5.2):
  every tier   main stage: 1,200 items x PV1-3 (3,600) + repeat of 10% of the main pairs at PV1 (30 pairs = 60)
  Haiku 5.5    + ext1000 (700 pairs x CC+CA/WC+CA x PV1-3 = 4,200) + PV0 on the CC+CA items of main + ext (1,000)
               + GitBug-Java RQ2-original (first 100 in manifest rank order x PV1-3 = 300)
Characters: main items rendered from the materialised stage file; ext1000 and the repeat from the pair manifest
(cc/wc chars per PV; PV0 chars are the same for both members); GitBug-Java from the <=1000 sample manifest.
Tiers without a pilot run (Sonnet 5.5): tokens per character = the largest measured among the pilot tiers,
billed output = the non-thinking pilot tier's mean (Haiku 5.5), at least 5 — an assumption, flagged in the report.

  .venv/bin/python -I scripts/ladder_budget.py --pilot anthropic/claude-opus-5-5=runs/<d>/pilot-claude-opus-5-5 \
      --pilot anthropic/claude-haiku-5-5=... --pilot anthropic/claude-fable-5-2=... --out runs/<d>/ladder-budget \
      --md results/budget.md
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import paid  # noqa: E402
from oracle_cls.data import load_items  # noqa: E402
from oracle_cls.prompt import TEMPLATE_VERSION, render  # noqa: E402
from oracle_cls.template_versions import exploratory_problem, mixed_versions, run_template  # noqa: E402

TIERS = ["anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-5", "anthropic/claude-opus-5-5",
         "anthropic/claude-fable-5-2"]
REPEAT_PAIRS = 30


def measure(run: Path) -> dict:
    with open(run / "samples.tsv", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    by_pv = defaultdict(lambda: dict(chars=0, tokens=0, out=0, think=0, n=0))
    oc = defaultdict(int)
    for r in rows:
        oc[r["outcome"]] += 1
        if r["outcome"] == "error" or not r["prompt_chars"]:
            continue
        d = by_pv[int(r["pv"])]
        d["chars"] += int(r["prompt_chars"])
        d["tokens"] += int(r["input_tokens"] or 0)
        d["out"] += int(r["output_tokens"] or 0)
        d["think"] += int(r["reasoning_tokens"] or 0)
        d["n"] += 1
    n = sum(oc.values())
    tpc = {pv: d["tokens"] / d["chars"] for pv, d in by_pv.items() if d["chars"]}
    nn = sum(d["n"] for d in by_pv.values())
    return dict(run=str(run), n=n, outcomes=dict(oc), tokens_per_char=tpc,
                mean_billed_output=sum(d["out"] for d in by_pv.values()) / max(1, nn),
                mean_thinking=sum(d["think"] for d in by_pv.values()) / max(1, nn),
                max_billed_output_by_pv={pv: d["out"] / max(1, d["n"]) for pv, d in by_pv.items()},
                refusal_rate=oc["refusal"] / max(1, n - oc["error"]),
                truncation_rate=oc["truncated"] / max(1, n - oc["error"]), error_rate=oc["error"] / max(1, n))


def request_chars(design: str, pairs_manifest: str, sample_manifest: str, main_items: str) -> dict:
    """chars per PV for each request set: {set: {pv: [chars,...]}}."""
    with open(design, newline="") as f:
        drows = list(csv.DictReader(f, delimiter="\t"))
    with gzip.open(pairs_manifest, "rt") as f:
        pm = {r["pair_id"]: r for r in csv.DictReader(f, delimiter="\t")}
    sets: dict[str, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    items = load_items(main_items)
    for it in items:
        for pv in (1, 2, 3):
            sets["main"][pv].append(len(render(it, pv)))
    main_pairs = list(dict.fromkeys(r["pair_id"] for r in drows if r["stage"] == "main"))
    ext_pairs = list(dict.fromkeys(r["pair_id"] for r in drows if r["stage"] == "ext1000"))
    for pid in main_pairs[:: max(1, len(main_pairs) // REPEAT_PAIRS)][:REPEAT_PAIRS]:
        p = pm[pid]
        sets["repeat"][1] += [int(p["cc_chars_pv1"]), int(p["wc_chars_pv1"])]
    for pid in ext_pairs:
        p = pm[pid]
        for pv in (1, 2, 3):
            sets["ext1000"][pv] += [int(p[f"cc_chars_pv{pv}"]), int(p[f"wc_chars_pv{pv}"])]
    for pid in main_pairs + ext_pairs:
        sets["pv0"][0].append(int(pm[pid]["cc_chars_pv0"]))
    with gzip.open(sample_manifest, "rt") as f:
        gb = sorted((r for r in csv.DictReader(f, delimiter="\t") if r["scenario"] == "RQ2-original"),
                    key=lambda r: r["rank"])[:100]
    for r in gb:
        for pv in (1, 2, 3):
            sets["gitbug"][pv].append(int(r[f"chars_pv{pv}"]))
    return sets


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot", action="append", default=[], help="model=run_dir (repeatable)")
    ap.add_argument("--design", default="runs/2026-11-13/pairs/design_items.tsv")
    ap.add_argument("--pairs-manifest", default="runs/2026-11-13/pairs/pair_manifest.tsv.gz")
    ap.add_argument("--sample-manifest", default="runs/2026-11-13/sample/sample_manifest.tsv.gz")
    ap.add_argument("--main-items", default="runs/2026-11-13/main_paired_items.jsonl")
    ap.add_argument("--task", default="P10-expand")
    ap.add_argument("--workspace", default="oracle")
    ap.add_argument("--task-cap", type=float, default=90.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--md", default=None, help="markdown report path (e.g. results/budget.md)")
    a = ap.parse_args()
    xprob = exploratory_problem([Path(spec.split("=", 1)[1]) for spec in a.pilot if "=" in spec])  # X-FORMAT-BUILD (DD-122, X-MEMO B7; D29): an exploratory cls-x1 run is refused before any row is read
    if xprob:
        print(xprob, file=sys.stderr)
        return 4
    meas = {}
    for spec in a.pilot:
        m, run = spec.split("=", 1)
        meas[m] = measure(Path(run))
    if not meas:
        ap.error("at least one --pilot model=run_dir is needed")
    # PAID-FORMAT (DD-103, B5): one template version per comparison, and the plan renders the current template, so its
    # token basis must come from runs of that template (a cls-v1 pilot is never a basis for a cls-v2 plan)
    runs = [Path(spec.split("=", 1)[1]) for spec in a.pilot]
    why = mixed_versions(runs)
    if why is None:
        other = [f"{r} ({run_template(r)[0]})" for r in runs if run_template(r)[0] not in (None, TEMPLATE_VERSION)]
        if other:
            why = (f"refusing: pilot runs of template other than the current {TEMPLATE_VERSION}: {', '.join(other)} "
                   "(docs/deviations.md D23)")
    if why:
        print(why, file=sys.stderr)
        return 4
    sets = request_chars(a.design, a.pairs_manifest, a.sample_manifest, a.main_items)
    plan_sets = {m: ["main", "repeat"] + (["ext1000", "pv0", "gitbug"] if "haiku" in m else []) for m in TIERS}
    max_tpc = {pv: max(v["tokens_per_char"].get(pv, 0) for v in meas.values()) for pv in (0, 1, 2, 3)}
    for pv in (0, 1, 2, 3):
        if not max_tpc[pv]:
            max_tpc[pv] = max_tpc[1] or (1 / 4.26)
    nonthink = [v for m, v in meas.items() if m not in paid.THINKING_MODELS]
    items, notes = [], []
    for m in TIERS:
        if m in meas:
            tpc = {pv: meas[m]["tokens_per_char"].get(pv) or max_tpc[pv] for pv in (0, 1, 2, 3)}
            out_tok = meas[m]["mean_billed_output"]
            src = "measured"
        else:
            tpc = max_tpc
            out_tok = max(5.0, max((v["mean_billed_output"] for v in nonthink), default=5.0)) \
                if m not in paid.THINKING_MODELS else paid.ASSUMED_THINKING_OUTPUT
            src = "assumed (no pilot run)"
            notes.append(f"{paid.short_name(m)}: no pilot run; tokens/char = max over pilot tiers, billed output = "
                         f"{out_tok:.1f} ({'non-thinking pilot tier mean' if m not in paid.THINKING_MODELS else 'assumption'})")
        n = 0
        tin = 0.0
        for s in plan_sets[m]:
            for pv, chars in sets[s].items():
                n += len(chars)
                tin += sum(chars) * tpc[pv]
        items.append(dict(model=paid.short_name(m), n=n, in_tok=round(tin / max(1, n), 1), out_tok=round(out_tok, 1),
                          batch=True, sets=plan_sets[m], source=src))
    plan = paid.budget_plan(a.task, a.workspace, a.task_cap, items)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "measured.json").write_text(json.dumps(meas, indent=1) + "\n")
    (out / "plan_main.json").write_text(json.dumps(plan, indent=1) + "\n")
    ops = paid.workspace_ops(ROOT)
    chk = dict(error="workspace ops/ not found")
    if ops is not None:
        r = subprocess.run([sys.executable, str(paid.budget_check_script(ops)), "check",
                            str((out / "plan_main.json").resolve()), "--dry-run"],
                           capture_output=True, text=True, env=paid.ops_env(ops))
        chk = json.loads(r.stdout) if r.stdout.strip().startswith("{") else dict(raw=r.stdout, stderr=r.stderr)
        chk["exit_code"] = r.returncode
    (out / "check_main_dryrun.json").write_text(json.dumps(chk, indent=1) + "\n")
    md = ["# B-LADDER budget from measured pilot tokens", "",
          "Generated by `scripts/ladder_budget.py` (do not edit by hand). Prices: ops/budget.yaml "
          f"(budget_check gate reasons: {chk.get('gate_reasons')}).", "",
          "## Pilot measurements", "", "| model | requests | outcomes | input tokens / char (PV0-3) | mean billed output "
          "| mean thinking | refusal rate | truncation rate |", "|---|---|---|---|---|---|---|---|"]
    for m, v in meas.items():
        tpc = ", ".join(f"PV{pv} {t:.3f}" for pv, t in sorted(v["tokens_per_char"].items()))
        md.append(f"| {paid.short_name(m)} | {v['n']} | {v['outcomes']} | {tpc} | {v['mean_billed_output']:.1f} | "
                  f"{v['mean_thinking']:.1f} | {v['refusal_rate']:.3f} | {v['truncation_rate']:.3f} |")
    md += ["", "## Main-stage plan (protocol §5.2), Batches, budget_check margins", "",
           "| model | request sets | requests | in_tok/request | billed out/request | source | est. USD |",
           "|---|---|---|---|---|---|---|"]
    for it, ci in zip(items, chk.get("items", items)):
        md.append(f"| {it['model']} | {'+'.join(it['sets'])} | {it['n']} | {it['in_tok']} | {it['out_tok']} | "
                  f"{it['source']} | {ci.get('est_usd', '')} |")
    md += ["", f"Total ${chk.get('estimate_usd')} vs limit ${chk.get('limit_usd')} (task cap {a.task_cap}, workspace "
           f"spent {chk.get('workspace_spent')}): ok={chk.get('ok')} (dry-run exit {chk.get('exit_code')})."]
    if chk.get("proposed_shrunk_items"):
        md.append("budget_check shrink proposal (Sonnet/Haiku first, then Opus, Fable last): " + ", ".join(
            f"{i['model']} n={i['n']}" for i in chk["proposed_shrunk_items"]) +
            f" -> ${chk.get('proposed_estimate_usd')} (feasible {chk.get('shrink_feasible')})")
    md += [""] + [f"- {n_}" for n_ in notes] + [""]
    if a.md:
        Path(a.md).parent.mkdir(parents=True, exist_ok=True)
        Path(a.md).write_text("\n".join(md))
    (out / "budget.md").write_text("\n".join(md))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
