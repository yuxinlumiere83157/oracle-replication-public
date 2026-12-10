"""Classification prompt, v2 Figure 3a.

Figure 3a (block order): [Class Under Test] (PV3 only) -> [Method Under Test] (docstring prepended
in PV2/PV3) -> [Test Prefix] -> [Instruction] -> [Assertion]. The figure names the slots but does not
show separators or whether the bracketed slot names were printed. Template "cls-v1" fills the slots
in that order, separated by one blank line, without slot names, no system message, one user turn
(docstring and MUT joined by a newline, as in the source file). See docs/deviations.md D1.
"""
from __future__ import annotations

import hashlib

TEMPLATE_ID = "cls-fig3a"
TEMPLATE_VERSION = "cls-v2"  # PAID-FORMAT (DD-103, D23); cls-v1 is V1_VERSION below
INSTRUCTION = (
    "You are a professional who writes Java test methods. Given the previous data, "
    "is the following assertion correct? Answer with only one word"
)
PVS = (1, 2, 3)
# PV0 = no-code control (protocol §8, review finding 7): test prefix + instruction + assertion, no MUT/CUT.
# Not one of the paper's variations; never part of the verdict; PV1-PV3 rendering (cls-v1) is unchanged.
CONTROL_PV = 0

# ------------------------------------------------------------------ frozen cls-v1 (layer 2, pinned artefacts, old runs)
V1_VERSION = "cls-v1"
V1_CONTROL_VERSION = "cls-v1-pv0"


def render_v1(item: dict, pv: int) -> str:
    if pv == CONTROL_PV:
        return "\n\n".join([item["tp"].strip("\n"), INSTRUCTION, item["assertion"].strip()])
    if pv not in PVS:
        raise ValueError(f"pv must be 0 (control), 1, 2 or 3, got {pv}")
    mut = item["mut"].strip("\n")
    if pv >= 2:
        mut = item["docstring"].strip("\n") + "\n" + mut
    blocks = []
    if pv == 3:
        blocks.append(item["cut"].strip("\n"))
    blocks += [mut, item["tp"].strip("\n"), INSTRUCTION, item["assertion"].strip()]
    return "\n\n".join(blocks)


_PROBE = dict(cut="<CUT>", docstring="<DOC>", mut="<MUT>", tp="<TP>", assertion="<ASSERT>")


def template_sha256_v1() -> str:
    """Hash of the cls-v1 template definition (instruction + rendering of a fixed probe item per PV)."""
    s = V1_VERSION + "\n" + "\n=====\n".join(render_v1(_PROBE, pv) for pv in PVS)
    return hashlib.sha256(s.encode()).hexdigest()


# ------------------------------------------------------------------ current template cls-v2 (every layer-3 run)
# PAID-FORMAT (DD-103; docs/deviations.md D23): template "cls-v2" = the "cls-v1" rendering of the same item and PV,
# byte for byte, then one blank line, then ANSWER_LINE; the template of every layer-3 run from 2026-12-01 (all models,
# one version). The exported current names (TEMPLATE_VERSION, CONTROL_VERSION, render, template_sha256) are cls-v2;
# the frozen cls-v1 names (V1_VERSION, V1_CONTROL_VERSION, render_v1, template_sha256_v1) stay for layer 2
# (oracle_cls/layer2.py), the pinned sample manifest (scripts/build_sample.py), the pair design (oracle_cls/pairs.py)
# and for reading old runs. INSTRUCTION stays on lines 15-17 (cited by replication/layer2_analysis_rules.md).
CONTROL_VERSION = "cls-v2-pv0"
# T1 of the PAID-FORMAT memo (exact; no trailing newline). It asks for no reasoning.
ANSWER_LINE = "Answer with exactly one word: Correct or Incorrect. Do not write anything else."
ANSWER_SUFFIX = "\n\n" + ANSWER_LINE


def render(item: dict, pv: int) -> str:
    """cls-v2: the cls-v1 rendering of the same item and PV (PV0 control included), unchanged, plus ANSWER_SUFFIX."""
    return render_v1(item, pv) + ANSWER_SUFFIX


def template_sha256() -> str:
    """Hash of the current (cls-v2) template definition, built as template_sha256_v1 is."""
    s = TEMPLATE_VERSION + "\n" + "\n=====\n".join(render(_PROBE, pv) for pv in PVS)
    return hashlib.sha256(s.encode()).hexdigest()
