"""B2-BUILD (DD-121; docs/deviations.md D27): the one analysis of the RQ2 anonymisation re-run read as ONE registered
sample, the first (101 + k') records per variant of the frozen file: the `rq2-anon` run (k = 101) plus the
`rq2-anon-rest` top-up (records 102 .. 101 + k'). Model-free: it reads run records and re-score folders only.

  .venv/bin/python -I scripts/analyse_rq2.py --first <runs/<d>/paid/rq2-anon/rq2/run> \
      --rest <runs/<d>/paid/rq2-anon-rest/rq2/run> [--out <dir>]
  make analyse-rq2 FIRST=<run dir> REST=<run dir> [OUT=<dir>]

Rules (an internal memo, §3, as changed by its review, C1-C8), applied in this order;
each refusal is one line and exit 4, and a refusal writes nothing:
  2  same run record: both run_manifest.json record the same requested model, the same served model ids on
     non-error samples (`served_ids_nonerror`), the same settings and the same template version and SHA (and
     batch_result.json the same registry model). Otherwise the parts are not pooled, they are reported separately,
     and the registered size counts as not reached.
  3  one decoder: each part is read ONLY from <run>/rescore-<d8>/ (d8 = current decoder_sha256()[:8]) and, for the
     strict reading, <run>/sens-ownerrows-<s8>/ (s8 = the sha8 `scripts/rescore.py --strict` gives the strict copy of
     the current audit table); never from a run's run-time scoring. Refused if any of the four folders is missing or
     either pair of sha8 differs (rescore.json records the decoder sha).
  6  only whole prefixes: the first part is final (finished, exit 0) at k = 101, the top-up final at its planned size
     k' >= 1 (its sub-run ended exit 0, not a canary tranche), and the rows of each part cover exactly its planned
     (item, PV) requests. Otherwise: "partial, not pooled" (the reported RQ2 set stays k = 101).
  4  gate: combined accuracy only if each part's own latest gate passes (oracle_cls.batches.h2_passed, which reads
     rescore-<d8>/decode_gate.json) AND decode gate H2 on the union rows passes; no union gate opens what a part's
     gate closes. Otherwise the combined block has validity counts only; the k = 101 block and the top-up block each
     stand or fall on their own gate. The strict gates are reported beside (DD-096: never opening anything).
  8  three blocks from the same re-scores, full and strict: combined (primary), first submission k = 101 (the
     prespecified sensitivity reading), top-up alone. No test between blocks.
  9  only the D11 per-cell figures (oracle_cls.aggregate.summarise per model x PV x variant) and the plain differences
     original - names and original - names+vars per PV (S3, descriptive, no statement word). No interval and no test
     is computed: any interval or test on these data without a rule committed before 2026-12-02 02:48 NZDT is
     exploratory (D27).
Output: a NEW folder (default runs/<today NZ>/paid/rq2-combined-<d8>/; an existing folder is refused, nothing is
overwritten): analysis.json (checks, inputs with paths and SHA-256, blocks) and tables.md. Stdout: one line (folder,
size label, whether combined accuracy is reported); no figure is printed.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import aggregate  # noqa: E402
from oracle_cls import batches as B  # noqa: E402
from oracle_cls import model_audit as MA  # noqa: E402
from oracle_cls.decode import MAP_PATH, decoder_sha256, normalise  # noqa: E402
from oracle_cls.template_versions import mixed_versions  # noqa: E402

NZ = ZoneInfo("Pacific/Auckland")
VARIANTS = ("RQ2-original", "RQ2-names", "RQ2-names+vars")
PVS = (1, 2, 3)
ACCURACY_KEYS = ("hits", "acc_all", "acc_valid", "acc_all_repo_mean", "acc_valid_repo_mean", "overall_pooled",
                 "overall_valid_pooled", "overall_repo_mean")
EXPLORATORY = ("No interval or test is computed. Any interval or test on these data that has no rule committed before "
               "2026-12-02 02:48 NZDT is exploratory and kept out of the registered table (D27).")
REGISTERED = "registered size: 400 records per variant (first submission 101 + top-up 299)"


class Refusal(Exception):
    """One-line refusal (exit 4)."""


def sha8s(table: Path = MAP_PATH) -> tuple[str, str]:
    """(d8, s8): the current decoder sha8 and the sha8 of the strict copy of the current audit table."""
    d8 = decoder_sha256()[:8] if table.resolve() == MAP_PATH.resolve() else MA.decoder_sha_for(table)[:8]
    s8 = MA.decoder_sha_for_bytes(MA.strict_table_bytes(table))[:8]
    return d8, s8


def _unescape(s: str) -> str:
    return s.replace("\\t", "\t").replace("\\n", "\n")


def read_rows(folder: Path) -> list[dict]:
    """Rows of a re-score folder's samples.tsv, typed as oracle_cls.aggregate expects (as scripts/rescore.py reads a
    run). `normalised` (not a samples.tsv column) is recomputed from the stored answer with the decoder's normalise,
    so the pending-string count of the gate is the same as in the re-score's own decode_gate.json."""
    with open(folder / "samples.tsv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for r in rows:
        r["pv"] = int(r["pv"]) if r["pv"] else None
        for k in ("input_tokens", "output_tokens"):
            r[k] = int(r[k] or 0)
        r["reasoning_tokens"] = int(r["reasoning_tokens"]) if r.get("reasoning_tokens") else None
        r["refusal"] = r["refusal"] == "True"
        r["hit"] = r["hit"] == "True"
        r["error"] = r["error"] or None
        r["decoded"] = r["decoded"] or None
        r["answer"] = _unescape(r.get("answer") or "")
        r["normalised"] = normalise(r["answer"])[0]
    return rows


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_part(run: Path, batch: str) -> dict:
    run = run.resolve()
    if not run.is_dir():
        raise Refusal(f"{batch}: run folder {run} does not exist")
    bdir = run.parent.parent
    br, man = bdir / "batch_result.json", run / "run_manifest.json"
    if not br.exists() or not man.exists():
        raise Refusal(f"{batch}: {run} is not a paid sub-run folder (needs ../../batch_result.json and run_manifest.json)")
    res = json.loads(br.read_text(encoding="utf-8"))
    if res.get("batch") != batch:
        raise Refusal(f"{batch}: {br} records batch {res.get('batch')!r}, not {batch!r}")
    return dict(batch=batch, run=run, batch_result=br, result=res, manifest=json.loads(man.read_text(encoding="utf-8")))


def check_same_record(a: dict, b: dict) -> dict:
    """Condition 2."""
    ma, mb = a["manifest"], b["manifest"]
    rec = {}
    for name, f in (("requested model", lambda m: (m.get("model") or {}).get("requested_id")),
                    # B2-CHECK C1: the model that answered = served ids of non-error samples (run_classification.py
                    # served_ids_nonerror); `served_ids` also holds "None" for an errored request (aggregate.py 148)
                    ("served model ids (non-error samples)",
                     lambda m: sorted((m.get("model") or {}).get("served_ids_nonerror") or [])),
                    ("settings", lambda m: m.get("settings")),
                    ("template version", lambda m: (m.get("prompt") or {}).get("version")),
                    ("template SHA", lambda m: (m.get("prompt") or {}).get("sha256"))):
        va, vb = f(ma), f(mb)
        if va in (None, [], {}) or va != vb:
            raise Refusal(f"condition 2: {name} differs or is not recorded ({va!r} vs {vb!r}): not pooled; the two "
                          "parts are reported separately and the registered size counts as not reached")
        rec[name] = va
    mixed = mixed_versions([a["run"], b["run"]])
    if mixed:
        raise Refusal(f"condition 2: {mixed}")
    if a["result"].get("model") != b["result"].get("model") or a["result"].get("model") != B.BATCHES["rq2-anon"].model:
        raise Refusal(f"condition 2: registry models differ ({a['result'].get('model')!r} vs "
                      f"{b['result'].get('model')!r}): not pooled")
    return rec


def check_one_decoder(p: dict, d8: str, s8: str) -> None:
    """Condition 3: fills p['full'] / p['strict'] (rows, folder, samples SHA-256)."""
    for kind, folder, want in (("full", p["run"] / f"rescore-{d8}", d8), ("strict", p["run"] / f"sens-ownerrows-{s8}", s8)):
        info = folder / "rescore.json"
        if not (folder / "samples.tsv").exists() or not info.exists():
            raise Refusal(f"condition 3: {p['batch']}: {folder.name}/ (the {kind} re-score under the current decoder "
                          "and audit table) is missing: run make rescore / make rescore-strict QUIET=1 on both parts")
        rj = json.loads(info.read_text(encoding="utf-8"))
        if str(rj.get("decoder_sha256", ""))[:8] != want or bool(rj.get("strict")) != (kind == "strict"):
            raise Refusal(f"condition 3: {p['batch']}: {folder.name}/rescore.json records decoder "
                          f"{str(rj.get('decoder_sha256', ''))[:8]} (strict {rj.get('strict')}), not {want}")
        p[kind] = dict(folder=folder, rows=read_rows(folder), samples_sha256=_sha(folder / "samples.tsv"),
                       decode_basis=rj.get("decode_basis"))


def planned_keys(batch: str, k: int) -> set[tuple[str, int]]:
    b = B.BATCHES[batch]
    sub = b.subruns[0]
    return {(it["id"], pv) for it in B.request_items(b, sub, k) for pv in sub.pvs}


def check_whole_prefix(first: dict, rest: dict) -> int:
    """Condition 6; returns k'."""
    for p, kreq in ((first, B.RQ2_FIRST_K), (rest, None)):
        res = p["result"]
        subs = res.get("subruns") or []
        done = [s for s in subs if s.get("name") == "rq2" and B.subrun_done(s)]
        if not res.get("finished") or res.get("exit") != 0 or not done:
            raise Refusal(f"condition 6: {p['batch']} is not final at its planned size (status {res.get('status')!r}; "
                          "canary-only, paused or unfinished): partial, not pooled; the reported RQ2 set stays k = 101")
        k = res.get("k")
        if not isinstance(k, int) or k < 1 or (kreq is not None and k != kreq):
            raise Refusal(f"condition 6: {p['batch']} has k = {k!r}"
                          + (f", not the registered first part k = {kreq}" if kreq else "") + ": not pooled")
        want = planned_keys(p["batch"], k)
        for kind in ("full", "strict"):
            have = [(r["id"], r["pv"]) for r in p[kind]["rows"]]
            if len(have) != len(set(have)) or set(have) != want:
                raise Refusal(f"condition 6: {p['batch']} {kind} rows do not cover exactly its planned {len(want)} "
                              "requests (whole prefix): partial, not pooled")
    kp = rest["result"]["k"]
    if kp > B.RQ2_FULL_K - B.RQ2_FIRST_K:
        raise Refusal(f"condition 6: top-up k' = {kp} exceeds {B.RQ2_FULL_K - B.RQ2_FIRST_K}")
    return kp


def withhold(summary: dict, why: str) -> dict:
    out = json.loads(json.dumps(summary, default=str))
    for sec in ("by_scenario", "overall"):
        for c in out.get(sec, []):
            for k in ACCURACY_KEYS:
                c.pop(k, None)
    out["accuracy"] = f"withheld: {why}"
    return out


def differences(summary: dict) -> list[dict]:
    """S3: original - names and original - names+vars per model x PV (acc_all and acc_valid; plain arithmetic)."""
    cell = {(c["model"], c["pv"], c["scenario"]): c for c in summary["by_scenario"]}
    out = []
    for (m, pv) in sorted({(c["model"], c["pv"]) for c in summary["by_scenario"]}, key=lambda t: (str(t[0]), t[1] or 0)):
        o = cell.get((m, pv, "RQ2-original"))
        for other in ("RQ2-names", "RQ2-names+vars"):
            x = cell.get((m, pv, other))
            d = dict(model=m, pv=pv, difference=f"RQ2-original - {other}")
            for key in ("acc_all", "acc_valid"):
                d[key] = (o[key] - x[key]) if o and x and o.get(key) is not None and x.get(key) is not None else None
            out.append(d)
    return out


def block(rows: list[dict], allowed: bool, why: str) -> dict:
    summ = aggregate.summarise(rows)
    if allowed:
        return dict(accuracy_reported=True, summary=json.loads(json.dumps(summ, default=str)),
                    differences=differences(summ))
    return dict(accuracy_reported=False, summary=withhold(summ, why), differences="withheld: " + why)


def analyse(first_run: Path, rest_run: Path, out_dir: Path | None = None, table: Path = MAP_PATH) -> tuple[Path, dict]:
    first, rest = load_part(first_run, "rq2-anon"), load_part(rest_run, "rq2-anon-rest")
    record = check_same_record(first, rest)                                   # condition 2
    d8, s8 = sha8s(table)
    for p in (first, rest):                                                   # condition 3
        check_one_decoder(p, d8, s8)
    kp = check_whole_prefix(first, rest)                                      # condition 6
    out_dir = out_dir or ROOT / "runs" / str(dt.datetime.now(NZ).date()) / "paid" / f"rq2-combined-{d8}"
    if out_dir.exists():
        raise Refusal(f"output folder {out_dir} exists: nothing is overwritten (choose --out)")
    # condition 4: each part's own latest gate (the code's rule) and the gate on the union rows
    g_first, why_first = B.h2_passed(first["run"])
    g_rest, why_rest = B.h2_passed(rest["run"])
    union_full = first["full"]["rows"] + rest["full"]["rows"]
    g_union = aggregate.decode_gate(union_full)["passed"]
    comb_ok = g_first and g_rest and g_union
    comb_why = "; ".join(w for ok, w in ((g_first, f"rq2-anon gate: {why_first}"), (g_rest, f"rq2-anon-rest gate: "
                                                                                     f"{why_rest}"),
                                          (g_union, "gate H2 on the union rows failed")) if not ok) or ""
    label = REGISTERED if kp == B.RQ2_FULL_K - B.RQ2_FIRST_K else \
        f"first {B.RQ2_FIRST_K + kp} records per variant (101 + {kp}), below the registered 400 (budget)"
    blocks = {}
    for kind in ("full", "strict"):                                           # condition 8 (and 9 inside block())
        blocks[kind] = dict(
            combined=block(first[kind]["rows"] + rest[kind]["rows"], comb_ok, comb_why),
            first_k101=block(first[kind]["rows"], g_first, f"rq2-anon gate: {why_first}"),
            topup_alone=block(rest[kind]["rows"], g_rest, f"rq2-anon-rest gate: {why_rest}"))
    strict_gates = {n: aggregate.decode_gate(rows)["passed"] for n, rows in
                    (("rq2-anon", first["strict"]["rows"]), ("rq2-anon-rest", rest["strict"]["rows"]),
                     ("union", first["strict"]["rows"] + rest["strict"]["rows"]))}
    out = dict(
        analysis="rq2-combined (B2-BUILD, DD-121, docs/deviations.md D27)",
        generated=dt.datetime.now(NZ).isoformat(timespec="seconds"),
        size=dict(first_k=B.RQ2_FIRST_K, topup_k=kp, per_variant=B.RQ2_FIRST_K + kp, label=label),
        decoder=dict(d8=d8, s8=s8),
        checks={"2 same run record": record, "3 one decoder": "ok: rescore-%s/ and sens-ownerrows-%s/ in both" % (d8, s8),
                "6 whole prefixes": "ok: both final, rows cover exactly the planned requests",
                "4 gate": dict(rq2_anon=g_first, rq2_anon_rest=g_rest, union=g_union,
                               combined_accuracy_reported=comb_ok, reason=comb_why or None,
                               strict_gates_beside=strict_gates)},
        inputs={p["batch"]: dict(run=B.rel(p["run"]), batch_result=B.rel(p["batch_result"]),
                                 batch_result_sha256=_sha(p["batch_result"]), k=p["result"]["k"],
                                 full=dict(folder=B.rel(p["full"]["folder"]), samples_sha256=p["full"]["samples_sha256"],
                                           decode_basis=p["full"]["decode_basis"]),
                                 strict=dict(folder=B.rel(p["strict"]["folder"]),
                                             samples_sha256=p["strict"]["samples_sha256"],
                                             decode_basis=p["strict"]["decode_basis"]))
                for p in (first, rest)},
        blocks=blocks,
        intervals_and_tests=EXPLORATORY,
        reading="S3 stays descriptive with no statement word; blocks are shown side by side with no test between them")
    out_dir.mkdir(parents=True)
    (out_dir / "analysis.json").write_text(json.dumps(out, indent=1, default=str) + "\n", encoding="utf-8")
    (out_dir / "tables.md").write_text(tables_md(out), encoding="utf-8")
    return out_dir, out


def _pct(x) -> str:
    return "" if x is None else f"{100 * x:.2f}"


def tables_md(out: dict) -> str:
    L = [f"# RQ2 combined analysis (D27) — {out['size']['label']}", "",
         f"Decoder {out['decoder']['d8']} (full), strict table {out['decoder']['s8']}. {EXPLORATORY}", ""]
    for kind in ("full", "strict"):
        L += [f"## {'Full audit table' if kind == 'full' else 'Strict: model marks counted as unparsed'}", "",
              "| block | PV | variant | n | errors | answered | unparsed | refusals | truncated | coverage | acc_all | "
              "acc_valid |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for bname, bl in out["blocks"][kind].items():
            for c in bl["summary"]["by_scenario"]:
                acc = (_pct(c.get("acc_all")), _pct(c.get("acc_valid"))) if bl["accuracy_reported"] else ("withheld",) * 2
                L.append(f"| {bname} | {c['pv']} | {c['scenario']} | {c['n']} | {c['errors']} | {c['answered']} | "
                         f"{c['unparsed']} | {c['refusals']} | {c['truncated']} | {_pct(c['coverage'])} | {acc[0]} | "
                         f"{acc[1]} |")
        L += ["", "| block | PV | difference | acc_all (points) | acc_valid (points) |", "|---|---|---|---|---|"]
        for bname, bl in out["blocks"][kind].items():
            if not bl["accuracy_reported"]:
                L.append(f"| {bname} | | {bl['differences']} | | |")
                continue
            for d in bl["differences"]:
                L.append(f"| {bname} | {d['pv']} | {d['difference']} | {_pct(d['acc_all'])} | {_pct(d['acc_valid'])} |")
        L.append("")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", required=True, help="rq2-anon sub-run folder (…/paid/rq2-anon/rq2/run)")
    ap.add_argument("--rest", required=True, help="rq2-anon-rest sub-run folder (…/paid/rq2-anon-rest/rq2/run)")
    ap.add_argument("--out", default=None, help="new output folder (default runs/<today>/paid/rq2-combined-<d8>/)")
    a = ap.parse_args(argv)
    try:
        out_dir, out = analyse(Path(a.first), Path(a.rest), Path(a.out).resolve() if a.out else None)
    except Refusal as e:
        print(f"refusing: {e}")
        return 4
    print(f"rq2-combined {B.rel(out_dir)}: {out['size']['label']}; combined accuracy "
          f"{'reported' if out['checks']['4 gate']['combined_accuracy_reported'] else 'withheld (gate)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
