"""Paired analysis of one run directory (protocol.md §3; oracle_cls.stats).

  .venv/bin/python -I scripts/analyse_pairs.py runs/<date>/<run> --design runs/2026-11-13/pairs/design_items.tsv \
      --stages pilot [--layer 3] [--allow-ungated] [--B 10000]

Reads <run>/samples.tsv and <run>/decode_gate.json; writes <run>/analysis/analysis.json and analysis.md:
  - decode gate status (H2). If it failed, everything is labelled EXPLORATORY and no verdict is given
    (unless --allow-ungated, which still labels the result exploratory);
  - per model: Δ (acc_all, acc_valid), cluster-bootstrap 95% CI (primary), stratified CI (sensitivity),
    per-PV Δ, verdict in layer-3 wording (no replicated / not-replicated for contemporary models);
  - data-source strata (finding 7): Δ for the 17 Apache Commons repositories vs the other 7, and
    acceptance per scenario (incl. RQ2-original / GitBug-Java and the PV0 no-code control when present).
    These describe; they do not remove or measure contamination.
  - decode basis (PAID-H2, DD-096, review C14): `decode_basis` in analysis.json ("model-audited (owner step not
    done)", "owner audit", or "model marks counted as unparsed" for a strict re-score), from the run's rescore.json
    when it has one, else from the rows and the current audit table; a model-audited or strict run gets the T5 /
    strict label as the first line under the title. A model-audited run (PAID-H2-CHECK C2): the T5 line is followed
    by the strict-twin pointer line (STRICT_TWIN_LINE), each Statement line is marked provisional
    (MODEL_STATEMENT_HEAD), and each model in analysis.json carries `statement_final: null` and `statement_rule`
    (the word stands only under the two-table rule, protocol.md §9 H2(a) item 9).
  - EXPLORATORY by code (XR-ORACLE F5): a local-anchor model (`hf/...`, or run_manifest model.label "local anchor")
    and every model under `--exploratory` get `exploratory: true` in analysis.json and an EXPLORATORY banner in the
    header and in front of the Statement line, even when the decode gate passed. (Not set from the manifest split:
    the paid batches also run with split "exploratory", and their gated main-stage statements are the project's
    layer-3 output.)
  - template versions (PAID-FORMAT, DD-103, B5): when the run and the run it re-scores record different template
    versions (run_manifest.json prompt.version), the script stops with one line (exit 4): cls-v1 and cls-v2 rows are
    never pooled (docs/deviations.md D23).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import aggregate, model_audit, stats  # noqa: E402
from oracle_cls.decode import MAP_PATH  # noqa: E402
from oracle_cls.template_versions import exploratory_problem, mixed_versions  # noqa: E402


def load_samples(run: Path) -> list[dict]:
    with open(run / "samples.tsv", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for r in rows:
        r["pv"] = int(r["pv"])
        r["hit"] = r["hit"] == "True"
        r["refusal"] = r["refusal"] == "True"
        r["decoded"] = r["decoded"] or None
        r["error"] = r["error"] or None
        for k in ("input_tokens", "output_tokens"):
            r[k] = int(r[k] or 0)
        r["reasoning_tokens"] = int(r["reasoning_tokens"]) if r.get("reasoning_tokens") else None
    return rows


LOCAL_ANCHOR_LABEL = "EXPLORATORY (local anchor, not comparable in settings, no project claim)"
FLAG_LABEL = "EXPLORATORY (--exploratory: no project claim)"


MODEL_STATEMENT_HEAD = ("Statement (model-audited decode; provisional: the word stands only under the two-table rule, "
                        "protocol.md §9 H2(a) item 9)")
STATEMENT_RULE = "model_audit.two_table_statement(full, strict, strict_gate_passed)"
STRICT_TWIN_LINE = ("Strict twin: make rescore-strict RUN={run} QUIET=1, then make analyse on "
                    "{run}/sens-ownerrows-<sha8>/.")


def exploratory_label(model: str, manifest: dict, flag: bool) -> str | None:
    """Why this model's analysis is exploratory regardless of the decode gate (None = not forced)."""
    if model.startswith("hf/") or (manifest.get("model") or {}).get("label") == "local anchor":
        return LOCAL_ANCHOR_LABEL
    return FLAG_LABEL if flag else None


def pct(x):
    return "" if x is None else f"{100 * x:.1f}"


def ci_s(ci):
    return "" if not ci else f"[{100 * ci[0]:.1f}, {100 * ci[1]:.1f}]"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--design", required=True)
    ap.add_argument("--stages", default="main")
    ap.add_argument("--layer", type=int, default=3)
    ap.add_argument("--allow-ungated", action="store_true")
    ap.add_argument("--B", type=int, default=stats.B_DEFAULT)
    ap.add_argument("--out-dir", default=None, help="where analysis.json/.md go (default <run>/analysis); use a new "
                    "directory to add a re-analysis next to a committed one instead of replacing it")
    ap.add_argument("--exploratory", action="store_true",
                    help="label every model's result EXPLORATORY (no project claim); local anchors always are")
    a = ap.parse_args()
    run = Path(a.run)
    xprob = exploratory_problem(run)  # X-FORMAT-BUILD (DD-122, X-MEMO B7; D29): an exploratory cls-x1 run is refused before any row is read
    if xprob:
        print(xprob, file=sys.stderr)
        return 4
    stages = set(a.stages.split(","))
    with open(a.design, newline="") as f:
        drows = [r for r in csv.DictReader(f, delimiter="\t") if r["stage"] in stages]
    pairs = {}
    for r in drows:
        p = pairs.setdefault(r["pair_id"], dict(pair_id=r["pair_id"], repo=r["repo"]))
        if r["role"] == "CC+CA":
            p["cc_id"] = r["item_id"]
        elif r["role"] == "WC+CA":
            p["wc_id"] = r["item_id"]
    pairs = [p for p in pairs.values() if "cc_id" in p and "wc_id" in p]
    rows = load_samples(run)
    gate = json.loads((run / "decode_gate.json").read_text()) if (run / "decode_gate.json").exists() else None
    if gate is None:
        gate = aggregate.decode_gate(rows)
    models = sorted({r["model"] for r in rows})
    manifest = json.loads((run / "run_manifest.json").read_text()) if (run / "run_manifest.json").exists() else {}
    labels = {m: exploratory_label(m, manifest, a.exploratory) for m in models}
    resc = json.loads((run / "rescore.json").read_text()) if (run / "rescore.json").exists() else {}
    # PAID-FORMAT (DD-103, B5): the rows of one comparison come from one template version (a re-score is read with
    # the run it re-scores); cls-v1 and cls-v2 rows are never pooled
    src = resc.get("source_run")
    mixed = mixed_versions([run] + ([Path(src)] if src and Path(src).is_dir() else []))
    if mixed:
        print(mixed, file=sys.stderr)
        return 4
    basis = resc.get("decode_basis") or model_audit.decode_basis(rows, MAP_PATH)
    out = dict(run=str(run), stages=sorted(stages), n_pairs=len(pairs), layer=a.layer,
               decode_gate_passed=bool(gate.get("passed")), exploratory=any(labels.values()), models={},
               decode_basis=basis)
    banner = sorted({v for v in labels.values() if v})
    model_basis = basis == model_audit.BASIS_MODEL
    head = []
    for line in model_audit.basis_lines(basis, resc.get("audit_table") or MAP_PATH, bool(gate.get("passed"))):
        head.append(line)
        if model_basis:                                         # PAID-H2-CHECK C2: the strict twin, right after T5
            head.append(STRICT_TWIN_LINE.format(run=resc.get("source_run") or run))
        head.append("")
    md = [f"# Paired analysis — {run.name}" + (f" — {' / '.join(banner)}" if banner else ""), "",
          *head,
          *([f"**{b}**: " + ", ".join(m for m in models if labels[m] == b) + ". The Statement below is the wording the "
             "script prints for a gated run, not a project result." for b in banner] + [""] if banner else []),
          f"Stages: {', '.join(sorted(stages))}; pairs in design: {len(pairs)}; layer {a.layer}; B = {a.B}.",
          f"Decode gate H2: **{'passed' if gate.get('passed') else 'FAILED — results below are EXPLORATORY, no verdict'}**"
          f" (pending unique answers {gate.get('pending_unique_answers')}, failed cells {gate.get('failed_cells')}).", ""]
    pilot = "pilot" in stages
    if pilot:
        md += ["Pilot stage: no Δ statement is made from pilot data (protocol §5.2); figures are EXPLORATORY.", ""]
    for m in models:
        res = stats.analyse(rows, pairs, m, a.layer, a.B, None if pilot else gate, a.allow_ungated and not pilot)
        res["pilot"] = pilot
        if labels[m]:
            res["exploratory"] = True
            res["exploratory_reason"] = labels[m]
        if res["verdict"] and m.startswith("hf/"):
            res["verdict"]["words"] = res["verdict"]["words"].replace("contemporary model", "local anchor")
        c0 = stats.pair_scores(rows, pairs, m, (0,), "all")
        res["pv0_control"] = dict(delta=stats.estimate(c0), ci=stats.cluster_bootstrap(c0, a.B),
                                  n_pairs=sum(len(v) for v in c0.values()),
                                  note="PV0 prompts of the two pair members are identical: this Δ is answer noise")
        one_per_repo = all(len(v) == 1 for v in stats.pair_scores(rows, pairs, m, stats.PRIMARY_PVS, "all").values())
        strata = {}
        for g in ("apache_commons", "other_rq1"):
            reps = {p["repo"] for p in pairs if stats.repo_group(p["repo"]) == g}
            sc = stats.pair_scores(rows, pairs, m, stats.PRIMARY_PVS, "all", reps)
            strata[g] = dict(delta_all=stats.estimate(sc), ci_all=stats.cluster_bootstrap(sc, a.B),
                             n_pairs=sum(len(v) for v in sc.values()), n_repos=len(sc))
        res["source_strata"] = strata
        acc = defaultdict(list)
        for r in rows:
            if r["model"] == m:
                acc[(r["pv"], r["scenario"])].append(r)
        res["acceptance_by_pv_scenario"] = {
            f"PV{pv}|{sc}": dict(n=len(v), **{k: aggregate.stats(v)[k] for k in ("acc_all", "acc_valid", "coverage")},
                                 accept_rate=(sum(1 for r in v if r["decoded"] == "correct") /
                                              max(1, sum(1 for r in v if r["outcome"] != "error"))))
            for (pv, sc), v in sorted(acc.items())}
        out["models"][m] = res
        v = res["verdict"]
        md += [f"## {m}", "",
               "| measure | Δ (points) | 95% CI cluster (primary) | 95% CI stratified | pairs | repos |",
               "|---|---|---|---|---|---|"]
        for meas in ("all", "valid"):
            md.append(f"| acc_{meas} | {pct(res[f'delta_{meas}'])} | {ci_s(res[f'ci_{meas}'])} | "
                      f"{ci_s(res[f'ci_{meas}_stratified'])} | {res[f'n_pairs_{meas}']} | {res[f'n_repos_{meas}']} |")
        if one_per_repo:
            md += ["", "Stratified CI is degenerate here (one pair per repository: nothing to resample within)."]
        md += ["", "Per PV (acc_all): " + "; ".join(
            f"PV{pv} {pct(d['delta'])} {ci_s(d['ci'])}" for pv, d in res["per_pv_all"].items()), ""]
        if res["pv0_control"]["n_pairs"]:
            p0 = res["pv0_control"]
            md += [f"PV0 no-code control (identical prompts for both members, so this is answer noise): "
                   f"Δ {pct(p0['delta'])} {ci_s(p0['ci'])} ({p0['n_pairs']} pairs)", ""]
        stmt = v['words'] + (' — ' + v['note'] if v['note'] else '') if v else 'none (exploratory)'
        if model_basis:                                         # PAID-H2-CHECK C2: provisional until two tables
            res["statement_final"] = None
            res["statement_rule"] = STATEMENT_RULE
        md.append(f"{MODEL_STATEMENT_HEAD if model_basis else 'Statement'}: "
                  f"{labels[m] + ': ' if labels[m] and v else ''}{stmt}")
        md += ["", "Data-source strata (descriptive; does not remove contamination): " + "; ".join(
            f"{g} Δ {pct(s['delta_all'])} {ci_s(s['ci_all'])} ({s['n_pairs']} pairs, {s['n_repos']} repos)"
            for g, s in strata.items()), "", "| PV | scenario | n | acc_all | acc_valid | coverage | accept rate |",
            "|---|---|---|---|---|---|---|"]
        for k, s in res["acceptance_by_pv_scenario"].items():
            pv, sc = k.split("|")
            md.append(f"| {pv} | {sc} | {s['n']} | {pct(s['acc_all'])} | {pct(s['acc_valid'])} | "
                      f"{pct(s['coverage'])} | {pct(s['accept_rate'])} |")
        md.append("")
    od = Path(a.out_dir) if a.out_dir else run / "analysis"
    od.mkdir(parents=True, exist_ok=True)
    (od / "analysis.json").write_text(json.dumps(out, indent=2, default=str) + "\n")
    (od / "analysis.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
