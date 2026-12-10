"""FRESH-AMEND: the pre-specified analysis of the fresh probe (docs/fresh_exec_rules.md amendment 9, which replaces the
reading rules of amendment 7 where they differ; docs/fresh_probe.md §7). Model-free: it reads run outputs only.

  .venv/bin/python -I scripts/analyse_fresh.py run --run haiku=<run dir> [--run sonnet=<dir>] [--run opus=<dir>] \
      --out <dir>          # <run dir> = runs/<date>/paid/fresh-<tier>/fresh/run (samples.tsv, decode gate, manifest)
  .venv/bin/python -I scripts/analyse_fresh.py sets       # the analysis sets of the unit file (JSON on stdout)
  .venv/bin/python -I scripts/analyse_fresh.py simulate   # null size / power at the real cluster sizes (JSON on stdout)

Rules (amendment 9; every number below is fixed before any fresh or control output exists):
  units     matched units of runs/2026-11-14/fresh_rev/probe_batch_items.jsonl (a fresh pair + its control pair of the
            same repository, type and position); cluster key = `fresh_gh_repo` (the item field `repo` differs between
            the strata: fresh-apache-commons-cli vs control-apache-commons-cli).
  y         y(i, p) = 1 if item i at PV p is answered and decoded "correct" (both CA items carry the label correct, so
            y is acceptance); refusal, truncated and unparsed count as y = 0 (acc_all).
  score     for two items a, b: s(a, b) = mean over the usable PVs p in {1, 2, 3} of y(a, p) - y(b, p); usable under
            acc_all = neither item has outcome "error" at p; under acc_valid = both answered (stats.pair_scores).
  CC+CA     on all 41 matched units: d_u = s(fresh CC+CA, control CC+CA); D_r = mean of d_u over repository r;
            estimate = (1/R) sum_r D_r (repository-weighted; the unit-weighted mean is printed beside it). Gate: the
            exact two-sided cluster-level sign-flip test (stats.sign_flip_test, all 2^R sign vectors, no resampling,
            no seed); with 7 clusters the smallest attainable p is 2/128. Statement "fresh lower / higher than the
            matched control, for this contemporary model" only if p <= 0.05 under acc_all AND the acc_valid test gives
            the same class (protocol §3.2 rule); else "inconclusive" ("inconclusive (missing-output sensitive)" when the
            two measures differ); below 6 clusters no 5% statement is attainable -> "inconclusive (fewer than 6
            clusters)".
  paired    DESCRIPTIVE ONLY (at most 5 clusters: the sign-flip floor is 2/32 = 6.25%): on the matched paired units
            whose fresh AND control pair are single-method (6 units, 3 repositories): dd_u = s(fresh CC+CA, fresh WC+CA)
            - s(control CC+CA, control WC+CA); estimate = (1/R) sum_r mean_r(dd_u). Estimate, per-pair and
            per-repository tables, no test, no interval, no direction words. All 18 matched paired units are listed
            per pair with both single-method flags; mixed-class pairs are not summarised.
  primary   exactly six primary statements: {haiku, sonnet, opus} x {CC+CA, paired}; a tier that was not run (e.g.
            fresh-opus below its floor) keeps its two rows as "not run". Sensitivity subsets get estimates and counts
            only (no test) and never upgrade, replace or reword a primary statement.
  gate H2   a run whose latest decode gate failed (batches.h2_passed), whose model is not the tier's model, or whose
            analysis rules were committed after its first batch submission gets estimates labelled EXPLORATORY and no
            statement.
  template  amendment 10 (PAID-FORMAT, DD-103): a run whose run_manifest.json prompt.version is not cls-v2 gets
            estimates labelled EXPLORATORY and no statement; the pre-specification check also requires the commit that
            added amendment 10 to be older than the run's first submission; runs of different template versions in
            one analysis stop it with one line (cls-v1 and cls-v2 rows are never pooled; D23).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from oracle_cls import aggregate, stats  # noqa: E402
from oracle_cls import batches as B  # noqa: E402
from oracle_cls.template_versions import exploratory_problem, mixed_versions, run_template  # noqa: E402

UNIT_FILE = ROOT / B.ITEM_FILES["fresh"]
TIERS = {"haiku": B.HAIKU, "sonnet": B.SONNET, "opus": B.OPUS}
ESTIMANDS = ("cc_ca", "paired")
PVS = (1, 2, 3)
ALPHA = 0.05
MIN_CLUSTERS_FOR_TEST = 6          # 2 / 2^6 = 3.1% <= 5%; with 5 clusters the floor is 6.25%
AMEND_MARKER = "9. 2026-11-14, FRESH-AMEND"   # heading of amendment 9 in docs/fresh_exec_rules.md
AMEND10_MARKER = "10. 2026-12-01, PAID-FORMAT"  # heading of amendment 10 (template cls-v2 and the pilot2 prerequisites)
AMEND11_MARKER = "11. 2026-12-01, PAID-PERMODEL"  # heading of amendment 11 (own-tier cls-v2 pilot prerequisite; D24)
FRESH_TEMPLATE = "cls-v2"  # amendment 10 (a): every fresh batch renders fresh and control items with this template
SIM_SEED = 20261114
FRESH_SENTENCE = ("Test record and fixed method first committed on the default branch after 2026-06-30; class context, "
                  "and {wc} the pre-fix method, are older; cutoff documented to the month only.")
WORDS = {
    "lower": "fresh lower than the matched pre-cutoff control, for this contemporary model (descriptive; not "
             "attributed to contamination alone; not compared with the paper)",
    "higher": "fresh higher than the matched pre-cutoff control, for this contemporary model (descriptive; not "
              "attributed to contamination alone; not compared with the paper)",
    "inconclusive": "inconclusive for this contemporary model",
    "missing": "inconclusive for this contemporary model (missing-output sensitive: acc_all and acc_valid differ)",
    "few_clusters": "inconclusive for this contemporary model (fewer than 6 clusters: no 5% statement attainable)",
    "descriptive": "descriptive only (at most 5 clusters: no 5% statement attainable; amendment 9)",
    "not_run": "not run",
}


# ----------------------------------------------------------------------------- units and analysis sets
def load_units(path: Path = UNIT_FILE) -> list[dict]:
    """Units in file order: unit, repo (= fresh_gh_repo of both strata), type, fresh {cc, wc}, control {cc, wc} | None."""
    by: dict[int, dict] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        it = json.loads(line)
        u = by.setdefault(it["fresh_unit"], dict(unit=it["fresh_unit"], repo=it["fresh_gh_repo"], type=it["fresh_set"],
                                                 fresh=None, control=None))
        if it["fresh_gh_repo"] != u["repo"] or it["fresh_set"] != u["type"]:
            raise ValueError(f"unit {u['unit']}: strata differ in repository or type")
        side = "control" if it["fresh_dataset"] == "fresh-control-v1" else "fresh"
        u[side] = u[side] or {}
        u[side]["cc" if it["scenario"] == "CC+CA" else "wc"] = it
    for u in by.values():
        u["matched"] = u["control"] is not None
        for side in ("fresh", "control"):
            if u[side] is not None:
                u[side].setdefault("wc", None)
    return list(by.values())


def single_method(it: dict) -> bool:
    return int(it["fresh_methods_changed_in_class"]) == 1


def unflagged(*its: dict) -> bool:
    return all(it["fresh_static_arity_matches"] is not False and it["fresh_static_prefix_balanced"] is not False
               for it in its)


def analysis_sets(units: list[dict]) -> dict:
    """Primary sets, the per-pair listing and the named sensitivity subsets (unit ids), fixed by amendment 9."""
    matched = [u for u in units if u["matched"]]
    paired_all = [u for u in matched if u["type"] == "paired"]
    paired = [u for u in paired_all if single_method(u["fresh"]["cc"]) and single_method(u["control"]["cc"])]
    ids = lambda us: [u["unit"] for u in us]  # noqa: E731
    f = lambda u: u["fresh"]["cc"]  # noqa: E731
    sens_cc = {
        "k4_concordant": [u for u in matched if f(u)["fresh_k4"] == u["control"]["cc"]["fresh_k4"]],
        "repo_capped": [u for u in matched if f(u)["fresh_repo_capped"]],
        "no_july_2026": [u for u in matched if not f(u)["fresh_july_2026"]],
        "no_static_flags": [u for u in matched if unflagged(f(u), u["control"]["cc"])],
    }
    for k4 in ("pass", "fail", "wc_not_built", "flaky"):  # the fresh_k4 stratifier (fresh side's value)
        sel = [u for u in matched if f(u)["fresh_k4"] == k4]
        if sel:
            sens_cc[f"stratum_fresh_k4_{k4}"] = sel
    sens_p = {
        "repo_capped": [u for u in paired if f(u)["fresh_repo_capped"]],
        "no_july_2026": [u for u in paired if not f(u)["fresh_july_2026"]],
        "no_static_flags": [u for u in paired if unflagged(u["fresh"]["cc"], u["fresh"]["wc"], u["control"]["cc"],
                                                           u["control"]["wc"])],
        "strict_k4": [u for u in paired if u["fresh"]["wc"]["fresh_exec_wc_strict"]
                      and u["control"]["wc"]["fresh_exec_wc_strict"]],
        "wc_mut_in_cutoff_snapshot": [u for u in paired if u["fresh"]["wc"]["fresh_wc_mut_in_cutoff_snapshot"]],
        "wc_mut_not_in_cutoff_snapshot": [u for u in paired
                                          if not u["fresh"]["wc"]["fresh_wc_mut_in_cutoff_snapshot"]],
    }
    return dict(cc_ca=ids(matched), paired=ids(paired), paired_listing=ids(paired_all),
                fresh_cc_ca_all=ids(units), fresh_paired_single_method=ids(
                    [u for u in units if u["type"] == "paired" and single_method(u["fresh"]["cc"])]),
                sensitivity=dict(cc_ca={k: ids(v) for k, v in sens_cc.items()},
                                 paired={k: ids(v) for k, v in sens_p.items()}))


def cluster_sizes(units: list[dict], ids: list[int]) -> list[int]:
    c = Counter(u["repo"] for u in units if u["unit"] in set(ids))
    return sorted(c.values(), reverse=True)


# ----------------------------------------------------------------------------- scores
def index_rows(rows: list[dict]) -> dict:
    return {(str(r["id"]), int(r["pv"])): r for r in rows}


def pair_score(idx: dict, a: str, b: str, measure: str, pvs=PVS) -> float | None:
    """s(a, b): the protocol pair score with item a in the CC role and item b in the WC role (stats.pair_scores)."""
    diffs = []
    for pv in pvs:
        ra, rb = idx.get((a, pv)), idx.get((b, pv))
        if ra is None or rb is None:
            continue
        oa, ob = stats._outcome(ra), stats._outcome(rb)
        if "error" in (oa, ob):
            continue
        if measure == "valid" and (oa != "answered" or ob != "answered"):
            continue
        diffs.append(stats._hit(ra) - stats._hit(rb))
    return mean(diffs) if diffs else None


def unit_value(u: dict, estimand: str, idx: dict, measure: str, pvs=PVS) -> dict | None:
    if estimand == "cc_ca":
        d = pair_score(idx, u["fresh"]["cc"]["id"], u["control"]["cc"]["id"], measure, pvs)
        return None if d is None else dict(d=d)
    if estimand == "paired":
        df = pair_score(idx, u["fresh"]["cc"]["id"], u["fresh"]["wc"]["id"], measure, pvs)
        dc = pair_score(idx, u["control"]["cc"]["id"], u["control"]["wc"]["id"], measure, pvs)
        return None if df is None or dc is None else dict(d=df - dc, delta_fresh=df, delta_control=dc)
    if estimand == "fresh_acceptance":   # standalone fresh description: y of the fresh CC+CA item alone
        vals = [stats._hit(idx[(u["fresh"]["cc"]["id"], pv)]) for pv in pvs if (u["fresh"]["cc"]["id"], pv) in idx
                and _usable_one(idx[(u["fresh"]["cc"]["id"], pv)], measure)]
        return dict(d=mean(vals)) if vals else None
    if estimand == "fresh_paired":
        d = pair_score(idx, u["fresh"]["cc"]["id"], u["fresh"]["wc"]["id"], measure, pvs)
        return None if d is None else dict(d=d)
    raise KeyError(estimand)


def _usable_one(r: dict, measure: str) -> bool:
    oc = stats._outcome(r)
    return oc != "error" and (measure == "all" or oc == "answered")


def summarise(units: list[dict], ids: list[int], estimand: str, idx: dict, measure: str, test: bool,
              pvs=PVS) -> dict:
    sel = [u for u in units if u["unit"] in set(ids)]
    per_unit, by_repo = {}, defaultdict(list)
    for u in sel:
        v = unit_value(u, estimand, idx, measure, pvs)
        if v is None:
            continue
        per_unit[u["unit"]] = v
        by_repo[u["repo"]].append(v["d"])
    by_repo = dict(by_repo)
    n = sum(len(v) for v in by_repo.values())
    out = dict(n_units_listed=len(sel), n_units_used=n, n_clusters=len(by_repo),
               estimate=stats.estimate(by_repo), pooled=mean([d for v in by_repo.values() for d in v]) if n else None,
               largest_cluster_share=(max(len(v) for v in by_repo.values()) / n) if n else None,
               per_repo={r: dict(n=len(v), mean=mean(v)) for r, v in sorted(by_repo.items())}, per_unit=per_unit)
    if estimand in ("cc_ca", "paired"):
        cls_mut = lambda side: len({(Path(u[side]["cc"]["fresh_main_path"]).stem, u[side]["cc"]["fresh_mut_name"])  # noqa: E731
                                    for u in sel if u["unit"] in per_unit})
        out.update(distinct_class_mut_fresh=cls_mut("fresh"), distinct_class_mut_control=cls_mut("control"))
    if test:
        out["test"] = stats.sign_flip_test(by_repo)
    return out


def classify_test(s: dict) -> str:
    t = s.get("test")
    if not t or s["n_clusters"] < MIN_CLUSTERS_FOR_TEST:
        return "few_clusters"
    if t["p"] <= ALPHA and s["estimate"] is not None and s["estimate"] != 0:
        return "lower" if s["estimate"] < 0 else "higher"
    return "inconclusive"


def statement(estimand: str, res: dict, allowed: bool) -> dict:
    if estimand == "paired":
        return dict(key="descriptive", words=WORDS["descriptive"])
    a, v = classify_test(res["all"]), classify_test(res["valid"])
    key = a if a == v else "missing"   # e.g. acc_valid loses repositories to missing outputs: missing-output sensitive
    if not allowed:
        return dict(key=None, words="EXPLORATORY: no statement (see reasons)", acc_all_class=a, acc_valid_class=v)
    return dict(key=key, words=WORDS[key], acc_all_class=a, acc_valid_class=v)


# ----------------------------------------------------------------------------- gate, provenance, pre-specification
def run_gate(run: Path, rows: list[dict]) -> dict:
    """Decode gate H2 as the protocol reads it: the latest result under the current decoder (batches.h2_passed) for a
    run with a run_manifest.json (every paid / mock-as run); else the run's decode_gate.json; else computed."""
    if (run / "run_manifest.json").exists():
        ok, why = B.h2_passed(run)
        return dict(passed=ok, source=why)
    if (run / "decode_gate.json").exists():
        g = json.loads((run / "decode_gate.json").read_text())
        return dict(passed=bool(g.get("passed")), source=str(run / "decode_gate.json"))
    g = aggregate.decode_gate(rows)
    return dict(passed=bool(g["passed"]), source="computed from samples.tsv (no decode_gate.json)")


def _git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def first_commit(*args: str) -> dict | None:
    out = _git("log", "--reverse", "--format=%H %cI", *args)
    if not out:
        return None
    h, t = out.splitlines()[0].split(" ", 1)
    return dict(commit=h, time=t)


def run_started(run: Path) -> str | None:
    """Earliest submission time of the run: first batch id record (batch_ids.jsonl `t`), else run_manifest run_date."""
    ts = []
    if (run / "batch_ids.jsonl").exists():
        for line in (run / "batch_ids.jsonl").read_text().splitlines():
            if line.strip() and json.loads(line).get("t"):
                ts.append(json.loads(line)["t"])
    if not ts and (run / "run_manifest.json").exists():
        rd = json.loads((run / "run_manifest.json").read_text()).get("run_date")
        if rd:
            ts.append(rd)
    return min(ts, key=dt.datetime.fromisoformat) if ts else None


def prespecification(run: Path) -> dict:
    """Pre-specification order from git commit times: the commit that added amendment 9, the commit that added
    amendment 10 (PAID-FORMAT), the commit that added amendment 11 (PAID-PERMODEL) and the first commit of this script
    must all be older than the run's first batch submission. ok None = not checkable (no git history of amendment 9 or
    of this script, or no submission time in the run); with those checkable, a missing amendment-10 or amendment-11
    commit fails the check."""
    amend = first_commit("-S", AMEND_MARKER, "--", "docs/fresh_exec_rules.md")
    amend10 = first_commit("-S", AMEND10_MARKER, "--", "docs/fresh_exec_rules.md")
    amend11 = first_commit("-S", AMEND11_MARKER, "--", "docs/fresh_exec_rules.md")
    script = first_commit("--diff-filter=A", "--", "scripts/analyse_fresh.py")
    started = run_started(run)
    ok = None
    if amend and script and started:
        t0 = dt.datetime.fromisoformat(started)
        ok = dt.datetime.fromisoformat(amend["time"]) < t0 and dt.datetime.fromisoformat(script["time"]) < t0 \
            and amend10 is not None and dt.datetime.fromisoformat(amend10["time"]) < t0 \
            and amend11 is not None and dt.datetime.fromisoformat(amend11["time"]) < t0
    return dict(amendment_commit=amend, amendment10_commit=amend10, amendment11_commit=amend11,
                script_first_commit=script,
                run_first_submission=started, ok=ok)


def stratum_tables(units: list[dict], ids: list[int], rows: list[dict]) -> dict:
    """acc_all / acc_valid / coverage with denominators and refusals by category, per stratum and role (PVs pooled)."""
    want: dict[str, tuple[str, str]] = {}
    for u in units:
        if u["unit"] not in set(ids):
            continue
        for side in ("fresh", "control"):
            for role in ("cc", "wc"):
                it = (u[side] or {}).get(role)
                if it is not None:
                    want[it["id"]] = (side, it["scenario"])
    groups = defaultdict(list)
    for r in rows:
        if str(r["id"]) in want and int(r["pv"]) in PVS:
            groups[want[str(r["id"])]].append(r)
    out = {}
    for (side, scen), rs in sorted(groups.items()):
        st = aggregate.stats(rs)
        st["refusal_categories"] = dict(Counter(str(r.get("refusal_category") or "none") for r in rs
                                                if stats._outcome(r) == "refusal"))
        out[f"{side} {scen}"] = st
    return out


def wc_count(units: list[dict], ids: list[int]) -> str:
    sel = [u for u in units if u["unit"] in set(ids) and u["fresh"]["wc"] is not None]
    if not sel:
        return "in most pairs"
    k = sum(1 for u in sel if u["fresh"]["wc"]["fresh_wc_mut_in_cutoff_snapshot"])
    return f"in {k} of {len(sel)} pairs"


# ----------------------------------------------------------------------------- one tier
def analyse_tier(tier: str, run: Path | None, units: list[dict], sets: dict) -> dict:
    if run is None:
        return dict(tier=tier, model=TIERS[tier], run=None, status="not run",
                    statements={e: dict(key="not_run", words=WORDS["not_run"]) for e in ESTIMANDS})
    from analyse_pairs import load_samples  # noqa: PLC0415  (same samples.tsv reader as the protocol analysis)
    rows_all = load_samples(run)
    want = {it["id"] for u in units for side in ("fresh", "control") if u[side] for it in u[side].values() if it}
    rows = [r for r in rows_all if str(r["id"]) in want]
    models = sorted({r["model"] for r in rows})
    if len(models) != 1:
        raise SystemExit(f"{run}: expected one model in samples.tsv, found {models}")
    gate = run_gate(run, rows)
    pre = prespecification(run)
    reasons = []
    if not gate["passed"]:
        reasons.append(f"decode gate H2 not passed ({gate['source']})")
    if models[0] != TIERS[tier]:
        reasons.append(f"run model {models[0]} is not the {tier} tier's model {TIERS[tier]}")
    if pre["ok"] is False:
        reasons.append("analysis rules (amendment 9 / amendment 10 / amendment 11 / this script) were committed after "
                       "the run's first submission")
    tmpl = run_template(run)[0]
    if tmpl != FRESH_TEMPLATE:
        reasons.append(f"run records template {tmpl or 'none (no run_manifest.json)'}, not {FRESH_TEMPLATE} "
                       "(amendment 10)")
    allowed = not reasons
    idx = index_rows(rows)
    res = dict(tier=tier, model=TIERS[tier], run_model=models[0], run=B.rel(run), status="run", template=tmpl,
               samples=len(rows), samples_outside_unit_file=len(rows_all) - len(rows), decode_gate=gate,
               prespecification=pre, exploratory=not allowed, exploratory_reasons=reasons, primary={},
               statements={}, sensitivity={}, standalone_fresh={}, per_pv={})
    for e in ESTIMANDS:
        res["primary"][e] = {m: summarise(units, sets[e], e, idx, m, test=(e == "cc_ca")) for m in ("all", "valid")}
        res["statements"][e] = statement(e, res["primary"][e], allowed)
        res["per_pv"][e] = {pv: summarise(units, sets[e], e, idx, "all", test=False, pvs=(pv,))["estimate"]
                            for pv in PVS}
        res["sensitivity"][e] = {name: {m: summarise(units, ids, e, idx, m, test=False) for m in ("all", "valid")}
                                 for name, ids in sets["sensitivity"][e].items()}
    res["standalone_fresh"] = {
        "fresh_cc_ca_acceptance (103 units)": summarise(units, sets["fresh_cc_ca_all"], "fresh_acceptance", idx, "all",
                                                         test=False),
        "fresh_paired_delta_single_method": summarise(units, sets["fresh_paired_single_method"], "fresh_paired", idx,
                                                      "all", test=False)}
    by_id = {u["unit"]: u for u in units}
    res["listing"] = {e: {uid: unit_value(by_id[uid], e, idx, "all") for uid in sets[lst]}
                      for e, lst in (("cc_ca", "cc_ca"), ("paired", "paired_listing"))}
    res["strata"] = stratum_tables(units, sets["cc_ca"], rows)
    return res


# ----------------------------------------------------------------------------- report
def pct(x) -> str:
    return "" if x is None else f"{100 * x:+.1f}"


def pval(t) -> str:
    return "" if not t else f"{t['p']:.4f} (floor {t['p_floor']:.4f}, {t['n_sign_vectors']} sign vectors)"


def report_md(out: dict, units: list[dict], sets: dict) -> str:
    by_id = {u["unit"]: u for u in units}
    L = ["# Fresh probe analysis (amendment 9 of docs/fresh_exec_rules.md; scripts/analyse_fresh.py)", "",
         "Exactly six primary statements (3 tiers x 2 estimands). Sensitivity subsets below never upgrade, replace or "
         "reword a primary statement. Cluster key: `fresh_gh_repo`. Units in this report are contemporary-model "
         "results; nothing here is compared with the paper.", "",
         "| tier | estimand | units (clusters) | estimate acc_all (pooled) | estimate acc_valid | sign-flip p acc_all / "
         "acc_valid | statement |", "|---|---|---|---|---|---|---|"]
    for p in out["primary_statements"]:
        t = out["tiers"][p["tier"]]
        if t["status"] != "run":
            L.append(f"| {p['tier']} | {p['estimand']} | | | | | {p['words']} |")
            continue
        a, v = t["primary"][p["estimand"]]["all"], t["primary"][p["estimand"]]["valid"]
        pv = "" if p["estimand"] == "paired" else f"{pval(a.get('test'))} / {pval(v.get('test'))}"
        lab = "EXPLORATORY: " if t["exploratory"] and not p["words"].startswith("EXPLORATORY") else ""
        L.append(f"| {p['tier']} | {p['estimand']} | {a['n_units_used']} ({a['n_clusters']}) | {pct(a['estimate'])} "
                 f"({pct(a['pooled'])}) | {pct(v['estimate'])} | {pv} | {lab}{p['words']} |")
    L += ["", "*" + FRESH_SENTENCE.format(wc=wc_count(units, sets["paired"])) + "*", ""]
    for tier, t in out["tiers"].items():
        L += [f"## {tier} ({t['model']})", ""]
        if t["status"] != "run":
            L += ["Not run (fresh batch not submitted, or settled as size 0: below the matched set).", ""]
            continue
        L += [f"Run `{t['run']}`; run model `{t['run_model']}`; {t['samples']} samples of the unit file "
              f"({t['samples_outside_unit_file']} others ignored).",
              f"Decode gate H2: **{'passed' if t['decode_gate']['passed'] else 'FAILED'}** ({t['decode_gate']['source']}).",
              f"Pre-specification: {json.dumps(t['prespecification'])}."]
        if t["exploratory"]:
            L.append("**EXPLORATORY** (no statement): " + "; ".join(t["exploratory_reasons"]) + ".")
        L += ["", "| stratum, role | n | errors | answered | refusals (categories) | truncated | unparsed | acc_all | "
              "acc_valid | coverage |", "|---|---|---|---|---|---|---|---|---|---|"]
        for k, st in t["strata"].items():
            f = lambda x: "" if x is None else f"{100 * x:.1f}"  # noqa: E731
            L.append(f"| {k} | {st['n']} | {st['errors']} | {st['answered']} | {st['refusals']} "
                     f"({st['refusal_categories']}) | {st['truncated']} | {st['unparsed']} | {f(st['acc_all'])} | "
                     f"{f(st['acc_valid'])} | {f(st['coverage'])} |")
        for e in ESTIMANDS:
            a = t["primary"][e]["all"]
            share = "" if a["largest_cluster_share"] is None else f"{a['largest_cluster_share']:.0%}"
            L += ["", f"### {e} (acc_all): estimate {pct(a['estimate'])} points, pooled {pct(a['pooled'])}, "
                  f"{a['n_units_used']} units in {a['n_clusters']} repositories, largest share {share}, distinct "
                  f"(class, MUT) fresh {a.get('distinct_class_mut_fresh')} / control {a.get('distinct_class_mut_control')}"
                  + (f"; sign-flip p {pval(a.get('test'))}" if e == "cc_ca" else "; descriptive only"), "",
                  f"Per PV (descriptive): {', '.join(f'PV{pv} {pct(x)}' for pv, x in t['per_pv'][e].items())}.", "",
                  "| repository | units | mean |", "|---|---|---|"]
            L += [f"| {r} | {v['n']} | {pct(v['mean'])} |" for r, v in a["per_repo"].items()]
            listing = sets["cc_ca"] if e == "cc_ca" else sets["paired_listing"]
            L += ["", "| unit | repository | fresh pair | control pair | fresh_k4 (fresh / control) | single-method "
                  "(fresh / control) | value acc_all | in summary |", "|---|---|---|---|---|---|---|---|"]
            for uid in listing:
                u = by_id[uid]
                val = t["listing"][e].get(uid)
                txt = "" if val is None else (pct(val["d"]) if e == "cc_ca" else
                                              f"{pct(val['delta_fresh'])} - {pct(val['delta_control'])} = {pct(val['d'])}")
                L.append(f"| {uid} | {u['repo']} | {u['fresh']['cc']['fresh_pair_id']} | "
                         f"{u['control']['cc']['fresh_pair_id']} | {u['fresh']['cc']['fresh_k4']} / "
                         f"{u['control']['cc']['fresh_k4']} | {single_method(u['fresh']['cc'])} / "
                         f"{single_method(u['control']['cc'])} | {txt} | {uid in set(sets[e])} |")
            L += ["", "Sensitivity subsets (estimates only; never a statement):", "",
                  "| subset | units (clusters) | estimate acc_all | estimate acc_valid |", "|---|---|---|---|"]
            for name, s in t["sensitivity"][e].items():
                L.append(f"| {name} | {s['all']['n_units_used']} ({s['all']['n_clusters']}) | {pct(s['all']['estimate'])} | "
                         f"{pct(s['valid']['estimate'])} |")
            L += ["", "*" + FRESH_SENTENCE.format(wc=wc_count(units, listing)) + "*"]
        L += ["", "Standalone fresh description (all fresh units, matched or not; descriptive):", ""]
        for name, s in t["standalone_fresh"].items():
            L.append(f"- {name}: {pct(s['estimate'])} (repository-weighted; acceptance shown as signed points), "
                     f"{s['n_units_used']} units in {s['n_clusters']} repositories")
        L += ["", "*" + FRESH_SENTENCE.format(wc=wc_count(units, sets["fresh_paired_single_method"])) + "*", ""]
    return "\n".join(L) + "\n"


def run_analysis(runs: dict[str, Path], out_dir: Path, unit_file: Path = UNIT_FILE) -> dict:
    xprob = exploratory_problem([r for r in runs.values() if r is not None])  # X-FORMAT-BUILD (DD-122, X-MEMO B7; D29): an exploratory cls-x1 run is refused before any row is read
    if xprob:
        raise SystemExit(xprob)
    mixed = mixed_versions([r for r in runs.values() if r is not None])  # PAID-FORMAT B5: never pool cls-v1 and cls-v2
    if mixed:
        raise SystemExit(mixed)
    units = load_units(unit_file)
    sets = analysis_sets(units)
    tiers = {}
    for tier in TIERS:
        tiers[tier] = analyse_tier(tier, runs.get(tier), units, sets)
    prim = [dict(tier=t, estimand=e, **tiers[t]["statements"][e]) for t in TIERS for e in ESTIMANDS]
    assert len(prim) == 6
    out = dict(rules="docs/fresh_exec_rules.md amendments 9 and 10", unit_file=B.rel(unit_file), cluster_key="fresh_gh_repo",
               alpha=ALPHA, min_clusters_for_test=MIN_CLUSTERS_FOR_TEST,
               sets=sets,
               cluster_sizes={e: cluster_sizes(units, sets[e]) for e in ("cc_ca", "paired", "paired_listing")},
               primary_statements=prim, tiers=tiers)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "analysis.json").write_text(json.dumps(out, indent=1, sort_keys=False, default=str) + "\n")
    (out_dir / "analysis.md").write_text(report_md(out, units, sets))
    return out


# ----------------------------------------------------------------------------- simulation at the real cluster sizes
def simulate(sizes: list[int], nsim: int = 4000, seed: int = SIM_SEED, delta: float = 0.0, tau: float = 0.0,
             pv_corr: str = "full", base: float = 0.6, repo_sd: float = 0.1, item_sd: float = 0.15,
             boot_B: int = 0, unit_flip_M: int = 0) -> dict:
    """Data sets of matched-unit differences d_u = s(fresh, control) with the given repository sizes: repository
    baseline base + N(0, repo_sd) shared by both strata, repository effect delta_r = delta + N(0, tau) (fresh at
    +delta_r/2, control at -delta_r/2), item difficulty N(0, item_sd) per item, three PVs either fully correlated (one
    draw per item, as the round-2 review's simulation) or independent given the item. Returns the share of data sets
    in which the sign-flip test rejects at 5% (and, with boot_B, in which the withdrawn 95% percentile cluster
    bootstrap excludes zero, repository-weighted and unit-weighted; with unit_flip_M, in which the not-chosen
    within-repository permutation of the labels, i.e. unit-level sign flips of d_u with the unit-weighted statistic,
    M random flips, rejects at 5%)."""
    rng = np.random.default_rng(seed)
    sizes = np.asarray(sizes)
    R, N = len(sizes), int(sizes.sum())
    rep = np.repeat(np.arange(R), sizes)
    base_r = base + rng.normal(0, repo_sd, (nsim, R))
    eff_r = delta + rng.normal(0, tau, (nsim, R))
    pf = np.clip(base_r[:, rep] + eff_r[:, rep] / 2 + rng.normal(0, item_sd, (nsim, N)), 0, 1)
    pc = np.clip(base_r[:, rep] - eff_r[:, rep] / 2 + rng.normal(0, item_sd, (nsim, N)), 0, 1)
    if pv_corr == "full":
        d = (rng.random((nsim, N)) < pf).astype(float) - (rng.random((nsim, N)) < pc)
    else:
        d = (rng.random((nsim, N, 3)) < pf[..., None]).mean(-1) - (rng.random((nsim, N, 3)) < pc[..., None]).mean(-1)
    D = np.stack([d[:, rep == r].mean(axis=1) for r in range(R)], axis=1)  # nsim x R
    signs = (((np.arange(2 ** R)[:, None] >> np.arange(R)) & 1) * 2 - 1).astype(float)
    t = D @ signs.T
    p = (np.abs(t) >= np.abs(D.sum(axis=1))[:, None] - 1e-12).mean(axis=1)
    est = D.mean(axis=1)
    res = dict(sizes=sizes.tolist(), nsim=nsim, seed=seed, delta=delta, tau=tau, pv_corr=pv_corr,
               sign_flip_reject=float(np.mean(p <= ALPHA)),
               sign_flip_reject_correct_sign=float(np.mean((p <= ALPHA) & (np.sign(est) == np.sign(delta))))
               if delta else None, p_floor=stats.sign_flip_floor(R))
    if boot_B:
        brng = np.random.default_rng(seed + 1)
        ex_r = ex_p = 0
        for lo in range(0, nsim, 250):
            Dc = D[lo:lo + 250]
            idx = brng.integers(0, R, size=(boot_B, R))
            er = Dc[:, idx].mean(axis=2)
            ep = (Dc[:, idx] * sizes[idx]).sum(axis=2) / sizes[idx].sum(axis=1)
            for e, acc in ((er, "r"), (ep, "p")):
                q = np.quantile(e, [0.025, 0.975], axis=1)
                hit = int(np.sum((q[0] > 0) | (q[1] < 0)))
                if acc == "r":
                    ex_r += hit
                else:
                    ex_p += hit
        res.update(bootstrap_B=boot_B, bootstrap_excludes_zero_repo_weighted=ex_r / nsim,
                   bootstrap_excludes_zero_unit_weighted=ex_p / nsim)
    if unit_flip_M:
        frng = np.random.default_rng(seed + 2)
        fl = frng.choice([-1.0, 1.0], size=(unit_flip_M, N))
        pu = (np.abs(d @ fl.T) >= np.abs(d.sum(axis=1))[:, None] - 1e-12).mean(axis=1)
        res.update(unit_flip_M=unit_flip_M, unit_flip_reject=float(np.mean(pu <= ALPHA)))
    return res


def simulate_report(nsim: int = 4000, seed: int = SIM_SEED, boot_B: int = 1000) -> dict:
    units = load_units()
    sets = analysis_sets(units)
    cc = cluster_sizes(units, sets["cc_ca"])
    out = dict(cc_ca_sizes=cc, paired_listing_sizes=cluster_sizes(units, sets["paired_listing"]),
               paired_primary_sizes=cluster_sizes(units, sets["paired"]), null=[], power=[])
    for tau in (0.0, 0.10, 0.20):
        for corr in ("full", "independent"):
            out["null"].append(simulate(cc, nsim, seed, 0.0, tau, corr, boot_B=boot_B, unit_flip_M=2000))
    for corr in ("full", "independent"):
        for delta in (-0.10, -0.20, -0.30):
            out["power"].append(simulate(cc, nsim, seed, delta, 0.0, corr))
    out["floors"] = {f"{R} clusters": stats.sign_flip_floor(R) for R in (3, 5, 6, 7)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("run")
    p.add_argument("--run", action="append", default=[], help="tier=run_dir (tier: haiku, sonnet, opus)")
    p.add_argument("--out", required=True)
    p.add_argument("--unit-file", default=str(UNIT_FILE))
    sp.add_parser("sets")
    p = sp.add_parser("simulate")
    p.add_argument("--nsim", type=int, default=4000)
    p.add_argument("--seed", type=int, default=SIM_SEED)
    p.add_argument("--boot-B", type=int, default=1000)
    a = ap.parse_args()
    if a.cmd == "sets":
        units = load_units()
        sets = analysis_sets(units)
        print(json.dumps(dict(sets=sets, cluster_sizes={e: cluster_sizes(units, sets[e]) for e in
                                                        ("cc_ca", "paired", "paired_listing")}), indent=1))
        return 0
    if a.cmd == "simulate":
        print(json.dumps(simulate_report(a.nsim, a.seed, a.boot_B), indent=1))
        return 0
    runs = {}
    for s in a.run:
        tier, path = s.split("=", 1)
        if tier not in TIERS:
            ap.error(f"unknown tier {tier!r}")
        runs[tier] = B.absp(path)
    out = run_analysis(runs, Path(a.out), Path(a.unit_file))
    print(json.dumps([dict(tier=p["tier"], estimand=p["estimand"], statement=p["words"])
                      for p in out["primary_statements"]], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
