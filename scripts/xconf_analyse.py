"""Registered analysis of the X-FORMAT confirmation sample `xconf-fable` (DD-137; memo Sections 5-7; D31).

Registered follow-up with an adjusted answer format (cls-x1). Committed before the sample's first request.

  .venv/bin/python -I scripts/xconf_analyse.py --out runs/<date>/xconfirm-analysis-<HHMMSS> [--root <xconfirm root>]
  (make analyse-xconfirm)

Reads only the xconf-fable record (batch_result.json under runs/*/xconfirm/, or --root) and its run folder
(run_manifest.json, samples.tsv); refuses any path under exploratory/, a run that does not record template cls-x1 with
the pinned template and scorer hashes, rows outside the planned keys, and an existing output folder (exit 4, nothing
written). Writes <out>/xconfirm_analysis.json and <out>/xconfirm_analysis.md (L1-L5 first).

  gate       "XC gate (H2 limits (b)-(e))": aggregate.decode_gate on exactly the analysed rows (6 model x scenario x
             PV cells); never worded "H2 passed"; rule x1 leaves nothing pending and reads no audit table.
  cells      per scenario x PV: n, errors, answered, refusals, truncated, unparsed, acc_all, acc_valid, coverage, with
             denominators.
  estimate   only when the gate passed, the outcome is "complete" (every tranche settled, every key of the registered
             size answered) and the analysis runs at the registration commit (real records): protocol §3.1 paired Δ,
             acc_all primary and acc_valid beside (oracle_cls.stats.analyse, layer 3), the one-stage cluster bootstrap
             over repositories (B 10,000, seed 20261113) for the statement, the stratified bootstrap and per-PV Δ
             beside, pairs, repositories, and the MDE at the achieved per-repository counts (scripts/power_sim.py one,
             protocol §5.3 assumptions). Statement: stats.verdict(layer=3) words behind the fixed prefix.
  partial    outcome "partial (cost)" / "partial (time)" / not final / gate failed: validity counts and gate on the
             settled rows only; no Δ, interval or statement.
Not computed: no pooling with any X discovery run, no difference with the discovery estimates, no Sonnet-against-Fable
figure, no comparison with registered Haiku 5.5 / Opus 5.5 rows, the comparator, layer 2, cls-v2 runs or the paper, no
per-repository or per-stage statement, no tier ordering.
Exit codes: 0 written; 4 refused.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from oracle_cls import aggregate  # noqa: E402
from oracle_cls import batches as RB  # noqa: E402
from oracle_cls import stats  # noqa: E402
from oracle_cls import xconf as C  # noqa: E402
from oracle_cls import xfmt as X  # noqa: E402

OUTCOMES = ("answered", "unparsed", "refusal", "truncated", "error")
NOT_COMPUTED = ("Not computed: no pooling with any X-FORMAT discovery run; no difference or test against the discovery "
                "estimates; no Sonnet-against-Fable figure; no comparison with the registered Haiku 5.5 or Opus 5.5 "
                "rows, the comparator, layer 2, cls-v2 runs or the paper; no per-repository or per-stage statement; "
                "no tier ordering.")
POWER_SEED = 20261113


class Refused(Exception):
    pass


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


def sample_pairs(n: int) -> list[dict]:
    """protocol §3.1 units of the sample: pair id, repository, CC+CA and WC+CA item ids (design_items.tsv)."""
    keep = set(C.retained(n))
    pairs: dict[str, dict] = {}
    with open(ROOT / RB.DESIGN, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["pair_id"] not in keep:
                continue
            p = pairs.setdefault(r["pair_id"], dict(pair_id=r["pair_id"], repo=r["repo"]))
            if r["role"] == "CC+CA":
                p["cc_id"] = r["item_id"]
            elif r["role"] == "WC+CA":
                p["wc_id"] = r["item_id"]
    return [p for p in pairs.values() if "cc_id" in p and "wc_id" in p]


def cells(rows: list[dict]) -> list[dict]:
    g = defaultdict(list)
    for r in rows:
        g[(r["scenario"], r["pv"])].append(r)
    out = []
    for (scen, pv), rs in sorted(g.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        c = Counter(r["outcome"] for r in rs)
        ne = len(rs) - c.get("error", 0)
        ans = c.get("answered", 0)
        hits = sum(1 for r in rs if r["outcome"] == "answered" and r["hit"])
        out.append(dict(scenario=scen, pv=pv, n=len(rs), errors=c.get("error", 0), answered=ans,
                        refusals=c.get("refusal", 0), truncated=c.get("truncated", 0), unparsed=c.get("unparsed", 0),
                        acc_all=round(hits / ne, 6) if ne else None, acc_all_denominator=ne,
                        acc_valid=round(hits / ans, 6) if ans else None, acc_valid_denominator=ans,
                        coverage=round(ans / ne, 6) if ne else None, coverage_denominator=ne))
    return out


def mde(counts: list[int], sims: int, boot: int, seed: int = POWER_SEED) -> dict:
    """MDE80 at the achieved per-repository pair counts: scripts/power_sim.py `one` on its Δ grid for τ 0 and 5 points,
    one default_rng(seed) over the grid in power_sim's order, linear interpolation (as power_sim.main)."""
    import power_sim as P
    rng = np.random.default_rng(seed)
    out = {}
    for tau in P.TAUS:
        res = []
        for d in P.DELTAS:
            pos = sum(1 for _ in range(sims) if P.one(rng, counts, d, tau, boot)[0] > 0)
            res.append((d, pos / sims))
        val = None
        for x, y in zip(res, res[1:]):
            if x[1] < 0.8 <= y[1]:
                val = round(100 * (x[0] + (0.8 - x[1]) / (y[1] - x[1]) * (y[0] - x[0])), 1)
                break
        out[f"tau_{int(round(100 * tau))}_points"] = val
    return dict(mde80_points=out, sims=sims, boot=boot, seed=seed, pairs=sum(counts), repositories=len(counts),
                assumptions="protocol §5.3: base acceptance 0.5, item SD 0.15, 3 PVs, no missing outputs")


def registration_state(res: dict, mock: bool) -> tuple[bool, str]:
    if mock:
        return True, "mock record: the registration check (g) does not apply"
    rec = res.get("registration_commit")
    cur = C.registration_commit()
    if not rec or rec != cur:
        return False, f"the record's registration commit {rec} is not the current XC commit {cur}"
    why = C.registration_problem()
    return (why is None), (why or f"at the registration commit {rec[:12]}")


def analyse(roots: list[Path], sims: int, boot: int, B: int) -> dict:
    for r in roots:
        if "exploratory" in Path(r).resolve().parts:
            raise Refused(f"{r}: an exploratory/ root is never read by the XC analysis")
    rp, res = C.xc_result(roots)
    if rp is None:
        raise Refused("no xconf-fable record under the roots")
    n = int(res.get("n") or 0)
    commit = res.get("registration_commit")
    mock = str(res.get("mode", "")).startswith("mock")
    outcome = res.get("xc_status") or "not final"
    head = dict(labels=C.labels(commit, ext=bool(n) and bool(C.stage_items(n)["ext1000"])) + [C.L5],
                record=RB.rel(rp), outcome=outcome, n_pairs=n, registration_commit=commit, mode=res.get("mode"),
                dd=C.XC_DD, deviation=C.XC_DEVIATION, not_computed=NOT_COMPUTED)
    run = RB.absp(Path(res["out"])) / C.XC_SUBRUN / "run"
    if "exploratory" in run.resolve().parts:
        raise Refused(f"{run}: under exploratory/")
    if not (run / "samples.tsv").exists():
        return dict(head, gate=None, cells=[], estimate=None,
                    statement=None, why_no_statement=f"{outcome}: no settled rows")
    m = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    pr, sc = m.get("prompt") or {}, m.get("scorer") or {}
    if (pr.get("version"), pr.get("sha256"), pr.get("decode_rule"), sc.get("sha256")) != \
            (X.X_VERSION, C.XC_TEMPLATE_SHA256, X.X_DECODE_RULE, C.XC_SCORER_SHA256):
        raise Refused(f"{run}: manifest does not record cls-x1 / x1 with the pinned template and scorer hashes")
    req = (m.get("model") or {}).get("requested_id")
    if req != C.XC_MODEL and not (mock and str(req).startswith("mockllm")):
        raise Refused(f"{run}: model {(m.get('model') or {}).get('requested_id')} is not {C.XC_MODEL}")
    rows = load_rows(run)
    planned = {(it["id"], pv) for it in C.items(n) for pv in C.XC_PVS}
    extra = {(r["id"], r["pv"]) for r in rows} - planned
    if extra:
        raise Refused(f"{run}: {len(extra)} row key(s) outside the planned sample")
    gate = aggregate.decode_gate(rows)
    gate_out = dict(name=C.GATE_NAME, passed=gate["passed"], failed_cells=gate["failed_cells"],
                    empty_cells=gate["empty_cells"], max_parse_fail=gate["max_parse_fail"],
                    max_truncation=gate["max_truncation"], max_error_share=gate["max_error_share"],
                    cells=gate["cells"], rows=len(rows))
    answered_keys = {(r["id"], r["pv"]) for r in rows if r["outcome"] != "error"}
    full = answered_keys == planned
    reg_ok, reg_why = registration_state(res, mock)
    why = []
    if outcome != C.COMPLETE:
        why.append(f"outcome {outcome}")
    if not full:
        why.append(f"{len(planned - answered_keys)} of {len(planned)} planned requests have no non-error row")
    if not gate["passed"]:
        why.append(f"{C.GATE_NAME} not passed")
    if not reg_ok:
        why.append(f"registration: {reg_why}")
    if not mock and B != stats.B_DEFAULT:   # XC-BUILD-CHECK C7: the registered interval uses B = 10,000
        why.append(f"B differs from the registered {stats.B_DEFAULT:,} (B = {B})")
    out = dict(head, gate=gate_out, cells=cells(rows), registration=reg_why, full_size_answered=full)
    if why:
        return dict(out, estimate=None, statement=None,
                    why_no_statement="validity counts and gate only; no Δ, interval or statement: " + "; ".join(why))
    pairs = sample_pairs(n)
    a = stats.analyse(rows, pairs, model=None, layer=3, B=B, gate=gate)
    sc_all = stats.pair_scores(rows, pairs, None, stats.PRIMARY_PVS, "all")
    counts = [len(sc_all[r]) for r in sorted(sc_all)]
    est = dict(delta_acc_all=a["delta_all"], ci95_acc_all=a["ci_all"], delta_acc_valid=a["delta_valid"],
               ci95_acc_valid=a["ci_valid"], beside=dict(stratified_acc_all=a["ci_all_stratified"],
                                                         stratified_acc_valid=a["ci_valid_stratified"],
                                                         per_pv_acc_all=a["per_pv_all"],
                                                         per_pv_acc_valid=a["per_pv_valid"]),
               pairs_acc_all=a["n_pairs_all"], repositories_acc_all=a["n_repos_all"],
               pairs_acc_valid=a["n_pairs_valid"], repositories_acc_valid=a["n_repos_valid"],
               bootstrap=dict(kind="one-stage cluster bootstrap over repositories, percentile 95%", B=B,
                              seed=stats.BOOT_SEED),
               mde_at_achieved_size=mde(counts, sims, boot))
    v = a["verdict"]
    text = C.STATEMENT_PREFIX + v["words"] + (f" ({v['note']})" if v["note"] else "")
    return dict(out, estimate=est, verdict=v, statement=text, why_no_statement=None)


def pct(x) -> str:
    return "" if x is None else f"{100 * x:.1f}"


def render(d: dict) -> str:
    L = list(d["labels"]) + [C.SUPERSEDE_TEXT, "", f"# {C.XC_NAME}: registered analysis ({d['dd']}, {d['deviation']})", "",
                             f"- record: `{d['record']}`; mode {d['mode']}; outcome **{d['outcome']}**; "
                             f"{d['n_pairs']} pairs; registration commit {d['registration_commit']}"]
    g = d.get("gate")
    if g:
        L += [f"- {g['name']}: {'passed' if g['passed'] else 'not passed'} on {g['rows']} rows (failed cells "
              f"{g['failed_cells']}; limits parse-fail {g['max_parse_fail']:.0%}, truncation {g['max_truncation']:.0%},"
              f" errors {g['max_error_share']:.0%} per scenario x PV)", "",
              "| scenario | PV | n | errors | answered | refusals | truncated | unparsed | acc_all (den.) | "
              "acc_valid (den.) | coverage (den.) |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for c in d["cells"]:
            L.append(f"| {c['scenario']} | {c['pv']} | {c['n']} | {c['errors']} | {c['answered']} | {c['refusals']} | "
                     f"{c['truncated']} | {c['unparsed']} | {pct(c['acc_all'])} ({c['acc_all_denominator']}) | "
                     f"{pct(c['acc_valid'])} ({c['acc_valid_denominator']}) | {pct(c['coverage'])} "
                     f"({c['coverage_denominator']}) |")
    e = d.get("estimate")
    if e:
        ci = lambda x: "-" if not x else f"[{100 * x[0]:.1f}, {100 * x[1]:.1f}]"  # noqa: E731
        md = e["mde_at_achieved_size"]
        L += ["", "| measure | Δ (points) | 95% cluster interval | pairs | repositories |", "|---|---|---|---|---|",
              f"| acc_all (primary) | {pct(e['delta_acc_all'])} | {ci(e['ci95_acc_all'])} | {e['pairs_acc_all']} | "
              f"{e['repositories_acc_all']} |",
              f"| acc_valid | {pct(e['delta_acc_valid'])} | {ci(e['ci95_acc_valid'])} | {e['pairs_acc_valid']} | "
              f"{e['repositories_acc_valid']} |", "",
              f"MDE80 at the achieved size: τ=0 {md['mde80_points']['tau_0_points']} / τ=5 "
              f"{md['mde80_points']['tau_5_points']} points ({md['sims']} data sets x {md['boot']} resamples, seed "
              f"{md['seed']}). Beside, never for the statement: stratified bootstrap acc_all "
              f"{ci(e['beside']['stratified_acc_all'])}, acc_valid {ci(e['beside']['stratified_acc_valid'])}; per PV "
              + ", ".join(f"PV{pv} {pct(x['delta'])} {ci(x['ci'])}" for pv, x in e["beside"]["per_pv_acc_all"].items())
              + ".", "", f"**Statement:** {d['statement']}"]
    else:
        L += ["", f"No Δ, interval or statement: {d.get('why_no_statement')}"]
    L += ["", d["not_computed"]]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--root", action="append", default=[])
    ap.add_argument("--B", type=int, default=stats.B_DEFAULT)
    ap.add_argument("--power-sims", type=int, default=2000)
    ap.add_argument("--power-boot", type=int, default=1000)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if not out.is_absolute():
        out = ROOT / out
    if out.exists():
        print(f"refusing: {out} exists (a new folder each time)", file=sys.stderr)
        return 4
    roots = [Path(r) if Path(r).is_absolute() else ROOT / r for r in a.root] or C.xc_roots(ROOT)
    try:
        d = analyse(roots, a.power_sims, a.power_boot, a.B)
    except Refused as e:
        print(f"refusing: {e}", file=sys.stderr)
        return 4
    d["settings"] = dict(B=a.B, power_sims=a.power_sims, power_boot=a.power_boot)
    out.mkdir(parents=True)
    (out / "xconfirm_analysis.json").write_text(json.dumps(d, indent=1, default=str) + "\n", encoding="utf-8")
    (out / "xconfirm_analysis.md").write_text(render(d), encoding="utf-8")
    print(f"[xconf-analyse] outcome {d['outcome']}; statement: {d.get('statement') or d.get('why_no_statement')} "
          f"({RB.rel(out)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
