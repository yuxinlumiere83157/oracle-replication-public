"""Token and cost estimate for the classification task (docs/budget.md).

Two steps:
  calibrate  tokenise a seeded subset of the sample with the local Qwen tokenizer (pinned revision) and,
             if available offline/online, tiktoken o200k_base; writes calibration.tsv (chars and tokens per
             item x PV). Needs the downloaded package.
               .venv/bin/python -I scripts/estimate_budget.py calibrate --manifest <sample_manifest.tsv.gz> \
                   --data <input_datasets dir> --per-scenario 50 --out runs/<date>/budget
  estimate   combine the full sample manifest (chars per item x PV), the calibration ratios and the measured
             local run (template overhead, output tokens) with the prices in ops/budget.yaml (Claude) and
             PRICE_ASSUMPTIONS (others) into estimate.json / estimate.md.
               .venv/bin/python -I scripts/estimate_budget.py estimate --manifest ... --calibration <calibration.tsv> \
                   --local-run runs/2026-11-13/local-qwen2.5-coder-1.5b --out runs/<date>/budget
All figures are estimates; Claude tokenizers are not available offline, so Claude token counts are
Qwen-token counts times a drift factor (1.0 low / 1.3 high; ops/budget.yaml notes "+30% text possible").
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

QWEN = ("Qwen/Qwen2.5-Coder-1.5B-Instruct", "2e1fd397ee46e1388853d2af2c993145b0f1098a")
RQ1 = ("CC+CA", "WC+CA", "CC+WA", "WC+WA")
# USD per million tokens. NOT verified in this task (no web check); from public list prices as last
# known to the author of this script. Re-verify before any decision. Batch discount assumed 50% where offered.
PRICE_ASSUMPTIONS = {
    "gpt-4o-mini (original, OpenAI)": (0.15, 0.60),
    "gpt-3.5-turbo-0125 (original, OpenAI)": (0.50, 1.50),
    # the paper's original model family (paper-design cost estimate only). The id deepseek-chat was retired by the
    # provider on 2026-07-24; the contemporary comparator sends deepseek-flash, priced in oracle_cls/noncl.py
    # PRICE_ASSUMED (DD-006, ORACLE-NONCL-PREP)
    "deepseek-chat V3 (original, DeepSeek API)": (0.27, 1.10),
    "codestral (original, Mistral)": (0.30, 0.90),
}
DRIFT = {"low": 1.0, "high": 1.3}
# billed output tokens per prompt (thinking included); PLAN: Fable thinking always on, +1-2K tokens per call
DESIGN_OUTPUTS = (("no thinking (5 out tok)", 5), ("thinking ~256 out tok", 256), ("thinking ~1500 out tok", 1500))


def read_manifest(p):
    with gzip.open(p, "rt") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def calibrate(a):
    from huggingface_hub import snapshot_download
    from transformers import AutoTokenizer

    from oracle_cls.data import materialise
    from oracle_cls.prompt import render

    tok = AutoTokenizer.from_pretrained(snapshot_download(QWEN[0], revision=QWEN[1], local_files_only=True))
    try:
        import tiktoken
        enc = tiktoken.get_encoding("o200k_base")
    except Exception as e:  # optional
        print(f"tiktoken unavailable: {e}")
        enc = None
    rows = sorted(read_manifest(a.manifest), key=lambda r: r["rank"])
    want, per = [], defaultdict(int)
    for r in rows:
        if r["scenario"] in RQ1 + ("RQ2-original",) and per[r["scenario"]] < a.per_scenario:
            per[r["scenario"]] += 1
            want.append(r["id"])
    items = materialise(a.data, want)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "calibration.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "scenario", "pv", "chars", "qwen_tokens", "o200k_tokens"])
        for it in items:
            for pv in (1, 2, 3):
                text = render(it.__dict__, pv)
                q = len(tok(text, add_special_tokens=False)["input_ids"])
                o = len(enc.encode(text, disallowed_special=())) if enc else ""
                w.writerow([it.id, it.scenario, pv, len(text), q, o])
    meta = dict(tokenizer=f"{QWEN[0]}@{QWEN[1]}", o200k=enc is not None, n_items=len(items),
                per_scenario=a.per_scenario, selection="first N per scenario in seeded rank order (no length cap)")
    (out / "calibration_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps(meta, indent=2))
    return 0


def estimate(a):
    man = read_manifest(a.manifest)
    cal = list(csv.DictReader(open(a.calibration), delimiter="\t"))
    ratio_q, ratio_o = {}, {}
    for pv in (1, 2, 3):
        c = [r for r in cal if int(r["pv"]) == pv]
        ratio_q[pv] = sum(int(r["chars"]) for r in c) / sum(int(r["qwen_tokens"]) for r in c)
        if all(r["o200k_tokens"] for r in c):
            ratio_o[pv] = sum(int(r["chars"]) for r in c) / sum(int(r["o200k_tokens"]) for r in c)
    # measured local run: chat-template overhead and output tokens
    loc = list(csv.DictReader(open(Path(a.local_run) / "samples.tsv"), delimiter="\t"))
    out_tok = [int(r["output_tokens"]) for r in loc]
    overhead = [int(r["input_tokens"]) - int(r["prompt_chars"]) / ratio_q[int(r["pv"])] for r in loc]
    overhead_q = max(0.0, sum(overhead) / len(overhead))
    cfg = yaml.safe_load(Path(a.budget_yaml).read_text())

    # full-task volumes (paper design: all sampled items x 3 PVs)
    vol = defaultdict(lambda: dict(prompts=0, chars=0))
    for r in man:
        part = "RQ1" if r["scenario"] in RQ1 else "RQ2"
        for pv in (1, 2, 3):
            for k in (part, f"{part}-PV{pv}", "ALL"):
                vol[k]["prompts"] += 1
                vol[k]["chars"] += int(r[f"chars_pv{pv}"])
    qin = {pv: sum(int(r[f"chars_pv{pv}"]) for r in man) / ratio_q[pv] for pv in (1, 2, 3)}
    n_prompts = len(man) * 3
    qin_total = sum(qin.values())
    out_per_prompt = {"no thinking (measured local 2 tok; assume 5)": 5,
                      "thinking ~256 tok/prompt": 256, "thinking ~1024 tok/prompt": 1024}

    claude = {}
    for m, p in cfg["models"].items():
        for dname, d in DRIFT.items():
            tin = qin_total * d  # message-format overhead for Claude ~ a few tokens, ignored
            for oname, o in out_per_prompt.items():
                usd = (tin * p["input"] + n_prompts * o * p["output"]) / 1e6
                claude[(m, dname, oname)] = dict(standard=usd, batch=usd * cfg["batch_discount"],
                                                 batch_with_margins=usd * cfg["batch_discount"]
                                                 * (1 + cfg["defaults"]["retry_margin"]) * (1 + cfg["defaults"]["safety_buffer"]))
    others = {}
    oin_total = sum(sum(int(r[f"chars_pv{pv}"]) for r in man) / ratio_o[pv] for pv in (1, 2, 3)) if ratio_o else qin_total
    for m, (pi, po) in PRICE_ASSUMPTIONS.items():
        usd = (oin_total * pi + n_prompts * 5 * po) / 1e6
        others[m] = dict(standard=usd, batch=usd * 0.5)

    # recommended protocol designs (protocol.md §5): mean prompt tokens per (group, PV)
    mean_tok = {}
    for grp, scens in (("RQ1", RQ1), ("RQ2", ("RQ2-original", "RQ2-names", "RQ2-names+vars"))):
        rs = [r for r in man if r["scenario"] in scens]
        for pv in (1, 2, 3):
            mean_tok[(grp, pv)] = sum(int(r[f"chars_pv{pv}"]) for r in rs) / len(rs) / ratio_q[pv] + overhead_q
    # PLAN B-LADDER: pilot 50 items per model (Opus 5.5, Haiku 5.5, Fable 5.2); main 300 items per
    # scenario x PV per model on the four tiers (same items across PVs, §3.4.3) + a 10% repeat (PV1).
    designs = {
        "pilot (week 2; 50 items x 3 PV)": [("RQ1", 1, 50), ("RQ1", 2, 50), ("RQ1", 3, 50)],
        "main (week 3; 300/scenario x 3 PV + 10% PV1 repeat)": [("RQ1", 1, 1200), ("RQ1", 2, 1200),
                                                               ("RQ1", 3, 1200), ("RQ1", 1, 120)],
    }
    plan_models = {"pilot (week 2; 50 items x 3 PV)": ["claude-opus-5-5", "claude-haiku-5-5", "claude-fable-5-2"],
                   "main (week 3; 300/scenario x 3 PV + 10% PV1 repeat)": ["claude-fable-5-2", "claude-opus-5-5",
                                                                          "claude-sonnet-5-5", "claude-haiku-5-5"]}
    design_rows = []
    for dname, parts in designs.items():
        n = sum(x[2] for x in parts)
        tin = sum(mean_tok[(g, pv)] * k for g, pv, k in parts)
        for m in plan_models[dname]:
            p = cfg["models"][m]
            for oname, o in DESIGN_OUTPUTS:
                for dn, d in DRIFT.items():
                    usd = (tin * d * p["input"] + n * o * p["output"]) / 1e6 * cfg["batch_discount"]
                    usd_m = usd * (1 + cfg["defaults"]["retry_margin"]) * (1 + cfg["defaults"]["safety_buffer"])
                    design_rows.append(dict(design=dname, model=m, prompts=n, input_tokens=tin * d, output=oname,
                                            drift=dn, batch_usd=usd, batch_usd_with_margins=usd_m))
    res = dict(
        n_items=len(man), n_prompts=n_prompts, ratio_chars_per_qwen_token=ratio_q, ratio_chars_per_o200k_token=ratio_o,
        chat_template_overhead_qwen_tokens=overhead_q, local_output_tokens_mean=sum(out_tok) / len(out_tok),
        qwen_input_tokens_by_pv=qin, qwen_input_tokens_total=qin_total, o200k_input_tokens_total=oin_total,
        volumes={k: v for k, v in vol.items()},
        claude={" | ".join(k): v for k, v in claude.items()}, others=others,
        mean_prompt_tokens_qwen={f"{g}-PV{pv}": v for (g, pv), v in mean_tok.items()}, designs=design_rows,
        prices_source="ops/budget.yaml (prices_verified=%s); others: PRICE_ASSUMPTIONS in this script (unverified)"
                      % cfg.get("prices_verified"),
    )
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "estimate.json").write_text(json.dumps(res, indent=2) + "\n")
    # markdown table
    L = [f"Full classification task as designed in the paper: {len(man):,} items x 3 PVs = {n_prompts:,} prompts per model.",
         f"Input tokens (Qwen tokenizer, from calibration): PV1 {qin[1]/1e6:.1f}M, PV2 {qin[2]/1e6:.1f}M, "
         f"PV3 {qin[3]/1e6:.1f}M, total {qin_total/1e6:.1f}M; o200k total {oin_total/1e6:.1f}M.", "",
         "| model | tokenizer drift | output assumption | standard USD | Batches USD | Batches + 10% retry + 15% buffer |",
         "|---|---|---|---|---|---|"]
    for (m, dn, on), v in claude.items():
        L.append(f"| {m} | {dn} ({DRIFT[dn]}x) | {on} | {v['standard']:,.0f} | {v['batch']:,.0f} | {v['batch_with_margins']:,.0f} |")
    L += ["", "| other model (price unverified) | standard USD | batch USD (if offered) |", "|---|---|---|"]
    for m, v in others.items():
        L.append(f"| {m} | {v['standard']:,.0f} | {v['batch']:,.0f} |")
    L += ["", "Recommended designs (Message Batches; Qwen-token based):", "",
          "| design | model | prompts | output | drift | input tok (M) | Batches USD | + margins |", "|---|---|---|---|---|---|---|---|"]
    for r in design_rows:
        L.append(f"| {r['design']} | {r['model']} | {r['prompts']:,} | {r['output']} | {r['drift']} | "
                 f"{r['input_tokens']/1e6:.2f} | {r['batch_usd']:.2f} | {r['batch_usd_with_margins']:.2f} |")
    for dn in DRIFT:
        for on, _ in DESIGN_OUTPUTS:
            tot = sum(r["batch_usd_with_margins"] for r in design_rows if r["drift"] == dn and r["output"] == on)
            L.append(f"| **total pilot + main** | all | | {on} | {dn} | | | **{tot:.2f}** |")
    (out / "estimate.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("calibrate")
    c.add_argument("--manifest", required=True)
    c.add_argument("--data", required=True)
    c.add_argument("--per-scenario", type=int, default=50)
    c.add_argument("--out", required=True)
    e = sub.add_parser("estimate")
    e.add_argument("--manifest", required=True)
    e.add_argument("--calibration", required=True)
    e.add_argument("--local-run", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--budget-yaml", default="<workspace>/ops/budget.yaml",
                   help="workspace ops/budget.yaml (prices + discount + margins; not copied into the repo)")
    a = ap.parse_args()
    return calibrate(a) if a.cmd == "calibrate" else estimate(a)


if __name__ == "__main__":
    sys.exit(main())
