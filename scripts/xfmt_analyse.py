"""Exploratory X-FORMAT analysis (X-MEMO §7 with X-REV C3; DD-122, DD-128, DD-136; docs/deviations.md D29).

Exploratory (X-FORMAT, template cls-x1, decode rule x1; written after the cls-v2 pilot gates failed): outside the
registered analysis. Sonnet 5.5 and Fable 5.2 remain not measured (D24).

  .venv/bin/python -I scripts/xfmt_analyse.py --root runs/<date>/exploratory [--root ...] --out <new dir> [--B 10000]
  (make analyse-xfmt XROOT=<root> OUT=<dir>)

Reads only X records (oracle_cls.xfmt.x_state over the roots) and the samples.tsv / x_gate.json of their sub-runs;
every run must record template cls-x1 (else exit 4, nothing written). Writes <out>/exploratory_analysis.json (first line
`{"label": "<sentence>",`) and <out>/exploratory_analysis.md (the sentence on its first line).

What is reported, per model:
  validity   every step: per scenario x PV the outcome counts (answered, unparsed, refusal, truncated, error) and the
             coverage, and the X-gate result ("X-gate (H2 limits, exploratory)": never written as H2).
  reading    only for an X2 run that settled with every sub-run's X-gate passed (not for X1, not for a canary-only X2,
             not when an X2 X-gate failed): per scenario x PV n, coverage, acc_all and acc_valid with their
             denominators; the paired difference CC+CA - WC+CA of protocol §3.1 (oracle_cls.stats.pair_scores, estimate,
             cluster_bootstrap over repositories, acc_all and acc_valid), captioned "exploratory estimate"; the PV1
             repeat agreement (main PV1 vs repeat PV1, same items, decoded label).
  extension  (DD-128, Sonnet only) on its own, with the same reading when its X-gate passed; main + extension pooled
             only when both passed.
  X3         (DD-136, fixed before any X reading; X3-MEMO §4 with X3-CHECK R2, C9) the added stage
             (xfmt-main2-fable, xfmt-ext2-sonnet) alone: validity only (outcome counts, its own X-gate, tokens), never a
             reading. Pooled readings, each pair once: Fable = X2 main sub-run (never the repeat) + xfmt-main2-fable;
             Sonnet = extension + xfmt-ext2-sonnet, and main + extension + xfmt-ext2-sonnet. A pooled reading is shown
             only if every earlier part passed its own X-gates (it has a reading above), the X3 batch is settled in
             full (not canary-only) and the X-gate limits pass on exactly the pooled rows; the X3 part's own X-gate is
             printed beside it every time, and the earlier reading is printed after the pooled one. An X3 batch with
             no record adds nothing (the output is then byte-identical to the five-step output).
No verdict, class or direction word, no comparison with another model, with cls-v2 runs or with the paper; no
difference or test between the X3 pairs and the earlier pairs, and no Sonnet-against-Fable difference.
Exit codes: 0 written; 4 refused (a non-X run, no X record, output folder exists).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import aggregate  # noqa: E402
from oracle_cls import batches as RB  # noqa: E402
from oracle_cls import stats  # noqa: E402
from oracle_cls import xfmt as X  # noqa: E402

CAPTION = "exploratory estimate"
OUTCOMES = ("answered", "unparsed", "refusal", "truncated", "error")


def load_rows(run: Path) -> list[dict]:
    with open(run / "samples.tsv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for r in rows:
        r["pv"] = int(r["pv"])
        r["hit"] = r["hit"] == "True"
        r["refusal"] = r["refusal"] == "True"
        r["decoded"] = r["decoded"] or None
        r["error"] = r["error"] or None
    return rows


def design_pairs(stages: set[str]) -> list[dict]:
    pairs: dict[str, dict] = {}
    with open(ROOT / RB.DESIGN, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["stage"] not in stages:
                continue
            p = pairs.setdefault(r["pair_id"], dict(pair_id=r["pair_id"], repo=r["repo"]))
            if r["role"] == "CC+CA":
                p["cc_id"] = r["item_id"]
            elif r["role"] == "WC+CA":
                p["wc_id"] = r["item_id"]
    return [p for p in pairs.values() if "cc_id" in p and "wc_id" in p]


def validity(rows: list[dict]) -> list[dict]:
    g = defaultdict(list)
    for r in rows:
        g[(r["scenario"], r["pv"])].append(r)
    out = []
    for (scen, pv), rs in sorted(g.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        c = Counter(r["outcome"] for r in rs)
        non_err = len(rs) - c.get("error", 0)
        out.append(dict(scenario=scen, pv=pv, requests=len(rs), **{k: c.get(k, 0) for k in OUTCOMES},
                        coverage=round(c.get("answered", 0) / non_err, 6) if non_err else None,
                        coverage_denominator=non_err))
    return out


def reading(rows: list[dict], stages: set[str], B: int) -> dict:
    g = defaultdict(list)
    for r in rows:
        g[(r["scenario"], r["pv"])].append(r)
    cells = []
    for (scen, pv), rs in sorted(g.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        ne = [r for r in rs if r["outcome"] != "error"]
        ans = [r for r in ne if r["outcome"] == "answered"]
        hits = sum(1 for r in ans if r["hit"])
        cells.append(dict(scenario=scen, pv=pv, n=len(ne), hits=hits, acc_all=round(hits / len(ne), 6) if ne else None,
                          acc_all_denominator=len(ne), answered=len(ans),
                          acc_valid=round(hits / len(ans), 6) if ans else None, acc_valid_denominator=len(ans),
                          coverage=round(len(ans) / len(ne), 6) if ne else None))
    pairs = design_pairs(stages)
    diff = {}
    for measure in ("all", "valid"):
        sc = stats.pair_scores(rows, pairs, None, stats.PRIMARY_PVS, measure)
        ci = stats.cluster_bootstrap(sc, B)
        diff[measure] = dict(caption=CAPTION, estimate=stats.estimate(sc), interval_95=list(ci) if ci else None,
                             pairs=sum(len(v) for v in sc.values()), repositories=len(sc))
    return dict(cells=cells, paired_difference=dict(definition="CC+CA - WC+CA per pair, PV1-PV3, repository mean "
                                                               "(protocol §3.1), one-stage bootstrap over repositories",
                                                    **diff))


def repeat_agreement(main_rows: list[dict], rep_rows: list[dict]) -> dict:
    m = {r["id"]: r for r in main_rows if r["pv"] == 1}
    both = agree = 0
    for r in rep_rows:
        a = m.get(r["id"])
        if a is None or "error" in (a["outcome"], r["outcome"]):
            continue
        both += 1
        agree += (a["outcome"], a["decoded"]) == (r["outcome"], r["decoded"])
    return dict(caption=CAPTION, items=both, same_outcome_and_label=agree,
                share=round(agree / both, 6) if both else None)


def sub_runs(st: dict) -> dict[str, Path]:
    return {s["name"]: RB.absp(s["out"]) for s in (st["data"].get("subruns") or []) if s.get("out")}


def tokens(rows: list[dict]) -> dict:
    """Token totals of a run's rows (validity reporting of the X3 stage)."""
    t = lambda k: sum(int(r.get(k) or 0) for r in rows)  # noqa: E731
    return dict(requests=len(rows), input_tokens=t("input_tokens"), output_tokens=t("output_tokens"))


def x3_pooled(label: str, earlier: list[tuple[str, list[dict]]], new_name: str, new_state: dict, new_rows: list[dict],
              new_gate: bool | None, stages: set[str], B: int) -> tuple[dict, list[str]]:
    """One DD-136 pooled reading: shown only if every earlier part has a reading, the X3 batch is settled in full and
    the X-gate limits pass on exactly the pooled rows; the X3 part's own X-gate is printed beside it every time."""
    res = dict(parts=[n for n, _ in earlier] + [new_name], caption=CAPTION,
               x3_part_x_gate=dict(name=X.X_GATE_NAME, passed=new_gate))
    md = [f"### {label}", "", X.X3_SENTENCE, ""]
    if "ext1000" in stages:
        md += [X.EXT_SENTENCE, ""]
    md.append(f"- {new_name} own {X.X_GATE_NAME}: {'passed' if new_gate else 'not passed'} (printed every time; not "
              "a condition by itself, DD-136)")
    why = None
    missing = [n for n, rs in earlier if not rs]
    if missing:
        why = "earlier part without its own reading (X-gates passed, rows present): " + ", ".join(missing)
    elif new_state.get("state") != "settled":
        why = f"{new_name} is not settled in full (state {new_state.get('state')})"
    elif not new_rows:
        why = f"{new_name} has no rows"
    else:  # each pair once: no item of the X3 part may be in an earlier part (memo §4)
        seen = {r["id"] for _, rs in earlier for r in rs}
        both = sorted({r["id"] for r in new_rows} & seen)
        if both:
            why = f"{len(both)} items of {new_name} are also in an earlier part (each pair once)"
    pooled_rows = [] if why else [r for _, rs in earlier for r in rs] + new_rows
    if not why:
        g = aggregate.decode_gate(pooled_rows)
        res["pooled_x_gate"] = dict(name=X.X_GATE_NAME, passed=bool(g.get("passed")),
                                    failed_cells=g.get("failed_cells"), rows=len(pooled_rows))
        md.append(f"- Pooled rows' {X.X_GATE_NAME}: {'passed' if g.get('passed') else 'not passed'} "
                  f"({len(pooled_rows)} rows; failed cells {g.get('failed_cells')})")
        if not g.get("passed"):
            why = "the X-gate limits do not pass on the pooled rows"
    if why:
        res.update(reading=None, reading_withheld=why)
        md += [f"- Pooled reading: not shown ({why}).", ""]
        return res, md
    res["reading"] = reading(pooled_rows, stages, B)
    md += ["", f"Pooled reading ({CAPTION}):", ""]
    md += md_table(res["reading"]["cells"], ["scenario", "pv", "n", "hits", "acc_all", "acc_all_denominator",
                                             "answered", "acc_valid", "acc_valid_denominator", "coverage"])
    for m in ("all", "valid"):
        d = res["reading"]["paired_difference"][m]
        md.append(f"- Pooled paired difference, acc_{m} ({CAPTION}): {d['estimate']} (95% interval "
                  f"{d['interval_95']}; {d['pairs']} pairs, {d['repositories']} repositories)")
    md.append("")
    return res, md


def md_table(cells: list[dict], cols: list[str]) -> list[str]:
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for c in cells:
        out.append("| " + " | ".join("" if c.get(k) is None else str(c.get(k)) for k in cols) + " |")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", action="append", required=True, help="an exploratory root (runs/<date>/exploratory)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--B", type=int, default=stats.B_DEFAULT)
    a = ap.parse_args(argv)
    roots = [Path(r) if Path(r).is_absolute() else ROOT / r for r in a.root]
    out = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
    if out.exists():
        print(f"refusing: {out} exists (a new folder each time)", file=sys.stderr)
        return 4
    states = {n: X.x_state(n, roots) for n in X.X_BATCHES}
    if not any(s["state"] for s in states.values()):
        print("refusing: no X-FORMAT record under the roots", file=sys.stderr)
        return 4
    for n, s in states.items():  # every run read must be an X run (cls-x1): nothing else is ever opened
        for sub, run in sub_runs(s).items():
            man = run / "run_manifest.json"
            if man.exists() and (json.loads(man.read_text()).get("prompt") or {}).get("version") != X.X_VERSION:
                print(f"refusing: {run} is not an X-FORMAT run (template not {X.X_VERSION}); nothing written",
                      file=sys.stderr)
                return 4
    res = dict(label=X.FIXED_SENTENCE, deviation=X.X_DEVIATION, template=X.X_VERSION, decode_rule=X.X_DECODE_RULE,
               gate_name=X.X_GATE_NAME, steps={})
    md = [X.FIXED_SENTENCE, "", "# Exploratory X-FORMAT supplement: analysis", "",
          f"Template {X.X_VERSION}, decode rule {X.X_DECODE_RULE}; gate: {X.X_GATE_NAME}. Every figure below is an "
          f"{CAPTION}; no comparison with another model, with cls-v2 runs or with the paper.", ""]
    passed_rows: dict[str, dict[str, list[dict]]] = {}
    x3_rows: dict[str, list[dict]] = {}
    x3_gate: dict[str, bool] = {}
    for n, s in states.items():
        b = X.X_BATCHES[n]
        if X.is_x3(b) and not s["state"]:  # DD-136: an X3 batch with no record adds nothing
            continue
        step = dict(batch=n, model=b.model, state=s["state"], record=RB.rel(s["path"]) if s["path"] else None)
        res["steps"][n] = step
        md += [f"## {n} ({RB.short_name(b.model)})", "", f"State: {s['state'] or 'no record'}."]
        if n == X.X_EXT:
            md += ["", X.EXT_SENTENCE]
        if X.is_x3(b):
            md += ["", X.X3_SENTENCE] + (["", X.EXT_SENTENCE] if "ext1000" in b.stages else [])
        if s["state"] not in ("settled",) and not str(s["state"] or "").startswith("canary-only"):
            md.append("")
            continue
        subs = sub_runs(s)
        gates, rows_by = {}, {}
        for sub, run in subs.items():
            g = X.x_gate_of(run)
            gates[sub] = None if g is None else bool(g.get("passed"))
            if (run / "samples.tsv").exists():
                rows_by[sub] = load_rows(run)
        step["x_gate"] = gates
        step["validity"] = {sub: validity(rs) for sub, rs in rows_by.items()}
        for sub, v in step["validity"].items():
            md += ["", f"Validity, sub-run {sub} ({X.X_GATE_NAME}: "
                   f"{'passed' if gates.get(sub) else 'not passed'}):", ""]
            md += md_table(v, ["scenario", "pv", "requests", *OUTCOMES, "coverage", "coverage_denominator"])
        x1 = "pilot" in b.stages
        settled_all = s["state"] == "settled" and all(gates.get(k) for k in subs) and bool(subs)
        if X.is_x3(b):  # DD-136: the added stage alone is read for validity only
            step["tokens"] = {sub: tokens(rs) for sub, rs in rows_by.items()}
            step["reading"] = None
            step["reading_withheld"] = "X3: the added stage alone is read for validity only (DD-136)"
            x3_rows[n] = [r for rs in rows_by.values() for r in rs]
            x3_gate[n] = all(gates.get(k) for k in subs) and bool(subs)
            for sub, t in step["tokens"].items():
                md.append(f"- Tokens, sub-run {sub}: {t['requests']} requests, {t['input_tokens']} input, "
                          f"{t['output_tokens']} output")
            md += ["", f"Reading: none ({step['reading_withheld']})."]
        elif x1 or not settled_all:
            why = ("X1: validity only (X-REV C3)" if x1 else
                   "canary-only run or an X-gate not passed: validity only (X-REV C3)")
            step["reading"] = None
            step["reading_withheld"] = why
            md += ["", f"Reading: none ({why})."]
        else:
            stages = set(b.stages)
            rows = [r for k, rs in rows_by.items() if k != "repeat" for r in rs]
            step["reading"] = reading(rows, stages, a.B)
            passed_rows.setdefault(b.model, {})[n] = rows
            if "repeat" in rows_by:
                step["repeat_agreement"] = repeat_agreement(rows_by.get("main", []), rows_by["repeat"])
            md += ["", f"Reading ({CAPTION}):", ""]
            md += md_table(step["reading"]["cells"], ["scenario", "pv", "n", "hits", "acc_all", "acc_all_denominator",
                                                      "answered", "acc_valid", "acc_valid_denominator", "coverage"])
            pdiff = step["reading"]["paired_difference"]
            for m in ("all", "valid"):
                d = pdiff[m]
                md.append(f"- Paired difference, acc_{m} ({CAPTION}): {d['estimate']} (95% interval "
                          f"{d['interval_95']}; {d['pairs']} pairs, {d['repositories']} repositories)")
            if step.get("repeat_agreement"):
                ra = step["repeat_agreement"]
                md.append(f"- PV1 repeat agreement ({CAPTION}): {ra['same_outcome_and_label']} of {ra['items']} "
                          f"({ra['share']})")
        md.append("")
    # DD-128: main + extension pooled only when both passed
    sm = passed_rows.get(X.SONNET, {})
    if "xfmt-main-sonnet" in sm and X.X_EXT in sm:
        pooled = reading(sm["xfmt-main-sonnet"] + sm[X.X_EXT], {"main", "ext1000"}, a.B)
        res["main_plus_extension_sonnet"] = pooled
        md += ["## Sonnet 5.5: main + extension pooled (both X-gates passed; DD-128)", "", X.EXT_SENTENCE, ""]
        for m in ("all", "valid"):
            d = pooled["paired_difference"][m]
            md.append(f"- Paired difference, acc_{m} ({CAPTION}): {d['estimate']} (95% interval {d['interval_95']}; "
                      f"{d['pairs']} pairs, {d['repositories']} repositories)")
        md.append("")
    # DD-136: pooled readings with the X3 stage (only when an X3 batch has a record)
    fm, sm = passed_rows.get(X.FABLE, {}), passed_rows.get(X.SONNET, {})
    pooled_specs = []
    if states[X.X3_FABLE]["state"]:
        pooled_specs.append(("fable_x2_main_plus_x3", "Fable 5.2: X2 main + xfmt-main2-fable pooled (DD-136)",
                             [(X.X_MAIN_OF[X.FABLE], fm.get(X.X_MAIN_OF[X.FABLE]))], X.X3_FABLE, {"main"},
                             "xfmt-main-fable"))
    if states[X.X3_SONNET]["state"]:
        pooled_specs.append(("sonnet_extension_plus_x3", "Sonnet 5.5: extension + xfmt-ext2-sonnet pooled (DD-136)",
                             [(X.X_EXT, sm.get(X.X_EXT))], X.X3_SONNET, {"ext1000"}, X.X_EXT))
        pooled_specs.append(("sonnet_main_extension_plus_x3",
                             "Sonnet 5.5: main + extension + xfmt-ext2-sonnet pooled (DD-136)",
                             [("xfmt-main-sonnet", sm.get("xfmt-main-sonnet")), (X.X_EXT, sm.get(X.X_EXT))],
                             X.X3_SONNET, {"main", "ext1000"}, None))
    if pooled_specs:
        res["x3_pooled"] = {}
        md += ["## Added stage X3: pooled readings (DD-136)", "", X.X3_SENTENCE, ""]
    for key, label, earlier, new, stages, earlier_step in pooled_specs:
        pr, pmd = x3_pooled(label, earlier, new, states[new], x3_rows.get(new, []), x3_gate.get(new), stages, a.B)
        # fixed order: the pooled reading first (when shown), then the earlier reading, always
        if earlier_step is not None:
            er = (res["steps"].get(earlier_step) or {}).get("reading")
            pr["earlier_reading"] = dict(batch=earlier_step,
                                         paired_difference=er["paired_difference"] if er else None)
            if er:
                for m in ("all", "valid"):
                    d = er["paired_difference"][m]
                    pmd.insert(-1, f"- Earlier reading ({earlier_step}), paired difference, acc_{m} ({CAPTION}): "
                                   f"{d['estimate']} (95% interval {d['interval_95']}; {d['pairs']} pairs, "
                                   f"{d['repositories']} repositories)")
            else:
                pmd.insert(-1, f"- Earlier reading ({earlier_step}): none (see its block above)")
        else:
            er = res.get("main_plus_extension_sonnet")
            pr["earlier_reading"] = dict(batch="main + extension pooled (DD-128)",
                                         paired_difference=er["paired_difference"] if er else None)
            pmd.insert(-1, "- Earlier reading (main + extension pooled, DD-128): "
                       + ("; ".join(f"acc_{m} {er['paired_difference'][m]['estimate']} (95% interval "
                                    f"{er['paired_difference'][m]['interval_95']})" for m in ("all", "valid"))
                          if er else "none (not shown above)"))
        res["x3_pooled"][key] = pr
        md += pmd
    out.mkdir(parents=True)
    body = json.dumps(res, indent=1, default=str)
    assert body.startswith('{\n "label"')
    (out / "exploratory_analysis.json").write_text('{"label": ' + json.dumps(X.FIXED_SENTENCE) + ",\n"
                                                   + body[len('{\n "label": ' + json.dumps(X.FIXED_SENTENCE) + ",\n"):]
                                                   + "\n", encoding="utf-8")
    (out / "exploratory_analysis.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"written {RB.rel(out / 'exploratory_analysis.json')} and exploratory_analysis.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
