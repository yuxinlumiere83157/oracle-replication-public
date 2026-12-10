"""Simulated power of the paired design (protocol.md §5; review finding 4). No model is run.

  .venv/bin/python -I scripts/power_sim.py --out runs/<date>/power [--sims 1000] [--boot 1000] [--item-sd 0.15]

Model (assumptions, not estimates; to be redone with pilot / local-anchor data):
  24 repositories; pairs per repository from oracle_cls.sampler.allocate (equal split);
  repository effect Δ_r = Δ + N(0, τ²); item difficulty u_i ~ N(0, 0.15²) shared by both members of a pair
  and by its three PVs (this is what pairing and pooling PVs exploit); acceptance probabilities
  0.5 + Δ_r/2 + u_i (CC+CA) and 0.5 - Δ_r/2 + u_i (WC+CA), clipped to [0, 1]; PVs drawn independently given
  these probabilities; no missing outputs (refusals/truncation would lower power further).
  Estimator and interval exactly as oracle_cls.stats (repo mean of pair differences; one-stage cluster
  bootstrap percentile CI). Reported: P(lower bound > 0) ("direction holds"), P(-3 < lower bound and upper
  bound < 3 points) ("small" = the whole CI inside (-3, +3) points, as oracle_cls.stats.classify; XR-ORACLE F1:
  before 2026-11-14 this counted upper bound < 3 alone), and the smallest Δ with power ≥ 0.8 (linear
  interpolation on the grid).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls.sampler import allocate  # noqa: E402
from oracle_cls.stats import SESOI  # noqa: E402

DESIGNS = (("Fable 5.2 reduced (110 pairs)", 110), ("main (300 pairs)", 300), ("Haiku 5.5 (1,000 pairs)", 1000))
DELTAS = (0.0, 0.03, 0.05, 0.08, 0.10, 0.12, 0.16, 0.20)
TAUS = (0.0, 0.05)


def one(rng, counts, delta, tau, B, item_sd=0.15):
    R = len(counts)
    d_r = delta + rng.normal(0, tau, R)
    means = np.empty(R)
    for r, n in enumerate(counts):
        u = rng.normal(0, item_sd, (n, 1))
        pc = np.clip(0.5 + d_r[r] / 2 + u, 0, 1)
        pw = np.clip(0.5 - d_r[r] / 2 + u, 0, 1)
        d = (rng.random((n, 3)) < pc).astype(float) - (rng.random((n, 3)) < pw)
        means[r] = d.mean()
    idx = rng.integers(0, R, size=(B, R))
    est = means[idx].mean(axis=1)
    return np.quantile(est, 0.025), np.quantile(est, 0.975)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sims", type=int, default=1000)
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261113)
    ap.add_argument("--item-sd", type=float, default=0.15, help="SD of shared item difficulty (0 = no pairing gain)")
    ap.add_argument("--pairs", type=int, nargs="+", default=None,
                    help="ORACLE-SEQ-FIX (2026-12-01): other designs, total pairs each (default: DESIGNS unchanged)")
    a = ap.parse_args()
    designs = DESIGNS if not a.pairs else tuple((f"{n} pairs", n) for n in a.pairs)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    repos = {f"r{i:02d}": 10**6 for i in range(24)}
    rows = []
    for name, total in designs:
        counts = list(allocate(total, repos, "power").values())
        for tau in TAUS:
            for delta in DELTAS:
                pos = small = 0
                for _ in range(a.sims):
                    lo, hi = one(rng, counts, delta, tau, a.boot, a.item_sd)
                    pos += lo > 0
                    small += (lo > -SESOI) and (hi < SESOI)  # equivalence, as stats.classify
                rows.append(dict(design=name, pairs=total, tau_points=100 * tau, delta_points=100 * delta,
                                 power_direction=pos / a.sims, p_small=small / a.sims))
                print(rows[-1], flush=True)
    mde = []
    for name, total in designs:
        for tau in TAUS:
            rs = [r for r in rows if r["pairs"] == total and r["tau_points"] == 100 * tau]
            val = None
            for x, y in zip(rs, rs[1:]):
                if x["power_direction"] < 0.8 <= y["power_direction"]:
                    f = (0.8 - x["power_direction"]) / (y["power_direction"] - x["power_direction"])
                    val = x["delta_points"] + f * (y["delta_points"] - x["delta_points"])
                    break
            mde.append(dict(design=name, pairs=total, tau_points=100 * tau, mde80_points=val))
    with open(out / "power.tsv", "w") as f:
        cols = list(rows[0])
        f.write("\t".join(cols) + "\n")
        for r in rows:
            f.write("\t".join(f"{r[c]:.3f}" if isinstance(r[c], float) else str(r[c]) for c in cols) + "\n")
    (out / "power_meta.json").write_text(json.dumps(dict(
        sims=a.sims, boot=a.boot, seed=a.seed, item_sd=a.item_sd, base_acceptance=0.5, pvs=3, repos=24,
        sesoi=SESOI, small_rule="-SESOI < lower and upper < SESOI (equivalence; XR-ORACLE F1)", mde80=mde), indent=2) + "\n")
    for m in mde:
        print(m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
