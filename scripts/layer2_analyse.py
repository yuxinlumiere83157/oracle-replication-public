"""Layer-2 analysis (DD-045 memo §6 as reviewed; committed before any output of this model exists).

Input: the run's sample rows (scripts/layer2_run.py `sample_rows`) and the step status. Nothing is computed from
accuracies before the decode gate H2 (oracle_cls.aggregate.decode_gate, decoder d2) has passed: until then only
validity counts are returned (no accuracy, Δ, interval or statement).

  cell value       unweighted mean over repositories of per-repository accuracy (acc_all and acc_valid; D5)
  Δ per PV         per repository acc(CC+CA) - acc(WC+CA), averaged over repositories
  primary Δ        mean of the three per-PV Δ (per repository: mean over PVs, then over repositories)
  interval         95% percentile cluster bootstrap over repositories, B = 10,000, default_rng(20261113)
  statement        oracle_cls.stats.verdict(layer=2) class, worded with oracle_cls.layer2.STATEMENT_WORDS
                   ("... ; snapshot by inference")
  agreement        12 cells (CC+CA, WC+CA, CC+WA x PV1-3, Δ x PV1-3): CI of (ours - paper) inside [-5, +5] points ->
                   agrees; wholly outside -> differs; else undetermined (acc_all)
  RQ2              12 cells, item-level bootstrap (variants resampled independently); drop classes; no statement words
  partial cells    a cell whose step is not complete takes no part in the counts and gets no statement
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import layer2 as L  # noqa: E402
from oracle_cls import stats as S  # noqa: E402
from oracle_cls.aggregate import decode_gate  # noqa: E402

# the paper's figures (v2, GPT-4o-mini; docs/paper_notes.md l.53-55, l.65; memo §6.1), percent
PAPER = {
    ("CC+CA", 1): 51.15, ("WC+CA", 1): 44.95, ("CC+WA", 1): 57.90, ("WC+WA", 1): 83.49,
    ("CC+CA", 2): 54.46, ("WC+CA", 2): 47.36, ("CC+WA", 2): 56.21, ("WC+WA", 2): 77.01,
    ("CC+CA", 3): 60.33, ("WC+CA", 3): 46.58, ("CC+WA", 3): 66.30, ("WC+WA", 3): 77.52,
}
PAPER_OVERALL = {1: 59.26, 2: 58.48, 3: 62.53}
PAPER_DELTA = {1: 6.20, 2: 7.10, 3: 13.75}
PAPER_RQ2 = {("RQ2-original", 1): 55.20, ("RQ2-names", 1): 53.40, ("RQ2-names+vars", 1): 42.60,
             ("RQ2-original", 2): 59.50, ("RQ2-names", 2): 56.00, ("RQ2-names+vars", 2): 44.70,
             ("RQ2-original", 3): 62.50, ("RQ2-names", 3): 58.20, ("RQ2-names+vars", 3): 47.10}
PAPER_DROP = {1: 12.60, 2: 14.80, 3: 15.40}
BAND = 5.0


def step_of_cell(scen: str, pv: int) -> str:
    return L.step_of(scen, pv, False)


def _acc(rs, key):
    n = sum(1 for r in rs if r["outcome"] != "error")
    ans = sum(1 for r in rs if r["outcome"] == "answered")
    h = sum(1 for r in rs if r["hit"])
    return (h / n if n else None) if key == "acc_all" else (h / ans if ans else None)


def per_repo(rows, scen, pv, key):
    by = defaultdict(list)
    for r in rows:
        if r["scenario"] == scen and r["pv"] == pv:
            by[r["repo"]].append(r)
    return {k: v for k, v in ((repo, _acc(rs, key)) for repo, rs in by.items()) if v is not None}


def boot(vals: dict[str, float]) -> tuple[float, float] | None:
    return S.cluster_bootstrap({k: [v] for k, v in vals.items()})


def agreement(ci_pts, paper):
    if ci_pts is None:
        return "undetermined"
    lo, hi = ci_pts[0] - paper, ci_pts[1] - paper
    if -BAND <= lo and hi <= BAND:
        return "agrees"
    if lo > BAND or hi < -BAND:
        return "differs"
    return "undetermined"


def item_boot(groups: list[list[int]], signs: list[int], B=S.B_DEFAULT, seed=S.BOOT_SEED):
    """Percentile CI of sum(sign * mean(group)) with every group resampled independently at item level."""
    rng = np.random.default_rng(seed)
    est = np.zeros(B)
    for g, s in zip(groups, signs):
        a = np.asarray(g, dtype=float)
        if len(a) == 0:
            return None
        est += s * a[rng.integers(0, len(a), size=(B, len(a)))].mean(axis=1)
    return float(np.quantile(est, 0.025)), float(np.quantile(est, 0.975))


def analyse(rows: list[dict], step_status: dict[str, str]) -> dict:
    gate = decode_gate(rows) if rows else dict(passed=False, cells=[], pending_unique_answers=0, failed_cells=0)
    validity = defaultdict(lambda: defaultdict(int))
    for r in rows:
        validity[f"{r['scenario']} PV{r['pv']}"][r["outcome"]] += 1
    out = dict(h2_passed=bool(gate.get("passed")), decode_gate={k: gate.get(k) for k in
               ("passed", "pending_unique_answers", "failed_cells")}, validity={k: dict(v) for k, v in validity.items()},
               step_status=step_status)
    if not gate.get("passed"):
        out["note"] = "decode gate H2 not passed: no accuracy, Δ, interval or statement is computed (protocol §9)"
        return out
    # a step is complete when every request has its final attempt ("complete", or "complete, K of N requests without a
    # result"); a cell whose requests without a result exceed MAX_ERROR_SHARE is partial (review FR-LAYER2-RUN-PREP
    # finding 1: the runner adds it as "<scenario> PV<pv>": "incomplete: ...")
    # review FR2-LAYER2-RUN-FIX finding A: the canary step must be complete too (its records belong to the cells)
    complete = lambda s, pv: str(step_status.get(step_of_cell(s, pv), "")).split(",")[0] == "complete" and \
        str(step_status.get("canary", "")).startswith("complete") and \
        not str(step_status.get(f"{s} PV{pv}", "")).startswith("incomplete")  # noqa: E731
    cells = {}
    for (scen, pv), paper in PAPER.items():
        pr_all = per_repo(rows, scen, pv, "acc_all")
        pr_val = per_repo(rows, scen, pv, "acc_valid")
        if not pr_all:
            continue
        ci = boot(pr_all)
        ci_pts = (100 * ci[0], 100 * ci[1]) if ci else None
        c = dict(acc_all=100 * mean(pr_all.values()), acc_valid=100 * mean(pr_val.values()) if pr_val else None,
                 ci=ci_pts, paper=paper, complete=complete(scen, pv), n_repos=len(pr_all))
        if scen != "WC+WA":
            c["agreement"] = agreement(ci_pts, paper) if c["complete"] else "partial"
        cells[f"{scen} PV{pv}"] = c
    deltas, dvals = {}, {}
    for pv in L.PVS:
        a, b = per_repo(rows, "CC+CA", pv, "acc_all"), per_repo(rows, "WC+CA", pv, "acc_all")
        av, bv = per_repo(rows, "CC+CA", pv, "acc_valid"), per_repo(rows, "WC+CA", pv, "acc_valid")
        d = {k: a[k] - b[k] for k in a if k in b}
        dv = {k: av[k] - bv[k] for k in av if k in bv}
        if not d:
            continue
        dvals[pv] = (d, dv)
        ci, civ = boot(d), boot(dv)
        ok = complete("CC+CA", pv) and complete("WC+CA", pv)
        ci_pts = (100 * ci[0], 100 * ci[1]) if ci else None
        deltas[pv] = dict(delta=100 * mean(d.values()), ci=ci_pts, ci_valid=(100 * civ[0], 100 * civ[1]) if civ else None,
                          paper=PAPER_DELTA[pv], complete=ok, cls=S.verdict(ci, civ, layer=2)["key"],
                          agreement=agreement(ci_pts, PAPER_DELTA[pv]) if ok else "partial")
    out["cells"], out["delta_by_pv"] = cells, {f"PV{k}": v for k, v in deltas.items()}
    if len(dvals) == 3 and all(v["complete"] for v in deltas.values()):
        repos = sorted(set.intersection(*(set(dvals[pv][0]) for pv in L.PVS)))  # DD-058: sorted, not set order
        prim = {r: mean(dvals[pv][0][r] for pv in L.PVS) for r in repos}
        reposv = sorted(set.intersection(*(set(dvals[pv][1]) for pv in L.PVS)))  # DD-058 (hash seed under -I)
        primv = {r: mean(dvals[pv][1][r] for pv in L.PVS) for r in reposv}
        ci, civ = boot(prim), boot(primv)
        v = S.verdict(ci, civ, layer=2)
        out["primary"] = dict(delta=100 * mean(prim.values()), ci=(100 * ci[0], 100 * ci[1]) if ci else None,
                              ci_valid=(100 * civ[0], 100 * civ[1]) if civ else None, key=v["key"],
                              statement=L.STATEMENT_WORDS[v["key"]], note=v["note"])
    else:
        out["primary"] = dict(statement=None, note="primary comparison not complete: no statement (memo §6.5)")
    counted = [c["agreement"] for c in cells.values() if c.get("agreement") not in (None, "partial")] + \
        [d["agreement"] for d in deltas.values() if d["agreement"] != "partial"]
    out["agreement_counts"] = {k: counted.count(k) for k in ("agrees", "differs", "undetermined")}
    out["agreement_counts"]["of"] = 12
    out["agreement_counts"]["partial_or_missing"] = 12 - len(counted)
    # overall (not a criterion): PVs with all four scenarios complete
    ov = {}
    for pv in L.PVS:
        if all(complete(s, pv) for s in L.RQ1):
            rq1 = [r for r in rows if r["pv"] == pv and r["scenario"] in L.RQ1 and r["outcome"] != "error"]
            pooled = 100 * sum(r["hit"] for r in rq1) / len(rq1) if rq1 else None
            ov[f"PV{pv}"] = dict(pooled=pooled, paper=PAPER_OVERALL[pv],
                                 simple_mean_of_cells=mean(cells[f"{s} PV{pv}"]["acc_all"] for s in L.RQ1))
    out["overall"] = ov
    # RQ2 (secondary, descriptive)
    rq2 = {}
    for (scen, pv), paper in PAPER_RQ2.items():
        g = [int(r["hit"]) for r in rows if r["scenario"] == scen and r["pv"] == pv and r["outcome"] != "error"]
        if not g:
            continue
        ci = item_boot([g], [1])
        ok = complete(scen, pv)
        rq2[f"{scen} PV{pv}"] = dict(acc=100 * mean(g), ci=(100 * ci[0], 100 * ci[1]), paper=paper,
                                     agreement=agreement((100 * ci[0], 100 * ci[1]), paper) if ok else "partial")
    drops = {}
    for pv in L.PVS:
        o = [int(r["hit"]) for r in rows if r["scenario"] == "RQ2-original" and r["pv"] == pv and r["outcome"] != "error"]
        nv = [int(r["hit"]) for r in rows if r["scenario"] == "RQ2-names+vars" and r["pv"] == pv and r["outcome"] != "error"]
        if o and nv:
            ci = item_boot([o, nv], [1, -1])
            lo, hi = 100 * ci[0], 100 * ci[1]
            cls = "drop present" if lo > 0 else "reversed" if hi < 0 else \
                "below 3 points" if lo > -3 and hi < 3 else "inconclusive"
            ok = complete("RQ2-original", pv) and complete("RQ2-names+vars", pv)
            drops[f"PV{pv}"] = dict(drop=100 * (mean(o) - mean(nv)), ci=(lo, hi), paper=PAPER_DROP[pv], cls=cls,
                                    agreement=agreement((lo, hi), PAPER_DROP[pv]) if ok else "partial")
    out["rq2"], out["rq2_drop"] = rq2, drops
    c2 = [v["agreement"] for v in list(rq2.values()) + list(drops.values()) if v["agreement"] != "partial"]
    out["rq2_agreement_counts"] = {k: c2.count(k) for k in ("agrees", "differs", "undetermined")}
    return out


def _ci(ci):
    return "n/a" if ci is None else f"[{ci[0]:.2f}, {ci[1]:.2f}]"


def _f(x):
    return "n/a" if x is None else f"{x:.2f}"


def render(an: dict) -> list[str]:
    L2 = [f"- decode gate H2 (d2): {'passed' if an['h2_passed'] else 'NOT passed'} ({an['decode_gate']})"]
    L2 += [f"- validity {k}: {v}" for k, v in sorted(an["validity"].items())]
    if not an["h2_passed"]:
        L2.append(f"- {an['note']}")
        return L2
    p = an["primary"]
    L2.append(f"- Finding 1 (primary Δ, mean of PV1-PV3): " + (f"{p['delta']:.2f} points, CI {_ci(p['ci'])}; "
              f"statement: **{p['statement']}** {p['note']}" if p.get("statement") else p["note"]))
    for k, d in an["delta_by_pv"].items():
        L2.append(f"- Δ {k}: {d['delta']:.2f} (CI {_ci(d['ci'])}), paper {d['paper']}: {d['agreement']}")
    for k, c in an["cells"].items():
        L2.append(f"- {k}: acc_all {c['acc_all']:.2f} (CI {_ci(c['ci'])}), acc_valid {_f(c['acc_valid'])}, paper {c['paper']}"
                  + (f": {c['agreement']}" if "agreement" in c else " (not a criterion)"))
    L2.append(f"- agreement counts (of 12): {an['agreement_counts']}")
    L2.append(f"- overall (not a criterion): {an['overall']}")
    L2.append(f"- RQ2 (secondary, descriptive; extends protocol §3.3 bands to Table 2): {an['rq2_agreement_counts']}; "
              f"drops {an['rq2_drop']}")
    return L2


# ----------------------------------------------------------------------------------------------- LAYER2-GATE-FIX (E)
# Owner 2026-11-19 item 5: items memo §6 promised and analyse() above does not compute, added as pure computation from
# the same rows, descriptive only: no new class, no new statement, no agreement count. analyse() and render() above are
# unchanged (tests/test_layer2_gate_fix.py compares them with their behaviour before this change); the runner calls
# descriptive() only when the decode gate H2 has passed. Every bootstrap here walks repositories in sorted order.
PAPER_TABLE4 = {1: 54.72, 2: 55.10, 3: 63.39}   # Table 4 "correct-code only", GPT-4o-mini (memo §6.1; paper_notes l.88)
NOT_DONE = (
    ("difference from the paper for the acceptance rate (S1)", "the paper prints no acceptance rate; deriving one from "
     "Table 1 (100 - accuracy for the WA scenarios) assumes every answer of the paper was decoded, an assumption, not "
     "a computation from our outputs"),
    ("an interval for S2 (Overall highest at PV3)", "the memo registers S2 as a yes / no on the Overall values; an "
     "interval for a maximum over three PVs is not defined in the memo, the protocol or the code"),
    ("refusal categories", "the provider returns no refusal category (message.refusal is free text); refusals are "
     "counted by channel (message.refusal, finish_reason content_filter) instead"),
)


def _complete(step_status: dict, s: str, pv: int) -> bool:
    """The same completeness rule as analyse() (its lambda, written out)."""
    return str(step_status.get(step_of_cell(s, pv), "")).split(",")[0] == "complete" and \
        str(step_status.get("canary", "")).startswith("complete") and \
        not str(step_status.get(f"{s} PV{pv}", "")).startswith("incomplete")


def _by_repo(rows, scens, pv) -> dict[str, list[dict]]:
    by = defaultdict(list)
    for r in rows:
        if r["scenario"] in scens and r["pv"] == pv:
            by[r["repo"]].append(r)
    return {k: by[k] for k in sorted(by)}


def _counts(rs, key) -> tuple[int, int]:
    """(hits, denominator) of acc_all (non-error rows) or acc_valid (answered rows), as _acc above."""
    h = sum(1 for r in rs if r["hit"])
    d = sum(1 for r in rs if r["outcome"] != "error") if key == "acc_all" else \
        sum(1 for r in rs if r["outcome"] == "answered")
    return h, d


def _accept(rs, key) -> tuple[int, int]:
    """(answers decoded "correct", denominator): the acceptance rate of S1 (protocol §1)."""
    a = sum(1 for r in rs if r["outcome"] == "answered" and r.get("decoded") == "correct")
    d = sum(1 for r in rs if r["outcome"] != "error") if key == "acc_all" else \
        sum(1 for r in rs if r["outcome"] == "answered")
    return a, d


def _pts(ci):
    return None if ci is None else (100 * ci[0], 100 * ci[1])


def _minus(ci, paper):
    return None if ci is None else (ci[0] - paper, ci[1] - paper)


def ratio_cluster_boot(per_repo: dict[str, tuple[int, int]], B=S.B_DEFAULT, seed=S.BOOT_SEED):
    """Items pooled over repositories (sum of hits / sum of denominators), percentile CI of a one-stage bootstrap over
    repositories (memo §6.2 interval applied to a pooled value)."""
    v = [(h, d) for h, d in per_repo.values() if d]
    if len(v) < 2:
        return None
    h, d = np.array([x[0] for x in v], float), np.array([x[1] for x in v], float)
    idx = np.random.default_rng(seed).integers(0, len(v), size=(B, len(v)))
    est = h[idx].sum(axis=1) / d[idx].sum(axis=1)
    return float(np.quantile(est, 0.025)), float(np.quantile(est, 0.975))


def fixed_repo_boot(groups: dict[str, list[tuple[float, int, int]]], B=S.B_DEFAULT, seed=S.BOOT_SEED):
    """Sensitivity interval registered in memo §6.2 ("repositories fixed, items resampled within each"): per repository
    sum over its groups of weight x (mean of its 0/1 items resampled with replacement), then the mean over
    repositories. The mean of n 0/1 items drawn with replacement is Binomial(n, h/n) / n, drawn as such."""
    reps = {k: v for k, v in sorted(groups.items()) if v and all(d for _w, _h, d in v)}
    if not reps:
        return None
    rng = np.random.default_rng(seed)
    acc = np.zeros(B)
    for v in reps.values():
        for w, h, d in v:
            acc += w * rng.binomial(d, h / d, size=B) / d
    est = acc / len(reps)
    return float(np.quantile(est, 0.025)), float(np.quantile(est, 0.975))


def descriptive(rows: list[dict], step_status: dict[str, str], an: dict) -> dict:
    """Memo §6.2 / §6.3 item 3 / §6.6 / §6.7 items analyse() does not compute; shown, never a criterion."""
    if not an.get("h2_passed"):
        return dict(note="decode gate H2 not passed: nothing descriptive beyond the validity counts")
    from oracle_cls.aggregate import stats as cell_stats
    out = dict(note="descriptive, shown and not a criterion: no class, no statement, no agreement count "
                    "(memo §6.3 item 3; owner 2026-11-19 item 5)")
    # per cell: n, errors, answered, refusals (by channel), truncated, unparsed, coverage (memo §6.2; protocol §3.1)
    val = {}
    for scen in L.RQ1 + L.RQ2:
        for pv in L.PVS:
            rs = [r for r in rows if r["scenario"] == scen and r["pv"] == pv]
            if not rs:
                continue
            st = cell_stats(rs)
            ref = [r for r in rs if r["outcome"] == "refusal"]
            val[f"{scen} PV{pv}"] = dict(
                n_total=st["n_total"], errors=st["errors"], n=st["n"], answered=st["answered"],
                unparsed=st["unparsed"], refusals=st["refusals"], truncated=st["truncated"], coverage=st["coverage"],
                refusals_by_channel=dict(
                    content_filter=sum(1 for r in ref if r.get("stop_reason") == "content_filter"),
                    message_refusal=sum(1 for r in ref if r.get("stop_reason") != "content_filter")))
    out["cell_validity"] = val
    # Overall (Eq. 1) under both poolings, with intervals and the difference from the paper (memo §6.3 item 3, §6.6)
    ov = {}
    for pv in L.PVS:
        if not all(_complete(step_status, s, pv) for s in L.RQ1):
            continue
        per = {k: _counts(v, "acc_all") for k, v in _by_repo(rows, L.RQ1, pv).items()}
        per = {k: v for k, v in per.items() if v[1]}
        if not per:
            continue
        rm = {k: h / d for k, (h, d) in per.items()}
        pooled = 100 * sum(h for h, _ in per.values()) / sum(d for _, d in per.values())
        repo_mean = 100 * mean(rm.values())
        ci_rm, ci_po = _pts(boot(rm)), _pts(ratio_cluster_boot(per))
        paper = PAPER_OVERALL[pv]
        cells = an.get("cells") or {}
        simple = mean(cells[f"{s} PV{pv}"]["acc_all"] for s in L.RQ1) if all(
            f"{s} PV{pv}" in cells for s in L.RQ1) else None
        paper_simple = mean(PAPER[(s, pv)] for s in L.RQ1)
        ov[f"PV{pv}"] = dict(
            pooled=pooled, ci_pooled=ci_po, repo_mean=repo_mean, ci_repo_mean=ci_rm, paper=paper,
            diff_pooled=pooled - paper, ci_diff_pooled=_minus(ci_po, paper), diff_repo_mean=repo_mean - paper,
            ci_diff_repo_mean=_minus(ci_rm, paper), simple_mean_of_cells=simple,
            gap_pooled=None if simple is None else pooled - simple,
            gap_repo_mean=None if simple is None else repo_mean - simple,
            paper_gap=PAPER_OVERALL[pv] - paper_simple)
    out["overall"] = ov
    # S2: is Overall highest at PV3 (memo §6.3 item 3: only if the tail ran, i.e. Overall exists at every PV)
    if all(f"PV{pv}" in ov for pv in L.PVS):
        out["s2_overall_highest_at_pv3"] = {
            k: ov["PV3"][k] > max(ov["PV1"][k], ov["PV2"][k]) for k in ("pooled", "repo_mean")}
    else:
        out["s2_overall_highest_at_pv3"] = "not computed: Overall is not complete at every PV"
    # S1: acceptance rate (share of answers decoded "correct") per RQ1 scenario x PV, repository mean
    s1 = {}
    for scen in L.RQ1:
        for pv in L.PVS:
            by = _by_repo(rows, (scen,), pv)
            ra = {k: a / d for k, (a, d) in ((k, _accept(v, "acc_all")) for k, v in by.items()) if d}
            rv = {k: a / d for k, (a, d) in ((k, _accept(v, "acc_valid")) for k, v in by.items()) if d}
            if ra:
                s1[f"{scen} PV{pv}"] = dict(acceptance_all=100 * mean(ra.values()), ci_all=_pts(boot(ra)),
                                            acceptance_valid=100 * mean(rv.values()) if rv else None,
                                            complete=_complete(step_status, scen, pv))
    out["s1_acceptance"] = s1
    # Table 4 column "correct-code only" (CC+CA and CC+WA together), acc_all; shown value = repository mean, sensitivity
    # row = pooled over items (check F5 of the plan reading; the paper defines no aggregation)
    t4 = {}
    for pv in L.PVS:
        if not (_complete(step_status, "CC+CA", pv) and _complete(step_status, "CC+WA", pv)):
            continue
        per = {k: _counts(v, "acc_all") for k, v in _by_repo(rows, ("CC+CA", "CC+WA"), pv).items()}
        per = {k: v for k, v in per.items() if v[1]}
        if not per:
            continue
        rm = {k: h / d for k, (h, d) in per.items()}
        val_rm = 100 * mean(rm.values())
        val_po = 100 * sum(h for h, _ in per.values()) / sum(d for _, d in per.values())
        ci_rm, ci_po = _pts(boot(rm)), _pts(ratio_cluster_boot(per))
        paper = PAPER_TABLE4[pv]
        t4[f"PV{pv}"] = dict(
            shown=dict(reading="repository mean", value=val_rm, ci=ci_rm, paper=paper, diff=val_rm - paper,
                       ci_diff=_minus(ci_rm, paper)),
            sensitivity=dict(reading="pooled over items", value=val_po, ci=ci_po, paper=paper, diff=val_po - paper,
                             ci_diff=_minus(ci_po, paper)))
    out["table4_correct_code_only"] = t4
    # sensitivity interval with repositories fixed (memo §6.2): 12 Table 1 cells (acc_all), Δ per PV, primary Δ
    sens = dict(note="sensitivity, reported and not used for any class or statement (memo §6.2)", cells={}, delta={})
    for scen in L.RQ1:
        for pv in L.PVS:
            g = {k: [(1.0, *_counts(v, "acc_all"))] for k, v in _by_repo(rows, (scen,), pv).items()}
            if g:
                sens["cells"][f"{scen} PV{pv}"] = _pts(fixed_repo_boot(g))
    dg = {key: {} for key in ("acc_all", "acc_valid")}
    for key in dg:
        for pv in L.PVS:
            cc, wc = _by_repo(rows, ("CC+CA",), pv), _by_repo(rows, ("WC+CA",), pv)
            g = {k: [(1.0, *_counts(cc[k], key)), (-1.0, *_counts(wc[k], key))] for k in cc if k in wc}
            dg[key][pv] = {k: v for k, v in g.items() if all(d for _w, _h, d in v)}
            if dg[key][pv]:
                sens["delta"].setdefault(f"PV{pv}", {})[key] = _pts(fixed_repo_boot(dg[key][pv]))
    if an.get("primary", {}).get("statement"):
        for key in dg:
            repos = set.intersection(*(set(dg[key][pv]) for pv in L.PVS)) if all(dg[key].values()) else set()
            g = {k: [(w / 3, h, d) for pv in L.PVS for (w, h, d) in dg[key][pv][k]] for k in sorted(repos)}
            sens.setdefault("primary", {})[key] = _pts(fixed_repo_boot(g)) if g else None
    out["sensitivity_fixed_repos"] = sens
    out["rq2_note"] = "GitBug-Java clustering by project is not modelled: item-level bootstrap (memo §6.4)"
    out["not_done"] = [dict(item=i, reason=r) for i, r in NOT_DONE]
    return out


def render_descriptive(an: dict, desc: dict) -> list[str]:
    """Lines printed after render(): items analyse() computes but render() does not print (per-PV Δ classes, the 9 RQ2
    cells, the clustering note; memo §6.3 item 1, §6.4) and the descriptive items above."""
    if not an.get("h2_passed"):
        return []
    out = ["", "## Shown, not a criterion (memo §6.3 item 3, §6.4, §6.6, §6.7; no statement word; the per-PV Δ classes, the RQ2 bands and drop classes are those `analyse()` already computes, and are not counted)", ""]
    for k, d in an.get("delta_by_pv", {}).items():
        out.append(f"- Δ {k} class (shown; not used for the statement): {d['cls']}")
    for k, c in an.get("rq2", {}).items():
        out.append(f"- RQ2 {k}: acc_all {c['acc']:.2f} (CI {_ci(c['ci'])}), paper {c['paper']}: {c['agreement']}")
    for k, d in an.get("rq2_drop", {}).items():
        out.append(f"- RQ2 drop {k}: {d['drop']:.2f} (CI {_ci(d['ci'])}), paper {d['paper']}: {d['cls']}; "
                   f"{d['agreement']}")
    out.append(f"- {desc['rq2_note']}")
    for k, v in desc.get("cell_validity", {}).items():
        out.append(f"- validity {k}: n {v['n']} (errors {v['errors']} excluded), answered {v['answered']}, unparsed "
                   f"{v['unparsed']}, refusals {v['refusals']} {v['refusals_by_channel']}, truncated {v['truncated']}, "
                   f"coverage {_f(None if v['coverage'] is None else 100 * v['coverage'])}")
    for k, o in desc.get("overall", {}).items():
        out.append(f"- Overall {k}: pooled (Eq. 1) {o['pooled']:.2f} (CI {_ci(o['ci_pooled'])}), repository mean "
                   f"{o['repo_mean']:.2f} (CI {_ci(o['ci_repo_mean'])}); paper {o['paper']}; ours - paper: pooled "
                   f"{o['diff_pooled']:.2f} (CI {_ci(o['ci_diff_pooled'])}), repository mean {o['diff_repo_mean']:.2f} "
                   f"(CI {_ci(o['ci_diff_repo_mean'])}); Overall - simple mean of the four cells: pooled "
                   f"{_f(o['gap_pooled'])}, repository mean {_f(o['gap_repo_mean'])}, paper {o['paper_gap']:.2f}")
    out.append(f"- S2, Overall highest at PV3: {desc.get('s2_overall_highest_at_pv3')}")
    for k, v in desc.get("s1_acceptance", {}).items():
        out.append(f"- S1 acceptance {k}: {v['acceptance_all']:.2f} of non-error rows (CI {_ci(v['ci_all'])}), "
                   f"{_f(v['acceptance_valid'])} of answered" + ("" if v["complete"] else " (partial)"))
    for k, t in desc.get("table4_correct_code_only", {}).items():
        a, b = t["shown"], t["sensitivity"]
        out.append(f"- Table 4 correct-code only {k}: {a['value']:.2f} ({a['reading']}; CI {_ci(a['ci'])}), paper "
                   f"{a['paper']}, ours - paper {a['diff']:.2f} (CI {_ci(a['ci_diff'])}); sensitivity "
                   f"({b['reading']}) {b['value']:.2f} (CI {_ci(b['ci'])}), ours - paper {b['diff']:.2f}")
    s = desc.get("sensitivity_fixed_repos", {})
    out.append(f"- sensitivity, repositories fixed and items resampled within each (not used): cells "
               f"{ {k: _ci(v) for k, v in s.get('cells', {}).items()} }; Δ "
               f"{ {k: {m: _ci(c) for m, c in v.items()} for k, v in s.get('delta', {}).items()} }; primary "
               f"{ {m: _ci(c) for m, c in (s.get('primary') or {}).items()} }")
    for x in desc.get("not_done", []):
        out.append(f"- not computed: {x['item']} ({x['reason']})")
    return out
