"""Inspect AI task for the classification problem (RQ1/RQ2), v2 §3.2-§3.6.

One task per prompt variation (PV1/PV2/PV3). Each sample = one item (record) from an items JSONL
(see oracle_cls.data). Target = expected label ("correct" for CA scenarios, "incorrect" for WA).

Scorer `oracle_accuracy` (version below) assigns every scored sample one outcome (review finding 3):
  refusal    stop_reason == "content_filter" (Inspect's mapping of API stop_reason "refusal"), category kept
  truncated  stop_reason in {"max_tokens", "model_length"}: the answer was cut, never decoded
  unparsed   decoder returned None (rule "pending" = not yet audited, "map" = audited as not an answer, "empty")
  answered   decoded to correct / incorrect
A sample with an Inspect error (transport/API failure) has no score; `aggregate` gives it outcome "error".
hit iff outcome == answered and decoded == target. Inspect's built-in accuracy below counts every
non-hit as a miss (it equals acc_all only when there are no errors); the protocol's figures come from
`aggregate` / `stats`, which keep the denominators apart.
"""
from __future__ import annotations

import hashlib
import inspect as _inspect
import sys

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.model import GenerateConfig
from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, grouped, scorer, stderr
from inspect_ai.solver import TaskState, generate

from .data import load_items
from .decode import DECODER_VERSION, decode_detail
from .prompt import CONTROL_VERSION, TEMPLATE_VERSION, render

SCORER_VERSION = f"oracle_accuracy-s2+{DECODER_VERSION}"
TRUNCATION_STOPS = ("max_tokens", "model_length")


def build_dataset(items: list[dict], pv: int) -> MemoryDataset:
    samples = [
        Sample(
            id=it["id"],
            input=render(it, pv),
            target=it["label"],
            metadata=dict(repo=it["repo"], scenario=it["scenario"], label=it["label"], pv=pv,
                          ordinal=it["ordinal"], source_file=it.get("source_file", ""),
                          template=TEMPLATE_VERSION if pv else CONTROL_VERSION),
        )
        for it in items
    ]
    return MemoryDataset(samples, name=f"oracle-cls-PV{pv}")


@scorer(metrics=[accuracy(), stderr(), grouped(accuracy(), "scenario")])
def oracle_accuracy():
    async def score(state: TaskState, target: Target) -> Score:
        out = state.output
        raw = out.completion if out else ""
        stop = out.stop_reason if out else None
        refusal = stop == "content_filter"
        details = None
        if out and out.choices and out.choices[0].stop_details is not None:
            sd = out.choices[0].stop_details
            details = getattr(sd, "category", None)
        dd = decode_detail(raw)
        if refusal:
            outcome, pred = "refusal", None
        elif stop in TRUNCATION_STOPS:
            outcome, pred = "truncated", None
        elif dd["label"] is None:
            outcome, pred = "unparsed", None
        else:
            outcome, pred = "answered", dd["label"]
        hit = outcome == "answered" and pred == target.text
        return Score(
            value=CORRECT if hit else INCORRECT,
            answer=raw,
            explanation=f"outcome={outcome} decoded={pred} target={target.text}",
            metadata=dict(outcome=outcome, decoded=pred, parsed=pred is not None, refusal=refusal,
                          refusal_category=details, stop_reason=stop, decode_rule=dd["rule"],
                          normalised=dd["normalised"], reasoning_stripped=dd["reasoning_stripped"],
                          scorer_version=SCORER_VERSION),
        )

    return score


@task
def oracle_classification(items: str, pv: int = 1, max_tokens: int = 16, temperature: float | None = 0.1,
                          effort: str | None = None, reasoning_effort: str | None = None):
    """items: path to items JSONL; pv: 1, 2, 3 (or 0 = no-code control); settings from oracle_cls.settings."""
    pv = int(pv)
    data = load_items(items)
    return Task(
        dataset=build_dataset(data, pv),
        solver=[generate()],
        scorer=oracle_accuracy(),
        name=f"oracle_cls_pv{pv}",
        config=GenerateConfig(max_tokens=int(max_tokens),
                              temperature=None if temperature is None else float(temperature),
                              effort=effort, reasoning_effort=reasoning_effort),
        metadata=dict(pv=pv, template=TEMPLATE_VERSION, scorer=SCORER_VERSION, items=str(items)),
    )


def scorer_sha256() -> str:
    from .decode import decoder_sha256
    src = _inspect.getsource(sys.modules[__name__]) + decoder_sha256()
    return hashlib.sha256(src.encode()).hexdigest()
