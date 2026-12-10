"""Layer 2 on gpt-4o-mini-2024-07-18 (DD-045 memo, DD-045-REV review, owner note 2026-11-17 ~22:35).

No network access in this module: it builds requests, plans waves, prices them, checks the provider's answers and
writes the fixed report lines. The provider client lives in oracle_cls/layer2_client.py and is used only by
scripts/layer2_run.py.

Owner note 2026-11-17 ~22:35 (governs where it differs from the memo and the review):
  1 cap US$45 for this run; the FULL paper design is ONE plan, the core first, then the tail (WC+WA at PV3); the tail
    runs whenever the budget gate, fed with measured spend, passes; if the gate would refuse any wave the runner STOPS
    and reports for the owner before any cell is dropped (there is no drop path in code)
  2 output cap 32 (a recorded deviation from the provider default); every report gives the share of responses that end
    at the cap and says so in its first lines above 1%; the cap is never changed after outputs are seen
  3 every report states that the records are the repository's seeded sample, not the paper's own (SAMPLE_SENTENCE),
    and that the snapshot is the paper's version by inference (INFERENCE_SENTENCE)
  4 batches planned for the lowest usage tier (Build queue limit), ordered: primary comparison, then the cells of the
    agreement criterion, then the rest; whatever is complete by LAST_SUBMISSION is reported as it stands
  5 the billing questions that could not be verified stay listed (UNVERIFIED); the budget gate is the control
  6 nothing is submitted before NOT_BEFORE and before the owner has prepaid and written the key

Owner note 2026-11-18 ~05:00 (DD-050; amends point 6 for this run only): the floor of 2026-11-20 exists for the Claude
credits and has no bearing on this run. The run has a gate of its own: when the OWNER has written the key
`layer2_gate_20261118` into ops/budget.yaml (GATE_KEY; no default), the first day is that key's not_before; without
the key it stays NOT_BEFORE. `floor_problem` is the runner's own reading of the key (second lock); the budget gate
reads it independently (ops/budget_check.py layer2_gate_reasons).
"""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import hashlib
import json
import math
import re
from collections import defaultdict
from pathlib import Path

from .prompt import V1_VERSION, render_v1

# ----------------------------------------------------------------------------------------------- fixed settings
MODEL_ID = "gpt-4o-mini-2024-07-18"          # sent as is; the alias is never sent (memo §3.3)
ALIAS = "gpt-4o-mini"
SETTINGS_KEY = "openai/" + MODEL_ID           # oracle_cls/settings.py entry
ENDPOINT = "/v1/chat/completions"
BASE_URL = "https://api.openai.com/v1"        # set explicitly; a redirected base URL is refused (memo §7.1 item 4)
COMPLETION_WINDOW = "24h"
BODY_FIELDS = ("model", "messages", "temperature", "max_completion_tokens")
TEMPERATURE = 0.1                             # paper §3.5
OUTPUT_CAP = 32                               # S4 / D21; never changed after outputs are seen (owner point 2)
TASK = "LAYER2-RUN"
WORKSPACE = "layer2"
CAP_USD = 45.0                                # owner point 1 (was US$35 in the memo and the review)
NOT_BEFORE = dt.date(2026, 11, 20)            # owner point 6: the first day while budget.yaml has no GATE_KEY
GATE_KEY = "layer2_gate_20261118"             # DD-050: the key only the owner writes into ops/budget.yaml
GATE_FIELDS = ("task", "workspace", "model", "not_before", "owner_confirmed")
GATE_CONFIRMATIONS = ("prepaid_usd_45", "auto_recharge_off", "price_row_checked")
APPROVALS_DIR = "budget_approvals_layer2"     # DD-050: where ops/budget_check.py writes this task's approvals
LAST_SUBMISSION = dt.date(2026, 12, 4)        # memo §9: last submission day (NZ)
# public Batch prices read 2026-11-17 08:19 UTC (review §1.1): reports and the cost table only; the gate prices from
# ops/budget.yaml (standard price x batch_discount 0.5 = these figures)
PUBLIC_BATCH_PRICE = {"input": 0.075, "output": 0.30}
MARGINS = (0.10, 0.15)                        # ops/budget.yaml defaults retry_margin, safety_buffer
FRAMING_ALLOWANCE = 10                        # input tokens per request before wave 0 measures the real value
EXPECTED_OUTPUT = 5                           # docs/budget.md §2 (assumption; reported beside the bound, never gated)
WAVE_FRACTION = 0.9
DEFAULT_QUEUE_LIMIT = 20_000_000              # Build tier, model page 2026-11-17 (owner point 4: lowest tier)
RESUBMIT_CODE = "token_limit_exceeded"         # owner note 2026-11-18 11:56 item 3a: the only code re-submitted
RESUBMIT_MAX = 3                               # automatic re-submissions per origin wave
RESUBMIT_WAITS_S = (1800, 3600, 7200)          # wait before re-submission 1, 2, 3
MOCK_RESUBMIT_WAITS_S = (0, 0, 0)              # mock runs; tests patch it
MAX_FILE_REQUESTS = 50_000
MAX_FILE_BYTES = 150 * 1024 * 1024            # the provider allows 200 MB; JSON escaping of Java inflates bytes
CANARY_PER_RQ1_CELL = 2                       # first 2 per repository x scenario (rank order)
CANARY_PER_RQ2_VARIANT = 10
PVS = (1, 2, 3)
RQ1 = ("CC+CA", "WC+CA", "CC+WA", "WC+WA")
RQ2 = ("RQ2-original", "RQ2-names", "RQ2-names+vars")
# canary checks (memo §5.4, review §6 item 2)
MAX_ERROR_SHARE = 0.02                        # C2 (oracle_cls.paid.MAX_RUN_ERROR_SHARE)
C3_PV_MAX = 0.05                              # C3 per PV
C3_CELL_STOP = 3                              # C3 per scenario x PV cell: 3 or more truncated stops (H2(c), review R4)
C4_RANGE = (0.85, 1.15)
TRUNCATION_FLAG_SHARE = 0.01                  # owner point 2: above this, the report says so in its first lines

LABEL = "layer 2 (snapshot by inference)"
INFERENCE_SENTENCE = ("The paper names no snapshot for GPT-4o-mini. `gpt-4o-mini-2024-07-18` is the only snapshot "
                      "OpenAI's public model list shows, so this run treats it as the version the paper used. That is "
                      "our inference from the public model list, not a statement by the authors.")
SAMPLE_SENTENCE = ("The records are the repository's seeded sample under the paper's filter and cap (seed "
                   "p4-2026-11-13, at most 1,000 records per repository and scenario; docs/deviations.md D3), not "
                   "the paper's own records, which are unpublished.")
UNVERIFIED = (
    "whether a batch refused for the queue limit, or a failed or cancelled batch, is charged (the Batch guide states a "
    "charge for completed requests only); the runner settles at zero a failed batch whose provider record shows no "
    "output file, no error file and 0 requests in total, 0 completed and 0 failed (owner note 2026-11-18 11:56 item 2; "
    "total 0 added by the owner's reply of 12:06) and holds every other failed or cancelled batch at its bound in the "
    "ledger",
    "whether the prepaid balance stops a batch already in progress exactly at zero; the budget gate, not the balance, "
    "keeps the run under the cap",
)
# memo §6.7 (DD-045): the method differences every report states (LAYER2-GATE-FIX, owner 2026-11-19 item 5)
METHOD_DIFFERENCES = (
    "records: the repository's seeded sample under the paper's filter and cap, not the paper's unpublished records (D3)",
    "rendering: template cls-v1, our separators, slot names not printed, no system message (D1; memo S1)",
    "decoding: decoder d2 with its blind human audit table, not the paper's unpublished manual decoding (D4a)",
    "endpoint: the Batch API; that batch and synchronous serving give the same distribution is not verified (memo S3)",
    "output cap: max_completion_tokens 32; a longer answer is the outcome truncated, never decoded (memo S4; D21)",
    "seed: none sent (memo S6)",
    "run date: the batch dates above, against a paper run of unknown date",
    "serving stack: the serving configuration of a deprecated snapshot cannot be verified or locked",
)
# review R7: layer-2 statement words carry the qualifier (oracle_cls.stats.LAYER2_WORDS keys)
STATEMENT_WORDS = {
    "positive": "replicated (direction; snapshot by inference)",
    "negative": "contradicted (direction reversed; snapshot by inference)",
    "small": "not replicated (effect absent or below 3 points: CI within (-3, +3) points; snapshot by inference)",
    "inconclusive": "inconclusive (neither the direction nor its absence shown; snapshot by inference)",
    "missing": "inconclusive (missing-output sensitive; snapshot by inference)",
}
# priority order (memo §4.5; owner point 4): primary comparison, then the agreement cells, then the rest; the tail last
STEPS = (
    ("canary", "wave 0: first 2 per repository x scenario and first 10 per RQ2 variant, PV1-PV3", None, PVS),
    ("primary-pv12", "CC+CA and WC+CA at PV1, PV2 (primary comparison)", ("CC+CA", "WC+CA"), (1, 2)),
    ("primary-pv3", "CC+CA and WC+CA at PV3 (primary comparison)", ("CC+CA", "WC+CA"), (3,)),
    ("agreement-ccwa", "CC+WA at PV1-PV3 (agreement criterion)", ("CC+WA",), PVS),
    ("rq2", "RQ2: three GitBug-Java variants at PV1-PV3", RQ2, PVS),
    ("wcwa-pv12", "WC+WA at PV1, PV2", ("WC+WA",), (1, 2)),
    ("tail", "tail: WC+WA at PV3 (runs whenever the budget gate on measured spend passes)", ("WC+WA",), (3,)),
)
STEP_NAMES = tuple(s[0] for s in STEPS)
CORE_STEPS = STEP_NAMES[:-1]
TAIL_STEP = "tail"
CUSTOM_ID = re.compile(r"l2-(\d{8})-pv([123])(-r2)?")  # -r2: the one re-send of an errored request


def custom_id(idx: int, pv: int, resend: bool = False) -> str:
    return f"l2-{idx:08d}-pv{pv}" + ("-r2" if resend else "")


def base_id(cid: str) -> str:
    """The request a custom_id stands for (a re-send carries -r2)."""
    return cid[:-3] if cid.endswith("-r2") else cid


def parse_custom_id(cid: str) -> tuple[int, int]:
    m = CUSTOM_ID.fullmatch(cid or "")
    if not m:
        raise ValueError(f"not a layer-2 custom_id: {cid!r}")
    return int(m.group(1)), int(m.group(2))


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ----------------------------------------------------------------------------------------------- request set
def load_manifest(path: str | Path) -> list[dict]:
    """Sample manifest rows (runs/2026-11-13/sample/sample_manifest.tsv.gz) with their row number `idx`, the number in
    every custom_id (manifest ids contain '|' and '+', which custom_id does not allow)."""
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rt", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for i, r in enumerate(rows):
        r["idx"] = i
    return rows


def canary_ids(rows: list[dict]) -> set[str]:
    """Wave 0 items: the first CANARY_PER_RQ1_CELL in rank order of every repository x RQ1 scenario and the first
    CANARY_PER_RQ2_VARIANT of each RQ2 variant (192 + 30 items for the real sample)."""
    by = defaultdict(list)
    for r in rows:
        by[(r["repo"], r["scenario"])].append(r)
    out: set[str] = set()
    for (_repo, scen), rs in by.items():
        k = CANARY_PER_RQ1_CELL if scen in RQ1 else CANARY_PER_RQ2_VARIANT if scen in RQ2 else 0
        out |= {r["id"] for r in sorted(rs, key=lambda r: r["rank"])[:k]}
    return out


def step_of(scenario: str, pv: int, canary: bool) -> str:
    if canary:
        return "canary"
    for name, _t, scens, pvs in STEPS[1:]:
        if scenario in scens and pv in pvs:
            return name
    raise ValueError(f"no step for {scenario} PV{pv}")


def ordered_requests(rows: list[dict]) -> list[dict]:
    """Every request of the full design in the priority order. Within a step, requests go by rank position
    round-robin over repositories (then scenario, PV), so any prefix of a step holds the first k records of every
    repository: a balanced, nested, seeded sub-sample (memo §4.5)."""
    can = canary_ids(rows)
    pos = {}
    by = defaultdict(list)
    for r in rows:
        by[(r["repo"], r["scenario"])].append(r)
    for rs in by.values():
        for k, r in enumerate(sorted(rs, key=lambda r: r["rank"])):
            pos[r["id"]] = k
    reqs = []
    for r in rows:
        for pv in PVS:
            st = step_of(r["scenario"], pv, r["id"] in can)
            reqs.append(dict(custom_id=custom_id(r["idx"], pv), idx=r["idx"], id=r["id"], repo=r["repo"],
                             scenario=r["scenario"], pv=pv, step=st, pos=pos[r["id"]],
                             chars=int(r[f"chars_pv{pv}"]) if r.get(f"chars_pv{pv}") else None))
    order = {s: i for i, s in enumerate(STEP_NAMES)}
    reqs.sort(key=lambda q: (order[q["step"]], q["pos"], q["repo"], q["scenario"], q["pv"]))
    return reqs


def body(text: str) -> dict:
    """The request body: exactly the four fields (memo §3.2; S1 no system message; S5-S7 nothing else sent)."""
    return {"model": MODEL_ID, "messages": [{"role": "user", "content": text}], "temperature": TEMPERATURE,
            "max_completion_tokens": OUTPUT_CAP}


def check_body(b: dict) -> list[str]:
    """Why a body may not be sent (empty = fine): only the four fields, the dated id (the alias and every other id are
    refused), one user message, temperature 0.1, the 32-token cap."""
    probs = []
    extra = sorted(set(b) - set(BODY_FIELDS))
    if extra:
        probs.append(f"fields not allowed: {extra}")
    missing = [f for f in BODY_FIELDS if f not in b]
    if missing:
        probs.append(f"fields missing: {missing}")
    if b.get("model") != MODEL_ID:
        probs.append(f"model {b.get('model')!r} is not {MODEL_ID!r}" + (" (alias refused)" if b.get("model") == ALIAS
                                                                          else ""))
    msgs = b.get("messages")
    if not (isinstance(msgs, list) and len(msgs) == 1 and isinstance(msgs[0], dict)
            and set(msgs[0]) == {"role", "content"} and msgs[0]["role"] == "user"
            and isinstance(msgs[0]["content"], str) and msgs[0]["content"]):
        probs.append("messages must be exactly one non-empty user message")
    if b.get("temperature") != TEMPERATURE:
        probs.append(f"temperature {b.get('temperature')!r} is not {TEMPERATURE}")
    if b.get("max_completion_tokens") != OUTPUT_CAP:
        probs.append(f"max_completion_tokens {b.get('max_completion_tokens')!r} is not {OUTPUT_CAP}")
    return probs


def request_line(cid: str, text: str) -> str:
    if not CUSTOM_ID.fullmatch(cid):
        raise ValueError(f"custom_id {cid!r} is not ASCII-safe l2-<8 digits>-pv<1-3>")
    b = body(text)
    probs = check_body(b)
    if probs:
        raise ValueError("; ".join(probs))
    return json.dumps({"custom_id": cid, "method": "POST", "url": ENDPOINT, "body": b}, ensure_ascii=False)


def check_input_file(lines: list[str]) -> list[str]:
    """Checks on one input file before upload: line count and size limits, unique custom_ids, one model, every body
    allowed."""
    probs = []
    if len(lines) > MAX_FILE_REQUESTS:
        probs.append(f"{len(lines)} requests > {MAX_FILE_REQUESTS}")
    size = sum(len(x.encode("utf-8")) + 1 for x in lines)
    if size > MAX_FILE_BYTES:
        probs.append(f"{size} bytes > {MAX_FILE_BYTES}")
    seen, models = set(), set()
    for x in lines:
        d = json.loads(x)
        if d.get("custom_id") in seen:
            probs.append(f"duplicate custom_id {d.get('custom_id')}")
        seen.add(d.get("custom_id"))
        if d.get("method") != "POST" or d.get("url") != ENDPOINT:
            probs.append(f"{d.get('custom_id')}: method/url not POST {ENDPOINT}")
        models.add(d.get("body", {}).get("model"))
        p = check_body(d.get("body", {}))
        if p:
            probs.append(f"{d.get('custom_id')}: " + "; ".join(p))
    if len(models) > 1:
        probs.append(f"more than one model in a file: {sorted(map(str, models))}")
    return probs


def cut_files(sizes: list[int], max_requests: int = MAX_FILE_REQUESTS, max_bytes: int = MAX_FILE_BYTES) -> list[range]:
    """Split a wave's request lines (their byte sizes, newline included) into files of at most max_requests lines and
    max_bytes bytes, in order."""
    out, start, n, b = [], 0, 0, 0
    for i, s in enumerate(sizes):
        if n and (n + 1 > max_requests or b + s > max_bytes):
            out.append(range(start, i))
            start, n, b = i, 0, 0
        n += 1
        b += s
    if n:
        out.append(range(start, len(sizes)))
    return out


# ----------------------------------------------------------------------------------------------- waves
def plan_waves(reqs: list[dict], tokens: dict[str, int], queue_limit: int = DEFAULT_QUEUE_LIMIT,
               framing: float = FRAMING_ALLOWANCE) -> list[dict]:
    """Waves in priority order. Wave 0 is the canary alone; then core requests are packed in order (steps may share a
    wave) so that each wave's planned input tokens (content + framing) are at most WAVE_FRACTION x queue_limit; the
    tail is never mixed with the core (core first, then the tail: owner point 1). A request larger than a whole wave
    goes alone in its wave."""
    cap = WAVE_FRACTION * queue_limit
    waves: list[dict] = []

    def new(kind):
        waves.append(dict(wave=len(waves), kind=kind, custom_ids=[], steps=[], planned_input=0.0))
        return waves[-1]

    cur = None
    for q in reqs:
        kind = "canary" if q["step"] == "canary" else "tail" if q["step"] == TAIL_STEP else "core"
        t = tokens[q["custom_id"]] + framing
        if cur is None or cur["kind"] != kind or (cur["custom_ids"] and cur["planned_input"] + t > cap):
            cur = new(kind)
        cur["custom_ids"].append(q["custom_id"])
        cur["planned_input"] += t
        if q["step"] not in cur["steps"]:
            cur["steps"].append(q["step"])
    for w in waves:
        w["n"] = len(w["custom_ids"])
        w["planned_input"] = round(w["planned_input"], 1)
    return waves


# ----------------------------------------------------------------------------------------------- money
def usd(n: int, input_tokens: float, out_per_request: float, prices: dict = PUBLIC_BATCH_PRICE,
        margins: bool = False) -> float:
    """Cost at Batch prices (USD per 1M tokens); with margins the ops/budget_check.py formula (x 1.10 x 1.15)."""
    v = (input_tokens * prices["input"] + n * out_per_request * prices["output"]) / 1e6
    if margins:
        v *= (1 + MARGINS[0]) * (1 + MARGINS[1])
    return v


def cost_row(n: int, input_tokens: float) -> dict:
    """Expected (5 out), with margins, strict bound (32 out, margins), real money at the cap without margins."""
    return dict(requests=n, input_mtok=round(input_tokens / 1e6, 3),
                expected=round(usd(n, input_tokens, EXPECTED_OUTPUT), 2),
                margins=round(usd(n, input_tokens, EXPECTED_OUTPUT, margins=True), 2),
                strict_bound=round(usd(n, input_tokens, OUTPUT_CAP, margins=True), 2),
                real_at_cap=round(usd(n, input_tokens, OUTPUT_CAP), 2))


COST_GROUPS = (
    ("Full paper design (one plan)", lambda q: True),
    ("Core: all but WC+WA PV3", lambda q: q["step"] != TAIL_STEP),
    ("Tail: WC+WA PV3", lambda q: q["step"] == TAIL_STEP),
    ("CC+CA + WC+CA (primary)", lambda q: q["scenario"] in ("CC+CA", "WC+CA")),
    ("CC+WA (agreement criterion)", lambda q: q["scenario"] == "CC+WA"),
    ("RQ2", lambda q: q["scenario"] in RQ2),
    ("WC+WA PV1, PV2", lambda q: q["scenario"] == "WC+WA" and q["pv"] in (1, 2)),
)


def cost_table(reqs: list[dict], tokens: dict[str, float], framing: float = FRAMING_ALLOWANCE,
               cap: float = CAP_USD) -> list[dict]:
    """The plan's cost table (review §1.3 columns) for the given per-request input tokens (framing added)."""
    out = []
    for name, sel in COST_GROUPS:
        qs = [q for q in reqs if sel(q)]
        tin = sum(tokens[q["custom_id"]] + framing for q in qs)
        r = cost_row(len(qs), tin)
        r["design"] = name
        r["under_cap"] = {k: r[k] <= cap for k in ("expected", "margins", "strict_bound")}
        out.append(r)
    return out


def cost_table_md(table: list[dict], cap: float = CAP_USD) -> str:
    L = [f"| Design | Requests | Input (M tok) | Expected (5 out) | + margins | Strict bound (32 out, margins) | "
         f"Real money at the cap, no margins | Under US${cap:.0f} (expected / margins / strict) |",
         "|---|---:|---:|---:|---:|---:|---:|---|"]
    yn = lambda b: "yes" if b else "NO"  # noqa: E731
    for r in table:
        u = r["under_cap"]
        L.append(f"| {r['design']} | {r['requests']:,} | {r['input_mtok']:.3f} | {r['expected']:.2f} | "
                 f"{r['margins']:.2f} | {r['strict_bound']:.2f} | {r['real_at_cap']:.2f} | "
                 f"{yn(u['expected'])} / {yn(u['margins'])} / {yn(u['strict_bound'])} |")
    return "\n".join(L)


def quantile(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def output_bound(completion_tokens: list[int]) -> int:
    """Billed output per request for planning after measurement: min(32, max(1.5 x p95, max)) (READY-ORACLE-REV2
    finding 2a; memo §5.3), rounded up; 32 before any measurement."""
    if not completion_tokens:
        return OUTPUT_CAP
    return int(min(OUTPUT_CAP, math.ceil(max(1.5 * quantile(completion_tokens, 0.95), max(completion_tokens)))))


def floor_problem(cfg: dict, today: dt.date) -> str | None:
    """Why the runner sends nothing today (None = the day is open), from the budget configuration alone (DD-050).

    Without GATE_KEY: nothing before NOT_BEFORE (2026-11-20), as before. With it: the key must be complete and name
    exactly this run, the owner's three confirmations must be true, and today must have reached its not_before; a key
    that is present but wrong refuses on every day, 2026-11-20 and later included, until the owner corrects or removes
    it. The runner never sets, defaults or repairs the key."""
    g = (cfg or {}).get(GATE_KEY)
    if g is None:
        if today < NOT_BEFORE:
            return (f"nothing is submitted before {NOT_BEFORE} (owner point 6) unless the owner has written "
                    f"`{GATE_KEY}` into ops/budget.yaml (owner note 2026-11-18 ~05:00); today {today} NZ")
        return None
    pre = f"`{GATE_KEY}` in ops/budget.yaml"
    if not isinstance(g, dict) or sorted(map(str, g)) != sorted(GATE_FIELDS):
        return f"{pre} must have exactly the fields {list(GATE_FIELDS)}; nothing is submitted"
    for k, want in (("task", TASK), ("workspace", WORKSPACE), ("model", MODEL_ID)):
        if g[k] != want:
            return f"{pre}: {k} must be {want!r}; nothing is submitted"
    conf = g["owner_confirmed"]
    if not isinstance(conf, dict) or sorted(map(str, conf)) != sorted(GATE_CONFIRMATIONS) \
            or any(conf[k] is not True for k in GATE_CONFIRMATIONS):
        return (f"{pre}: owner_confirmed must set exactly {list(GATE_CONFIRMATIONS)} to true (owner step); nothing is "
                "submitted")
    try:
        floor = dt.date.fromisoformat(str(g["not_before"]))
    except ValueError:
        return f"{pre}: not_before must be a date (YYYY-MM-DD); nothing is submitted"
    if today < floor:
        return f"nothing is submitted before {floor} ({pre}, not_before); today {today} NZ"
    return None


def gate_plan(wave: dict, reqs_by_id: dict[str, dict], tokens: dict[str, int], framing: float, out_bound: int,
              run_id: str, input_sha256: list[str], task_cap_usd: float) -> dict:
    """Plan for `ops/budget_check.py check` (review R3): one item per PV of the wave, in_tok = mean planned input per
    request including framing, out_tok = the BOUND output per request (32 for wave 0, the measured bound after), bound
    to this run, wave and input files."""
    by_pv = defaultdict(list)
    for c in wave["custom_ids"]:
        by_pv[reqs_by_id[base_id(c)]["pv"]].append(c)
    items = []
    for pv in sorted(by_pv):
        cs = by_pv[pv]
        tin = sum(tokens[base_id(c)] + framing for c in cs) / len(cs)
        items.append(dict(model=MODEL_ID, n=len(cs), in_tok=round(tin, 1), out_tok=int(out_bound), batch=True,
                          pvs=[pv], run_id=run_id, wave=wave["wave"], subrun=f"wave-{wave['wave']}-pv{pv}",
                          items_sha256=sha256_bytes("\n".join(input_sha256).encode()),
                          input_sha256=list(input_sha256), max_tokens=OUTPUT_CAP,
                          expected_out_tok=EXPECTED_OUTPUT))
    return dict(task=TASK, workspace=WORKSPACE, task_cap_usd=round(task_cap_usd, 6), items=items)


def own_gate_check(plan: dict, out_bound: int) -> list[str]:
    """The runner's own check of a gate plan before budget_check sees it (review §6 item 1): the bound output, never
    the expected one; this model, task, workspace and cap only."""
    probs = []
    if plan.get("task") != TASK or plan.get("workspace") != WORKSPACE:
        probs.append(f"plan is for {plan.get('task')}/{plan.get('workspace')}, not {TASK}/{WORKSPACE}")
    if not isinstance(plan.get("task_cap_usd"), (int, float)) or plan["task_cap_usd"] > CAP_USD + 1e-9:
        probs.append(f"task_cap_usd {plan.get('task_cap_usd')!r} is not a number <= {CAP_USD}")
    if not plan.get("items"):
        probs.append("plan has no items")
    for it in plan.get("items", []):
        if it.get("model") != MODEL_ID:
            probs.append(f"item model {it.get('model')!r} is not {MODEL_ID}")
        if int(it.get("out_tok", 0)) < int(out_bound):
            probs.append(f"item out_tok {it.get('out_tok')} is below the bound {out_bound} (the gate prices the bound)")
        if int(it.get("max_tokens", 0)) != OUTPUT_CAP:
            probs.append(f"item max_tokens {it.get('max_tokens')} is not {OUTPUT_CAP}")
        if not it.get("run_id") or not it.get("input_sha256"):
            probs.append("item is not bound to a run and its input files")
    return probs


# ----------------------------------------------------------------------------------------------- provider answers
def served_ok(served: str | None) -> bool:
    """C1 / memo §3.3: every response's `model` must EQUAL the dated id (no alias, no suffix rule: OpenAI's date form
    is matched by equality only; oracle_cls.paid.served_model_ok is not used here)."""
    return served == MODEL_ID


def parse_output_line(line: str) -> dict:
    """One line of a provider output file -> one result row (raw fields kept; no decoding here)."""
    d = json.loads(line)
    resp = d.get("response") or {}
    b = resp.get("body") or {}
    ch = (b.get("choices") or [{}])[0] if isinstance(b.get("choices"), list) else {}
    msg = ch.get("message") or {}
    usage = b.get("usage") or {}
    det = usage.get("completion_tokens_details") or {}
    err = d.get("error")
    status = resp.get("status_code")
    return dict(custom_id=d.get("custom_id"), status_code=status, error=json.dumps(err) if err else None,
                model=b.get("model"), system_fingerprint=b.get("system_fingerprint"),
                finish_reason=ch.get("finish_reason"), content=msg.get("content"), refusal=msg.get("refusal"),
                prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"),
                reasoning_tokens=det.get("reasoning_tokens"), batch_request_id=d.get("id"))


def parse_error_line(line: str) -> dict:
    d = json.loads(line)
    err = d.get("error") or ((d.get("response") or {}).get("body") or {}).get("error")
    return dict(custom_id=d.get("custom_id"), status_code=(d.get("response") or {}).get("status_code"),
                error=json.dumps(err) if err else "error-file line", code=(err or {}).get("code"))


def outcome_of(r: dict) -> str:
    """Outcome of one result (S9; protocol §3.1): error (transport / provider error, error file, batch_expired), refusal
    (message.refusal or finish_reason content_filter), truncated (finish_reason length), else answered or unparsed by
    decoder d2 (decided by the caller)."""
    if r.get("error") or (r.get("status_code") not in (None, 200)):
        return "error"
    if r.get("refusal") or r.get("finish_reason") == "content_filter":
        return "refusal"
    if r.get("finish_reason") == "length":
        return "truncated"
    return "decode"


# ----------------------------------------------------------------------------------------------- canary / wave checks
def wave_checks(results: list[dict], reqs_by_id: dict[str, dict], planned: dict[str, float], canary: bool) -> dict:
    """Every wave: C1 served model equal (memo §3.3: a response with another model stops the run at that wave); C6
    completion_tokens <= 32 for every response; C7 reasoning tokens 0 or absent. On the canary also C2 errors <= 2%, C3 truncation per PV (<= 5%) and per scenario x PV cell (fewer than 3 truncated) and C4
    measured / planned input per PV in 0.85-1.15. C5 is the runner's (it needs the ledger). Nothing here looks at
    whether an answer is right."""
    ok_rows = [r for r in results if outcome_of(r) != "error"]
    out: dict = {"n": len(results), "checks": {}, "stop": []}

    def put(name, ok, detail):
        out["checks"][name] = dict(ok=bool(ok), detail=detail)
        if not ok:
            out["stop"].append(name)

    bad_model = sorted({str(r.get("model")) for r in ok_rows if not served_ok(r.get("model"))})
    put("C1", not bad_model, f"served {sorted({str(r.get('model')) for r in ok_rows})}" +
        (f"; not {MODEL_ID}: {bad_model}" if bad_model else ""))
    errs = len(results) - len(ok_rows)
    out["errors"] = errs
    if canary:   # memo §5.4: on wave 0; later waves re-send errored and expired requests once and report the counts
        put("C2", (errs / len(results) if results else 0) <= MAX_ERROR_SHARE, f"{errs} of {len(results)} errored")
    over = [r["custom_id"] for r in ok_rows if (r.get("completion_tokens") or 0) > OUTPUT_CAP]
    put("C6", not over, f"{len(over)} responses above {OUTPUT_CAP} completion tokens" +
        (f" (e.g. {over[:3]})" if over else ""))
    reas = [r["custom_id"] for r in ok_rows if (r.get("reasoning_tokens") or 0) != 0]
    put("C7", not reas, f"{len(reas)} responses with reasoning tokens")
    trunc = truncation_table(results, reqs_by_id)
    out["truncation"] = trunc
    if canary:
        pv_bad = {pv: v for pv, v in trunc["by_pv"].items() if (v["share"] or 0) > C3_PV_MAX}
        cell_bad = {k: v for k, v in trunc["by_cell"].items() if v["truncated"] >= C3_CELL_STOP}
        put("C3", not pv_bad and not cell_bad,
            f"PV over {C3_PV_MAX:.0%}: {sorted(pv_bad) or 'none'}; cells with >= {C3_CELL_STOP} truncated: "
            f"{sorted(cell_bad) or 'none'}")
        meas = defaultdict(float)
        plan = defaultdict(float)
        for r in ok_rows:
            pv = reqs_by_id[base_id(r["custom_id"])]["pv"]
            meas[pv] += r.get("prompt_tokens") or 0
            plan[pv] += planned[r["custom_id"]]
        ratios = {pv: (meas[pv] / plan[pv] if plan[pv] else None) for pv in sorted(plan)}
        bad = {pv: x for pv, x in ratios.items() if x is None or not C4_RANGE[0] <= x <= C4_RANGE[1]}
        out["input_ratio"] = ratios
        put("C4", not bad, "measured / planned input per PV " +
            ", ".join(f"PV{pv} {x:.3f}" if x is not None else f"PV{pv} n/a" for pv, x in ratios.items()))
    return out


def truncation_table(results: list[dict], reqs_by_id: dict[str, dict]) -> dict:
    """Share of responses ending at the cap (finish_reason length) overall, per PV and per scenario x PV cell, with
    completion_tokens p50 / p95 / max per cell (review §6 item 7; owner point 2)."""
    cells = defaultdict(list)
    for r in results:
        if outcome_of(r) == "error":
            continue
        q = reqs_by_id[base_id(r["custom_id"])]
        cells[(q["scenario"], q["pv"])].append(r)

    def summ(rs):
        t = sum(1 for r in rs if r.get("finish_reason") == "length")
        ct = [int(r.get("completion_tokens") or 0) for r in rs]
        return dict(n=len(rs), truncated=t, share=(t / len(rs) if rs else None), p50=quantile(ct, 0.5),
                    p95=quantile(ct, 0.95), max=max(ct) if ct else None)

    allr = [r for rs in cells.values() for r in rs]
    by_pv = {pv: summ([r for (s, p), rs in cells.items() if p == pv for r in rs])
             for pv in sorted({p for _, p in cells})}
    return dict(overall=summ(allr), by_pv=by_pv, by_cell={f"{s} PV{p}": summ(rs) for (s, p), rs in sorted(cells.items())})


# ----------------------------------------------------------------------------------------------- report lines
def report_header(truncation_share: float | None, step_status: dict[str, str] | None = None) -> list[str]:
    """The first lines of every layer-2 report: the truncation flag first when the share at the cap exceeds 1% (owner
    point 2), then the two fixed statements (owner point 3; memo's inference sentence), the label, the steps not
    complete (owner point 4) and the unverified billing questions (owner point 5)."""
    L = []
    if truncation_share is not None and truncation_share > TRUNCATION_FLAG_SHARE:
        L.append(f"**Truncation flag: {truncation_share:.2%} of responses ended at the {OUTPUT_CAP}-token output cap "
                 f"(more than {TRUNCATION_FLAG_SHARE:.0%}). The cap is the registered setting and was not changed "
                 "after outputs were seen.**")
    elif truncation_share is not None:
        L.append(f"Share of responses ending at the {OUTPUT_CAP}-token output cap: {truncation_share:.2%} "
                 f"(not above {TRUNCATION_FLAG_SHARE:.0%}).")
    else:
        L.append(f"Share of responses ending at the {OUTPUT_CAP}-token output cap: no responses yet.")
    L.append(f"Sample: {SAMPLE_SENTENCE}")
    L.append(f"Snapshot: {INFERENCE_SENTENCE}")
    L.append(f"Label of every row and table: **{LABEL}**.")
    if step_status:
        # review FR-LAYER2-RUN-PREP findings 1 and 6: a step is named with its cell text; a cell whose requests without
        # a result exceed MAX_ERROR_SHARE is named by its own key ("CC+CA PV1")
        text = {name: t for name, t, _s, _p in STEPS}
        inc = {k: v for k, v in step_status.items() if v != "complete"}
        L.append("Steps not complete: " + ("; ".join(f"{k} [{text[k]}] ({v})" if k in text else f"{k} ({v})"
                                                     for k, v in inc.items()) if inc else "none") + ".")
    L.append("Not verified (budget gate is the control): " + "; ".join(UNVERIFIED) + ".")
    return L


def has_fixed_statements(text: str) -> bool:
    return SAMPLE_SENTENCE in text and INFERENCE_SENTENCE in text and "snapshot by inference" in text


# ----------------------------------------------------------------------------------------------- token counts
# the cache FILE name tiktoken uses for o200k_base (sha1 of the encoding's URL); L2-SCAN-NAMES: named as a file
O200K_CACHE_FILE = "fb374d419588a4632f3f557e76b4b70aebbca790"
# prepare_meta.json: the sha256 of token_counts.tsv.gz. L2-SCAN-NAMES renamed the field (the workspace secret scan
# read the old name beside a long hex value as a credential); readers accept the old name in existing files.
COUNTS_DIGEST_FIELD = "counts_sha256"
COUNTS_DIGEST_FIELD_BEFORE = "token_counts_sha256"  # prepare_meta.json files written before L2-SCAN-NAMES


def local_encoder():
    """tiktoken o200k_base from the local cache only (a local tokenizer, not a provider call). Refuses when the cache
    file is missing instead of letting tiktoken download it."""
    import os
    import tempfile
    cache = os.environ.get("TIKTOKEN_CACHE_DIR") or os.environ.get("DATA_GYM_CACHE_DIR") or \
        os.path.join(tempfile.gettempdir(), "data-gym-cache")
    if not (Path(cache) / O200K_CACHE_FILE).is_file():
        raise RuntimeError(f"o200k_base is not in the local tiktoken cache {cache}; refusing to download it")
    import tiktoken
    return tiktoken.get_encoding("o200k_base")


def count_tokens(texts: list[str], enc=None) -> list[int]:
    enc = enc or local_encoder()
    return [len(t) for t in enc.encode_ordinary_batch(texts, num_threads=8)]


def counts_digest(meta: dict) -> str:
    """The token-count file's sha256 recorded in a prepare_meta.json: the current field, else the field name used
    before L2-SCAN-NAMES (the committed runs/2026-11-17/LAYER2-RUN-PREP/prep/prepare_meta.json keeps it)."""
    for name in (COUNTS_DIGEST_FIELD, COUNTS_DIGEST_FIELD_BEFORE):
        if name in meta:
            return meta[name]
    raise KeyError(f"prepare_meta.json has neither {COUNTS_DIGEST_FIELD} nor {COUNTS_DIGEST_FIELD_BEFORE}")


def read_token_counts(path: str | Path) -> dict[str, int]:
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rt", encoding="utf-8") as f:
        r = csv.DictReader(f, delimiter="\t")
        return {x["custom_id"]: int(x["o200k_tokens"]) for x in r}


def render_request(item: dict, pv: int) -> str:
    assert V1_VERSION == "cls-v1"
    return render_v1(item, pv)
