"""Template-sensitivity table of ONE model: its cls-v1 run and its cls-v2 run side by side (PAID-FORMAT, DD-103;
docs/deviations.md D23 item (3) and Limits; memo PAID-FORMAT-MEMO Q3, review C4).

  .venv/bin/python -I scripts/template_sensitivity.py --v1 <cls-v1 run dir> --v2 <cls-v2 run dir> --out <dir>

Takes exactly two runs. Both must have a run_manifest.json; the first must record template cls-v1 and the second
cls-v2; both must be runs of the same model (manifest model.requested_id, and one model in each samples.tsv) on the
same items (manifest data.sha256) and the same PVs. Otherwise it stops with one line (exit 4).

Writes <out>/template_sensitivity.json and .md: per template, per scenario x PV (and all PVs pooled), the validity
counts (requests, errors, answered, unparsed, refusals, truncated). Acceptance (share of non-error answers decoded
"correct") is added ONLY for the local anchor (a model id starting with hf/ or manifest model.label "local anchor"):
its two runs on identical items, seed and settings are the one acceptance comparison of the two templates. For a
Claude tier (the cls-v1 and cls-v2 pilots) the table shows validity counts only: the cls-v1 pilots support no
accuracy (decode gate not passed), so their effect on acceptance is not measured there.

Description only: no test, no interval, no statement, no pooling of the two templates into one figure.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from oracle_cls import stats  # noqa: E402
from oracle_cls.prompt import TEMPLATE_VERSION, V1_VERSION  # noqa: E402
from oracle_cls.template_versions import run_template  # noqa: E402

COUNTS = ("requests", "errors", "answered", "unparsed", "refusals", "truncated")


def is_local_anchor(model: str, manifest: dict) -> bool:
    return model.startswith("hf/") or (manifest.get("model") or {}).get("label") == "local anchor"


def cell(rs: list[dict], acceptance: bool) -> dict:
    c = Counter(stats._outcome(r) for r in rs)
    d = dict(requests=len(rs), errors=c["error"], answered=c["answered"], unparsed=c["unparsed"],
             refusals=c["refusal"], truncated=c["truncated"])
    if acceptance:
        n = len(rs) - c["error"]
        acc = sum(1 for r in rs if stats._outcome(r) == "answered" and str(r.get("decoded")) == "correct")
        d["acceptance"] = round(acc / n, 6) if n else None
    return d


def check(v1: Path, v2: Path) -> tuple[str | None, dict]:
    """(one-line refusal or None, info)."""
    from analyse_pairs import load_samples  # noqa: PLC0415  (the protocol analysis's samples.tsv reader)
    info = {}
    for tag, run, want in (("v1", v1, V1_VERSION), ("v2", v2, TEMPLATE_VERSION)):
        man = run / "run_manifest.json"
        if not man.exists() or not (run / "samples.tsv").exists():
            return f"refusing: {run} has no run_manifest.json / samples.tsv", info
        ver, _ = run_template(run)
        if ver != want:
            return f"refusing: {run} records template {ver}, expected {want} as --{tag}", info
        m = json.loads(man.read_text(encoding="utf-8"))
        rows = load_samples(run)
        models = sorted({r["model"] for r in rows})
        if len(models) != 1:
            return f"refusing: {run} holds {len(models)} models; one model per run", info
        info[tag] = dict(run=str(run), manifest=m, rows=rows, model=models[0])
    a, b = info["v1"], info["v2"]
    if a["model"] != b["model"] or (a["manifest"].get("model") or {}).get("requested_id") != \
            (b["manifest"].get("model") or {}).get("requested_id"):
        return f"refusing: the two runs are of different models ({a['model']} / {b['model']})", info
    if (a["manifest"].get("data") or {}).get("sha256") != (b["manifest"].get("data") or {}).get("sha256"):
        return "refusing: the two runs are on different item files (data.sha256)", info
    if {(r["id"], r["pv"]) for r in a["rows"]} != {(r["id"], r["pv"]) for r in b["rows"]}:
        return "refusing: the two runs do not hold the same item x PV requests", info
    return None, info


def table(info: dict) -> dict:
    acc = is_local_anchor(info["v1"]["model"], info["v1"]["manifest"])
    out = dict(model=info["v1"]["model"], acceptance_shown=acc,
               rule="local anchor: validity counts and acceptance; other models: validity counts only (D23)",
               runs={t: info[t]["run"] for t in ("v1", "v2")}, cells={})
    for tag, ver in (("v1", V1_VERSION), ("v2", TEMPLATE_VERSION)):
        rows = info[tag]["rows"]
        keys = sorted({(r["scenario"], int(r["pv"])) for r in rows})
        cells = {f"{s} PV{p}": cell([r for r in rows if r["scenario"] == s and int(r["pv"]) == p], acc)
                 for s, p in keys}
        for s in sorted({r["scenario"] for r in rows}):
            cells[f"{s} all PVs"] = cell([r for r in rows if r["scenario"] == s], acc)
        out["cells"][ver] = cells
    return out


def report_md(t: dict) -> str:
    cols = list(COUNTS) + (["acceptance"] if t["acceptance_shown"] else [])
    L = [f"# Template sensitivity — {t['model']} (cls-v1 vs cls-v2; descriptive, D23)", "",
         f"Runs: cls-v1 `{t['runs']['v1']}`; cls-v2 `{t['runs']['v2']}`. {t['rule']}. No test, no interval, no "
         "statement.", "", "| cell | template | " + " | ".join(cols) + " |", "|---|---|" + "---|" * len(cols)]
    v1, v2 = t["cells"][V1_VERSION], t["cells"][TEMPLATE_VERSION]
    for k in v1:
        for ver, d in ((V1_VERSION, v1[k]), (TEMPLATE_VERSION, v2.get(k, {}))):
            L.append(f"| {k} | {ver} | " + " | ".join("" if d.get(c) is None else str(d.get(c)) for c in cols) + " |")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--v1", required=True, help="the model's cls-v1 run dir")
    ap.add_argument("--v2", required=True, help="the same model's cls-v2 run dir")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    why, info = check(Path(a.v1), Path(a.v2))
    if why:
        print(why, file=sys.stderr)
        return 4
    t = table(info)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "template_sensitivity.json").write_text(json.dumps(t, indent=1) + "\n", encoding="utf-8")
    (out / "template_sensitivity.md").write_text(report_md(t), encoding="utf-8")
    print(f"wrote {out / 'template_sensitivity.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
