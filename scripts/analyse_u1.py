"""U1 analysis driver (U1-BUILD; DD-126 as changed by HEADROOM-DDC-REV C2, C3; protocol §3.4; deviation D28).

A driver only: it calls the registered layer-2 unpaired functions, unchanged, at the commits registered before the first
Haiku cls-v2 outcome (2026-12-02 02:55:18 NZDT): scripts/layer2_analyse.py at 8874da5 (`analyse`, `per_repo`) and
oracle_cls/layer2.py at 4537a4c (both re-checked here against those blobs; any difference -> exit 4). No new
estimator. It writes, per scenario x PV cell, the validity counts, acc_all and acc_valid with their denominators and
the interval the registered functions return (§3.1 cluster bootstrap over repositories, seed 20261113, B = 10,000);
the three per-PV Δ and the primary Δ of §3.3 (i) by acc_all with their intervals, acc_valid beside them; and, only
when the gate passed and the set is complete, the one descriptive subtraction U1 primary Δ minus the comparator (D28):
Haiku's registered paired Δ by protocol §3.1 (oracle_cls.stats: pair_scores + estimate, acc_all) on the §5.2 pair set
(main + ext1000, 1,000 pairs, cls-v2), with no interval. Every figure is captioned "descriptive (§3.4), no statement".
It writes NO agreement class, no ±5 band, no per-PV or Finding 1 class, no statement word and no paper figure: the keys
the registered functions return for those are dropped unprinted (KEEP_TOP and DROP_* below).

Rows: U1's own responses only, decoded by the route of the Haiku cls-v2 runs (the comparator's): decoder d2 with the
shared audit table, strings pending audit by the DD-096 route. Each sub-run is read from its re-score under the CURRENT
decoder and audit table (<run>/rescore-<decoder sha8>/samples.tsv, `make rescore RUN=<run> QUIET=1`), or from its own
samples.tsv when it was scored with the current scorer (oracle_cls.batches.h2_passed's rule); never through
scripts/layer2_run.py `sample_rows` and never through the layer-2 owner sheet. The runner already reduced each sub-run
to one row per request (oracle_cls.fetched.merge_rows: first non-error draw); the driver refuses a duplicate
(item id, PV) across the set. The comparator's rows are read the same way, with the same decoder sha8.

Gate (C3): the registered decode_gate() (H2 limits) over U1's six cells, all or nothing:
  (a) passed                      -> the figures above;
  (b) failed after the audit      -> validity counts only, labelled exploratory (nothing pending; a limit failed);
  (c) pending audit               -> validity counts only, status "gate pending audit", not exploratory, not failed
                                     (strings still pending; with --closing-summary the status is the one written into
                                     the 10 December closing summary). Its figures are computed later under this rule.

--strict (DD-130; protocol §9 H2(a) item 9; written 2026-12-03, after the U1 outcome, so its output is exploratory):
the strict twin. Every run, U1's 31 sub-runs and the comparator's main + ext1000, is read from its strict re-score
<run>/sens-ownerrows-<s8>/samples.tsv (`make rescore-strict RUN=<run> QUIET=1`: decoder d2 with every `model-audit:`
row of the audit table read as unparsed), where s8 is found as scripts/rescore.py --strict and scripts/analyse_rq2.py
find it: the sha8 of the decoder over the strict copy of the CURRENT audit table (model_audit.strict_table_bytes);
nothing else changes (same registered functions, same set-level decode gate over the strict rows, same comparator
recomputation, strict on both sides). A run without its current strict folder refuses (exit 4, the command named);
there is no fallback to the run's own samples.tsv. No --comparator-record (DD-131: no comparator record for U1).
Every caption and the json carry STRICT_CAPTION; output goes to runs/<date>/u1-analysis-strict/ (or --out) as
u1_analysis_strict.json / .md, never into a folder named u1-analysis or one holding a default u1_analysis.json.

  .venv/bin/python -I scripts/analyse_u1.py [--mock --sandbox DIR] [--out DIR] [--closing-summary] [--strict]
Exit 0 written; 4 bad input (layer-2 code changed, a sub-run needing `make rescore` or, with --strict, `make
rescore-strict`, a template other than cls-v2, duplicate rows, no U1 run, a strict output folder that is not new).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import importlib.util
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import aggregate, stats  # noqa: E402
from oracle_cls import batches as B  # noqa: E402
from oracle_cls import layer2 as L  # noqa: E402

NZ = ZoneInfo("Pacific/Auckland")
REGISTERED = {"scripts/layer2_analyse.py": "8874da5", "oracle_cls/layer2.py": "4537a4c"}
CAPTION = "descriptive (§3.4), no statement"
SCENARIOS = ("CC+CA", "WC+CA")
# keys of the registered functions' output that U1 never writes (HEADROOM-DDC-REV C2)
KEEP_TOP = ("h2_passed", "validity", "cells", "delta_by_pv", "primary")   # a whitelist: every other key of analyse()
# (agreement_counts, overall, rq2, rq2_drop, rq2_agreement_counts, note, step_status, ...) is dropped unprinted
DROP_CELL = ("paper", "agreement")
DROP_DELTA = ("paper", "agreement", "cls")
DROP_PRIMARY = ("key", "statement", "note")
STATUS_PENDING = "gate pending audit"
DESIGN = "runs/2026-11-13/pairs/design_items.tsv"
# DD-130: the strict twin (--strict)
STRICT_CAPTION = ("strict twin (protocol 9 H2(a) item 9), computed by a driver option written after the outcome "
                  "(DD-130); exploratory")
STRICT_PREFIX = "sens-ownerrows-"


def registered_code_problem() -> str | None:
    """The two registered files must equal their blobs at the registered commits (no edit since)."""
    bad = []
    for path, commit in REGISTERED.items():
        want = subprocess.run(["git", "-C", str(ROOT), "rev-parse", f"{commit}:{path}"], capture_output=True, text=True)
        have = subprocess.run(["git", "-C", str(ROOT), "hash-object", str(ROOT / path)], capture_output=True, text=True)
        if want.returncode or have.returncode or want.stdout.strip() != have.stdout.strip():
            bad.append(f"{path} differs from its registered blob at {commit}")
    return "; ".join(bad) or None


def load_layer2_analyse():
    spec = importlib.util.spec_from_file_location("layer2_analyse_registered", ROOT / "scripts" / "layer2_analyse.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def strict_sha8() -> str:
    """s8 of the current strict decoding, as scripts/rescore.py --strict names its folder: the decoder sha over the
    strict copy of the repository's current audit table (every model-audit row read as unparsed)."""
    from oracle_cls import model_audit as MA
    from oracle_cls.decode import MAP_PATH
    return MA.decoder_sha_for_bytes(MA.strict_table_bytes(MAP_PATH))[:8]


def scored_dir(run: Path, strict: bool = False) -> tuple[Path | None, str]:
    """Where a run's rows under the current decoder and table are: its rescore-<sha8>/, else the run itself if it was
    scored with the current scorer; else None and the command that makes them. With strict (DD-130) only its
    sens-ownerrows-<s8>/ of the current strict table counts (no fallback)."""
    if strict:
        s8 = strict_sha8()
        sd = run / f"{STRICT_PREFIX}{s8}"
        if (sd / "samples.tsv").exists():
            return sd, s8
        return None, f"make rescore-strict RUN={B.rel(run)} QUIET=1"
    from oracle_cls.decode import decoder_sha256
    from oracle_cls.task import scorer_sha256
    d8 = decoder_sha256()[:8]
    resc = run / f"rescore-{d8}"
    if (resc / "samples.tsv").exists():
        return resc, d8
    man = run / "run_manifest.json"
    scorer = (json.loads(man.read_text()).get("scorer") or {}).get("sha256") if man.exists() else None
    if scorer == scorer_sha256() and (run / "samples.tsv").exists():
        return run, d8
    return None, f"make rescore RUN={B.rel(run)} QUIET=1"


def load_rows(path: Path) -> list[dict]:
    with open(path / "samples.tsv", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for r in rows:
        r["pv"] = int(r["pv"])
        r["hit"] = r["hit"] == "True"
        r["refusal"] = r["refusal"] == "True"
        r["decoded"] = r["decoded"] or None
        r["error"] = r["error"] or None
    return rows


def roots_for(a) -> list[Path]:
    if a.mock:
        sandbox = Path(a.sandbox) if a.sandbox else Path("/tmp") / f"oracle-ready-sandbox-{dt.datetime.now(NZ).date()}"
        return [sandbox / "paid"]
    return B.workspace_roots(ROOT)


def collect(roots: list[Path], strict: bool = False) -> dict:
    """U1 sub-runs: per batch its result facts (no outcome) and the scored rows folder."""
    subs, problems = {}, []
    for n in B.U1_NAMES:
        d = B.submitted(n, roots)
        if not d:
            subs[n] = dict(submitted=False)
            continue
        sub = next((s for s in d.get("subruns", []) if s.get("name") == B.U1_SUBRUN), None)
        run = B.absp(sub["out"]) if sub else None
        e = dict(submitted=True, final=bool(d.get("finished")) and d.get("exit") == 0, exit=d.get("exit"),
                 run=B.rel(run) if run else None)
        if run and run.exists():
            tp = B.template_problem(run)
            if tp:
                problems.append(f"{n}: {tp}")
            path, info = scored_dir(run, strict)
            if path is None:
                problems.append(f"{n}: not scored under the current " + ("strict decoding" if strict else
                                                                          "decoder and table") + f": {info}")
            else:
                e.update(rows_from=B.rel(path), decoder_sha8=info)
        subs[n] = e
    return dict(subruns=subs, problems=problems)


def step_status(subs: dict, rows: list[dict]) -> tuple[dict, bool]:
    """Step status in the registered functions' terms (layer2.step_of): U1 has no canary step; its two primary steps
    are complete only when every U1 batch is final with exit 0; a cell whose errored share exceeds MAX_ERROR_SHARE is
    marked incomplete (the rule of the registered runner)."""
    complete = all(v.get("final") for v in subs.values())
    word = "complete" if complete else "partial: not every U1 sub-run final with exit 0"
    st = {"canary": "complete (U1 has no canary step)", "primary-pv12": word, "primary-pv3": word}
    by = defaultdict(list)
    for r in rows:
        by[(r["scenario"], r["pv"])].append(r)
    for (s, pv), rs in by.items():
        err = sum(1 for r in rs if r["outcome"] == "error")
        if rs and err / len(rs) > L.MAX_ERROR_SHARE:
            st[f"{s} PV{pv}"] = f"incomplete: {err} of {len(rs)} requests errored"
    return st, complete


def denominators(rows: list[dict]) -> dict:
    out = {}
    for s in SCENARIOS:
        for pv in L.PVS:
            st = aggregate.stats([r for r in rows if r["scenario"] == s and r["pv"] == pv])
            out[f"{s} PV{pv}"] = dict(n_total=st["n_total"], n_nonerror=st["n"], n_answered=st["answered"])
    return out


def valid_points(la, rows: list[dict]) -> tuple[dict, float | None]:
    """acc_valid points of the per-PV and primary Δ, from the registered per_repo (the point whose interval the
    registered analyse() returns as ci_valid; same per-repository arithmetic)."""
    dv = {}
    for pv in L.PVS:
        av, bv = la.per_repo(rows, "CC+CA", pv, "acc_valid"), la.per_repo(rows, "WC+CA", pv, "acc_valid")
        d = {k: av[k] - bv[k] for k in av if k in bv}
        if d:
            dv[pv] = d
    per = {f"PV{pv}": 100 * mean(d.values()) for pv, d in dv.items()}
    prim = None
    if len(dv) == 3:
        reps = sorted(set.intersection(*(set(dv[pv]) for pv in L.PVS)))
        if reps:
            prim = 100 * mean(mean(dv[pv][r] for pv in L.PVS) for r in reps)
    return per, prim


def strip(an: dict) -> dict:
    out = {k: v for k, v in an.items() if k in KEEP_TOP}
    out["cells"] = {k: {kk: vv for kk, vv in c.items() if kk not in DROP_CELL} for k, c in an.get("cells", {}).items()}
    out["delta_by_pv"] = {k: {kk: vv for kk, vv in d.items() if kk not in DROP_DELTA}
                          for k, d in an.get("delta_by_pv", {}).items()}
    if "primary" in an:
        out["primary"] = {k: v for k, v in an["primary"].items() if k not in DROP_PRIMARY}
    return out


EXPLORATORY_CMP = ("exploratory: comparator pooled by driver code of 2026-12-02 (DD-126, later selection code)")


def registered_record(path: Path) -> dict:
    """U1-BUILD-CHECK C3: the comparator figure from the analysis record the registered route
    (scripts/analyse_pairs.py) wrote for Haiku's §5.2 statement (stages main + ext1000, cls-v2): its Haiku model's
    `delta_all` (a fraction) and its decoder sha8 (a `decoder_sha8` field, else the `rescore-<sha8>` folder of its
    `run`). Returns dict(delta=..., decoder_sha8=...) or dict(problem=...); found=False when the file is absent."""
    if not path.is_file():
        return dict(found=False, problem=f"comparator record {B.rel(path)} not found")
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return dict(found=True, problem=f"comparator record {B.rel(path)} unreadable: {type(e).__name__}")
    if sorted(rec.get("stages") or []) != ["ext1000", "main"]:
        return dict(found=True, problem=f"comparator record stages {rec.get('stages')}, not main + ext1000")
    if not rec.get("decode_gate_passed"):
        return dict(found=True, problem="comparator record: its decode gate H2 has not passed")
    ms = [m for m in (rec.get("models") or {}) if "haiku" in m.lower()]
    if len(ms) != 1 or (rec["models"][ms[0]] or {}).get("delta_all") is None:
        return dict(found=True, problem=f"comparator record: not exactly one Haiku model with delta_all ({ms})")
    d8 = rec.get("decoder_sha8")
    if not d8:
        hit = [q.name[len("rescore-"):] for q in [Path(str(rec.get("run") or ""))] + list(
            Path(str(rec.get("run") or "")).parents) if q.name.startswith("rescore-")]
        d8 = hit[0] if hit else None
    return dict(found=True, delta=float(rec["models"][ms[0]]["delta_all"]), decoder_sha8=d8, model=ms[0],
                record=B.rel(path))


def comparator(roots: list[Path], d8: str, runs: list[str] | None, record: str | None = None,
               strict: bool = False) -> dict:
    """Haiku's registered paired Δ (protocol §3.1, oracle_cls.stats) on the §5.2 pair set (main + ext1000), acc_all,
    from the comparator's rows under the same decoder sha8; its own decode gate must have passed.
    U1-BUILD-CHECK C3: with --comparator-record the figure is the registered record's `delta_all` and this
    recomputation is a cross-check only (same decoder sha8 as U1 and |registered - recomputed| <= 1e-9 as fractions,
    else no difference is written); with no record given or found the difference is captioned EXPLORATORY_CMP."""
    own = _comparator_recomputed(roots, d8, runs, strict)
    if own.get("problem") or record is None:
        return own
    reg = registered_record(B.absp(record))
    if not reg.get("found"):
        return own | dict(record_problem=reg["problem"])
    if reg.get("problem"):
        return dict(delta=None, problem=reg["problem"], recomputed=own.get("delta"))
    if reg["decoder_sha8"] != d8:
        return dict(delta=None, recomputed=own.get("delta"),
                    problem=f"comparator record decoder sha8 {reg['decoder_sha8']} is not U1's {d8}")
    est = own.get("delta_fraction")
    if est is None or abs(reg["delta"] - est) > 1e-9:
        return dict(delta=None, recomputed=own.get("delta"),
                    problem="the driver's recomputation does not match the registered record's delta_all "
                            "(cross-check failed)")
    return own | dict(delta=100 * reg["delta"], source="registered record", record=reg["record"],
                      cross_check="recomputation matches the registered record (|d| <= 1e-9)")


def _comparator_recomputed(roots: list[Path], d8: str, runs: list[str] | None, strict: bool = False) -> dict:
    if runs:
        dirs = [B.absp(r) for r in runs]
    else:
        d = B.submitted("expand-haiku", roots)
        if not d:
            return dict(problem="expand-haiku has no submitted batch_result.json in these run roots")
        dirs = [B.absp(s["out"]) for s in d.get("subruns", []) if s.get("name") in ("main", "ext1000")]
        if len(dirs) != 2:
            return dict(problem="expand-haiku: sub-runs main and ext1000 not both present")
    rows = []
    for run in dirs:
        path, info = scored_dir(run, strict)
        if path is None:
            return dict(problem=f"comparator {B.rel(run)} not scored under the current " +
                        ("strict decoding" if strict else "decoder and table") + f": {info}")
        if info != d8:
            return dict(problem=f"comparator {B.rel(run)} decoder sha8 {info} differs from U1's {d8}")
        tp = B.template_problem(run)
        if tp:
            return dict(problem=f"comparator {B.rel(run)}: {tp}")
        g = path / "decode_gate.json"
        if not (g.exists() and json.loads(g.read_text()).get("passed")):
            return dict(problem=f"comparator {B.rel(path)}: its decode gate H2 has not passed")
        rows += load_rows(path)
    with open(ROOT / DESIGN, newline="") as f:
        drows = [r for r in csv.DictReader(f, delimiter="\t") if r["stage"] in ("main", "ext1000")]
    pairs = {}
    for r in drows:
        p = pairs.setdefault(r["pair_id"], dict(pair_id=r["pair_id"], repo=r["repo"]))
        p["cc_id" if r["role"] == "CC+CA" else "wc_id" if r["role"] == "WC+CA" else "other"] = r["item_id"]
    pairs = [p for p in pairs.values() if "cc_id" in p and "wc_id" in p]
    sc = stats.pair_scores(rows, pairs, None, stats.PRIMARY_PVS, "all")
    est = stats.estimate(sc)
    out = dict(delta=None if est is None else 100 * est, delta_fraction=est, source="driver recomputation",
               n_pairs_design=len(pairs),
               n_pairs=sum(len(v) for v in sc.values()), runs=[B.rel(x) for x in dirs], decoder_sha8=d8,
               rule="protocol §3.1, oracle_cls.stats.pair_scores + estimate, acc_all, PV1-PV3, stages main + ext1000")
    if strict:
        out.update(rows_from=f"{STRICT_PREFIX}{d8}/ of each run", caption=STRICT_CAPTION)
    return out


def analyse_set(roots: list[Path], closing_summary: bool, comparator_runs: list[str] | None = None,
                comparator_record: str | None = None, strict: bool = False) -> tuple[int, dict]:
    prob = registered_code_problem()
    if prob:
        return 4, dict(problem=prob)
    if strict and comparator_record:
        return 4, dict(problem="--strict takes no --comparator-record (DD-131: no comparator record for U1)")
    col = collect(roots, strict)
    if col["problems"]:
        return 4, dict(problem="; ".join(col["problems"]), subruns=col["subruns"])
    subs = col["subruns"]
    read = [v for v in subs.values() if v.get("rows_from")]
    if not read:
        return 4, dict(problem="no U1 sub-run with rows in these run roots", subruns=subs)
    d8s = {v["decoder_sha8"] for v in read}
    if len(d8s) != 1:
        return 4, dict(problem=f"U1 sub-runs scored under different decoders: {sorted(d8s)}")
    d8 = d8s.pop()
    rows = []
    for v in read:
        rows += load_rows(B.absp(v["rows_from"]))
    dup = [k for k, c in Counter((r["id"], r["pv"]) for r in rows).items() if c > 1]
    if dup:
        return 4, dict(problem=f"{len(dup)} (item id, PV) keys appear more than once across the U1 sub-runs")
    bad = sorted({r["scenario"] for r in rows} - set(SCENARIOS))
    if bad:
        return 4, dict(problem=f"rows of other scenarios in the U1 set: {bad}")
    la = load_layer2_analyse()
    st, complete = step_status(subs, rows)
    an = la.analyse(rows, st)
    gate = aggregate.decode_gate(rows)
    pending = int(gate.get("pending_unique_answers") or 0)
    out = dict(analysis="U1: protocol §3.4 paid-tier unpaired run, Haiku 5.5, cls-v2 (DD-126, D28)", caption=CAPTION,
               registered_code=REGISTERED, decoder_sha8=d8, set_complete=complete,
               subruns_final=sum(1 for v in subs.values() if v.get("final")), subruns=len(B.U1_NAMES),
               validity=an["validity"], denominators=denominators(rows),
               decode_gate=dict(passed=bool(gate.get("passed")), pending_unique_answers=pending,
                                failed_cells=gate.get("failed_cells")))
    if strict:
        out["analysis"] += " - strict twin"
        out["caption"] = f"{CAPTION}; {STRICT_CAPTION}"
        out.update(strict_twin=STRICT_CAPTION, exploratory=True, decode_basis="model marks counted as unparsed",
                   rows_folder=f"{STRICT_PREFIX}{d8}/ (make rescore-strict)")
        out["decode_gate"]["role"] = "strict set-level gate (§9 H2(a) item 9: reported beside the model-audited gate)"
    if gate.get("passed"):
        out["gate_outcome"] = "(a) passed"
        out.update(strip(an))
        per_v, prim_v = valid_points(la, rows)
        for k, v in per_v.items():
            out["delta_by_pv"].setdefault(k, {})["delta_valid"] = v
        if "delta" in out.get("primary", {}):
            out["primary"]["delta_valid"] = prim_v
        if complete and out.get("primary", {}).get("delta") is not None:
            cmp_ = comparator(roots, d8, comparator_runs, comparator_record, strict)
            out["comparator"] = cmp_
            if cmp_.get("delta") is not None:
                reg = cmp_.get("source") == "registered record"
                cap = CAPTION if reg else EXPLORATORY_CMP
                out["difference"] = dict(value=out["primary"]["delta"] - cmp_["delta"], interval=None,
                                         caption=f"{cap}; {STRICT_CAPTION}" if strict else cap,
                                         exploratory=strict or not reg,
                                         rule="U1 primary Δ (acc_all) minus the comparator's paired Δ (acc_all); one "
                                              "descriptive subtraction, no interval (D28)")
            else:
                out["difference"] = dict(value=None, why=f"no difference: {cmp_.get('problem')}")
        else:
            out["difference"] = dict(value=None, why="U1 is not complete: no difference (§3.3 (iv))")
    elif pending:
        out["gate_outcome"] = "(c) " + STATUS_PENDING
        out["status"] = STATUS_PENDING + (" (at the 10 December closing summary)" if closing_summary else "")
        out["exploratory"] = strict
        out["note_u1"] = ("validity counts only; " + ("not failed (strict twin, exploratory)" if strict else
                                                      "not exploratory and not failed") +
                          "; the registered figures are computed "
                          "later under this same rule if the DD-096 route clears the pending strings (C3 (c))")
    else:
        out["gate_outcome"] = "(b) failed after the audit"
        out["status"] = "exploratory"
        out["exploratory"] = True
        out["note_u1"] = "validity counts only; no accuracy, no Δ and no difference (rules §9; C3 (b))"
    return 0, out


def f2(x):
    return "n/a" if x is None else f"{x:.2f}"


def ci2(ci):
    return "n/a" if not ci else f"[{ci[0]:.2f}, {ci[1]:.2f}]"


def render(out: dict) -> list[str]:
    cap = out.get("caption", CAPTION)
    L_ = [f"# {out['analysis']}", "", f"Every figure: {cap}. Gate: {out['gate_outcome']}; decoder {out['decoder_sha8']}; "
          f"sub-runs final {out['subruns_final']} of {out['subruns']}" + ("" if out["set_complete"] else " (partial)"), ""]
    if out.get("strict_twin"):
        L_ += [f"Rows: {out['rows_folder']} of every run (decode basis: {out['decode_basis']}); set-level gate over "
               f"the strict rows: {'passed' if out['decode_gate']['passed'] else 'not passed'}.", ""]
    if out.get("status"):
        L_ += [f"Status: **{out['status']}**. {out.get('note_u1', '')}", ""]
    L_ += ["| cell | outcomes | non-error | answered |", "|---|---|---|---|"]
    for k, d in out["denominators"].items():
        L_.append(f"| {k} | {json.dumps(out['validity'].get(k, {}), sort_keys=True)} | {d['n_nonerror']} | "
                  f"{d['n_answered']} |")
    if out.get("cells"):
        L_ += ["", f"Cells ({cap}; points, unweighted mean over repositories)", "",
               "| cell | acc_all | 95% CI | acc_valid | repositories | complete |", "|---|---|---|---|---|---|"]
        for k, c in out["cells"].items():
            L_.append(f"| {k} | {f2(c.get('acc_all'))} | {ci2(c.get('ci'))} | {f2(c.get('acc_valid'))} | "
                      f"{c.get('n_repos')} | {c.get('complete')} |")
        L_ += ["", f"Δ CC+CA − WC+CA ({cap}; points)", "",
               "| | Δ acc_all | 95% CI | Δ acc_valid | 95% CI (valid) |", "|---|---|---|---|---|"]
        for k, d in out["delta_by_pv"].items():
            L_.append(f"| {k} | {f2(d.get('delta'))} | {ci2(d.get('ci'))} | {f2(d.get('delta_valid'))} | "
                      f"{ci2(d.get('ci_valid'))} |")
        p = out.get("primary") or {}
        L_.append(f"| primary (§3.3 (i)) | {f2(p.get('delta'))} | {ci2(p.get('ci'))} | {f2(p.get('delta_valid'))} | "
                  f"{ci2(p.get('ci_valid'))} |")
        c = out.get("comparator")
        if c:
            L_ += ["", f"Comparator (D28): " + (f"paired Δ {f2(c.get('delta'))} points ({c.get('n_pairs')} pairs)"
                                                if c.get("delta") is not None else f"not computed: {c.get('problem')}")
                   + (f" ({out['strict_twin']})" if out.get("strict_twin") else "")]
        dd = out.get("difference")
        if dd:
            L_ += [f"Difference U1 − comparator ({dd.get('caption', CAPTION)}; no interval): {f2(dd.get('value'))}"
                   + (f" ({dd['why']})" if dd.get("why") else "")]
    return L_ + [""]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--sandbox", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--closing-summary", action="store_true")
    ap.add_argument("--strict", action="store_true",
                    help="strict twin (DD-130): read sens-ownerrows-<s8>/ of every run; exploratory")
    ap.add_argument("--comparator-run", action="append", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--comparator-record", default=None,
                    help="analysis.json the registered route wrote for Haiku's §5.2 statement (main + ext1000, "
                         "cls-v2); named by the orchestrator (U1-BUILD-CHECK C3)")
    a = ap.parse_args()
    roots = roots_for(a)
    name, stem = ("u1-analysis-strict", "u1_analysis_strict") if a.strict else ("u1-analysis", "u1_analysis")
    od = Path(a.out) if a.out else (roots[0].parent / name if a.mock else
                                    ROOT / "runs" / str(dt.datetime.now(NZ).date()) / name)
    if a.strict and (od.name == "u1-analysis" or (od / "u1_analysis.json").exists()):
        print(f"refusing: --strict never writes into the default output folder ({B.rel(od)})", file=sys.stderr)
        return 4
    rc, out = analyse_set(roots, a.closing_summary, a.comparator_run, a.comparator_record, a.strict)
    if rc:
        print(f"refusing: {out.get('problem')}", file=sys.stderr)
        return rc
    dd, cmp_ = out.get("difference") or {}, out.get("comparator") or {}
    if cmp_ and dd.get("value") is None and cmp_.get("problem"):
        print(f"no difference written: {cmp_['problem']}")
    elif dd.get("exploratory"):
        print(f"difference captioned exploratory: {cmp_.get('record_problem') or 'no --comparator-record given'}"
              + ("; strict twin (DD-130)" if a.strict else ""))
    od.mkdir(parents=True, exist_ok=True)
    (od / f"{stem}.json").write_text(json.dumps(out, indent=1, default=str) + "\n", encoding="utf-8")
    (od / f"{stem}.md").write_text("\n".join(render(out)), encoding="utf-8")
    print(f"U1 analysis written to {B.rel(od)}: gate {out['gate_outcome']}; sub-runs final {out['subruns_final']} of "
          f"{out['subruns']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
