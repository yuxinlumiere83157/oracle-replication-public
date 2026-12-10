"""Decode a free-text one-word answer into "correct" / "incorrect" / None (not decoded).

The paper (§3.3) expects a binary word ("True/False, Correct/Incorrect") and (§6.2) "manually checked
that all unique answers given by the models were decoded correctly". Its decoding table is not
published, so the rules are ours (docs/deviations.md D4, D4a).

Decoder d2 (current; replaces d1 after review finding 6, P5):
  1. drop reasoning a provider returned inside the text (<think>...</think>, <thinking>...</thinking>) and
     flag it; lower-case; remove markdown emphasis/code marks and quotes; collapse whitespace; strip
     surrounding punctuation;
  2. the WHOLE normalised answer is one word of POSITIVE -> correct, of NEGATIVE -> incorrect, or exactly
     "not <positive word>" -> incorrect (rule "one-word" / "not-word");
  3. otherwise look up the exact normalised string in the human audit table `decode_map_d2.tsv`
     (label correct / incorrect / unparsed, with auditor and date; rule "map");
  4. otherwise None with rule "pending": not decoded until a human maps that exact unique string.
No keyword search inside longer text: d1 decoded "No issues" and "The assertion has no errors" as
incorrect and "Yes, it is wrong" as correct; d2 leaves such strings to the audit. The audit table is part
of the decoder (its rows are hashed into `decoder_sha256`), is done on unique strings without scenario or
label, and every run of a comparison uses the same table version.

d1 (P4) is kept as `decode_d1` for re-reading old runs only.
"""
from __future__ import annotations

import csv
import hashlib
import inspect
import re
from functools import lru_cache
from pathlib import Path

DECODER_VERSION = "d2"
POSITIVE = {"correct", "true", "yes", "valid", "right", "pass", "passes", "accurate"}
NEGATIVE = {"incorrect", "false", "no", "invalid", "wrong", "fail", "fails", "inaccurate", "incorrectly"}
MAP_PATH = Path(__file__).with_name("decode_map_d2.tsv")
MAP_LABELS = {"correct", "incorrect", "unparsed"}
_WORD = re.compile(r"[a-z]+")
_THINK = re.compile(r"<(think|thinking)>.*?</\1>", re.S | re.I)
_MARKS = re.compile(r"[*_`\"'“”‘’]")


def normalise(text: str | None) -> tuple[str, bool]:
    """Return (normalised answer, reasoning_stripped)."""
    if not text:
        return "", False
    stripped = _THINK.sub(" ", text)
    had = stripped != text
    s = _MARKS.sub("", stripped.lower())
    s = " ".join(s.split())
    s = s.strip(" .,:;!?()[]{}-")
    return s, had


@lru_cache(maxsize=4)
def _load_map(path: str) -> dict[str, str]:
    p = Path(path)
    if not p.exists():
        return {}
    out = {}
    with open(p, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            lab = (r.get("label") or "").strip()
            if lab not in MAP_LABELS:
                raise ValueError(f"{p}: bad label {lab!r} for {r.get('normalised')!r}")
            out[r["normalised"]] = lab
    return out


def decode_detail(text: str | None, map_path: str | Path = MAP_PATH) -> dict:
    """label (correct/incorrect/None), rule (empty/one-word/not-word/map/pending), normalised, reasoning_stripped."""
    s, had = normalise(text)
    if not s:
        return dict(label=None, rule="empty", normalised=s, reasoning_stripped=had)
    if s in POSITIVE:
        return dict(label="correct", rule="one-word", normalised=s, reasoning_stripped=had)
    if s in NEGATIVE:
        return dict(label="incorrect", rule="one-word", normalised=s, reasoning_stripped=had)
    w = s.split(" ")
    if len(w) == 2 and w[0] == "not" and w[1] in POSITIVE:
        return dict(label="incorrect", rule="not-word", normalised=s, reasoning_stripped=had)
    m = _load_map(str(map_path))
    if s in m:
        lab = m[s]
        return dict(label=None if lab == "unparsed" else lab, rule="map", normalised=s, reasoning_stripped=had)
    return dict(label=None, rule="pending", normalised=s, reasoning_stripped=had)


def decode(text: str | None) -> str | None:
    return decode_detail(text)["label"]


def decode_d1(text: str | None) -> str | None:
    """Superseded P4 rule set d1 (first word, then keyword search). Kept to re-read P4 runs; do not use."""
    if not text:
        return None
    words = _WORD.findall(text.lower())
    if not words:
        return None
    w0 = words[0]
    if w0 == "not" and len(words) > 1 and words[1] in POSITIVE:
        return "incorrect"
    if w0 in POSITIVE:
        return "correct"
    if w0 in NEGATIVE:
        return "incorrect"
    pos = any(w in POSITIVE for w in words)
    neg = any(w in NEGATIVE for w in words) or any(
        a == "not" and b in POSITIVE for a, b in zip(words, words[1:]))
    if pos and not neg:
        return "correct"
    if neg and not pos:
        return "incorrect"
    if neg and pos and re.search(r"\bnot (correct|true|valid|right)\b", text.lower()):
        stripped = re.sub(r"\bnot (correct|true|valid|right)\b", "", text.lower())
        if not any(w in POSITIVE for w in _WORD.findall(stripped)):
            return "incorrect"
    return None


def decoder_sha256() -> str:
    import sys
    src = inspect.getsource(sys.modules[__name__])
    tab = MAP_PATH.read_bytes() if MAP_PATH.exists() else b""
    return hashlib.sha256(src.encode() + b"\x00" + tab).hexdigest()
