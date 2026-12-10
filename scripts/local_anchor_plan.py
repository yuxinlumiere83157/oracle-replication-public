"""Size the local-anchor run of a paired stage to the time available on this machine (PLAN P10 step 5).

  probe      pick a throughput probe from a stage's items: one item at each PV3-length decile midpoint plus the
             longest item (default 10 items; run them at PV0-PV3 = 40 prompts)
  fit        read the per-sample wall times of a finished run (Inspect `total_time`, input tokens) and fit
             seconds = a + b*tokens + c*tokens^2 (least squares); predict the run time of a stage for every
             "first K pairs per repository" subsample and pick the largest K that fits --budget-h
  subsample  write the items of the first K pairs per repository (design order) of a stage, all four roles of a
             pair together (stratified by repository: every repository keeps min(K, its pairs) pairs)

Token counts for prediction: rendered prompt characters / calibrated Qwen chars-per-token per PV (docs/budget.md
§2: 4.26 PV1, 4.22 PV2, 4.94 PV3; PV0 uses the PV1 value) + 45 chat-template tokens (D12).

  .venv/bin/python -I scripts/local_anchor_plan.py probe --items runs/2026-11-13/main_paired_items.jsonl --out P.jsonl
  .venv/bin/python -I scripts/local_anchor_plan.py fit --run runs/<date>/<probe-run> --items <stage items> \
      --design runs/2026-11-13/pairs/design_items.tsv --stage main --budget-h 2.5 --out <plan.json>
  .venv/bin/python -I scripts/local_anchor_plan.py subsample --items <stage items> --design ... --stage main --k 6 --out S.jsonl
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls.data import load_items  # noqa: E402
from oracle_cls.prompt import render  # noqa: E402

CHARS_PER_TOKEN = {0: 4.26, 1: 4.26, 2: 4.22, 3: 4.94}
CHAT_OVERHEAD = 45
PVS = (0, 1, 2, 3)


def est_tokens(item: dict, pv: int) -> float:
    return len(render(item, pv)) / CHARS_PER_TOKEN[pv] + CHAT_OVERHEAD


def write_items(items: list[dict], out: str) -> None:
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")


def pair_order(design: str, stage: str) -> dict[str, list[list[str]]]:
    """repo -> list of pairs (design order), each pair = its item ids (all roles)."""
    by_repo: dict[str, dict[str, list[str]]] = defaultdict(dict)
    with open(design, newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["stage"] == stage:
                by_repo[r["repo"]].setdefault(r["pair_id"], []).append(r["item_id"])
    return {repo: list(p.values()) for repo, p in by_repo.items()}


def subsample_ids(design: str, stage: str, k: int) -> list[str]:
    ids = []
    for repo in sorted(pair_order(design, stage)):
        for pair in pair_order(design, stage)[repo][:k]:
            ids += pair
    return ids


def cmd_probe(a) -> int:
    items = load_items(a.items)
    order = sorted(items, key=lambda it: (len(render(it, 3)), it["id"]))
    n = len(order)
    picks = [order[min(n - 1, int((i + 0.5) * n / (a.n - 1)))] for i in range(a.n - 1)] + [order[-1]]
    seen, out = set(), []
    for it in picks:
        if it["id"] not in seen:
            seen.add(it["id"])
            out.append(it)
    write_items(out, a.out)
    print(json.dumps([dict(id=it["id"], pv3_chars=len(render(it, 3))) for it in out], indent=1))
    return 0


def _solve3(xs, ys):
    """Least squares y = a + b x + c x^2 via normal equations (3x3, no numpy dependency needed)."""
    s = [[0.0] * 3 for _ in range(3)]
    t = [0.0] * 3
    for x, y in zip(xs, ys):
        v = (1.0, x, x * x)
        for i in range(3):
            t[i] += v[i] * y
            for j in range(3):
                s[i][j] += v[i] * v[j]
    m = [row[:] + [t[i]] for i, row in enumerate(s)]
    for i in range(3):
        p = max(range(i, 3), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(3):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [m[r][c] - f * m[i][c] for c in range(4)]
    return [m[i][3] / m[i][i] for i in range(3)]


def cmd_fit(a) -> int:
    from inspect_ai.log import read_eval_log

    xs, ys, est = [], [], []
    for p in sorted(glob.glob(str(Path(a.run) / "logs" / "*.eval"))):
        lg = read_eval_log(p)
        pv = int((lg.eval.task_args or {}).get("pv", 0))
        for s in lg.samples or []:
            tok = sum((u.input_tokens or 0) for u in (s.model_usage or {}).values())
            if s.total_time is None or not tok:
                continue
            xs.append(tok)
            ys.append(float(s.total_time))
            est.append(dict(pv=pv, id=str(s.id), tokens=tok, seconds=float(s.total_time)))
    a_, b_, c_ = _solve3(xs, ys)
    model = lambda x: max(0.05, a_ + b_ * x + c_ * x * x)  # noqa: E731
    items = {it["id"]: it for it in load_items(a.items)}
    pairs = pair_order(a.design, a.stage)
    kmax = max(len(v) for v in pairs.values())
    pred_sec = {iid: sum(model(est_tokens(it, pv)) for pv in PVS) for iid, it in items.items()}
    table, best = [], None
    for k in range(1, kmax + 1):
        ids = subsample_ids(a.design, a.stage, k)
        sec = sum(pred_sec[i] for i in ids)
        n_pairs = sum(min(k, len(v)) for v in pairs.values())
        total_pairs = sum(len(v) for v in pairs.values())
        row = dict(k_per_repo=k, pairs=n_pairs, items=len(ids), prompts=len(ids) * len(PVS),
                   fraction_of_stage_pairs=round(n_pairs / total_pairs, 4), predicted_hours=round(sec / 3600, 3))
        table.append(row)
        if sec / 3600 <= a.budget_h:
            best = row
    plan = dict(run=str(a.run), stage=a.stage, budget_h=a.budget_h, fit=dict(a=a_, b=b_, c=c_, n=len(xs),
                observed_seconds_total=round(sum(ys), 2), observed_tokens_total=sum(xs),
                observed_max_seconds=max(ys), observed_max_tokens=max(xs)),
                probe_samples=est, by_k=table, chosen=best,
                note="prediction = fitted per-prompt wall time from the probe run, summed over PV0-PV3 of every item; "
                     "machine load during the probe is part of the measurement")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(plan, indent=1) + "\n")
    print(json.dumps({k: v for k, v in plan.items() if k != "probe_samples"}, indent=1))
    return 0


def cmd_subsample(a) -> int:
    items = {it["id"]: it for it in load_items(a.items)}
    ids = subsample_ids(a.design, a.stage, a.k)
    write_items([items[i] for i in ids], a.out)
    pairs = pair_order(a.design, a.stage)
    n_pairs = sum(min(a.k, len(v)) for v in pairs.values())
    print(json.dumps(dict(k_per_repo=a.k, pairs=n_pairs, items=len(ids),
                          fraction=round(n_pairs / sum(len(v) for v in pairs.values()), 4), out=a.out)))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("probe")
    p.add_argument("--items", required=True)
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--out", required=True)
    for name in ("fit", "subsample"):
        p = sp.add_parser(name)
        p.add_argument("--items", required=True)
        p.add_argument("--design", required=True)
        p.add_argument("--stage", default="main")
        p.add_argument("--out", required=True)
        if name == "fit":
            p.add_argument("--run", required=True)
            p.add_argument("--budget-h", type=float, default=2.5)
        else:
            p.add_argument("--k", type=int, required=True)
    a = ap.parse_args()
    return {"probe": cmd_probe, "fit": cmd_fit, "subsample": cmd_subsample}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
