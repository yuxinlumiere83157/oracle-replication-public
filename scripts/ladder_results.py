"""P10-ANALYSIS (owner note 2026-12-07 22:5x items 1 and 4): the P10 evidence files of finished runs, from committed
outputs only. No model, paid or web call; no answer string, audit sheet, decode table or samples.tsv is read.

  .venv/bin/python -I scripts/ladder_results.py build [--check]      (make ladder / make ladder-check)
  .venv/bin/python -I scripts/ladder_results.py sources --ws <workspace root>   (refresh the two pinned copies)

Writes:
  results/ladder.csv               one row per contemporary model tier x decoding, main stage (protocol §3, §5.2), and
                                   the fixed not-measured rows of Sonnet 5.5 and Fable 5.2 (D24); no X-FORMAT figure
  results/pareto.csv, pareto.png   the Haiku 5.5 effort sweep (PLAN P10 step 4; D18 item 2) as the committed
                                   analyses give it; the thinking-off point has no committed command and is "not given"
  results/ladder_registration.csv  registered-rules test: last change of the producing code (git, as of the commit
                                   that added the analysis output) against the run's first submission

Reads (all committed): for each run the analysis/analysis.json and summary.json and rescore.json of the two re-score
folders that REPORT §4 cites (`rescore-cd020300` model-audited, `sens-ownerrows-9467207e` strict), the run's
run_manifest.json and batch_ids.jsonl, the batch's batch_result.json and (comparator) version_record.json, and two
pinned copies of workspace rows under results/ladder_sources/ (oracle ledger rows of these sub-runs; the D30
re-cost rows). `sources` refreshes the copies from the workspace (verbatim lines; it never edits the workspace).

Exit codes: 0 ok; 1 `--check` found a difference; 3 an input contradicts another (gate failed, ledger sum differs from
the booked cost, re-score of another run); 4 a run is an exploratory X-FORMAT run (cls-x1; refused, D29).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls.template_versions import exploratory_problem  # noqa: E402

NZ = ZoneInfo("Pacific/Auckland")
P = "runs/2026-12-02/paid"
FULL, STRICT = "rescore-cd020300", "sens-ownerrows-9467207e"
DECODINGS = ((FULL, "model-audited (owner step not done)"), (STRICT, "strict (model marks counted as unparsed)"))
NM = "not measured"
NG = "not given"
TIERS = (
    dict(tier="Claude Haiku 5.5 (contemporary model)", batch="expand-haiku", run=f"{P}/expand-haiku/main/run"),
    dict(tier="Claude Opus 5.5 (contemporary model)", batch="expand-opus", run=f"{P}/expand-opus/main/run"),
    dict(tier="deepseek-flash (contemporary model)", batch="noncl-comparator", run=f"{P}/noncl-comparator/main/run",
         version_record=f"{P}/noncl-comparator/version_record.json"),
)
NOT_MEASURED_TIERS = ("Claude Sonnet 5.5 (contemporary model) — not measured",
                      "Claude Fable 5.2 (contemporary model) — not measured")
EFFORT = (("low", f"{P}/expand-effort/effort-low/run"), ("medium", f"{P}/expand-effort/effort-medium/run"),
          ("high", f"{P}/expand-effort/effort-high/run"))
EFFORT_BATCH = f"{P}/expand-effort/batch_result.json"
SOURCES = ROOT / "results" / "ladder_sources"
LEDGER_COPY, RECOST_COPY = "ledger_rows.jsonl", "recost_rows.jsonl"
WS_LEDGER, WS_RECOST = "ops/ledger/batches.jsonl", "ops/logs/recost-cache-writes-20261203.jsonl"
OUT_LADDER, OUT_PARETO_CSV, OUT_PARETO_PNG, OUT_REG = ("results/ladder.csv", "results/pareto.csv",
                                                       "results/pareto.png", "results/ladder_registration.csv")
# protocol §3.2 layer-3 words (oracle_cls.stats.LAYER3_WORDS without the parenthetical)
WORDS = {"positive": "direction holds for this contemporary model",
         "negative": "direction reversed for this contemporary model",
         "small": "no difference of 3 points or more for this contemporary model",
         "inconclusive": "inconclusive for this contemporary model",
         "missing": "inconclusive for this contemporary model (missing-output sensitive)"}
PROVISIONAL = " (provisional: the owner's blind audit is not done, D22)"
# code that produces a figure (the registered command and what it imports for the figure); decode-table rows are
# written after a run by design (protocol §9 H2(a)) and are not code
CODE_MAIN = ("scripts/analyse_pairs.py", "oracle_cls/stats.py", "oracle_cls/aggregate.py", "scripts/rescore.py",
             "oracle_cls/model_audit.py", "oracle_cls/decode.py", "oracle_cls/template_versions.py",
             "oracle_cls/noncl.py")  # noncl: imported by aggregate.py (P10-ANALYSIS-CHECK C2)
LADDER_COLS = ("tier", "model_sent", "served_id", "documented_version", "decoding", "stage", "pairs_acc_all",
               "pairs_acc_valid", "repositories", "delta_acc_all_pts", "ci95_acc_all_low", "ci95_acc_all_high",
               "delta_acc_valid_pts", "ci95_acc_valid_low", "ci95_acc_valid_high", "statement", "requests", "errors",
               "refusals", "input_tokens", "output_tokens", "thinking_tokens", "cost_booked_usd",
               "cost_corrected_usd", "settings", "source")
PARETO_COLS = ("point", "label", "model", "thinking", "effort", "pv", "pairs", "repositories", "delta_acc_all_pts",
               "ci95_acc_all_low", "ci95_acc_all_high", "delta_acc_valid_pts", "cc_ca_accepted", "wc_ca_accepted",
               "per_role", "requests", "input_tokens", "output_tokens", "thinking_tokens", "cost_booked_usd",
               "cost_corrected_usd", "source")
REG_COLS = ("figure", "run", "code_file", "last_change_commit", "last_change_nzdt", "first_submission_nzdt", "order",
            "label")


class InputError(Exception):
    code = 3


class Refused(Exception):
    code = 4


def jload(root: Path, rel: str):
    return json.loads((root / rel).read_text(encoding="utf-8"))


def pts(x) -> str:
    return f"{100 * x:.1f}"


def usd(x) -> str:
    return f"{x:.6f}"


def refuse_exploratory(root: Path, runs) -> None:
    for r in runs:
        msg = exploratory_problem(root / r)
        if msg:
            raise Refused(msg.replace(str(root) + "/", ""))


def read_decoding(root: Path, run: str, folder: str) -> dict:
    d = f"{run}/{folder}"
    resc = jload(root, f"{d}/rescore.json")
    if resc.get("source_run") != run:
        raise InputError(f"{d}/rescore.json re-scores {resc.get('source_run')}, not {run}")
    an = jload(root, f"{d}/analysis/analysis.json")
    summ = jload(root, f"{d}/summary.json")
    if not (an.get("decode_gate_passed") and resc.get("decode_gate_passed")):
        raise InputError(f"{d}: decode gate H2 not passed; no Δ is given (protocol §3.1)")
    (model, res), = an["models"].items()
    return dict(folder=d, an=an, res=res, model=model, summ=summ, resc=resc)


def ledger_rows(root: Path) -> list[dict]:
    return [json.loads(x) for x in (root / "results/ladder_sources" / LEDGER_COPY).read_text().splitlines() if x]


def recost_rows(root: Path) -> dict:
    return {r["run"]: r for r in (json.loads(x) for x in
                                  (root / "results/ladder_sources" / RECOST_COPY).read_text().splitlines() if x)
            if "run" in r}


def subrun_record(root: Path, batch_result: str, run: str) -> dict:
    br = jload(root, batch_result)
    sub = [s for s in br["subruns"] if s["out"] == run]
    if len(sub) != 1:
        raise InputError(f"{batch_result}: no single sub-run with out = {run}")
    return sub[0]


def costs(root: Path, run: str, batch_result: str) -> tuple[str, str, str]:
    """(booked, corrected, note). Booked = run_manifest cost.computed_from_tokens.usd, which must equal the sum of
    the sub-run's ledger rows (estimates plus settlements); corrected = the D30 re-cost (Anthropic runs only)."""
    man = jload(root, f"{run}/run_manifest.json")
    booked = float(man["cost"]["computed_from_tokens"]["usd"])
    sub = subrun_record(root, batch_result, run)
    ids = set(sub["batch_ids"]) | set(sub["settlements"])
    rows = [r for r in ledger_rows(root) if r["batch_id"] in ids]
    if {r["batch_id"] for r in rows} != ids:
        raise InputError(f"{run}: ledger copy lacks rows {sorted(ids - {r['batch_id'] for r in rows})}")
    total = sum(float(r.get("estimated_usd") or 0) + float(r.get("actual_usd") or 0) for r in rows)
    if abs(total - booked) > 5e-6:
        raise InputError(f"{run}: ledger rows sum to {total:.6f}, run_manifest books {booked:.6f}")
    if man["model"]["requested_id"].startswith("anthropic/"):
        rc = recost_rows(root).get(run)
        if rc is None or abs(float(rc["booked_usd"]) - booked) > 5e-7:
            raise InputError(f"{run}: no D30 re-cost row with booked_usd {booked:.6f}")
        return usd(booked), usd(float(rc["real_usd"])), "D30 re-cost (cache writes at 1.25x)"
    return usd(booked), usd(booked), "no D30 correction: not an Anthropic request (no cache writes billed)"


def settings_text(man: dict) -> str:
    s = man.get("settings") or {}
    parts = [f"max_tokens {s.get('max_tokens')}", f"thinking {s.get('thinking')}",
             f"effort {s.get('effort') if s.get('effort') else 'not sent'}"]
    if s.get("temperature") is not None:
        parts.append(f"temperature {s['temperature']} sent; server-side mapping not documented (D20)")
    else:
        parts.append("temperature not set (D16)")
    parts.append("Message Batches" if s.get("batch") else "no batch API")
    return "; ".join(parts)


def ladder(root: Path) -> list[dict]:
    out = []
    for t in TIERS:
        run = t["run"]
        man = jload(root, f"{run}/run_manifest.json")
        if man["prompt"]["version"] != "cls-v2":
            raise InputError(f"{run}: template {man['prompt']['version']}, not cls-v2")
        dec = {f: read_decoding(root, run, f) for f, _ in DECODINGS}
        full_key = dec[FULL]["res"]["verdict"]["key"]
        strict_key = dec[STRICT]["res"]["verdict"]["key"]
        strict_gate = bool(dec[STRICT]["an"]["decode_gate_passed"])
        word = WORDS[full_key] if (strict_gate and strict_key == full_key) else WORDS["inconclusive"]
        if t.get("version_record"):
            vr = jload(root, t["version_record"])
            version = (f"{', '.join(vr['versions_read'])} (D20; {len(vr['reads'])} reads; crossing versions: "
                       f"{'yes' if vr['crossing_versions'] else 'no'})")
        else:
            version = "n/a (Anthropic id; no dated version is documented)"
        booked, corrected, note = costs(root, run, f"{P}/{t['batch']}/batch_result.json")
        for folder, label in DECODINGS:
            d = dec[folder]
            res, summ = d["res"], d["summ"]
            tok = summ["tokens"]
            if folder == FULL:
                stmt = word + PROVISIONAL
            else:
                stmt = ("same class under the strict decoding (two-table rule, protocol §9 H2(a) item 9)"
                        if strict_key == full_key else "different class under the strict decoding: the entry reads "
                        "inconclusive (two-table rule)")
            out.append(dict(
                tier=t["tier"], model_sent=man["model"]["requested_id"],
                served_id=", ".join(man["model"]["served_ids"]), documented_version=version, decoding=label,
                stage="main (protocol §5.2; 300-pair design)", pairs_acc_all=res["n_pairs_all"],
                pairs_acc_valid=res["n_pairs_valid"], repositories=res["n_repos_all"],
                delta_acc_all_pts=pts(res["delta_all"]), ci95_acc_all_low=pts(res["ci_all"][0]),
                ci95_acc_all_high=pts(res["ci_all"][1]), delta_acc_valid_pts=pts(res["delta_valid"]),
                ci95_acc_valid_low=pts(res["ci_valid"][0]), ci95_acc_valid_high=pts(res["ci_valid"][1]),
                statement=stmt, requests=tok["n_samples"], errors=summ["errors"],
                refusals=sum(int(c["refusals"]) for c in summ["by_scenario"]), input_tokens=tok["input_total"],
                output_tokens=tok["output_total"], thinking_tokens=tok["reasoning_total"], cost_booked_usd=booked,
                cost_corrected_usd=corrected, settings=settings_text(man),
                source=(f"{d['folder']}/analysis/analysis.json; {d['folder']}/summary.json; {run}/run_manifest.json; "
                        f"cost: {note}")))
    for name in NOT_MEASURED_TIERS:
        out.append({c: (name if c == "tier" else NM) for c in LADDER_COLS})
    return out


def pareto(root: Path) -> list[dict]:
    out = []
    for level, run in EFFORT:
        man = jload(root, f"{run}/run_manifest.json")
        dec = {f: read_decoding(root, run, f) for f, _ in DECODINGS}
        full, strict = dec[FULL]["res"], dec[STRICT]["res"]
        if (full["delta_all"], full["ci_all"]) != (strict["delta_all"], strict["ci_all"]):
            raise InputError(f"{run}: the two decodings differ; the pareto point would need both")
        summ = dec[FULL]["summ"]
        cell = {c["scenario"]: c for c in summ["by_scenario"] if c["pv"] == 1}
        booked, corrected, note = costs(root, run, EFFORT_BATCH)
        tok = summ["tokens"]
        out.append(dict(
            point=f"effort {level}", label="registered, descriptive (D18 item 2; no statement, protocol §3.1)",
            model=man["model"]["requested_id"], thinking=man["settings"]["thinking"], effort=level, pv="PV1",
            pairs=full["n_pairs_all"], repositories=full["n_repos_all"], delta_acc_all_pts=pts(full["delta_all"]),
            ci95_acc_all_low=pts(full["ci_all"][0]), ci95_acc_all_high=pts(full["ci_all"][1]),
            delta_acc_valid_pts=pts(full["delta_valid"]), cc_ca_accepted=cell["CC+CA"]["hits"],
            wc_ca_accepted=cell["WC+CA"]["hits"], per_role=cell["CC+CA"]["n"], requests=tok["n_samples"],
            input_tokens=tok["input_total"], output_tokens=tok["output_total"], thinking_tokens=tok["reasoning_total"],
            cost_booked_usd=booked, cost_corrected_usd=corrected,
            source=f"{dec[FULL]['folder']}/analysis/analysis.json (same under {STRICT}); summary.json; cost: {note}"))
    off = {c: NG for c in PARETO_COLS}
    off.update(point="thinking off (Haiku 5.5 main run, same 48 pairs)", model="anthropic/claude-haiku-5-5",
               thinking="disabled", effort="low (sent; no thinking)", pv="PV1",
               label="not given: no command committed before the runs computes it (REPORT §4); not added post hoc",
               source="docs/paid_batches.md expand-effort row names it; no committed command")
    out.append(off)
    return out


# --------------------------------------------------------------------------------------------- registration test
def git(root: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if r.returncode:
        raise InputError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def nz(ts: str) -> str:
    return dt.datetime.fromisoformat(ts).astimezone(NZ).strftime("%Y-%m-%d %H:%M:%S")


def first_submission(root: Path, run: str) -> str:
    first = (root / run / "batch_ids.jsonl").read_text().splitlines()[0]
    return json.loads(first)["t"]


def registration(root: Path) -> list[dict]:
    out = []
    groups = [("main-stage Δ, CI, statement, strata (paired, §3.1-3.2)", t["run"]) for t in TIERS]
    groups += [(f"effort sweep Δ and CI, effort {lvl} (descriptive)", run) for lvl, run in EFFORT]
    for figure, run in groups:
        sub = first_submission(root, run)
        for folder, _ in DECODINGS:
            an = f"{run}/{folder}/analysis/analysis.json"
            added = git(root, "log", "--diff-filter=A", "--format=%H", "-1", "--", an)
            if not added:
                raise InputError(f"{an} is not committed")
            for code in CODE_MAIN:
                h, ts = git(root, "log", "-1", "--format=%H %cI", added, "--", code).split()
                first = dt.datetime.fromisoformat(ts) < dt.datetime.fromisoformat(sub)
                out.append(dict(figure=f"{figure}; {folder}", run=run, code_file=code, last_change_commit=h[:7],
                                last_change_nzdt=nz(ts), first_submission_nzdt=nz(sub),
                                order="code first" if first else "run first",
                                label="registered" if first else "exploratory (post hoc)"))
    for figure, run, why in (
            ("Haiku 5.5 paired Δ on 1,000 pairs (main + ext1000 as one set, §5.2)", f"{P}/expand-haiku/main/run",
             "no committed command reads the two sub-run folders as one set (scripts/analyse_pairs.py reads one "
             "folder); the only pooled figure is the U1 driver's comparator (code of 2026-12-02 23:00, exploratory, "
             "REPORT §4)"),
            ("repeat agreement between two passes (§5.5)", f"{P}/expand-haiku/repeat/run",
             "protocol §5.5 names the figure; no code committed before the runs computes it"),
            ("effort sweep thinking-off point on the same 48 pairs (D18 item 2)", f"{P}/expand-haiku/main/run",
             "no committed command restricts the main run to the 48 sweep pairs")):
        out.append(dict(figure=figure, run=run, code_file="none", last_change_commit=NG, last_change_nzdt=NG,
                        first_submission_nzdt=nz(first_submission(root, run)), order="no code before the run",
                        label=f"{NG}: {why}"))
    return out


# --------------------------------------------------------------------------------------------- writers
def csv_bytes(cols, rows) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def png_bytes(rows: list[dict]) -> bytes:
    import os
    os.environ.setdefault("MPLCONFIGDIR", str(Path(os.environ.get("TMPDIR", "/tmp")) / "mpl-ladder"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    pts_ = [r for r in rows if r["point"].startswith("effort ")]
    x = [float(r["cost_corrected_usd"]) for r in pts_]
    y = [float(r["delta_acc_all_pts"]) for r in pts_]
    lo = [yy - float(r["ci95_acc_all_low"]) for yy, r in zip(y, pts_)]
    hi = [float(r["ci95_acc_all_high"]) - yy for yy, r in zip(y, pts_)]
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "svg.hashsalt": "ladder"})
    fig, ax = plt.subplots(figsize=(7.2, 4.6), dpi=120)
    ax.axhline(0, color="#999999", lw=0.8)
    ax.plot(x, y, color="#4a6fa5", lw=1.2, zorder=1,
            label="frontier through the three measured points (descriptive; levels not tested)")
    ax.errorbar(x, y, yerr=[lo, hi], fmt="o", color="#1f3b63", ecolor="#7f9cc4", capsize=4, zorder=2,
                label="Δ acc_all, 95% cluster-bootstrap CI over 24 repositories")
    for r, xx, yy in zip(pts_, x, y):
        ax.annotate(f"effort {r['effort']}\n{int(r['output_tokens']):,} output tokens", (xx, yy),
                    textcoords="offset points", xytext=(8, -4), fontsize=8)
    ax.set_xlim(min(x) - 0.1 * (max(x) - min(x)), max(x) + 0.35 * (max(x) - min(x)))
    ax.set_xlabel("cost of the 192 requests, US$ (corrected for cache writes, D30)")
    ax.set_ylabel("paired Δ acc_all, points (CC+CA minus WC+CA)")
    ax.set_title("Claude Haiku 5.5 (contemporary model), adaptive thinking: effort sweep\n"
                 "48 pairs in 24 repositories, PV1 only; descriptive, no statement", fontsize=10)
    ax.legend(loc="lower right", fontsize=7.5, frameon=False)
    fig.text(0.01, 0.01, "Thinking-off point on the same 48 pairs: not given (no committed command). "
             "Source: results/pareto.csv.", fontsize=7, color="#555555")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    buf = io.BytesIO()
    fig.savefig(buf, format="png", metadata={"Software": None})
    plt.close(fig)
    return buf.getvalue()


def build(root: Path, check: bool) -> int:
    runs = [t["run"] for t in TIERS] + [r for _, r in EFFORT]
    refuse_exploratory(root, runs)
    lad = ladder(root)
    par = pareto(root)
    outs = {OUT_LADDER: csv_bytes(LADDER_COLS, lad), OUT_PARETO_CSV: csv_bytes(PARETO_COLS, par),
            OUT_PARETO_PNG: png_bytes(par), OUT_REG: csv_bytes(REG_COLS, registration(root))}
    bad = []
    for rel, data in outs.items():
        p = root / rel
        if check:
            if not p.exists() or p.read_bytes() != data:
                bad.append(rel)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
    if check:
        print("ladder check: " + ("ok, byte for byte" if not bad else "differs: " + ", ".join(bad)))
        return 1 if bad else 0
    print("wrote " + ", ".join(outs))
    return 0


def sources(root: Path, ws: Path) -> int:
    """Copy, verbatim, the workspace ledger rows of these sub-runs (plus the D30 P10-expand correction row) and the
    D30 re-cost rows of these runs into results/ladder_sources/."""
    ids = set()
    runs = [t["run"] for t in TIERS] + [r for _, r in EFFORT]
    for t in TIERS:
        ids |= {i for s in jload(root, f"{P}/{t['batch']}/batch_result.json")["subruns"] for i in
                s["batch_ids"] + s["settlements"]}
    ids |= {i for s in jload(root, EFFORT_BATCH)["subruns"] for i in s["batch_ids"] + s["settlements"]}
    ids.add("correction-20261203-cachewrite-P10-expand")
    led = [x for x in (ws / WS_LEDGER).read_text().splitlines() if x and json.loads(x).get("batch_id") in ids]
    rc = [x for x in (ws / WS_RECOST).read_text().splitlines() if x and json.loads(x).get("run") in runs]
    (root / "results/ladder_sources").mkdir(parents=True, exist_ok=True)
    (root / "results/ladder_sources" / LEDGER_COPY).write_text("\n".join(led) + "\n")
    (root / "results/ladder_sources" / RECOST_COPY).write_text("\n".join(rc) + "\n")
    print(f"copied {len(led)} ledger rows and {len(rc)} re-cost rows")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("--check", action="store_true")
    b.add_argument("--root", default=str(ROOT))
    s = sp.add_parser("sources")
    s.add_argument("--ws", required=True)
    s.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    try:
        if a.cmd == "sources":
            return sources(root, Path(a.ws))
        return build(root, a.check)
    except (InputError, Refused) as e:
        print(f"ladder_results: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
