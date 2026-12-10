"""Aggregate Inspect logs of oracle_classification into the paper's accuracy measures.

Per (model, PV, scenario)        Eq. 2: accuracy = hits / (hits + misses)
Per (model, PV) over RQ1 cases   Eq. 1: overall = (TP + TN) / (TP + TN + FP + FN)

Outcomes (oracle_cls.task): answered, unparsed, refusal, truncated; plus error (Inspect sample error,
no score). Denominators (PLAN refusal rules; review finding 3), all explicit:
  n          = all samples - errors   (errors are transport failures: retried, excluded, counted)
  acc_all    = hits / n               (refusal, truncated, unparsed count as misses; the Eq. 2 reading)
  acc_valid  = hits / answered        (conditional accuracy on decoded answers)
  coverage   = answered / n
  refusal_rate = refusals / n ; truncation_rate = truncated / n
  parse_fail_rate = unparsed / (answered + unparsed)   (gate H2)
Repo aggregation: `*_repo_mean` = unweighted mean over repositories of the per-repo value (D5); `*_pooled` =
pooled over items. Paired Δ, CIs and verdicts are in oracle_cls.stats.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from .noncl import response_markers

RQ1 = ("CC+CA", "WC+CA", "CC+WA", "WC+WA")
OUTCOMES = ("answered", "unparsed", "refusal", "truncated", "error")
GATE_MAX_PARSE_FAIL = 0.05
GATE_MAX_TRUNCATION = 0.05
# READY-ORACLE-REV (FR-READY-ORACLE finding 1b): a cell whose requests all errored (n = 0) or whose error share is above
# 5% has not been measured, so it cannot pass the gate (before: rate None was read as 0 and the cell passed).
GATE_MAX_ERROR_SHARE = 0.05


def sample_rows(log_path: str | Path) -> list[dict]:
    from inspect_ai.log import read_eval_log

    log = read_eval_log(str(log_path))
    pv = (log.eval.task_args or {}).get("pv")
    if pv is None:
        pv = (log.eval.metadata or {}).get("pv")
    rows = []
    for s in log.samples or []:
        sc = (s.scores or {}).get("oracle_accuracy")
        md = sc.metadata if sc and sc.metadata else {}
        usage_in = usage_out = 0
        reasoning = None
        for u in (s.model_usage or {}).values():
            usage_in += (u.input_tokens or 0) + (u.input_tokens_cache_read or 0) + (u.input_tokens_cache_write or 0)
            usage_out += u.output_tokens or 0
            if u.reasoning_tokens is not None:
                reasoning = (reasoning or 0) + u.reasoning_tokens
        served = s.output.model if s.output else None
        # ORACLE-NONCL-PREP (DD-006 C2): system_fingerprint of the raw response, kept in the sample's model event when
        # the run had log_model_api=True (the comparator, oracle_cls/noncl.py CAPTURE); retries Inspect recorded
        mk = response_markers(s)
        if s.error or sc is None:
            outcome = "error"
        else:
            outcome = md.get("outcome") or ("refusal" if md.get("refusal") else
                                            "answered" if md.get("decoded") else "unparsed")
        rows.append(dict(
            log=Path(log_path).name, model=log.eval.model, served_model=served, pv=int(pv) if pv is not None else None,
            id=str(s.id), repo=s.metadata.get("repo"), scenario=s.metadata.get("scenario"),
            label=s.metadata.get("label"), answer=(sc.answer if sc else "") or "",
            outcome=outcome, decoded=md.get("decoded"), decode_rule=md.get("decode_rule"),
            normalised=md.get("normalised"), hit=bool(sc and sc.value == "C" and outcome == "answered"),
            refusal=outcome == "refusal", refusal_category=md.get("refusal_category"),
            stop_reason=md.get("stop_reason") or (s.output.stop_reason if s.output and s.output.choices else None),
            input_tokens=usage_in, output_tokens=usage_out, reasoning_tokens=reasoning,
            prompt_chars=len(s.input) if isinstance(s.input, str) else None,
            error=str(s.error.message)[:200] if s.error else None,
            # READY-ORACLE-REV (finding 5): a request served through a fallback model is recorded per sample
            fallback=bool(getattr(s, "model_fallbacks", None)) or bool(s.output and getattr(s.output, "fallback", None)),
            # READY-ORACLE-REV2 (finding 1): where the row comes from (log / fetched) and when it was drawn, so the
            # first draw of a request is the datum when a fetched batch and a log both hold one (oracle_cls.fetched)
            source="log", drawn_at=str(getattr(s, "started_at", None) or log.eval.created or "") or None,
            system_fingerprint=mk["system_fingerprint"], api_retries=mk["api_retries"], raw_response=mk["raw_response"],
        ))
    return rows


def _outcome(r: dict) -> str:
    if "outcome" in r and r["outcome"]:
        return r["outcome"]
    if r.get("error"):
        return "error"
    if r.get("refusal"):
        return "refusal"
    return "answered" if r.get("decoded") else "unparsed"


def stats(rs: list[dict]) -> dict:
    c = Counter(_outcome(r) for r in rs)
    n = len(rs) - c["error"]
    hits = sum(1 for r in rs if r["hit"] and _outcome(r) == "answered")
    ans = c["answered"]
    div = lambda a, b: a / b if b else None  # noqa: E731
    return dict(n_total=len(rs), errors=c["error"], n=n, hits=hits, answered=ans, unparsed=c["unparsed"],
                refusals=c["refusal"], truncated=c["truncated"],
                acc_all=div(hits, n), acc_valid=div(hits, ans), coverage=div(ans, n),
                refusal_rate=div(c["refusal"], n), truncation_rate=div(c["truncated"], n),
                parse_fail_rate=div(c["unparsed"], ans + c["unparsed"]))


_stats = stats  # P4 name


def _repo_mean(rs: list[dict], key: str) -> float | None:
    by = defaultdict(list)
    for r in rs:
        by[r["repo"]].append(r)
    vals = [stats(v)[key] for v in by.values()]
    vals = [v for v in vals if v is not None]
    return mean(vals) if vals else None


def summarise(rows: list[dict]) -> dict:
    out = {"by_scenario": [], "overall": []}
    groups = defaultdict(list)
    for r in rows:
        groups[(r["model"], r["pv"])].append(r)
    for (model, pv), rs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] or 0)):
        by_scen = defaultdict(list)
        for r in rs:
            by_scen[r["scenario"]].append(r)
        for scen, srs in sorted(by_scen.items()):
            st = stats(srs)
            st.update(model=model, pv=pv, scenario=scen, n_repos=len({r["repo"] for r in srs}),
                      acc_all_repo_mean=_repo_mean(srs, "acc_all"),
                      acc_valid_repo_mean=_repo_mean(srs, "acc_valid"))
            out["by_scenario"].append(st)
        rq1 = [r for r in rs if r["scenario"] in RQ1]
        if rq1:
            st = stats(rq1)
            out["overall"].append(dict(model=model, pv=pv, n=st["n"], overall_pooled=st["acc_all"],
                                       overall_valid_pooled=st["acc_valid"],
                                       overall_repo_mean=_repo_mean(rq1, "acc_all"),
                                       coverage=st["coverage"], refusals=st["refusals"],
                                       unparsed=st["unparsed"], truncated=st["truncated"], errors=st["errors"]))
    out["tokens"] = dict(
        n_samples=len(rows),
        input_total=sum(r["input_tokens"] for r in rows),
        output_total=sum(r["output_tokens"] for r in rows),
        reasoning_total=sum(r["reasoning_tokens"] or 0 for r in rows),
    )
    out["served_models"] = sorted({str(r["served_model"]) for r in rows})
    out["errors"] = sum(1 for r in rows if _outcome(r) == "error")
    out["decode_gate"] = decode_gate(rows)
    return out


def decode_gate(rows: list[dict], max_parse_fail: float = GATE_MAX_PARSE_FAIL,
                max_truncation: float = GATE_MAX_TRUNCATION, max_error_share: float = GATE_MAX_ERROR_SHARE) -> dict:
    """Gate H2 (protocol §9; review findings 3d, 6). Must pass before any accuracy or Δ is reported.

    Fails if (a) any unique answer is still pending human audit (decode rule "pending"), or (b) in any
    model x scenario x PV cell the parse-failure rate exceeds 5%, or (c) the truncation rate exceeds 5%, or
    (d) a cell has no non-error sample (n = 0: nothing was measured), or (e) more than 5% of a cell's samples are
    errors (READY-ORACLE-REV, FR-READY-ORACLE finding 1b: an all-error pilot used to pass with n = 0).
    Refusal rates are recorded per cell and category, not gated (refusals are data).
    """
    pending = sorted({(r["model"], r.get("normalised") or "") for r in rows
                      if _outcome(r) == "unparsed" and r.get("decode_rule") == "pending"})
    cells = []
    groups = defaultdict(list)
    for r in rows:
        groups[(r["model"], r["pv"], r["scenario"])].append(r)
    for (m, pv, scen), rs in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), kv[0][1] or 0, str(kv[0][2]))):
        st = stats(rs)
        fails = []
        if (st["parse_fail_rate"] or 0) > max_parse_fail:
            fails.append("parse_fail")
        if (st["truncation_rate"] or 0) > max_truncation:
            fails.append("truncation")
        if st["n"] == 0:
            fails.append("empty")
        if st["n_total"] and st["errors"] / st["n_total"] > max_error_share:
            fails.append("errors")
        cells.append(dict(model=m, pv=pv, scenario=scen, n=st["n"], parse_fail_rate=st["parse_fail_rate"],
                          truncation_rate=st["truncation_rate"], refusal_rate=st["refusal_rate"],
                          errors=st["errors"], fails=fails))
    failed_cells = [c for c in cells if c["fails"]]
    return dict(passed=bool(cells) and not pending and not failed_cells, pending_unique_answers=len(pending),
                pending_examples=[p[1] for p in pending[:20]], failed_cells=len(failed_cells),
                empty_cells=sum(1 for c in cells if "empty" in c["fails"]),
                max_parse_fail=max_parse_fail, max_truncation=max_truncation, max_error_share=max_error_share,
                cells=cells)


def fallbacks_in_run(headers: list, rows: list[dict]) -> tuple[list[str], int]:
    """(fallback models configured in any log header, samples served through a fallback): READY-ORACLE-REV finding 5,
    so run_manifest `model.fallbacks_enabled` is read from the run instead of written as a constant."""
    configured: list[str] = []
    for h in headers:
        for cfg in (getattr(getattr(h, "eval", None), "model_generate_config", None),
                    getattr(getattr(h, "plan", None), "config", None)):
            if cfg is not None and getattr(cfg, "fallback_models", None):
                configured += [str(m) for m in cfg.fallback_models]
    return sorted(set(configured)), sum(1 for r in rows if r.get("fallback"))


def write_outputs(rows: list[dict], outdir: str | Path) -> dict:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    summ = summarise(rows)
    (outdir / "summary.json").write_text(json.dumps(summ, indent=2, default=str) + "\n")
    (outdir / "decode_gate.json").write_text(json.dumps(summ["decode_gate"], indent=2, default=str) + "\n")
    cols = ["log", "model", "served_model", "pv", "id", "repo", "scenario", "label", "outcome", "decoded",
            "decode_rule", "hit", "refusal", "refusal_category", "stop_reason", "input_tokens", "output_tokens",
            "reasoning_tokens", "prompt_chars", "error", "answer", "fallback", "source", "drawn_at",
            "system_fingerprint", "api_retries"]  # ORACLE-NONCL-PREP: appended last (readers go by column name)
    with open(outdir / "samples.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(cols)
        for r in rows:
            w.writerow([str(r[c]).replace("\n", "\\n").replace("\t", "\\t") if r.get(c) is not None else "" for c in cols])
    # unique-answer audit sheet: no scenario or label columns (audit is blind to them, finding 6)
    uniq = Counter((r["model"], r.get("normalised") or "", r["decoded"], r.get("decode_rule"), _outcome(r))
                   for r in rows if _outcome(r) != "error")
    with open(outdir / "unique_answers.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["model", "normalised", "decoded", "rule", "outcome", "count", "audit"])
        for (m, a, d, rule, oc), c in sorted(uniq.items(), key=lambda kv: -kv[1]):
            w.writerow([m, a.replace("\n", "\\n").replace("\t", "\\t"), d, rule, oc, c,
                        "PENDING" if rule == "pending" else ""])
    return summ


def format_table(summ: dict) -> str:
    lines = ["model\tPV\tscenario\tn\terrors\thits\tacc_all\tacc_valid\tcoverage\trefusals\ttruncated\tunparsed\t"
             "acc_all_repo_mean"]
    f = lambda x: "" if x is None else f"{100 * x:.2f}"  # noqa: E731
    for s in summ["by_scenario"]:
        lines.append(f"{s['model']}\t{s['pv']}\t{s['scenario']}\t{s['n']}\t{s['errors']}\t{s['hits']}\t"
                     f"{f(s['acc_all'])}\t{f(s['acc_valid'])}\t{f(s['coverage'])}\t{s['refusals']}\t"
                     f"{s['truncated']}\t{s['unparsed']}\t{f(s['acc_all_repo_mean'])}")
    lines.append("")
    lines.append("model\tPV\tn\toverall_pooled(Eq1)\toverall_valid\toverall_repo_mean\tcoverage")
    for o in summ["overall"]:
        lines.append(f"{o['model']}\t{o['pv']}\t{o['n']}\t{f(o['overall_pooled'])}\t{f(o['overall_valid_pooled'])}\t"
                     f"{f(o['overall_repo_mean'])}\t{f(o['coverage'])}")
    g = summ.get("decode_gate")
    if g:
        lines.append("")
        lines.append(f"decode gate H2: {'PASSED' if g['passed'] else 'FAILED'} (pending unique answers "
                     f"{g['pending_unique_answers']}, failed cells {g['failed_cells']}"
                     + (f" of which empty (n = 0) {g['empty_cells']}" if g.get("empty_cells") else "")
                     + f"; thresholds parse-fail {g['max_parse_fail']:.0%}, truncation {g['max_truncation']:.0%}"
                     + (f", errors {g['max_error_share']:.0%}" if g.get("max_error_share") is not None else "")
                     + " per model x scenario x PV)")
    return "\n".join(lines) + "\n"
