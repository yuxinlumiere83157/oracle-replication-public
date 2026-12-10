"""X-FORMAT: the exploratory Sonnet 5.5 and Fable 5.2 supplement (DD-122, DD-127, DD-128; docs/deviations.md D29).

Exploratory (X-FORMAT, template cls-x1, decode rule x1; written after the cls-v2 pilot gates failed): outside the
registered analysis. Sonnet 5.5 and Fable 5.2 remain not measured (D24).

Sources: ops/maint/paid/X-MEMO-fable.md as changed by ops/maint/paid/X-REV-opus.md (APPLY WITH CHANGES C1-C11; the
review's replacement texts govern), DD-122, DD-127 (the oracle ledger ceiling replaces the 6.56 reserve), DD-128 (the
larger Sonnet sample on the ext1000 items), HEADROOM-PLAN-20261202.md §2, §4, §8 with HEADROOM-CHECK-opus.md, and
U1-BUILD-CHECK-opus.md N1 (the X planner hands allocate() the limit C - S of `ops/budget_check.py ceiling`).

What lives here (new module; nothing registered is edited by it):
  template  cls-x1 = the frozen cls-v1 rendering (prompt.render_v1) of the same item and PV, byte for byte, then one
            blank line, then X_LINE (no trailing newline). PV1-PV3 only; PV0 is refused.
  decoder   rule x1 (decode_x1): (1) the registered d2 one-word / not-word rule on the whole normalised reply;
            (2) else the last non-empty line (after the registered removal of <think> blocks), normalised with the
            registered `normalise`, must be exactly "answer: <word>" or "answer <word>", <word> decoded by the same
            one-word / not-word rule; (3) else unparsed. Never "pending"; the audit table decode_map_d2.tsv is never
            read (the registered decoder hash cannot move through it).
  scorer    x_accuracy: the registered outcome order of oracle_cls/task.py (refusal on content_filter, then truncated on
            max_tokens / model_length, then rule x1); fetched results through Inspect's own conversion
            (score_result_x; fetched.score_result, which calls the d2 scorer, is never used for X rows).
  settings  the registered rows (settings.py) with Sonnet 5.5 max_tokens 256 -> 1,024 (X-REV C10); Fable 8,192.
  gate      "X-gate (H2 limits, exploratory)": aggregate.decode_gate (limits (b)-(e)) on x1 rows, written to
            x_gate.json. Never "H2 passed"; an X run folder holds no decode_gate.json and no rescore-* folder, and
            batches.h2_passed never reads x_gate.json.
  registry  X_BATCHES (task X-FORMAT, workspace oracle): xfmt-pilot-sonnet / -fable (X1, 13 pilot pairs x PV1-PV3 =
            156 requests, 13 or not run), xfmt-main-sonnet / -fable (X2: main + PV1 repeat, 3,660 requests at full
            size, floor 2 pairs per repository, canary first), xfmt-ext-sonnet (DD-128: ext1000; k_full 26 pairs per repository by owner
            decision 2026-12-03 07:1x, 3,744 requests at full size (design k = 30: 4,200), floor 2, canary first). Every X batch is planned alone (X-REV C1: X2 Sonnet at full size first, X2
            Fable after every X2 Sonnet tranche is settled, taking what is left; the extension after both).
            X3 (DD-134..DD-136; owner decisions 2026-12-03 16:54 and 17:23; memo ops/maint/paid/X3-MEMO-fable.md with
            X3-CHECK-opus.md C1-C9): xfmt-main2-fable (main-stage pairs beyond Fable's first 4 per repository; 19
            pairs = 228 requests, floor 9) and xfmt-ext2-sonnet (ext1000 pairs beyond Sonnet's first 26; 29 pairs =
            174 requests, floor 17), unit pairs_next (batches.py; hash order "X3|<repo>"), item sets pinned by
            X3_IDS_SHA256, plan rows bounded at max_tokens (C4), the stage limit x3_stage_left (C2, C3, C6), last
            submission 2026-12-14 NZ for these two only.
  planner   x_task_limit: the registered task_limit of task X-FORMAT (the X ledger rows count in the oracle spend) minus
            the X batches' own unfinished reserve, capped by the DD-127 ceiling C - S computed here AND by
            `ops/budget_check.py ceiling` -> left_usd (N1): the expected-cost limit and the bound limit handed to
            allocate() are both at most left_usd, so the plan the planner sizes is the plan budget_check accepts.
  order     registered work first (X-REV C4; real runs): no registered oracle batch open, every registered plan step
            (fresh-opus, rq2-anon-rest, the 31 U1 batches) settled or recorded not run, no unsettled registered
            approval under the ceiling, and the COMP971 ranks 3-4 (A11 ten-repetition rows of 2 Dec) submitted and
            settled in the workspace ledger. Dates (real runs): X1 last day 2026-12-08, X2 and the extension
            2026-12-09 NZ; nothing of those five is submitted after 2026-12-09. X3: 2026-12-14 NZ (per batch,
            nothing_after()).
  build     a real X submission needs the last commit that changed an X module to be an ancestor of `main`, and the X
            modules clean in the working tree (X-MEMO B0).
  folders   runs/<date>/exploratory/<batch>/<sub-run>/run/ (outside batches.workspace_roots, which reads runs/*/paid
            only); every folder holds EXPLORATORY.md with FIXED_SENTENCE.
"""
from __future__ import annotations

import csv
import datetime as dt
import glob
import hashlib
import inspect as _inspect
import json
import subprocess
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import batches as _B
from .batches import FABLE, MAIN_SUBRUNS, SONNET, Batch, SubRun
from .data import load_items
from .decode import NEGATIVE, POSITIVE, _THINK, normalise
from .prompt import PVS, _PROBE, render_v1
from .settings import THINKING_MODELS, settings_for

ROOT = Path(__file__).resolve().parents[1]

# ----------------------------------------------------------------------------- names and labels (X-MEMO §5)
X_TASK = "X-FORMAT"
X_WORKSPACE = "oracle"
X_VERSION = "cls-x1"
X_TEMPLATE_ID = "cls-fig3a"            # same Figure 3a slots as cls-v1 / cls-v2; the version tells them apart
X_DECODE_RULE = "x1"
X_SCORE_KEY = "x_accuracy"
X_SCORER_VERSION = "x_accuracy-x1"
X_GATE_NAME = "X-gate (H2 limits, exploratory)"
X_GATE_FILE = "x_gate.json"
X_DEVIATION = "D29"
# X-MEMO §2.1 (exact; no trailing newline). It replaces the cls-v2 answer line; the paper's INSTRUCTION stays.
X_LINE = 'The last line of your reply must be exactly "Answer: Correct" or exactly "Answer: Incorrect".'
FIXED_SENTENCE = ("Exploratory (X-FORMAT, template cls-x1, decode rule x1; written after the cls-v2 pilot gates "
                  "failed): outside the registered analysis. Sonnet 5.5 and Fable 5.2 remain not measured (D24).")
# DD-128: "Labels as DD-122 plus one sentence that 5.2 registers these items for Haiku only"
EXT_SENTENCE = ("Protocol §5.2 registers the ext1000 items for Haiku 5.5 only; the Sonnet 5.5 rows on them are "
                "exploratory and outside the registered analysis.")
# X3 (memo §4, DD-134): on every output of the added stage
X3_SENTENCE = ("Added stage (owner decision 2026-12-03 16:54 NZDT, DD-134): sized by cost alone on 3 December 2026, "
               "before anyone read an X-FORMAT result; its pairs are the next ones of the frozen design in a fixed "
               "order.")
EXPLORATORY_MD = "EXPLORATORY.md"
# X-REV C10: Sonnet 5.5 cap 256 -> 1,024 for the X runs only (one value, one try); Fable 8,192 unchanged
X_MAX_TOKENS = {SONNET: 1024}
X_MODELS = (SONNET, FABLE)

# ----------------------------------------------------------------------------- dates (DD-122; owner 13:49; real runs)
X1_LAST_DAY = "2026-12-08"
X2_LAST_DAY = "2026-12-09"
NOTHING_AFTER = "2026-12-09"          # the five earlier X batches (unchanged)
X3_LAST_DAY = "2026-12-14"            # X3 (DD-134; owner 16:51 item 2): the two added batches only
X3_NOTHING_AFTER = X3_LAST_DAY

# ----------------------------------------------------------------------------- X3 names, pins and money (DD-134, DD-135)
X3_FABLE = "xfmt-main2-fable"
X3_SONNET = "xfmt-ext2-sonnet"
X3_NAMES = (X3_FABLE, X3_SONNET)
# SHA-256 of the sorted item ids (joined by "\n", no trailing newline) at full size (memo §3; X3-CHECK re-derived)
X3_IDS_SHA256 = {X3_FABLE: "be206537ef86711f3d502cca7a9f2035ba401b5b9aba3b7d23025622afa6eab0",
                 X3_SONNET: "d998eda6406c1a9a6b249d50ea0f684351cb66cec3022d087e68830d0388a45b"}
X3_STAGE_LIMIT_USD = 52.0             # owner 16:51 item 1: promotional credit only (DD-135 (a))
X3_SNAPSHOT_USD = 171.032633          # X3-CHECK C2: all workspaces' ledger spend at the 16:51 snapshot
X3_CONSOLE_LIMIT_USD = 190.0          # X3-CHECK C3 with the DD-135 amendment (owner 17:23): Console workspace limit
X3_SNAPSHOT_T = "2026-12-03T16:51:00+13:00"  # the 16:51 snapshot: non-oracle ledger rows before it are inside 171.032633
LAYER2_APPROVALS = "budget_approvals_layer2"  # layer2's own approvals folder (DD-050), never read by paid.committed

# ----------------------------------------------------------------------------- registered work first (X-REV C4)
REGISTERED_PLAN_STEPS = ("fresh-opus", "rq2-anon-rest", *_B.U1_NAMES)
COMP971_RANKS_3_4 = dict(workspace="comp971", task="A11", since="2026-12-02", batches=2,
                         note="plan ranks 3-4: c971-a11-v2-r10 and c971-a11-v1-r10 (planned names)")
X_MODULES = ("oracle_cls/xfmt.py", "scripts/xfmt_batch.py", "scripts/xfmt_analyse.py")
X_PATH_MODULES = X_MODULES + ("scripts/run_classification.py", "scripts/paid_batch.py", "oracle_cls/batches.py",
                              "oracle_cls/fetched.py", "oracle_cls/template_versions.py")


# ============================================================================= template cls-x1
def render_x1(item: dict, pv: int) -> str:
    """The cls-v1 rendering of the item and PV, byte for byte, one blank line, X_LINE. PV1-PV3 only."""
    if int(pv) not in PVS:
        raise ValueError(f"template {X_VERSION} is defined for PV1-PV3 only, got PV{pv} (PV0 is refused)")
    return render_v1(item, int(pv)) + "\n\n" + X_LINE


def x_template_sha256() -> str:
    """Hash of the cls-x1 template definition, built as prompt.template_sha256 is."""
    s = X_VERSION + "\n" + "\n=====\n".join(render_x1(_PROBE, pv) for pv in PVS)
    return hashlib.sha256(s.encode()).hexdigest()


def x_current_template() -> dict:
    return dict(template_version=X_VERSION, template_sha256=x_template_sha256())


# ============================================================================= rule x1
_PUNCT = " .,:;!?()[]{}-"


def _word_label(s: str) -> tuple[str | None, str | None]:
    """The registered d2 one-word / not-word rule on an already normalised string: (label, rule)."""
    if s in POSITIVE:
        return "correct", "one-word"
    if s in NEGATIVE:
        return "incorrect", "one-word"
    w = s.split(" ")
    if len(w) == 2 and w[0] == "not" and w[1] in POSITIVE:
        return "incorrect", "not-word"
    return None, None


def _final_line(text: str) -> str:
    lines = [ln for ln in _THINK.sub(" ", text).splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def decode_x1(text: str | None) -> dict:
    """label (correct / incorrect / None), rule (one-word / not-word / final-line / empty / unparsed), normalised (the
    whole normalised reply), final_line (the normalised last non-empty line), reasoning_stripped."""
    s, had = normalise(text)
    if not s:
        return dict(label=None, rule="empty", normalised=s, final_line="", reasoning_stripped=had)
    lab, rule = _word_label(s)
    if lab is not None:                                   # 1. whole-reply rule (as d2)
        return dict(label=lab, rule=rule, normalised=s, final_line=s, reasoning_stripped=had)
    fl, _ = normalise(_final_line(text or ""))
    rest = None
    if fl.startswith("answer:"):
        rest = fl[len("answer:"):]
    elif fl.startswith("answer "):
        rest = fl[len("answer "):]
    if rest is not None:                                  # 2. final-line rule
        lab, _ = _word_label(rest.strip(_PUNCT))
        if lab is not None:
            return dict(label=lab, rule="final-line", normalised=s, final_line=fl, reasoning_stripped=had)
    return dict(label=None, rule="unparsed", normalised=s, final_line=fl, reasoning_stripped=had)  # 3.


# ============================================================================= X scorer and task
TRUNCATION_STOPS = ("max_tokens", "model_length")


def x_score_output(out, target_text: str) -> dict:
    """Outcome of one model output under the registered outcome order (task.py), decoded by rule x1."""
    raw = out.completion if out else ""
    stop = out.stop_reason if out else None
    refusal = stop == "content_filter"
    details = None
    if out and out.choices and out.choices[0].stop_details is not None:
        details = getattr(out.choices[0].stop_details, "category", None)
    dd = decode_x1(raw)
    if refusal:
        outcome, pred = "refusal", None
    elif stop in TRUNCATION_STOPS:
        outcome, pred = "truncated", None
    elif dd["label"] is None:
        outcome, pred = "unparsed", None
    else:
        outcome, pred = "answered", dd["label"]
    return dict(raw=raw, outcome=outcome, decoded=pred, hit=outcome == "answered" and pred == target_text,
                refusal=refusal, refusal_category=details, stop_reason=stop, decode_rule=dd["rule"],
                normalised=dd["normalised"], final_line=dd["final_line"], reasoning_stripped=dd["reasoning_stripped"])


def _inspect_parts():
    from inspect_ai import Task, task
    from inspect_ai.dataset import MemoryDataset, Sample
    from inspect_ai.model import GenerateConfig
    from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, grouped, scorer, stderr
    from inspect_ai.solver import TaskState, generate
    return locals()


@lru_cache(maxsize=1)
def _x_inspect():
    """The Inspect scorer and task factories (built once, lazily, so importing this module needs no Inspect)."""
    p = _inspect_parts()

    @p["scorer"](metrics=[p["accuracy"](), p["stderr"](), p["grouped"](p["accuracy"](), "scenario")])
    def x_accuracy():
        async def score(state, target):
            r = x_score_output(state.output, target.text)
            return p["Score"](
                value=p["CORRECT"] if r["hit"] else p["INCORRECT"], answer=r["raw"],
                explanation=f"outcome={r['outcome']} decoded={r['decoded']} target={target.text}",
                metadata=dict(outcome=r["outcome"], decoded=r["decoded"], parsed=r["decoded"] is not None,
                              refusal=r["refusal"], refusal_category=r["refusal_category"],
                              stop_reason=r["stop_reason"], decode_rule=r["decode_rule"],
                              normalised=r["normalised"], final_line=r["final_line"],
                              reasoning_stripped=r["reasoning_stripped"], scorer_version=X_SCORER_VERSION,
                              template=X_VERSION, exploratory=True))
        return score

    @p["task"]
    def x_classification(items: str, pv: int = 1, max_tokens: int = 1024, temperature: float | None = None,
                         effort: str | None = None, reasoning_effort: str | None = None):
        pv = int(pv)
        if pv not in PVS:
            raise ValueError(f"template {X_VERSION}: PV{pv} refused (PV1-PV3 only)")
        data = load_items(items)
        ds = p["MemoryDataset"]([
            p["Sample"](id=it["id"], input=render_x1(it, pv), target=it["label"],
                        metadata=dict(repo=it["repo"], scenario=it["scenario"], label=it["label"], pv=pv,
                                      ordinal=it["ordinal"], source_file=it.get("source_file", ""),
                                      template=X_VERSION, exploratory=True))
            for it in data], name=f"xfmt-cls-x1-PV{pv}")
        return p["Task"](dataset=ds, solver=[p["generate"]()], scorer=x_accuracy(), name=f"xfmt_cls_x1_pv{pv}",
                         config=p["GenerateConfig"](max_tokens=int(max_tokens),
                                                    temperature=None if temperature is None else float(temperature),
                                                    effort=effort, reasoning_effort=reasoning_effort),
                         metadata=dict(pv=pv, template=X_VERSION, scorer=X_SCORER_VERSION, items=str(items),
                                       exploratory=True, label=FIXED_SENTENCE))

    return x_accuracy, x_classification


def x_classification(**kw):
    return _x_inspect()[1](**kw)


def x_scorer_sha256() -> str:
    """Hash of the X decoding and scoring source (rule x1, the outcome order, the line) plus the registered pieces it
    calls (normalise, the word sets, the reasoning-block pattern). Not part of any registered hash."""
    src = "\n".join(_inspect.getsource(f) for f in (_word_label, _final_line, decode_x1, x_score_output, normalise))
    src += "\n" + X_LINE + "\n" + repr(sorted(POSITIVE)) + repr(sorted(NEGATIVE)) + _THINK.pattern
    return hashlib.sha256(src.encode()).hexdigest()


# ============================================================================= rows (X logs) and outputs
def sample_rows_x(log_path) -> list[dict]:
    """aggregate.sample_rows for a cls-x1 log: the same row fields, read from the `x_accuracy` score."""
    from inspect_ai.log import read_eval_log

    from .noncl import response_markers

    log = read_eval_log(str(log_path))
    pv = (log.eval.task_args or {}).get("pv")
    if pv is None:
        pv = (log.eval.metadata or {}).get("pv")
    rows = []
    for s in log.samples or []:
        sc = (s.scores or {}).get(X_SCORE_KEY)
        md = sc.metadata if sc and sc.metadata else {}
        usage_in = usage_out = 0
        reasoning = None
        for u in (s.model_usage or {}).values():
            usage_in += (u.input_tokens or 0) + (u.input_tokens_cache_read or 0) + (u.input_tokens_cache_write or 0)
            usage_out += u.output_tokens or 0
            if u.reasoning_tokens is not None:
                reasoning = (reasoning or 0) + u.reasoning_tokens
        mk = response_markers(s)
        outcome = "error" if (s.error or sc is None) else (md.get("outcome") or "unparsed")
        rows.append(dict(
            log=Path(log_path).name, model=log.eval.model, served_model=s.output.model if s.output else None,
            pv=int(pv) if pv is not None else None, id=str(s.id), repo=s.metadata.get("repo"),
            scenario=s.metadata.get("scenario"), label=s.metadata.get("label"), answer=(sc.answer if sc else "") or "",
            outcome=outcome, decoded=md.get("decoded"), decode_rule=md.get("decode_rule"),
            normalised=md.get("normalised"), hit=bool(sc and sc.value == "C" and outcome == "answered"),
            refusal=outcome == "refusal", refusal_category=md.get("refusal_category"),
            stop_reason=md.get("stop_reason") or (s.output.stop_reason if s.output and s.output.choices else None),
            input_tokens=usage_in, output_tokens=usage_out, reasoning_tokens=reasoning,
            prompt_chars=len(s.input) if isinstance(s.input, str) else None,
            error=str(s.error.message)[:200] if s.error else None,
            fallback=bool(getattr(s, "model_fallbacks", None)) or bool(s.output and getattr(s.output, "fallback", None)),
            source="log", drawn_at=str(getattr(s, "started_at", None) or log.eval.created or "") or None,
            system_fingerprint=mk["system_fingerprint"], api_retries=mk["api_retries"], raw_response=mk["raw_response"],
        ))
    return rows


def score_result_x(result: dict, item: dict, pv: int, eval_model: str, batch_id: str, drawn_at: str | None) -> dict:
    """fetched.score_result for a cls-x1 sub-run: Inspect's own conversion of the message, scored by rule x1."""
    import asyncio

    from anthropic.types import Message
    from inspect_ai.model._providers.anthropic import model_output_from_message

    from .fetched import _error_row

    res = result.get("result") or {}
    kind = res.get("type", "unknown")
    base = dict(log=f"fetched:{batch_id}", model=eval_model, pv=int(pv), id=str(item["id"]), repo=item.get("repo"),
                scenario=item.get("scenario"), label=item.get("label"), prompt_chars=len(render_x1(item, int(pv))),
                source="fetched", batch_id=batch_id, custom_id=result.get("custom_id"), drawn_at=drawn_at)
    if kind != "succeeded":
        return _error_row(base, kind, res.get("error"))
    raw = res.get("message") or {}
    out, _ = asyncio.run(model_output_from_message(None, None, Message.model_validate(raw), []))
    r = x_score_output(out, item["label"])
    u = out.usage
    return dict(base, served_model=out.model, answer=r["raw"] or "", outcome=r["outcome"], decoded=r["decoded"],
                decode_rule=r["decode_rule"], normalised=r["normalised"], hit=r["hit"], refusal=r["refusal"],
                refusal_category=r["refusal_category"], stop_reason=r["stop_reason"],
                input_tokens=int((u.input_tokens or 0) + (u.input_tokens_cache_read or 0)
                                 + (u.input_tokens_cache_write or 0)) if u else 0,
                output_tokens=int(u.output_tokens or 0) if u else 0,
                reasoning_tokens=u.reasoning_tokens if u else None, error=None,
                fallback=any((b or {}).get("type") == "fallback" for b in raw.get("content") or []))


SAMPLE_COLS = ["log", "model", "served_model", "pv", "id", "repo", "scenario", "label", "outcome", "decoded",
               "decode_rule", "hit", "refusal", "refusal_category", "stop_reason", "input_tokens", "output_tokens",
               "reasoning_tokens", "prompt_chars", "error", "answer", "fallback", "source", "drawn_at",
               "system_fingerprint", "api_retries"]


def write_x_outputs(rows: list[dict], outdir) -> dict:
    """The run-folder outputs of an X run: summary.json (with `x_gate`, no `decode_gate`), x_gate.json, samples.tsv
    (the registered columns), EXPLORATORY.md. No decode_gate.json and no unique-answer audit sheet (rule x1 has no
    audit). Returns the summary: tokens, served models, outcome counts and the X-gate (no accuracy figure)."""
    from . import aggregate
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    full = aggregate.summarise(rows)
    gate = full["decode_gate"]
    # validity fields only (X-REV C3): no accuracy figure is written into an X run folder's own summary
    summ = dict(label=FIXED_SENTENCE, tokens=full["tokens"], served_models=full["served_models"],
                errors=full["errors"], outcomes=outcome_counts(rows), x_gate=dict(name=X_GATE_NAME, **gate))
    (outdir / "summary.json").write_text(json.dumps(summ, indent=2, default=str) + "\n")
    (outdir / X_GATE_FILE).write_text(json.dumps(dict(name=X_GATE_NAME, label=FIXED_SENTENCE, decode_rule=X_DECODE_RULE,
                                                      template=X_VERSION, **gate), indent=2, default=str) + "\n")
    with open(outdir / "samples.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(SAMPLE_COLS)
        for r in rows:
            w.writerow([str(r[c]).replace("\n", "\\n").replace("\t", "\\t") if r.get(c) is not None else ""
                        for c in SAMPLE_COLS])
    write_exploratory_md(outdir)
    return summ


def x_format_table(summ: dict) -> str:
    """summary.txt of an X run: the label line, then validity counts only (X-REV C3: X1 is read for validity only; any
    accuracy reading belongs to scripts/xfmt_analyse.py, never to the run's own output)."""
    g = summ["x_gate"]
    lines = [FIXED_SENTENCE, "", "model\tPV\tscenario\tn\terrors\trefusal_rate\ttruncation_rate\tparse_fail_rate\tfails"]
    pct = lambda x: "" if x is None else f"{100 * x:.2f}"  # noqa: E731
    for c in g["cells"]:
        lines.append(f"{c['model']}\t{c['pv']}\t{c['scenario']}\t{c['n']}\t{c['errors']}\t{pct(c.get('refusal_rate'))}\t"
                     f"{pct(c['truncation_rate'])}\t{pct(c['parse_fail_rate'])}\t{','.join(c['fails']) or '-'}")
    lines += ["", x_gate_line(g)]
    return "\n".join(lines) + "\n"


def x_gate_line(gate: dict) -> str:
    return (f"{X_GATE_NAME}: {'passed' if gate.get('passed') else 'not passed'} (failed cells "
            f"{gate.get('failed_cells')}; limits parse-fail {gate.get('max_parse_fail'):.0%}, truncation "
            f"{gate.get('max_truncation'):.0%}, errors {gate.get('max_error_share'):.0%} per model x scenario x PV)")


def write_exploratory_md(folder, ext: bool = False, x3: bool = False) -> Path:
    p = Path(folder) / EXPLORATORY_MD
    p.parent.mkdir(parents=True, exist_ok=True)
    text = FIXED_SENTENCE + "\n" + (EXT_SENTENCE + "\n" if ext else "") + (X3_SENTENCE + "\n" if x3 else "")
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")
    return p


# ============================================================================= settings
def x_settings_for(model: str) -> dict:
    s = settings_for(model)
    if model in X_MAX_TOKENS:
        s["max_tokens"] = X_MAX_TOKENS[model]
    return s


# ============================================================================= registry (X-MEMO §4, DD-128)
X_PILOT_OF = {SONNET: "xfmt-pilot-sonnet", FABLE: "xfmt-pilot-fable"}
X_MAIN_OF = {SONNET: "xfmt-main-sonnet", FABLE: "xfmt-main-fable"}
X_EXT = "xfmt-ext-sonnet"
X_BATCHES: dict[str, Batch] = {b.name: b for b in [
    Batch("xfmt-pilot-sonnet", X_TASK, X_WORKSPACE, SONNET,
          "X1 EXPLORATORY (DD-122): X-gate (H2 limits, exploratory) of template cls-x1 / rule x1; validity only",
          "pilot_pairs", 13, 13, (SubRun("pilot", "pilot", (1, 2, 3)),), 1, 1, stages=("pilot",), k_run_min=13,
          note="13 pilot pairs or not run (X-MEMO §3)"),
    Batch("xfmt-pilot-fable", X_TASK, X_WORKSPACE, FABLE,
          "X1 EXPLORATORY (DD-122): X-gate (H2 limits, exploratory) of template cls-x1 / rule x1; validity only",
          "pilot_pairs", 13, 13, (SubRun("pilot", "pilot", (1, 2, 3)),), 2, 2, stages=("pilot",), k_run_min=13,
          note="13 pilot pairs or not run; unmeasured, so its bound is the worst case (8,192 output tokens)"),
    Batch("xfmt-main-sonnet", X_TASK, X_WORKSPACE, SONNET,
          "X2 EXPLORATORY (DD-122): main stage + PV1 repeat under cls-x1 / x1; descriptive exploratory reading",
          "pairs_per_repo", 0, 2, MAIN_SUBRUNS, 3, 3, note="only after its own X1 passed its X-gate; canary first"),
    Batch("xfmt-main-fable", X_TASK, X_WORKSPACE, FABLE,
          "X2 EXPLORATORY (DD-122): main stage + PV1 repeat under cls-x1 / x1; descriptive exploratory reading",
          "pairs_per_repo", 0, 2, MAIN_SUBRUNS, 4, 4,
          note="only after its own X1 passed and every X2 Sonnet tranche is settled (X-REV C1); canary first"),
    Batch(X_EXT, X_TASK, X_WORKSPACE, SONNET,
          "Extension EXPLORATORY (DD-128): the frozen ext1000 items under cls-x1 / x1, Sonnet 5.5 only",
          # k_full 26, not the design's 30: owner decision 2026-12-03 07:1x ("the Sonnet extension at k=26"); the
          # planner sizes down from here, never up (DD-133)
          "pairs_per_repo", 26, 2, (SubRun("ext1000", "ext1000", (1, 2, 3)),), 5, 5, stages=("ext1000",),
          note="only after X2 Sonnet passed its own X-gate on its X2 run and settled, and X2 Fable settled or not run "
               "(path B: only if X2 Fable is not run); canary first; basis Sonnet's own X2 run"),
]}
X3_PURPOSE = ("X3 EXPLORATORY (DD-134): one further X-FORMAT stage under cls-x1 / x1, the next pairs of the frozen "
              "design in hash order; validity alone, pooled reading under DD-136")
X_BATCHES.update({b.name: b for b in [
    # k_min = k_run_min (X3-CHECK C7): the floor is the smallest size with a 100-request canary (9 x 12 = 108)
    Batch(X3_FABLE, X_TASK, X_WORKSPACE, FABLE, X3_PURPOSE, "pairs_next", 19, 9,
          (SubRun("main", "main", (1, 2, 3)),), 6, 6, stages=("main",), k_run_min=9, skip=4,
          note="after xfmt-main-fable settled; canary first; no repeat; bound = max_tokens (X3-CHECK C4)"),
    # 17 x 6 = 102 requests
    Batch(X3_SONNET, X_TASK, X_WORKSPACE, SONNET, X3_PURPOSE, "pairs_next", 29, 17,
          (SubRun("ext1000", "ext1000", (1, 2, 3)),), 7, 7, stages=("ext1000",), k_run_min=17, skip=26,
          note="after xfmt-ext-sonnet settled and xfmt-main2-fable settled or recorded final; canary first"),
]})
X3_PREREQ = {X3_FABLE: X_MAIN_OF[FABLE], X3_SONNET: X_EXT}
X2_NAMES = tuple(X_MAIN_OF.values()) + (X_EXT,)


def is_x3(b_or_name) -> bool:
    return (getattr(b_or_name, "name", b_or_name)) in X3_NAMES


def x3_ids_sha256(name: str, k: int | None = None) -> str:
    """SHA-256 of the sorted item ids of an X3 batch at size k (default: full size)."""
    b = X_BATCHES[name]
    k = _B.k_full(b) if k is None else k
    ids = sorted({it["id"] for s in b.subruns for it in _B.request_items(b, s, k)})
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()


def x3_pin_problem(name: str) -> str | None:
    """DD-134: the full-size item set of an X3 batch must hash to its pin (checked before planning and before every
    approval); any smaller size is a prefix of the same sequence."""
    if name not in X3_NAMES:
        return None
    got = x3_ids_sha256(name)
    if got != X3_IDS_SHA256[name]:
        return f"{name}: item ids hash {got[:12]} != pinned {X3_IDS_SHA256[name][:12]} (DD-134): refused"
    return None


def is_x_batch(name: str) -> bool:
    return name in X_BATCHES


# ============================================================================= planner (cls-x1 lengths, X settings)
@lru_cache(maxsize=None)
def x_chars_table(key: str) -> dict[str, dict[int, int]]:
    return {it["id"]: {pv: len(render_x1(it, pv)) for pv in PVS} for it in _B._items(key)}


def x_canary_needed(b: Batch, row: dict) -> bool:
    """X-REV C3: both X2 batches (and the extension) go canary first: every non-pilot row with at least
    CANARY_MIN_REQUESTS requests (the repeat sub-run, 60 requests, is one tranche, as under the registered rule)."""
    return "pilot" not in b.stages and int(row.get("n_total", row["n"])) >= _B.CANARY_MIN_REQUESTS


def x_token_basis(b: Batch, sub: SubRun, meas: dict[str, dict]) -> dict:
    """batches.token_basis with the X settings: only the model's own usable X measurement sizes it (a cls-v2 pilot is
    never an X basis: `meas` holds X runs only), else the registered assumptions with the worst case as bound."""
    from .paid import ASSUMED_THINKING_OUTPUT, CHARS_PER_TOKEN, CLAUDE_DRIFT, NON_THINKING_OUTPUT
    default_tpc = {pv: CLAUDE_DRIFT / CHARS_PER_TOKEN[pv] for pv in (0, 1, 2, 3)}
    meas = {k: m for k, m in meas.items() if _B.usable(meas, k)}
    cfg = x_settings_for(b.model)
    own = f"measured ({meas[b.model].get('basis') or 'X1'})" if b.model in meas else None
    out_bound = None
    if b.model in meas:
        tpc = {pv: meas[b.model]["tokens_per_char"].get(pv) or meas[b.model]["tokens_per_char"].get(str(pv))
               or default_tpc[pv] for pv in (0, 1, 2, 3)}
        src_in = own
        out, src_out = (meas[b.model]["mean_billed_output"] if b.model in THINKING_MODELS
                        else max(1.0, meas[b.model]["mean_billed_output"])), own
        out_bound = _B.output_bound(meas[b.model], cfg["max_tokens"])
    else:
        tpc, src_in = default_tpc, "Qwen-calibrated chars/token x 1.3"
        if b.model in THINKING_MODELS:
            out, src_out = float(ASSUMED_THINKING_OUTPUT), "assumed 2,000 (no own X measurement)"
        else:
            out, src_out = float(NON_THINKING_OUTPUT), "assumed 5 (no own X measurement)"
    if out_bound is not None:
        out_bound = max(out_bound, float(out))
    return dict(tpc=tpc, out=float(out), out_bound=out_bound, src_in=src_in, src_out=src_out,
                max_tokens=cfg["max_tokens"])


def x_subrun_plan(b: Batch, sub: SubRun, k: int, meas: dict[str, dict]) -> dict:
    """batches.subrun_plan with cls-x1 prompt lengths and the X settings (Sonnet 1,024)."""
    items = _B.request_items(b, sub, k)
    tb = x_token_basis(b, sub, meas)
    key = {"repeat": "main"}.get(sub.items, sub.items)
    tin = tmax = 0.0
    for it in items:
        ch = x_chars_table(key)[it["id"]]
        tin += sum(ch[pv] * tb["tpc"][pv] for pv in sub.pvs)
        tmax = max([tmax] + [ch[pv] * tb["tpc"][pv] for pv in sub.pvs])
    n = len(items) * len(sub.pvs)
    cfg = x_settings_for(b.model)
    think = b.model in THINKING_MODELS
    row = dict(model=_B.short_name(b.model), n=n, in_tok=round(tin / max(1, n), 1), out_tok=round(tb["out"], 1),
               batch=b.batch_api, subrun=sub.name, items=len(items), pvs=list(sub.pvs), effort=cfg["effort"],
               thinking=cfg["thinking"], max_tokens=cfg["max_tokens"], out_tok_worst=cfg["max_tokens"],
               thinking_tok=round(max(0.0, tb["out"] - _B.ANSWER_TOKENS), 1) if think else 0.0,
               thinking_tok_worst=(cfg["max_tokens"] - 1) if think else 0, max_in_tok=round(tmax, 1),
               src_in=tb["src_in"], src_out=tb["src_out"], template=X_VERSION, exploratory=True)
    if tb["out_bound"] is not None:
        row["out_tok_bound"] = round(tb["out_bound"], 1)
    if is_x3(b):  # X3-CHECK C4: whatever the basis (plan, canary, remainder re-plan), the bound is the worst case
        row["out_tok_bound"] = float(cfg["max_tokens"])
        row["ids_pin_sha256"] = X3_IDS_SHA256[b.name]  # the full-size pin (X3-BUILD-CHECK, optional)
    row["canary"] = x_canary_needed(b, row)
    return row


def x_batch_plan(b: Batch, k: int, meas: dict[str, dict]) -> list[dict]:
    if not _B.size_allowed(b, k):
        raise ValueError(f"{b.name}: size {k} is below its floor of {b.k_run_min} units "
                         + ("(X3: pairs; DD-134)" if is_x3(b) else "(13 pilot pairs or not run)"))
    return [x_subrun_plan(b, s, k, meas) for s in b.subruns] if k > 0 else []


# ============================================================================= roots, records, gates
def x_roots(root: Path = ROOT) -> list[Path]:
    """Real-mode X output roots: runs/<date>/exploratory for every date (never read by the registered planner)."""
    return [Path(p) for p in sorted(glob.glob(str(Path(root) / "runs" / "*" / "exploratory")))]


def _results(name: str, roots: list[Path]) -> list[tuple[Path, dict]]:
    hits = []
    for r in roots:
        hits += glob.glob(str(Path(r) / name / "batch_result.json"))
    out = []
    for h in sorted(set(hits), reverse=True):
        try:
            out.append((Path(h), json.loads(Path(h).read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return out


def x_state(name: str, roots: list[Path]) -> dict:
    """State of one X step from its batch_result.json (fields read: submitted, finished, exit, status, x_status,
    subruns[].out / tranche): settled | not run (...) | canary-only (...) | open | planned-not-submitted | None."""
    res = _results(name, roots)
    sub = [(p, d) for p, d in res if d.get("submitted")]
    rec = [(p, d) for p, d in res if str(d.get("x_status") or "").startswith(("not run", "canary-only"))]
    if rec:
        p, d = rec[0]
        return dict(state=d["x_status"], path=str(p), data=d)
    if sub:
        p, d = sub[0]
        if d.get("finished") and d.get("exit") == 0:
            return dict(state="settled", path=str(p), data=d)
        return dict(state="open", path=str(p), data=d)
    if res:
        return dict(state="planned-not-submitted", path=str(res[0][0]), data=res[0][1])
    return dict(state=None, path=None, data={})


def resolved(st: dict) -> bool:
    return st["state"] == "settled" or str(st["state"] or "").startswith(("not run", "canary-only"))


def x_gate_of(run: Path) -> dict | None:
    p = Path(run) / X_GATE_FILE
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return None


def batch_gate(st: dict) -> tuple[bool, str]:
    """X-gate of a settled X batch: every sub-run run folder has x_gate.json passed and records cls-x1."""
    d = st.get("data") or {}
    runs = [_B.absp(s["out"]) for s in d.get("subruns", []) if s.get("out") and not s.get("tranche")]
    if not runs:
        return False, "no finished sub-run"
    for run in runs:
        g = x_gate_of(run)
        if g is None:
            return False, f"{run} has no {X_GATE_FILE}"
        if not g.get("passed"):
            return False, f"{X_GATE_NAME} not passed on {run}"
        man = Path(run) / "run_manifest.json"
        m_ = json.loads(man.read_text()) if man.exists() else {}
        pr = m_.get("prompt") or {}
        if pr.get("version") != X_VERSION:
            return False, f"{run} records template {pr.get('version')}, not {X_VERSION}"
        is_mock = str((m_.get("model") or {}).get("provider", "")).startswith("mockllm")
        if not pr.get("x_build_commit") and not is_mock:  # a real X run records its build commit (X-MEMO B0)
            return False, f"{run} records no X build commit"
    return True, "passed"


def x_measured_runs(roots: list[Path], mock: bool) -> dict[str, dict]:
    """Per X model: its X1 pilot run (if usable by measurement_problem), replaced by its latest settled X2 main-stage
    run (DD-128: the extension's basis is Sonnet's own X2 run). Only cls-x1 runs; never a registered run."""
    out: dict[str, dict] = {}
    for model, names in ((m, (X_PILOT_OF[m], X_MAIN_OF[m])) for m in X_MODELS):
        for name, subname, basis in ((names[0], "pilot", "X1"), (names[1], "main", "X2 main")):
            st = x_state(name, roots)
            if st["state"] not in ("settled",) and not str(st["state"] or "").startswith("canary-only"):
                continue
            sub = next((s for s in (st["data"].get("subruns") or []) if s.get("name") == subname), None)
            if not sub or (basis == "X2 main" and (sub.get("tranche") or not _B.subrun_done(sub))):
                continue
            run = _B.absp(sub["out"])
            man = run / "run_manifest.json"
            if not (run / "samples.tsv").exists() or not man.exists():
                continue
            m_ = json.loads(man.read_text())
            if (m_.get("prompt") or {}).get("version") != X_VERSION:
                continue
            if str(m_["model"]["provider"]).startswith("mockllm") != mock:
                continue
            meas = _B.measure(run)
            meas["basis"] = basis
            if _B.measurement_problem(meas, model) is None:
                out[model] = meas
            elif basis == "X1":
                meas["problem"] = f"X1 {name} not usable as a measurement: {_B.measurement_problem(meas, model)}"
                out[model] = meas
    return out


def x_check_measured_run(run, model: str, mock: bool):
    run = _B.absp(run)
    man = run / "run_manifest.json"
    if man.exists() and (json.loads(man.read_text()).get("prompt") or {}).get("version") != X_VERSION:
        return None, f"{run}: not a {X_VERSION} run (a cls-v2 run is never an X basis, X-REV C8)"
    return _B.check_measured_run(run, model, mock)


def x3_non_oracle_in_flight(ops_dir: Path | None, now: dt.datetime | None = None) -> list[str]:
    """X3-BUILD-CHECK C1 (DD-135 (a)): reasons a non-oracle paid run is approved or in flight: an approved file in
    <ops>/budget_approvals_layer2/ younger than paid.APPROVAL_MAX_AGE_H, or a non-oracle ledger batch row after the
    16:51 snapshot with no settle-<task>-<batch id> row (rows before the snapshot are inside 171.032633)."""
    from .paid import APPROVAL_MAX_AGE_H
    if ops_dir is None:
        return []
    out: list[str] = []
    now = now or dt.datetime.now(dt.timezone.utc)
    for f in sorted((Path(ops_dir) / LAYER2_APPROVALS).glob("*.json")):
        try:
            ap = json.loads(f.read_text(encoding="utf-8"))
            t = dt.datetime.fromisoformat(ap["approved_at"])
        except (ValueError, KeyError, TypeError, OSError):
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        if ap.get("approved") is True and (now - t).total_seconds() / 3600 <= APPROVAL_MAX_AGE_H:
            out.append(f"layer2 approval {f.name} is approved and younger than {APPROVAL_MAX_AGE_H:g} h")
    rows = _B.ledger_rows(Path(ops_dir))
    snap = dt.datetime.fromisoformat(X3_SNAPSHOT_T)
    settled = {str(r.get("batch_id")) for r in rows if str(r.get("batch_id", "")).startswith("settle-")}
    for r in rows:
        bid = str(r.get("batch_id", ""))
        if r.get("workspace") == X_WORKSPACE or bid.startswith(("settle-", "correction-")):
            continue
        try:
            t = dt.datetime.fromisoformat(str(r.get("t")))
        except ValueError:
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        if t >= snap and f"settle-{r.get('task')}-{bid}" not in settled:
            out.append(f"{r.get('workspace')} ledger row {bid} has no settlement")
    return out


def x_prerequisites(b: Batch, roots: list[Path], mock: bool, reg_roots: list[Path] | None = None,
                    path_b: bool | None = None, ops_dir: Path | None = None) -> list[str]:
    """Order and gating of the X steps (X-MEMO §4 with X-REV C1, C3; DD-128). Same rules in mock and real mode (the X
    mock answers pass the X-gate unless a test asks for unparsed replies)."""
    unmet: list[str] = []
    if b.name == "xfmt-pilot-fable":
        if not resolved(x_state("xfmt-pilot-sonnet", roots)):
            unmet.append("X1 Sonnet (xfmt-pilot-sonnet) is neither settled nor recorded not run (order X1 Sonnet, X1 "
                         "Fable)")
    if b.name in X_MAIN_OF.values():
        p = x_state(X_PILOT_OF[b.model], roots)
        if p["state"] != "settled":
            unmet.append(f"{X_PILOT_OF[b.model]} is not settled (state {p['state']})")
        else:
            ok, why = batch_gate(p)
            if not ok:
                unmet.append(f"{X_PILOT_OF[b.model]}: {why} (one try per model: no X2)")
        if b.name == "xfmt-main-sonnet" and not resolved(x_state("xfmt-pilot-fable", roots)):
            unmet.append("X1 Fable (xfmt-pilot-fable) is neither settled nor recorded not run (rank order)")
        if b.name == "xfmt-main-fable":
            s = x_state("xfmt-main-sonnet", roots)
            if not resolved(s) and not _x2_impossible(SONNET, roots):
                unmet.append("X2 Sonnet is planned first and must be settled (every tranche) or recorded not run "
                             "before X2 Fable is planned (X-REV C1)")
    if is_x3(b):  # X3 (memo §5 item 3): own prerequisite settled; Sonnet after Fable settled or recorded final
        pre = x_state(X3_PREREQ[b.name], roots)
        if pre["state"] != "settled":
            unmet.append(f"{X3_PREREQ[b.name]} is not settled (state {pre['state']}) (DD-134)")
        if b.name == X3_SONNET and not resolved(x_state(X3_FABLE, roots)):
            unmet.append(f"{X3_FABLE} is neither settled nor recorded final (Fable first; DD-134)")
        live = x3_non_oracle_in_flight(ops_dir)
        if live:
            unmet.append("no non-oracle paid run approved or in flight (DD-135 (a)): " + "; ".join(live))
    if b.name == X_EXT:
        s = x_state("xfmt-main-sonnet", roots)
        if s["state"] != "settled":
            unmet.append(f"X2 Sonnet is not settled with every tranche (state {s['state']}) (DD-128)")
        else:
            ok, why = batch_gate(s)
            if not ok:
                unmet.append(f"X2 Sonnet: {why} (DD-128: the extension needs X2 Sonnet's own X-gate)")
        f = x_state("xfmt-main-fable", roots)
        fable_done = resolved(f) or _x2_impossible(FABLE, roots)
        if not fable_done:
            unmet.append("X2 Fable is neither settled nor recorded not run (DD-128)")
        elif path_of(reg_roots, path_b) and f["state"] == "settled":
            unmet.append("path B (U1 not run): the extension runs only if X2 Fable is not run (DD-128)")
    return unmet


def _x2_impossible(model: str, roots: list[Path]) -> bool:
    """The model's X2 cannot run: its X1 is recorded not run, or settled with the X-gate not passed."""
    p = x_state(X_PILOT_OF[model], roots)
    if str(p["state"] or "").startswith("not run"):
        return True
    return p["state"] == "settled" and not batch_gate(p)[0]


def path_of(reg_roots: list[Path] | None, path_b: bool | None) -> bool:
    """True = path B (DD-126: U1 not run). path_b given (mock and tests) wins; else read from the registered roots."""
    if path_b is not None:
        return path_b
    return reg_roots is not None and not u1_ran(reg_roots)


def u1_ran(reg_roots: list[Path]) -> bool:
    """Path A (DD-126): U1 sub-run 1 was submitted (else path B)."""
    return _B.submitted(_B.U1_FIRST, reg_roots) is not None


# ============================================================================= dates, registered work first, build
def x_last_day(b: Batch) -> str:
    if is_x3(b):
        return X3_LAST_DAY
    return X1_LAST_DAY if "pilot" in b.stages else X2_LAST_DAY


def nothing_after(b: Batch) -> str:
    """The last NZ day any submission of this batch may happen (checked per batch: X3 2026-12-14, the rest 12-09)."""
    return X3_NOTHING_AFTER if is_x3(b) else NOTHING_AFTER


def x_date_problem(b: Batch, today: str) -> str | None:
    last = x_last_day(b)
    if today > last or today > nothing_after(b):
        src = "DD-134; owner 2026-12-03 16:51" if is_x3(b) else "DD-122; owner 2026-12-02 13:49"
        return (f"not run (time): {b.name} may be submitted until {last} NZ ({src}); "
                f"today is {today}; nothing is submitted after {nothing_after(b)}")
    return None


def budget_ceiling(ops_dir: Path) -> dict:
    """`ops/budget_check.py ceiling` of this ops dir (DD-127): left_usd and the unsettled rows (N1)."""
    from .paid import budget_check_script
    r = subprocess.run([sys.executable, str(budget_check_script(ops_dir)), "ceiling"], capture_output=True, text=True,
                       env=_B.env_ops(Path(ops_dir)))
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return dict(ok=False, error=(r.stderr or r.stdout)[-300:], left_usd=0.0, unsettled=[])
    d["ok"] = r.returncode == 0 and "left_usd" in d
    return d


def registered_open(reg_roots: list[Path], ops_dir: Path, ceiling: dict | None = None) -> list[str]:
    """X-REV C4 (real runs): reasons an X step may not be submitted now. Reads only non-outcome fields: batch_result
    submitted / finished / exit / status, the ceiling's unsettled rows (approval, task), and the ledger's workspace /
    task / batch_id / t fields."""
    probs: list[str] = []
    for name, b in _B.BATCHES.items():
        if b.workspace != X_WORKSPACE:
            continue
        for p, d in _results(name, reg_roots):
            if d.get("submitted") and not d.get("finished"):
                probs.append(f"registered {name} is submitted and not finished ({_B.rel(p)})")
    for name in REGISTERED_PLAN_STEPS:
        res = _results(name, reg_roots)
        ok = any(d.get("submitted") and d.get("finished") and d.get("exit") == 0 for _, d in res) or \
            any(str(d.get("status") or "").startswith("not run") for _, d in res)
        if not ok:
            probs.append(f"registered plan step {name} is unsubmitted or unsettled (and not recorded not run)")
    ceil = ceiling if ceiling is not None else budget_ceiling(ops_dir)
    if not ceil.get("ok"):
        probs.append(f"ops/budget_check.py ceiling failed: {ceil.get('error')}")
    for r in ceil.get("unsettled") or []:
        if r.get("task") != X_TASK and r.get("counted_usd", 0) > 0:
            probs.append(f"unsettled registered approval {r.get('approval')} (task {r.get('task')}, {r.get('state')})")
    rows = _B.ledger_rows(Path(ops_dir))
    c = COMP971_RANKS_3_4
    mine = [r for r in rows if r.get("workspace") == c["workspace"] and r.get("task") == c["task"]
            and str(r.get("t", "")) >= c["since"]]
    sent = [r for r in mine if not str(r.get("batch_id", "")).startswith("settle-")]
    settled_ids = {str(r.get("batch_id"))[len("settle-" + c["task"] + "-"):] for r in mine
                   if str(r.get("batch_id", "")).startswith("settle-")}
    if len(sent) < c["batches"]:
        probs.append(f"COMP971 ranks 3-4 ({c['note']}): fewer than {c['batches']} submitted {c['task']} rows since "
                     f"{c['since']} in the workspace ledger (submit them or record them not run first)")
    elif any(str(r.get("batch_id")) not in settled_ids for r in sent):
        probs.append(f"COMP971 ranks 3-4: a {c['task']} batch since {c['since']} has no settlement row yet")
    return probs


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def x_build_commit() -> str | None:
    """The last commit that changed an X module (the build commit recorded in every X run manifest)."""
    r = _git("log", "-1", "--format=%H", "--", *X_MODULES)
    return r.stdout.strip() or None


BUILD_CLEAN_PATHS = ("oracle_cls", "scripts", "Makefile")  # X-FORMAT-CHECK C2: every module an X step can import


def build_commit_problem() -> str | None:
    """X-MEMO B0 with X-FORMAT-CHECK C2 (real runs): the build commit is an ancestor of HEAD and of `main`, HEAD is on
    `main` (X steps run main's code only), and oracle_cls/, scripts/ and the Makefile have no uncommitted changes."""
    c = x_build_commit()
    if not c:
        return "no commit contains the X modules (build not committed)"
    if _git("merge-base", "--is-ancestor", c, "main").returncode != 0:
        return f"the X build commit {c[:12]} is not an ancestor of main (integrate the build first)"
    if _git("merge-base", "--is-ancestor", c, "HEAD").returncode != 0:
        return f"the X build commit {c[:12]} is not in this checkout"
    if _git("merge-base", "--is-ancestor", "HEAD", "main").returncode != 0:  # X-FORMAT-CHECK C2
        return "this checkout's HEAD is not on main (X steps run main's code only; integrate first)"
    dirty = [ln for ln in _git("status", "--porcelain", "--", *BUILD_CLEAN_PATHS).stdout.splitlines() if ln.strip()]
    if dirty:  # porcelain lines are "XY path"; the leading status column may be a space, so never strip the output
        return "uncommitted changes in the code an X step runs: " + " ".join(sorted({ln[3:] for ln in dirty}))
    return None


def x_record() -> dict:
    """What every X plan row records next to the template (B5, B6)."""
    return dict(exploratory=True, decode_rule=X_DECODE_RULE, x_build_commit=x_build_commit(), label=FIXED_SENTENCE)


# ============================================================================= money (DD-127 with N1)
def x_task_limit(workspace: str, cfg: dict, rows: list[dict], x_roots_: list[Path], reg_roots: list[Path],
                 ops_dir: Path | None, exclude_prefix: str | None = None, exclude_batch: str | None = None,
                 ceiling: dict | None = None) -> dict:
    """Money for one X batch: the registered task_limit of task X-FORMAT (the X ledger rows are oracle spend; the
    registered unfinished reserve is subtracted) minus the X batches' own unfinished reserve, then both the expected
    limit and the bound limit capped by the DD-127 ceiling C - S - committed - unfinished bounds (registered and X)
    and by `ops/budget_check.py ceiling` left_usd (N1). The 6.56 reserve of DD-122 is replaced, not stacked."""
    lim = _B.task_limit(X_TASK, workspace, cfg, rows, reg_roots, ops_dir=ops_dir, exclude_prefix=exclude_prefix,
                        exclude_batch=None)
    if not lim.get("ok"):
        return lim
    xunf = _B.unfinished_reserve(workspace, x_roots_, exclude=exclude_batch, registry=X_BATCHES)
    com_usd = round(sum(r["est_usd"] for r in lim["committed_rows"]), 6)
    c_usd = _B.oracle_ledger_ceiling_usd(cfg)          # DD-127's C = the oracle cap, 1:1 (CACHEWRITE-FIX)
    planner_left = round(c_usd - _B.spent(rows, workspace) - com_usd
                         - lim["unfinished"]["bound"] - xunf["bound"], 6)
    ceil = ceiling if ceiling is not None else (budget_ceiling(ops_dir) if ops_dir is not None else
                                                dict(ok=False, left_usd=0.0, error="no ops dir"))
    bc_left = float(ceil.get("left_usd") or 0.0) if ceil.get("ok") else 0.0
    left = max(0.0, min(planner_left, bc_left))
    stage = None
    if exclude_batch in X3_NAMES:  # DD-135 with X3-CHECK C2, C3, C6: the X3 stage limit (the two X3 batches only)
        unsettled = round(com_usd + lim["unfinished"]["bound"] + xunf["bound"], 6)
        stage = x3_stage_left(exclude_batch, rows, workspace, unsettled, x_roots_, cfg=cfg, ops_dir=ops_dir)
        left = max(0.0, min(left, stage["left_usd"]))
    limit = round(max(0.0, min(lim["limit"] - xunf["expected"], left)), 6)
    hard = round(max(0.0, min(lim["hard_limit"] - xunf["bound"], left)), 6)
    return dict(lim, task=X_TASK, limit=limit, hard_limit=hard, x_unfinished=xunf,
                ceiling=dict(ref="DD-127 (N1)", ceiling_usd=c_usd,
                             planner_left_usd=round(max(0.0, planner_left), 6), budget_check_left_usd=round(bc_left, 6),
                             budget_check_ok=bool(ceil.get("ok")), left_usd=round(left, 6),
                             rule="expected limit and bound limit handed to allocate() are both <= left_usd"),
                **({"x3_stage": stage} if stage is not None else {}))


def ledger_total_usd(rows: list[dict]) -> float:
    """Ledger spend of every workspace (the promotional credit is shared by all of them; X3-CHECK C2)."""
    return round(sum(r.get("actual_usd", r.get("estimated_usd", 0.0)) for r in rows), 6)


def x3_fable_worst_submitted(roots: list[Path]) -> float:
    """X3-CHECK C6: the worst cases of the xfmt-main2-fable tranches actually submitted: the whole row when its
    remainder was sent (or the batch is open), the canary's share of it when canary-only, 0 when never submitted."""
    st = x_state(X3_FABLE, roots)
    d = st.get("data") or {}
    if not d.get("submitted"):
        return 0.0
    tot = 0.0
    for name, pr in (d.get("plan_rows") or {}).items():
        worst = float(pr.get("est_worst") or 0.0)
        sub = next((s for s in d.get("subruns") or [] if s.get("name") == name), None)
        if sub is None:
            continue
        canary = sub.get("canary") or {}
        if str(st["state"] or "").startswith("canary-only") and canary.get("keys") and not _B.subrun_done(sub):
            tot += worst * int(canary["keys"]) / max(1, int(pr.get("n") or 1))
        else:
            tot += worst
    return round(tot, 6)


def x3_stage_left(name: str, rows: list[dict], workspace: str, unsettled: float, roots: list[Path],
                  cfg: dict | None = None, ops_dir: Path | None = None) -> dict:
    """DD-135 (a)-(c) with X3-CHECK C2, C3, C6 and the DD-135 amendment (Console 190.0): the money an X3 batch's worst
    case may use. (a) 52.0 less every workspace's ledger spend above the 16:51 snapshot 171.032633, less the unsettled
    worst cases (committed approvals, unfinished bounds); (c) the Console room 190.0 less the oracle ledger, less the
    same unsettled worst cases; Sonnet also (C6) 52.0 less Fable's worst case at the size Fable ran. (b), the DD-127
    ceiling, is applied by x_task_limit itself. X3-BUILD-CHECK C1: (a) also subtracts the approved-but-unrecorded spend
    of every other workspace of the budget config (paid.committed per workspace; the credit is shared)."""
    total = ledger_total_usd(rows)
    others = round(sum(_B.committed_spend(ops_dir, w)["usd"] for w in ((cfg or {}).get("workspaces") or {})
                       if w != workspace), 6) if ops_dir is not None else 0.0
    a_left = X3_STAGE_LIMIT_USD - max(0.0, total - X3_SNAPSHOT_USD) - unsettled - others
    c_left = X3_CONSOLE_LIMIT_USD - _B.spent(rows, workspace) - unsettled
    parts = dict(promotional_left_usd=round(a_left, 6), console_left_usd=round(c_left, 6))
    if name == X3_SONNET:
        fw = x3_fable_worst_submitted(roots)
        parts.update(fable_worst_submitted_usd=fw, after_fable_left_usd=round(X3_STAGE_LIMIT_USD - fw, 6))
    left = max(0.0, min(v for k, v in parts.items() if k.endswith("_left_usd")))
    return dict(ref="DD-135 (X3-CHECK C2, C3, C6)", stage_limit_usd=X3_STAGE_LIMIT_USD, snapshot_usd=X3_SNAPSHOT_USD,
                console_limit_usd=X3_CONSOLE_LIMIT_USD, ledger_total_usd=total, unsettled_usd=round(unsettled, 6),
                other_workspaces_committed_usd=others,
                **parts, left_usd=round(left, 6))


# ============================================================================= the facade scripts/xfmt_batch.py hands
# to scripts/paid_batch.py (its `B`): the registered runner, unchanged, runs an X batch through these overrides
class XFacade:
    """Stands in for oracle_cls.batches inside scripts/paid_batch.py for one X batch. Everything not overridden is the
    registered function. The U1 hooks of paid_batch (is_u1, u1_problem, u1_date_problem, u1_first_status, u1_record)
    carry the X checks: before planning and again right before every approval (registered work first, the build
    commit, the dates), and the X record of every plan row."""

    def __init__(self, mock: bool, reg_roots: list[Path], log=None, path_b: bool | None = None):
        self.mock = mock
        self.path_b = path_b
        self.reg_roots = list(reg_roots)
        self.log = log or (lambda s: print(s, flush=True))
        self.BATCHES = X_BATCHES
        self.U1_FIRST = None
        self.checks: list[dict] = []

    def __getattr__(self, k):
        return getattr(_B, k)

    # --- registry views
    def not_measured(self, b):
        return None

    def workspace_roots(self, root):
        return x_roots(root)

    def measured_runs(self, roots, mock):
        return x_measured_runs(roots, mock)

    def check_measured_run(self, run, model, mock):
        return x_check_measured_run(run, model, mock)

    def pending_of(self, task, roots, include=None):
        return [include] if include in X_BATCHES else []

    def allocate(self, task, cfg, limit, meas, pending, floors=None, hard_limit=None):
        return _B.allocate(task, cfg, limit, meas, pending, floors, hard_limit=hard_limit, registry=X_BATCHES,
                           plan_fn=x_batch_plan)

    def batch_plan(self, b, k, meas):
        return x_batch_plan(b, k, meas)

    def task_limit(self, task, workspace, cfg, rows, roots, ops_dir=None, exclude_prefix=None, exclude_batch=None):
        return x_task_limit(workspace, cfg, rows, roots, self.reg_roots, ops_dir, exclude_prefix, exclude_batch)

    def current_template(self):
        return x_current_template()

    def subrun_template_problem(self, plan_row, run):
        return x_subrun_template_problem(plan_row, run)

    def prerequisites(self, b, roots, mock):
        return x_prerequisites(b, roots, mock, self.reg_roots, self.path_b,
                               Path(self.ops) if getattr(self, "ops", None) else None)

    # --- the U1 hooks of paid_batch, used for the X checks
    def is_u1(self, b):
        return b.name in X_BATCHES

    def u1_first_status(self, roots):
        return dict(settled=False)

    def u1_record(self, key):
        return x_record()

    def u1_date_problem(self, b, today):
        return x_date_problem(b, today)

    def u1_problem(self, b, roots, need_first: bool = True):
        pin = x3_pin_problem(b.name)  # DD-134: before planning (every mode) and before every approval
        if pin:
            return pin
        st = x_state(b.name, roots)
        if str(st["state"] or "").startswith(("not run", "canary-only")):
            return f"already recorded: {st['state']} ({st['path']})"
        if not need_first:      # plan-only: no order or build check
            return None
        if self.mock:
            self.checks.append(dict(check="registered work first; build commit", result="skipped in mock"))
            return None
        why = build_commit_problem()
        if why:
            return f"build: {why}"
        ops = Path(self.ops) if getattr(self, "ops", None) else None
        if ops is None:
            return "no ops dir for the registered-work-first check"
        probs = registered_open(self.reg_roots, ops)
        self.checks.append(dict(check="registered work first (X-REV C4)", problems=probs))
        return ("registered work first (X-REV C4): " + "; ".join(probs)) if probs else None


def x_subrun_template_problem(plan_row: dict | None, run: Path | None) -> str | None:
    cur = x_current_template()
    from .template_versions import run_template
    rec_v = (plan_row or {}).get("template_version")
    rec_s = (plan_row or {}).get("template_sha256")
    if not rec_v and run is not None:
        rec_v, rec_s = run_template(run)
    if not rec_v:
        return "no template recorded for this X sub-run: refused"
    if rec_v != cur["template_version"] or (rec_s and rec_s != cur["template_sha256"]):
        return (f"this checkout renders {cur['template_version']} ({cur['template_sha256'][:12]}) but the X sub-run "
                f"was sent with {rec_v} ({(rec_s or '?')[:12]}): refused")
    return None


def is_x_run(run) -> bool:
    from .template_versions import run_template
    return run_template(run)[0] == X_VERSION


def today_nz() -> str:
    from zoneinfo import ZoneInfo
    return str(dt.datetime.now(ZoneInfo("Pacific/Auckland")).date())


def requests_full(name: str) -> int:
    b = X_BATCHES[name]
    k = _B.k_full(b)
    return sum(len(_B.request_items(b, s, k)) * len(s.pvs) for s in b.subruns)


def outcome_counts(rows: list[dict]) -> dict:
    return dict(Counter(r.get("outcome") for r in rows))

