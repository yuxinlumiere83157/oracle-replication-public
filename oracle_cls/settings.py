"""Per-model generation settings, fixed before the pilot (protocol.md §6; review finding 3c).

Facts these rest on (installed inspect-ai 0.3.289 Anthropic provider, read in P5; Claude API notes as of
2026-11): on API version 2026-10-21 `temperature` is rejected on every Claude model, so it is not sent;
`max_tokens` is the cap on thinking + visible answer together and is sent as given when set explicitly;
Claude Opus 5.5 and Claude Fable 5.2 always think (thinking cannot be disabled; effort is the only control);
Claude Haiku 5.5 accepts thinking "disabled" and Claude Sonnet 5.5 accepts "between_tools" (no up-front
thinking) at effort high or below; Inspect sends those for `reasoning_effort="none"`.

Choices (B-level, P5): every Claude tier runs at the lowest effort ("low"); thinking off where the API allows
(Haiku, Sonnet), on where it cannot be turned off (Opus 5.5, Fable 5.2). A one-word answer needs 1-3 tokens:
non-thinking models get max_tokens 256 (room for a verbose answer so it is decoded or audited instead of
cut), thinking models 8,192 (thinking at low effort plus the answer). Billed output is what is generated,
not the cap. Truncation (stop_reason max_tokens / model_length) is its own outcome and is gated at 5% per
model x scenario x PV in the pilot; if a cell exceeds it, the cap is raised for that model before the main
run (budget-driven change, recorded), never per item.
"""
from __future__ import annotations

MODEL_SETTINGS: dict[str, dict] = {
    "anthropic/claude-haiku-5-5": dict(effort="low", reasoning_effort="none", thinking="disabled", max_tokens=256,
                                       temperature=None),
    "anthropic/claude-sonnet-5-5": dict(effort="low", reasoning_effort="none", thinking="between_tools",
                                        max_tokens=256, temperature=None),
    "anthropic/claude-opus-5-5": dict(effort="low", reasoning_effort="low", thinking="adaptive (cannot be disabled)",
                                      max_tokens=8192, temperature=None),
    "anthropic/claude-fable-5-2": dict(effort="low", reasoning_effort="low", thinking="adaptive (always on)",
                                       max_tokens=8192, temperature=None),
    # contemporary non-Claude comparator (PLAN P10 step 6; protocol §6 "Non-Claude"). Id per DD-006 as applied after
    # DD-006-REV (ORACLE-NONCL-PREP): `deepseek-flash`, the name the provider documents
    # (S1 footnote 1); the id registered before, `deepseek/deepseek-chat`, was retired by the provider on 2026-07-24
    # 15:59 UTC and is never sent (oracle_cls/noncl.py RETIRED_PLACEHOLDER). The owner still confirms on the account
    # day that the account exposes it (DD-006 §4.5 fallback order). Settings unchanged by DD-006: thinking off where
    # the API allows it (D13 rule; Inspect's DeepSeek provider sends reasoning_effort "none" as thinking
    # {"type": "disabled"}), temperature 0.1 as in the paper (sent; accepted only without thinking; any server-side
    # mapping is not documented), one-word answer room as Haiku/Sonnet. Raw responses kept and requests checked:
    # oracle_cls/noncl.py CAPTURE.
    "deepseek/deepseek-flash": dict(effort=None, reasoning_effort="none", thinking="disabled", max_tokens=256,
                                    temperature=0.1),
    # layer 2 (DD-045 as reviewed; owner note 2026-11-17 ~22:35; D21): the paper's GPT-4o-mini at the dated snapshot
    # `gpt-4o-mini-2024-07-18` (snapshot by inference), Batch API, sent by scripts/layer2_run.py only (not Inspect):
    # temperature 0.1 as in the paper, output cap 32 (max_completion_tokens; a recorded deviation from the provider
    # default, never changed after outputs are seen), no seed, no system message, no thinking. oracle_cls/layer2.py
    # holds the request body; this entry exists so settings_for() knows the model.
    "openai/gpt-4o-mini-2024-07-18": dict(effort=None, reasoning_effort=None, thinking=None, max_tokens=32,
                                          temperature=0.1),
    # local anchor: sampling as in D6 (T=0.1 + generation_config defaults); one-word answers use 2 tokens
    "hf-local": dict(effort=None, reasoning_effort=None, thinking=None, max_tokens=64, temperature=0.1),
    # offline pipeline check
    "mock": dict(effort=None, reasoning_effort=None, thinking=None, max_tokens=16, temperature=0.1),
}

THINKING_MODELS = {k for k, v in MODEL_SETTINGS.items() if v["thinking"] and v["thinking"].startswith("adaptive")}


def settings_for(model: str) -> dict:
    if model not in MODEL_SETTINGS:
        raise KeyError(f"no fixed settings for {model!r}; add them to oracle_cls/settings.py before any run")
    return dict(MODEL_SETTINGS[model])


# PLAN P10 step 4 (accuracy-cost frontier over reasoning effort on one model; READY-ORACLE, A-level): Claude Haiku 5.5,
# whose main run has thinking disabled, re-run with adaptive thinking at effort low / medium / high. The only setting
# that changes besides effort is max_tokens (room for thinking at high effort); everything else as in the main run.
EFFORT_SWEEP_MODELS = {"anthropic/claude-haiku-5-5"}
EFFORT_SWEEP_MAX_TOKENS = 16_384
# billed output per request assumed for the plan (thinking + answer); the pilot has no thinking-on Haiku run, so
# these stay assumptions until the sweep's own first sub-run is measured
EFFORT_SWEEP_OUTPUT = {"low": 2_000, "medium": 4_000, "high": 8_000}


def effort_profile(model: str, effort: str) -> dict:
    """Settings of one effort-sweep run (thinking on at the given effort)."""
    if model not in EFFORT_SWEEP_MODELS or effort not in EFFORT_SWEEP_OUTPUT:
        raise KeyError(f"no effort-sweep profile for {model!r} at effort {effort!r}")
    s = settings_for(model)
    s.update(effort=effort, reasoning_effort=effort, thinking=f"adaptive (effort sweep, {effort})",
             max_tokens=EFFORT_SWEEP_MAX_TOKENS)
    return s


# Local anchor analysis set (protocol §5; review finding 9): fixed before any paired local run.
# A pair is in the set if the PV3 prompts of both members (and of its CC+WA partner, if any) have at most
# this many characters (~13k Qwen tokens at the calibrated 4.9 chars/token for PV3). Pairs outside the set
# are not run on the local anchor (excluded, never scored as misses); every other model is also reported on
# the same set next to its full-set result.
LOCAL_ANCHOR_MAX_PV3_CHARS = 64_000


def local_anchor_fits(pair_row: dict) -> bool:
    vals = [pair_row["cc_chars_pv3"], pair_row["wc_chars_pv3"], pair_row.get("ccwa_chars_pv3") or 0]
    return all(int(v or 0) <= LOCAL_ANCHOR_MAX_PV3_CHARS for v in vals)
