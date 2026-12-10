"""X-CONFIRM: the registered X-FORMAT confirmation sample `xconf-fable` (DD-137; docs/deviations.md D31).

Registered follow-up with an adjusted answer format (cls-x1). Source: an internal memo as revised after
its check (changes C1 C2 C3 C4); owner decision 2026-12-07 23:5x. This module implements the
memo's Sections 2-7 and nothing else; every number below is the memo's (tests re-derive them from the pinned items).

What lives here (new module; no registered or X module is edited by it):
  items     Fable 5.2 only (Sonnet 5.5 is skipped: 47 unused pairs, MDE above 11.3 points; L5). Pairs never sent to
            Fable 5.2 in any X run (the frozen per-model used lists in oracle_cls/xconf_used_pairs.json), the two
            members CC+CA and WC+CA of each pair at PV1-PV3. Fixed hash order, salt "XC": repositories of stage main by
            ascending SHA-256("XC|<repo>"); a repository's lane = its unused main pairs by SHA-256("XC|<pair_id>"),
            then its unused ext1000 pairs the same way; the sequence takes the lanes rank by rank; size n = the first
            n pairs (288 full, 110 floor; shrinks from the end, never grows). Pins: XC_IDS_SHA256 (288), XC_FLOOR_SHA256
            (110); Sonnet's 47 for the record.
  canary    the registered canary_keys rule applied separately to the main part and to the ext1000 part, each at share
            0.10, main first (C2): 111 + 61 = 172 requests at 288 pairs, 66 + 0 at 110.
  tranches  remainder per stage in the same rule's order at share 1.0 (all keys) minus the keys already answered;
            tranche of size s = floor(s x |M| / (|M| + |E|)) main keys + the rest ext1000; s = the largest size whose
            max_tokens worst case W fits R - 2.00 and whose priced cost s x P_F fits the money limits (C1).
  money     priced cost per request P_F = 0.025988 (1.5 x the highest X sub-run mean of Fable, 3.950025 / 228); plan rows
            carry it as out_tok_bound (B, a price in tokens; budget_check unchanged); W(step) and R as Section 4;
            limits as Section 7 (e).
  stop      after the canary and after every settled tranche: cumulative measured cost per answered request (all input
            as cache writes, the canary_check formula, no margins) > P_F -> stop, outcome "partial (cost)" (C4).
  checks    (a) date <= 2026-12-14 NZ, (b) pins, (c) template / rule / scorer / settings = the X runs', (d) every X
            discovery batch settled and nothing X or XC open, (e) money, (f) no non-oracle paid run approved or in
            flight, (g) registration commit an ancestor of main and of github/main, the code paths clean.
  labels    L1-L5 (Section 6), L1 filled with the registration commit (the last commit that changed an XC path, read
            from git at run time: a commit cannot name its own hash, so check (g) reads it and the run records it).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import subprocess
from functools import lru_cache
from pathlib import Path

from . import batches as _B
from . import xfmt as X
from .batches import FABLE, SONNET, Batch, SubRun

ROOT = Path(__file__).resolve().parents[1]

# ----------------------------------------------------------------------------- names (memo Section 7)
XC_TASK = "X-CONFIRM"
XC_WORKSPACE = "oracle"
XC_NAME = "xconf-fable"
XC_SUBRUN = "conf"
XC_MODEL = FABLE
XC_DIR = "xconfirm"                       # runs/<date>/xconfirm/xconf-fable/conf/run/ (not under exploratory/)
XC_MD = "REGISTERED_FOLLOWUP.md"
XC_DD = "DD-137"
XC_DEVIATION = "D31"
XC_SALT = "XC"
XC_STAGES = ("main", "ext1000")
XC_SCENARIOS = ("CC+CA", "WC+CA")
XC_PVS = (1, 2, 3)
K_FULL = 288
K_MIN = 110
CANARY_SHARE = _B.CANARY_SHARE            # 0.10, per stage (C2)
XC_PATHS = ("oracle_cls/xconf.py", "oracle_cls/xconf_used_pairs.json", "scripts/xconf_batch.py",
            "scripts/xconf_analyse.py")
XC_BATCH = Batch(XC_NAME, XC_TASK, XC_WORKSPACE, XC_MODEL,
                 "Registered follow-up (DD-137): X-FORMAT confirmation sample of Fable 5.2 under cls-x1 / x1",
                 "xconf_sequence", K_FULL, K_MIN, (SubRun(XC_SUBRUN, XC_SUBRUN, XC_PVS),), 1, 1, stages=XC_STAGES,
                 k_run_min=K_MIN, note="canary first, then tranches each bounded by W <= R - 2 (XC-CHECK C1)")

# ----------------------------------------------------------------------------- pins (memo Section 2)
XC_IDS_SHA256 = "2f568390132672a22d22ba97c95524e3cc4a9818f30c1c602b1b13c0186adc6d"     # 288 pairs, 576 ids
XC_FLOOR_SHA256 = "2015873728711cc9430911745725068d25ef484d8f769fbe6d5dd9f0c7769015"   # 110 pairs, 220 ids
XC_SONNET_SHA256 = "2af6b758875c361c27cd21d9bff8cd07bb9b347a0a000c8f7897eba7a0bea5d8"  # Sonnet's 47, record only
USED_PAIRS_FILE = ROOT / "oracle_cls" / "xconf_used_pairs.json"
USED_PAIRS_SHA256 = {FABLE: "ea76a4d9c1d99db6c6682e392526823ffbcd95af810e46f7609d5fd4b56a0c21",   # 128 pairs
                     SONNET: "6ccef0dd8c757fa1dae56b9b7f4cd179e2660e9176c3cb04a7786c394e2a1a76"}  # 966 pairs
# Section 1 / check (c): the X runs' template, decode rule, scorer and Fable settings (xfmt-main2-fable manifest)
XC_TEMPLATE_SHA256 = "008fa6280a913386d39faf8db63657445eeb34e3e195e823f0fe3b096e529000"
XC_SCORER_SHA256 = "7880b6357a705c606f3ed902db33fd7cb88bae145d61bc6370ca788f2d519582"
XC_SETTINGS = dict(effort="low", temperature=None, max_tokens=8192, thinking="adaptive (always on)", batch=True)

# ----------------------------------------------------------------------------- money (memo Sections 3, 4, 7 (e))
M_F_TOTAL_USD = 3.950025                  # xfmt-main2-fable/main: sum of c over its 228 requests (highest Fable mean)
M_F_REQUESTS = 228
M_F = M_F_TOTAL_USD / M_F_REQUESTS        # 0.017324671...
P_F = 0.025988                            # ceil6(1.5 x M_F): priced cost per request (the stop-rule constant)
PRICED_FACTOR = 1.5
XC_STAGE_LIMIT_USD = 45.0                 # owner item 2: the US$45 of this stage
XC_CREDIT_USD = 53.21                     # promotional credit at the 23:58 snapshot
XC_SNAPSHOT_USD = 175.48376               # all workspaces' ledger total at the 23:58 snapshot
XC_CONSOLE_USD = 190.0                    # Console workspace limit (= oracle cap = DD-127 C)
XC_W_MARGIN_USD = 2.00                    # W(step) <= R - 2.00
XC_W_TOKENS_PER_CHAR = 0.50               # largest input tokens per character over Fable's 1,596 X rows (0.497), up
XC_W_PRICES = dict(input=8.0, output=40.0, cache_write=1.25, batch=0.5, max_tokens=8192)
XC_LAST_DAY = "2026-12-14"                # last NZ day of any XC submission (canary and every tranche)
# token basis of the plan rows: xfmt-main2-fable/main token columns (memo Section 3: out_tok 335.1, input 0.36565 t/char)
XC_BASIS = dict(run="runs/2026-12-07/exploratory/xfmt-main2-fable/main/run", requests=228, output_tokens=76410,
                input_tokens={1: 29408, 2: 36889, 3: 418068}, prompt_chars={1: 73274, 2: 94696, 3: 1156705})
XC_OUT_TOK = round(XC_BASIS["output_tokens"] / XC_BASIS["requests"], 1)   # 335.1
XC_SRC_OUT = "measured (XC priced basis: 1.5 x highest X sub-run mean, DD-137)"
XC_SRC_IN = "measured (xfmt-main2-fable tokens per character, DD-137)"
XC_B_NOTE = ("out_tok_bound is the price P_F = 0.025988 per request expressed in output tokens (DD-137), not a claim "
             "about any reply's length; the max_tokens worst case is bounded by W(step) <= R - 2.00")
USEFUL_MDE_POINTS = 11.3                  # protocol §5.3, the smallest registered design (110 pairs), upper end

# ----------------------------------------------------------------------------- labels (memo Section 6, exact)
REG_PLACEHOLDER = "<registration commit>"
L1 = ("Registered follow-up with an adjusted answer format (cls-x1): Fable 5.2 under template cls-x1 and decode rule "
      "x1 with the X-FORMAT settings, on pairs never sent to Fable 5.2 in any X-FORMAT run, most of them answered by "
      "Sonnet 5.5 in its X-FORMAT discovery runs, chosen by a fixed hash order; registered in commit "
      "<registration commit> before its first request (DD-137); reported on its own.")
L2 = ("The X-FORMAT discovery figures (seven steps, 3 to 7 December 2026) stay exploratory, outside the registered "
      "analysis, and are not pooled with this sample.")
L3 = ("Under the registered template cls-v2, Sonnet 5.5 and Fable 5.2 remain not measured (D24); this follow-up does not "
      "change that record.")
L4 = ("Protocol §5.2 registers the ext1000 items for Haiku 5.5 only; the Fable 5.2 rows on them belong to this "
      "follow-up alone.")
L5 = ("Sonnet 5.5 is not in the registered follow-up: only 47 pairs were never sent to it in an X-FORMAT run, too few "
      "for a useful sample (MDE 16.4–16.8 points against the registered 11.3), and no item was reused.")
STATEMENT_PREFIX = "Fable 5.2, registered follow-up with an adjusted answer format (cls-x1): "
GATE_NAME = "XC gate (H2 limits (b)-(e))"

# outcomes (C4); every one but "complete" ends the sample with validity counts only
COMPLETE = "complete"
PARTIAL_COST = "partial (cost)"
PARTIAL_TIME = "partial (time)"
NOT_RUN_COST = "not run (cost)"
NOT_RUN_TIME = "not run (time)"
VERIFY_FAILED = "verification failed"     # XC-BUILD-CHECK C3: served model / fallbacks / manifest: final, never resumed
FINAL_STATES = (COMPLETE, PARTIAL_COST, PARTIAL_TIME, NOT_RUN_COST, NOT_RUN_TIME, VERIFY_FAILED)

# XC-BUILD-CHECK C8: the unchanged shared X runner labels the run folder as exploratory; this file supersedes that
SUPERSEDE_MD = "SUPERSEDES_EXPLORATORY.md"
SUPERSEDE_TEXT = ("EXPLORATORY.md, the label fields of summary.json and x_gate.json, the gate name 'X-gate (H2 limits, "
                  "exploratory)', the first line of summary.txt and the run_manifest notes in this folder are written by "
                  "the unchanged shared X runner and do not describe this run: it is the registered follow-up xconf-fable "
                  "(DD-137, D31), analysed only by scripts/xconf_analyse.py under the XC gate; this file and "
                  "REGISTERED_FOLLOWUP.md supersede them.")


def l1(commit: str | None) -> str:
    return L1.replace(REG_PLACEHOLDER, commit or REG_PLACEHOLDER)


def labels(commit: str | None, ext: bool) -> list[str]:
    """L1-L4 of an output of the sample (L4 only when it holds ext1000 rows)."""
    return [l1(commit), L2, L3] + ([L4] if ext else [])


def write_registered_md(folder: Path, commit: str | None, ext: bool) -> Path:
    p = Path(folder) / XC_MD
    p.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(labels(commit, ext)) + "\n"
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")
    write_supersede_md(folder)
    return p


def write_supersede_md(folder: Path) -> Path:
    """XC-BUILD-CHECK C8: SUPERSEDES_EXPLORATORY.md beside REGISTERED_FOLLOWUP.md (which stays L1-L4 exactly)."""
    p = Path(folder) / SUPERSEDE_MD
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists() or p.read_text(encoding="utf-8") != SUPERSEDE_TEXT + "\n":
        p.write_text(SUPERSEDE_TEXT + "\n", encoding="utf-8")
    return p


# ============================================================================= Section 2: the item sequence
def _h(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


@lru_cache(maxsize=None)
def used_pairs(model: str) -> frozenset:
    """The pairs sent to `model` in any X run (frozen list; its SHA-256 is pinned)."""
    doc = json.loads(USED_PAIRS_FILE.read_text(encoding="utf-8"))
    lst = sorted(doc["used_pairs"][model])
    got = _h("\n".join(lst))
    if got != USED_PAIRS_SHA256[model]:
        raise ValueError(f"xconf_used_pairs.json for {model}: sha256 {got[:12]} != pinned "
                         f"{USED_PAIRS_SHA256[model][:12]} (DD-137)")
    return frozenset(lst)


def used_pairs_from_runs(model: str, root: Path = ROOT) -> set[str]:
    """Re-derivation of the frozen list: the pair of any id in any items.jsonl under runs/*/exploratory/ whose batch
    model is `model` (ids only; tests compare it with the frozen list)."""
    _, pair_of = _B._design()
    out: set[str] = set()
    for f in sorted(Path(root).glob("runs/*/exploratory/*/*/items.jsonl")):
        b = X.X_BATCHES.get(f.parent.parent.name)
        if b is None or b.model != model:
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.add(pair_of[json.loads(line)["id"]])
    return out


def repo_order() -> list[str]:
    pairs, _ = _B._design()
    return sorted(pairs["main"], key=lambda r: _h(f"{XC_SALT}|{r}"))


def lane(repo: str, model: str = XC_MODEL) -> list[str]:
    pairs, _ = _B._design()
    used = used_pairs(model)
    out: list[str] = []
    for stage in XC_STAGES:
        out += sorted((p for p in pairs[stage].get(repo, []) if p not in used), key=lambda p: _h(f"{XC_SALT}|{p}"))
    return out


@lru_cache(maxsize=None)
def sequence(model: str = XC_MODEL) -> tuple[str, ...]:
    lanes = [lane(r, model) for r in repo_order()]
    seq: list[str] = []
    for rank in range(max((len(x) for x in lanes), default=0)):
        seq += [ln[rank] for ln in lanes if rank < len(ln)]
    return tuple(seq)


def retained(n: int, model: str = XC_MODEL) -> list[str]:
    if model == XC_MODEL and not (K_MIN <= n <= K_FULL):
        raise ValueError(f"{XC_NAME}: size {n} outside {K_MIN}..{K_FULL} pairs (DD-137)")
    return list(sequence(model)[:n])


def stage_items(n: int, model: str = XC_MODEL) -> dict[str, list[dict]]:
    """{stage: items in frozen file order} of the first n pairs, CC+CA and WC+CA only."""
    _, pair_of = _B._design()
    keep = set(retained(n, model)) if model == XC_MODEL else set(sequence(model)[:n])
    return {st: [it for it in _B._items(st) if pair_of.get(it["id"]) in keep and it["scenario"] in XC_SCENARIOS]
            for st in XC_STAGES}


def items(n: int) -> list[dict]:
    """The sub-run's items file: the main part, then the ext1000 part (frozen file order inside each)."""
    s = stage_items(n)
    return s["main"] + s["ext1000"]


def ids_sha256(n: int, model: str = XC_MODEL) -> str:
    s = stage_items(n, model)
    return _h("\n".join(sorted(it["id"] for st in XC_STAGES for it in s[st])))


def pin_problem(n: int) -> str | None:
    """Check (b): the full-size ids hash to the pin, the floor to its pin, and 110 <= n <= 288 (any size is a prefix of
    the same sequence by construction)."""
    if not (K_MIN <= int(n) <= K_FULL):
        return f"size {n} outside {K_MIN}..{K_FULL} pairs (DD-137)"
    for k, pin in ((K_FULL, XC_IDS_SHA256), (K_MIN, XC_FLOOR_SHA256)):
        got = ids_sha256(k)
        if got != pin:
            return f"item ids at {k} pairs hash {got[:12]} != pinned {pin[:12]} (DD-137): refused"
    if retained(n) != list(sequence()[:n]):
        return "size is not a prefix of the sequence"
    return None


# ============================================================================= Section 4: canary and tranche order
def stratified_order(its: list[dict], pvs=XC_PVS, share: float = 1.0) -> list[tuple[str, int]]:
    """oracle_cls.batches.canary_keys on an explicit item list (same algorithm, byte for byte: tests compare both on
    registered batches): floor(share x requests) keys (at least 1) over the PV x scenario groups, round-robin over the
    repositories (file order inside a repository; group g rotated), groups interleaved."""
    n = len(its) * len(pvs)
    if n == 0:
        return []
    c = max(1, int(math.floor(share * n + 1e-9)))
    groups: dict[tuple, dict[str, list]] = {}
    for pv in pvs:
        for it in its:
            groups.setdefault((pv, it.get("scenario")), {}).setdefault(it.get("repo") or "", []).append((it["id"], pv))
    ordered = []
    for gi, g in enumerate(groups.values()):
        seq, lanes = [], [list(v) for v in g.values()]
        rot = (gi * max(1, len(lanes) // max(1, len(groups)))) % max(1, len(lanes))
        lanes = lanes[rot:] + lanes[:rot]
        while any(lanes):
            for ln in lanes:
                if ln:
                    seq.append(ln.pop(0))
        ordered.append(seq)
    out: list[tuple[str, int]] = []
    while len(out) < c and any(ordered):
        for seq in ordered:
            if seq and len(out) < c:
                out.append(seq.pop(0))
    return out


def full_orders(n: int) -> dict[str, list[tuple[str, int]]]:
    s = stage_items(n)
    return {st: stratified_order(s[st], XC_PVS, 1.0) for st in XC_STAGES}


def canary_parts(n: int) -> dict[str, list[tuple[str, int]]]:
    s = stage_items(n)
    return {st: (stratified_order(s[st], XC_PVS, CANARY_SHARE) if s[st] else []) for st in XC_STAGES}


def canary(n: int) -> list[tuple[str, int]]:
    p = canary_parts(n)
    return p["main"] + p["ext1000"]


def remainder_lists(n: int, done: set | None = None) -> tuple[list, list]:
    """(M, E): per stage, the full stratified order without the keys already answered (`done`; default: the canary
    keys, i.e. the plan before anything was sent). An errored key is not answered and so is sent again (a retry
    batch is a tranche)."""
    done = set(canary(n)) if done is None else {(str(i), int(p)) for i, p in done}
    o = full_orders(n)
    return [k for k in o["main"] if k not in done], [k for k in o["ext1000"] if k not in done]


def tranche_keys(s: int, M: list, E: list) -> tuple[list, int]:
    """Tranche of size s: a = floor(s x |M| / (|M| + |E|)) keys from the head of M, s - a from the head of E."""
    tot = len(M) + len(E)
    s = max(0, min(int(s), tot))
    a = math.floor(s * len(M) / tot) if tot else 0
    a = min(a, len(M))
    b = min(s - a, len(E))
    if a + b < s:          # one list is short: the other fills (only when a stage is exhausted)
        a = min(len(M), s - b)
    return M[:a] + E[:b], a


# ============================================================================= Sections 3-4: prices, W, R, plan rows
@lru_cache(maxsize=None)
def _chars() -> dict[tuple[str, int], int]:
    out: dict[tuple[str, int], int] = {}
    for st in XC_STAGES:
        for iid, per in X.x_chars_table(st).items():
            for pv, ch in per.items():
                out[(iid, pv)] = ch
    return out


def prompt_chars(key) -> int:
    return _chars()[(str(key[0]), int(key[1]))]


def w_request(chars: int) -> float:
    p = XC_W_PRICES
    return (math.ceil(chars * XC_W_TOKENS_PER_CHAR) * p["input"] * p["cache_write"]
            + p["max_tokens"] * p["output"]) * p["batch"] / 1e6


def w_usd(keys) -> float:
    """W(step): the max_tokens worst case of a step, all input as cache writes at 0.50 tokens per character."""
    return round(sum(w_request(prompt_chars(k)) for k in keys), 6)


def priced_usd(n_requests: int) -> float:
    return round(int(n_requests) * P_F, 6)


def tokens_per_char() -> dict[int, float]:
    return {pv: XC_BASIS["input_tokens"][pv] / XC_BASIS["prompt_chars"][pv] for pv in XC_PVS}


def basis_from_run(run: Path) -> dict:
    """The token-column sums of the basis run (tests / check: equal to XC_BASIS). Reads only the token columns."""
    import csv
    with open(Path(run) / "samples.tsv", newline="", encoding="utf-8") as f:
        rows = [{k: r[k] for k in ("pv", "input_tokens", "output_tokens", "prompt_chars")}
                for r in csv.DictReader(f, delimiter="\t")]
    return dict(requests=len(rows), output_tokens=sum(int(r["output_tokens"] or 0) for r in rows),
                input_tokens={pv: sum(int(r["input_tokens"] or 0) for r in rows if int(r["pv"]) == pv) for pv in XC_PVS},
                prompt_chars={pv: sum(int(r["prompt_chars"] or 0) for r in rows if int(r["pv"]) == pv) for pv in XC_PVS})


def out_tok_bound(cfg: dict, in_tok: float) -> float:
    """B: the output tokens at which ops/budget_check.py estimate of one request equals P_F (rounded up to 0.1)."""
    m = cfg["models"][_B.short_name(XC_MODEL)]
    d = cfg["defaults"]
    cw = float(cfg.get("cache_write_multiplier") or 1.0)
    margins = cfg["batch_discount"] * (1 + d["retry_margin"]) * (1 + d["safety_buffer"])
    b = (P_F / margins * 1e6 - in_tok * m["input"] * cw) / m["output"]
    return math.ceil(round(b * 10, 6)) / 10


def plan_row(cfg: dict, keys: list, tranche: str, n_pairs: int) -> dict:
    """One budget-plan row of an XC step (full plan, canary or tranche) with the registered pricing basis."""
    cfgm = X.x_settings_for(XC_MODEL)
    tpc = tokens_per_char()
    n = len(keys)
    tin = sum(prompt_chars(k) * tpc[int(k[1])] for k in keys)
    tmax = max([prompt_chars(k) * tpc[int(k[1])] for k in keys] or [0.0])
    in_tok = round(tin / max(1, n), 1)
    stages = _key_stages(keys, n_pairs)
    return dict(model=_B.short_name(XC_MODEL), n=n, in_tok=in_tok, out_tok=XC_OUT_TOK, batch=True, subrun=XC_SUBRUN,
                items=len({k[0] for k in keys}), pvs=list(XC_PVS), effort=cfgm["effort"], thinking=cfgm["thinking"],
                max_tokens=cfgm["max_tokens"], out_tok_worst=cfgm["max_tokens"],
                thinking_tok=round(max(0.0, XC_OUT_TOK - _B.ANSWER_TOKENS), 1), thinking_tok_worst=cfgm["max_tokens"] - 1,
                max_in_tok=round(tmax, 1), src_in=XC_SRC_IN, src_out=XC_SRC_OUT, out_tok_bound=out_tok_bound(cfg, in_tok),
                out_tok_bound_note=XC_B_NOTE, xc_priced_usd_per_request=P_F, pricing_basis=XC_DD,
                xc_priced_usd=priced_usd(n), xc_w_usd=w_usd(keys), tranche=tranche, stage_counts=stages,
                ids_pin_sha256=XC_IDS_SHA256, template=X.X_VERSION, registered_followup=True)


def _key_stages(keys, n_pairs: int) -> dict[str, int]:
    s = stage_items(n_pairs)
    main_ids = {it["id"] for it in s["main"]}
    m = sum(1 for k in keys if k[0] in main_ids)
    return dict(main=m, ext1000=len(keys) - m)


# ============================================================================= measured cost, stop rule, R
def run_rows(run: Path) -> list[dict]:
    """Non-error rows of the XC run dir: samples.tsv plus fetched rows not in it (first draw = datum), as canary_rows."""
    from . import fetched as F
    by: dict = {}
    for r in F.samples_tsv_rows(run):
        if r.get("pv") and r.get("outcome") and r["outcome"] != "error":
            by[(str(r["id"]), int(r["pv"]))] = r
    for r in F.fetched_rows(run):
        k = (str(r["id"]), int(r["pv"]))
        if r.get("outcome") != "error" and k not in by:
            by[k] = r
    return list(by.values())


def measured_usd(cfg: dict, rows: list[dict]) -> float:
    """The canary_check formula (Section 3): ops/budget.yaml prices, Batches discount, all input as cache writes, no
    margins."""
    from .paid import cost_from_tokens
    per = [(int(r.get("input_tokens") or 0), int(r.get("output_tokens") or 0), int(r.get("input_tokens") or 0), 0)
           for r in rows]
    if not per:
        return 0.0
    c = cost_from_tokens(cfg, XC_MODEL, 0, 0, True, per_request=per)
    return float(c["usd"]) if c else 0.0


def stop_rule(cfg: dict, rows: list[dict]) -> dict:
    """Cumulative measured cost per answered request of all settled XC requests against the constant P_F."""
    usd = measured_usd(cfg, rows)
    n = len(rows)
    per = round(usd / n, 8) if n else None
    return dict(answered=n, cost_usd=round(usd, 6), per_request_usd=per, p_f=P_F,
                stop=per is not None and per > P_F + 1e-12,
                rule="stop if the cumulative measured cost per answered request exceeds P_F = 0.025988 (DD-137)")


def ledger_total(rows: list[dict]) -> float:
    return X.ledger_total_usd(rows)


def xc_ledger_usd(rows: list[dict]) -> float:
    return round(sum(r.get("actual_usd", r.get("estimated_usd", 0.0)) for r in rows if r.get("task") == XC_TASK), 6)


def credit_left(cfg: dict, rows: list[dict], run: Path | None) -> dict:
    """R = 53.21 - (all-workspace ledger total - 175.48376) - measured cost of XC steps settled but not yet in the
    ledger (Section 4)."""
    total = ledger_total(rows)
    meas = measured_usd(cfg, run_rows(run)) if run is not None and Path(run).exists() else 0.0
    unledgered = round(max(0.0, meas - xc_ledger_usd(rows)), 6)
    r = round(XC_CREDIT_USD - (total - XC_SNAPSHOT_USD) - unledgered, 6)
    return dict(credit_usd=XC_CREDIT_USD, snapshot_usd=XC_SNAPSHOT_USD, ledger_total_usd=total,
                xc_measured_usd=round(meas, 6), xc_unledgered_usd=unledgered, R=r, R_minus_margin=round(r - XC_W_MARGIN_USD, 6))


def money_limits(cfg: dict, rows: list[dict], ops_dir: Path | None, submitted_priced_usd: float,
                 unsettled_xc_priced_usd: float, ceiling: dict | None) -> dict:
    """Section 7 (e): the most priced cost the next step may have."""
    others = round(sum(_B.committed_spend(ops_dir, w)["usd"] for w in (cfg.get("workspaces") or {})
                       if w != XC_WORKSPACE), 6) if ops_dir is not None else 0.0
    total = ledger_total(rows)
    ceil = ceiling or dict(ok=False, left_usd=0.0, unsettled_bound_usd=0.0)
    parts = dict(
        stage_left_usd=round(XC_STAGE_LIMIT_USD - submitted_priced_usd, 6),
        credit_left_usd=round(XC_CREDIT_USD - (total - XC_SNAPSHOT_USD) - unsettled_xc_priced_usd - others, 6),
        dd127_left_usd=round(float(ceil.get("left_usd") or 0.0) if ceil.get("ok") else 0.0, 6),
        console_left_usd=round(XC_CONSOLE_USD - _B.spent(rows, XC_WORKSPACE)
                               - float(ceil.get("unsettled_bound_usd") or 0.0) - unsettled_xc_priced_usd, 6))
    return dict(parts, other_workspaces_committed_usd=others, limit_usd=round(max(0.0, min(parts.values())), 6))


def size_step(M: list, E: list, r_minus_margin: float, limit_usd: float) -> tuple[int, list, int]:
    """The largest tranche size s (>= 0) whose W fits R - 2 and whose priced cost fits the limit; (s, keys, a)."""
    best = (0, [], 0)
    for s in range(1, len(M) + len(E) + 1):
        keys, a = tranche_keys(s, M, E)
        if w_usd(keys) > r_minus_margin + 1e-9 or priced_usd(s) > limit_usd + 1e-9:
            break
        best = (s, keys, a)
    return best


def initial_size(limit_usd: float) -> int:
    """Sizes only shrink before the canary: the largest n <= 288 whose priced cost 6n x P_F fits; 0 below 110."""
    for n in range(K_FULL, K_MIN - 1, -1):
        if priced_usd(2 * len(XC_PVS) * n) <= limit_usd + 1e-9:
            return n
    return 0


def expected_schedule(n: int = K_FULL, mean_cost: float = M_F) -> list[dict]:
    """Section 4's expected schedule: R after the canary settles at `mean_cost` per request, falling by s x mean_cost per
    tranche (real sizes come from the ledger at each approval)."""
    can = canary(n)
    r = XC_CREDIT_USD - len(can) * mean_cost
    M, E = remainder_lists(n)
    out = []
    while M or E:
        s, keys, a = size_step(M, E, r - XC_W_MARGIN_USD, float("inf"))
        if s == 0:
            break
        out.append(dict(tranche=len(out) + 1, R_minus_margin=round(r - XC_W_MARGIN_USD, 2), size=s, main=a,
                        ext1000=s - a, W=round(w_usd(keys), 2)))
        M, E = M[a:], E[s - a:]
        r -= s * mean_cost
    return out


# ============================================================================= checks (a)-(g)
def date_problem(today: str, submitted: bool) -> str | None:
    """(a): NZ date <= 2026-12-14 for the canary and every tranche."""
    if today > XC_LAST_DAY:
        st = PARTIAL_TIME if submitted else NOT_RUN_TIME
        return f"{st}: {XC_NAME} may be submitted until {XC_LAST_DAY} NZ (DD-137); today is {today}"
    return None


def x_manifests(roots: list[Path]) -> list[Path]:
    out = []
    for r in roots:
        out += sorted(Path(r).glob("*/*/run/run_manifest.json"))
    return out


def template_problem(roots: list[Path]) -> str | None:
    """(c): the current cls-x1 template sha, decode rule, scorer sha and Fable X settings equal the pinned values and
    those recorded by every Fable X run manifest under the X roots."""
    cur = dict(template=X.x_template_sha256(), rule=X.X_DECODE_RULE, scorer=X.x_scorer_sha256(),
               settings={k: X.x_settings_for(XC_MODEL).get(k) for k in ("effort", "temperature", "max_tokens",
                                                                          "thinking")})
    if cur["template"] != XC_TEMPLATE_SHA256 or cur["scorer"] != XC_SCORER_SHA256:
        return "cls-x1 template or x1 scorer hash differs from the X runs' (DD-137 check (c)): refused"
    want = {k: v for k, v in XC_SETTINGS.items() if k != "batch"}
    if cur["settings"] != want:
        return f"Fable X settings {cur['settings']} differ from the X runs' {want}: refused"
    seen = 0
    for man in x_manifests(roots):
        m = json.loads(man.read_text(encoding="utf-8"))
        if (m.get("model") or {}).get("requested_id") != XC_MODEL:
            continue
        seen += 1
        pr, sc, se = m.get("prompt") or {}, m.get("scorer") or {}, m.get("settings") or {}
        got = dict(template=pr.get("sha256"), rule=pr.get("decode_rule"), scorer=sc.get("sha256"),
                   settings={k: se.get(k) for k in ("effort", "temperature", "max_tokens", "thinking", "batch")})
        if got != dict(template=XC_TEMPLATE_SHA256, rule=X.X_DECODE_RULE, scorer=XC_SCORER_SHA256, settings=XC_SETTINGS):
            return f"{_B.rel(man)} records {got}, not the XC template / rule / scorer / settings: refused"
    if not seen:
        return "no Fable X run manifest found to compare the template, rule, scorer and settings with: refused"
    return None


def discovery_problem(x_roots: list[Path], xc_run: Path | None) -> list[str]:
    """(d): every X discovery batch settled or recorded final, and nothing X or XC open (no unfinished batch id)."""
    from .paid import unfinished_batches
    probs = []
    for name in X.X_BATCHES:
        st = X.x_state(name, x_roots)
        if not X.resolved(st):
            probs.append(f"X discovery batch {name} is not settled or recorded final (state {st['state']})")
        d = st.get("data") or {}
        for s in d.get("subruns") or []:
            if s.get("out") and unfinished_batches(_B.absp(s["out"])):
                probs.append(f"X batch {name} has an unfinished batch id")
    if xc_run is not None and Path(xc_run).exists() and unfinished_batches(xc_run):
        probs.append(f"{XC_NAME} has an unfinished batch id (fetch it with scripts/batch_fetch.py first)")
    return probs


def in_flight_problem(ops_dir: Path | None, ceiling: dict | None, cfg: dict | None = None) -> list[str]:
    """(f) and "nothing else of any workspace approved or in flight": the X3 rule x3_non_oracle_in_flight extended to
    this batch, plus any unsettled oracle approval of another task under the DD-127 ceiling, plus (XC-BUILD-CHECK C5)
    any approved and unused or in-flight approval of a non-oracle workspace in <ops>/budget_approvals/."""
    probs = list(X.x3_non_oracle_in_flight(ops_dir))
    if ops_dir is not None:
        for w in ((cfg or {}).get("workspaces") or {}):
            if w == XC_WORKSPACE:
                continue
            com = _B.committed_spend(ops_dir, w)
            if com["usd"] > 0:
                probs.append(f"workspace {w} has approved, unrecorded spend US${com['usd']:.6f} "
                             f"({', '.join(sorted({r['approval'] for r in com['rows']}))})")
    for r in (ceiling or {}).get("unsettled") or []:
        if r.get("task") != XC_TASK and float(r.get("counted_usd") or 0.0) > 0:
            probs.append(f"unsettled oracle approval {r.get('approval')} (task {r.get('task')}, {r.get('state')})")
    return probs


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def registration_commit() -> str | None:
    """The registration commit: the last commit that changed an XC module, the used-pair list or the analysis script."""
    r = _git("log", "-1", "--format=%H", "--", *XC_PATHS)
    return r.stdout.strip() or None


REMOTE_MAIN = "github/main"


def registration_problem() -> str | None:
    """(g): the registration commit is an ancestor of main and of the pushed github/main ref, HEAD is on main, and the
    code an XC step runs (oracle_cls/, scripts/, Makefile) has no uncommitted change."""
    c = registration_commit()
    if not c:
        return "no commit contains the XC modules (not registered)"
    for ref in ("main", REMOTE_MAIN):
        if _git("merge-base", "--is-ancestor", c, ref).returncode != 0:
            return f"the registration commit {c[:12]} is not an ancestor of {ref} (register and push first)"
    if _git("merge-base", "--is-ancestor", "HEAD", "main").returncode != 0:
        return "this checkout's HEAD is not on main (XC steps run main's code only)"
    dirty = [ln for ln in _git("status", "--porcelain", "--", *X.BUILD_CLEAN_PATHS).stdout.splitlines() if ln.strip()]
    if dirty:
        return "uncommitted changes in the code an XC step runs: " + " ".join(sorted({ln[3:] for ln in dirty}))
    return None


def head_commit() -> str | None:
    r = _git("rev-parse", "HEAD")
    return (r.stdout.strip() or None) if r.returncode == 0 else None


CODE_PATHS = ("oracle_cls", "scripts", "Makefile")


def code_change_problem(rec: dict) -> str | None:
    """XC-BUILD-CHECK C6: a submitted sample runs every later step on the code of its first submission: the XC
    registration commit is still the record's, and oracle_cls/, scripts/ and Makefile have no change between the HEAD
    pinned at the first submission (`code_head`) and HEAD."""
    reg, cur = rec.get("registration_commit"), registration_commit()
    if not reg or cur != reg:
        return f"the XC registration commit is now {cur}, not the record's {reg}"
    head = rec.get("code_head")
    if not head:
        return "the record has no code_head pinned at its first submission"
    if _git("diff", "--quiet", head, "HEAD", "--", *CODE_PATHS).returncode != 0:
        return f"the code ({', '.join(CODE_PATHS)}) changed between {head[:12]} (first submission) and HEAD"
    return None


def today_nz() -> str:
    from zoneinfo import ZoneInfo
    return str(dt.datetime.now(ZoneInfo("Pacific/Auckland")).date())


def xc_roots(root: Path = ROOT) -> list[Path]:
    return sorted(Path(p) for p in Path(root).glob(f"runs/*/{XC_DIR}"))


def xc_result(roots: list[Path]) -> tuple[Path | None, dict]:
    hits = []
    for r in roots:
        p = Path(r) / XC_NAME / "batch_result.json"
        if p.exists():
            hits.append(p)
    for p in sorted(hits, reverse=True):
        try:
            return p, json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
    return None, {}


# ============================================================================= the facade paid_batch.run_subrun uses
class XCFacade:
    """Stands in for oracle_cls.batches inside scripts/paid_batch.py's run_subrun / verify_subrun: the XC item list for
    xconf-fable, every other name the registered function."""

    def __init__(self, n: int):
        self.n = n

    def __getattr__(self, k):
        return getattr(_B, k)

    def request_items(self, b, sub, k):
        if b.name == XC_NAME:
            return items(self.n)
        return _B.request_items(b, sub, k)
