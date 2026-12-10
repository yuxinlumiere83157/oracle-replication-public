"""Paired estimator, bootstrap intervals and verdict rules (protocol.md §3; review findings 1-5).

Estimator (fixed before any pilot output). For one model and a set of PVs (primary: PV1, PV2, PV3 pooled):
  unit i = one pair (CC+CA item c_i, WC+CA item w_i) of repository r, with its PVs kept together;
  d_i   = mean over the pair's usable PVs p of ( y(c_i, p) - y(w_i, p) ),   y = 1 if hit else 0;
  D_r   = mean of d_i over the pairs of repository r;
  Δ     = mean of D_r over the repositories with at least one usable pair (unweighted, as Table 1's
          "average across all repositories"; D5).
Two versions, both required for a direction statement (finding 3):
  measure "all"   (acc_all):   a pair-PV is usable unless one member has outcome "error"; refusal,
                                truncated and unparsed count as y = 0;
  measure "valid" (acc_valid): a pair-PV is usable only if both members have outcome "answered".
Because both CA scenarios have the label "correct", y is the acceptance indicator and Δ is the paired
difference in acceptance of the same correct assertion on original vs mutated code.

Interval (primary): percentile interval of a one-stage cluster bootstrap over repositories — draw R
repositories with replacement from the R observed, each carrying all of its pairs and PVs; Δ* = mean of
their D_r; B = 10,000; numpy default_rng(BOOT_SEED). This targets "repositories like these" and includes
between-repository variance. Sensitivity (reported, not used for the verdict): stratified bootstrap with
the repositories fixed and pairs resampled with replacement within each repository (the benchmark as a
fixed population). tests/test_stats.py checks coverage of both on synthetic data with a known Δ.

Verdict (per measure; SESOI = 3 points, half the paper's smallest Δ 6.20):
  lower bound > 0                       -> "positive"
  upper bound < 0                       -> "negative"
  else -SESOI < lower AND upper < SESOI -> "small"  (the whole CI inside (-3, +3) points: differences of 3 points
                                                     or more excluded in BOTH directions; not "no effect")
  else                                  -> "inconclusive" (incl. upper < SESOI with lower <= -SESOI: a gain of 3
                                                     points or more is excluded, a reversal of 3 points or more is not)
acc_all and acc_valid must agree, otherwise "inconclusive (missing-output sensitive)". A CI that merely
includes 0 is never read as "not replicated". (XR-ORACLE F1: until 2026-11-14 "small" needed only upper < SESOI,
a non-superiority bound that was worded as equivalence; fixed before any paid output was read.) Wording differs by layer: layer 3 (contemporary models) gets
descriptive, per-model wording and no replicated / not-replicated verdict (finding 1); layer 2 wording
applies only to an original model under gate H4.

Fresh probe (FRESH-AMEND, docs/fresh_exec_rules.md amendment 9): its fresh-vs-control statements have 3-7 clusters,
where the percentile cluster bootstrap over-rejects; they use `sign_flip_test` (exact, cluster level) instead, and a
comparison with fewer than 6 clusters is descriptive only (`sign_flip_floor`). Code: scripts/analyse_fresh.py.
"""
from __future__ import annotations

from collections import defaultdict
from statistics import mean

import numpy as np

BOOT_SEED = 20261113
B_DEFAULT = 10_000
SESOI = 0.03
PRIMARY_PVS = (1, 2, 3)

LAYER3_WORDS = {
    "positive": "direction holds for this contemporary model (acc(CC+CA) > acc(WC+CA))",
    "negative": "direction reversed for this contemporary model",
    "small": "no difference of 3 points or more for this contemporary model (CI within (-3, +3) points)",
    "inconclusive": "inconclusive for this contemporary model",
    "missing": "inconclusive for this contemporary model (missing-output sensitive: acc_all and acc_valid disagree)",
}
LAYER2_WORDS = {
    "positive": "replicated (direction)",
    "negative": "contradicted (direction reversed)",
    "small": "not replicated (effect absent or below 3 points: CI within (-3, +3) points)",
    "inconclusive": "inconclusive (neither the direction nor its absence shown)",
    "missing": "inconclusive (missing-output sensitive)",
}


def _outcome(r: dict) -> str:
    oc = r.get("outcome")
    if oc:
        return oc
    if r.get("error"):
        return "error"
    if r.get("refusal") in (True, "True"):
        return "refusal"
    return "answered" if r.get("decoded") else "unparsed"


def _hit(r: dict) -> int:
    h = r.get("hit")
    return 1 if h in (True, "True", 1, "1") and _outcome(r) == "answered" else 0


def pair_scores(rows: list[dict], pairs: list[dict], model: str | None = None, pvs=PRIMARY_PVS,
                measure: str = "all", repos: set[str] | None = None,
                pair_ids: set[str] | None = None) -> dict[str, list[float]]:
    """repo -> list of d_i. rows: sample rows (aggregate.sample_rows or samples.tsv); pairs: dicts with
    pair_id, repo, cc_id, wc_id. Optional filters: model, repos, pair_ids (e.g. the local-anchor fit set)."""
    if measure not in ("all", "valid"):
        raise ValueError(measure)
    idx = {}
    for r in rows:
        if model is not None and r["model"] != model:
            continue
        idx[(str(r["id"]), int(r["pv"]))] = r
    out: dict[str, list[float]] = defaultdict(list)
    for p in pairs:
        if repos is not None and p["repo"] not in repos:
            continue
        if pair_ids is not None and p["pair_id"] not in pair_ids:
            continue
        diffs = []
        for pv in pvs:
            a, b = idx.get((p["cc_id"], pv)), idx.get((p["wc_id"], pv))
            if a is None or b is None:
                continue
            oa, ob = _outcome(a), _outcome(b)
            if "error" in (oa, ob):
                continue
            if measure == "valid" and (oa != "answered" or ob != "answered"):
                continue
            diffs.append(_hit(a) - _hit(b))
        if diffs:
            out[p["repo"]].append(mean(diffs))
    return dict(out)


def estimate(scores: dict[str, list[float]]) -> float | None:
    vals = [mean(v) for v in scores.values() if v]
    return mean(vals) if vals else None


def cluster_bootstrap(scores: dict[str, list[float]], B: int = B_DEFAULT, seed: int = BOOT_SEED,
                      alpha: float = 0.05) -> tuple[float, float] | None:
    """Percentile CI, one-stage bootstrap over repositories (primary)."""
    means = np.array([mean(v) for v in scores.values() if v], dtype=float)
    if len(means) < 2:
        return None
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(means), size=(B, len(means)))
    est = means[idx].mean(axis=1)
    return float(np.quantile(est, alpha / 2)), float(np.quantile(est, 1 - alpha / 2))


def stratified_bootstrap(scores: dict[str, list[float]], B: int = B_DEFAULT, seed: int = BOOT_SEED,
                         alpha: float = 0.05) -> tuple[float, float] | None:
    """Percentile CI, repositories fixed, pairs resampled within each repository (sensitivity)."""
    reps = [np.asarray(v, dtype=float) for v in scores.values() if v]
    if not reps:
        return None
    rng = np.random.default_rng(seed)
    acc = np.zeros(B)
    for v in reps:
        acc += v[rng.integers(0, len(v), size=(B, len(v)))].mean(axis=1)
    est = acc / len(reps)
    return float(np.quantile(est, alpha / 2)), float(np.quantile(est, 1 - alpha / 2))


def sign_flip_floor(n_clusters: int) -> float:
    """Smallest two-sided p-value an exact cluster-level sign-flip test can reach with R clusters: 2 / 2^R
    (7 clusters: 2/128 = 1.56%; 5 clusters: 2/32 = 6.25%, so no 5% statement is attainable below 6 clusters)."""
    return 2.0 / 2 ** n_clusters if n_clusters > 0 else 1.0


def sign_flip_test(scores: dict[str, list[float]], eps: float = 1e-12) -> dict | None:
    """Exact two-sided cluster-level sign-flip test of H0: the cluster means D_r are symmetric about 0 (FRESH-AMEND,
    docs/fresh_exec_rules.md amendment 9; replaces the percentile cluster bootstrap as the fresh probe's gate).

    Statistic T = (1/R) sum_r D_r (the repository-weighted estimate). All 2^R sign vectors s are enumerated (no
    resampling, no seed): p = #{s : |sum_r s_r D_r| >= |sum_r D_r|} / 2^R. Flipping the sign of D_r is the same as
    swapping the fresh / control labels of every matched unit of repository r at once, so within-repository
    correlation and heterogeneity of the repositories' effects (symmetric under H0) are allowed. R <= 20."""
    means = np.array([mean(v) for v in scores.values() if v], dtype=float)
    R = len(means)
    if R == 0:
        return None
    if R > 20:
        raise ValueError(f"{R} clusters: exact enumeration is limited to 20")
    signs = (((np.arange(2 ** R)[:, None] >> np.arange(R)) & 1) * 2 - 1).astype(float)
    t = signs @ means
    obs = float(means.sum())
    p = float(np.mean(np.abs(t) >= abs(obs) - eps))
    return dict(p=p, statistic=obs / R, n_clusters=R, n_sign_vectors=2 ** R, p_floor=sign_flip_floor(R))


def classify(ci: tuple[float, float] | None, sesoi: float = SESOI) -> str:
    if ci is None:
        return "inconclusive"
    lo, hi = ci
    if lo > 0:
        return "positive"
    if hi < 0:
        return "negative"
    if lo > -sesoi and hi < sesoi:  # equivalence: the whole CI inside (-SESOI, +SESOI)
        return "small"
    return "inconclusive"


def verdict(ci_all, ci_valid, layer: int = 3, sesoi: float = SESOI) -> dict:
    if layer == 1:
        raise ValueError("layer 1 is a recomputation of the paper's tables; no Δ verdict")
    a, v = classify(ci_all, sesoi), classify(ci_valid, sesoi)
    key = a if a == v else "missing"
    words = LAYER3_WORDS if layer == 3 else LAYER2_WORDS
    note = ""
    if key == "positive" and ci_all and ci_all[1] < sesoi:
        note = "upper bound below 3 points: direction holds, magnitude small"
    elif key == "negative" and ci_all and ci_all[0] > -sesoi:
        note = "lower bound above -3 points: reversal holds, magnitude small"
    elif key == "inconclusive" and ci_all and ci_valid and max(ci_all[1], ci_valid[1]) < sesoi:
        note = ("upper bound below 3 points but lower bound at or below -3 points: a gain of 3 points or more is "
                "excluded, a reversal of 3 points or more is not")
    return dict(key=key, acc_all_class=a, acc_valid_class=v, words=words[key], note=note, layer=layer)


def analyse(rows: list[dict], pairs: list[dict], model: str | None = None, layer: int = 3,
            B: int = B_DEFAULT, gate: dict | None = None, allow_ungated: bool = False,
            repos: set[str] | None = None, pair_ids: set[str] | None = None) -> dict:
    """Primary paired analysis for one model: Δ (acc_all, acc_valid), both bootstrap CIs, per-PV Δ, verdict.

    The decode gate (aggregate.decode_gate) must have passed; otherwise the result is marked exploratory
    and carries no verdict unless allow_ungated (still labelled exploratory)."""
    gated = bool(gate and gate.get("passed"))
    res = dict(model=model, layer=layer, decode_gate_passed=gated, exploratory=not gated)
    for measure in ("all", "valid"):
        sc = pair_scores(rows, pairs, model, PRIMARY_PVS, measure, repos, pair_ids)
        res[f"delta_{measure}"] = estimate(sc)
        res[f"ci_{measure}"] = cluster_bootstrap(sc, B)
        res[f"ci_{measure}_stratified"] = stratified_bootstrap(sc, B)
        res[f"n_pairs_{measure}"] = sum(len(v) for v in sc.values())
        res[f"n_repos_{measure}"] = len(sc)
        res[f"per_pv_{measure}"] = {}
        for pv in PRIMARY_PVS:
            s1 = pair_scores(rows, pairs, model, (pv,), measure, repos, pair_ids)
            res[f"per_pv_{measure}"][pv] = dict(delta=estimate(s1), ci=cluster_bootstrap(s1, B))
    if gated or allow_ungated:
        res["verdict"] = verdict(res["ci_all"], res["ci_valid"], layer)
    else:
        res["verdict"] = None
    return res


def repo_group(repo: str) -> str:
    """Data-source strata of the RQ1 repositories (protocol §8; finding 7): 17 Apache Commons projects
    (commons_* and BCEL) vs the other 7 (EvoSuite-benchmark and similar projects)."""
    return "apache_commons" if repo.startswith("commons_") or repo.startswith("bcel") else "other_rq1"
