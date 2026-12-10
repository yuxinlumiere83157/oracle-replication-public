"""Contemporary non-Claude comparator (DeepSeek): DD-006 as applied after DD-006-REV (ORACLE-NONCL-PREP, 2026-11-16).

Decision DD-006 (§4 and its section "Applied after DD-006-REV"), with its review.
Everything specific to the comparator lives here; the batch runner and the
classification runner call it only for models in CAPTURE.

1. Ids. The comparator sends `deepseek-flash` (Inspect `deepseek/deepseek-flash`, the provider's own endpoint). The id
   registered before DD-006, `deepseek-chat`, was retired by the provider on 2026-07-24 15:59 UTC and stays in the
   record as retired (RETIRED_PLACEHOLDER); it is never sent.
2. Per-response capture (C2). Inspect's OpenAI-compatible provider copies the response `model` into ModelOutput (our
   served model) but not `system_fingerprint`. The comparator therefore runs with `log_model_api=True` (the raw
   response of every request stays in its model event) and `response_markers` reads the fingerprint back per sample.
3. Request check (review §6). `request_problems` checks a logged request: the id sent, thinking disabled, temperature
   0.1, max_tokens 256, and none of `safety_check`, `tools`, `tool_choice`, `response_format`, `top_p`.
4. Concurrency (review §6). MAX_CONNECTIONS caps the comparator's connections below the documented limits.
5. Documented version (C3). `read_documented_version` reads the S1 "MODEL VERSION" cell for the id sent (URL, UTC time,
   SHA-256; the body is not stored); `version_record` applies the C3 rule to the reads and the per-response markers.

No function here calls a model. `read_documented_version` reads one public documentation page; the mock batch path
uses `MockVersionReader` instead (no network).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from html.parser import HTMLParser

NONCLAUDE = "deepseek/deepseek-flash"
ID_SENT = "deepseek-flash"
RETIRED_PLACEHOLDER = "deepseek/deepseek-chat"
RETIRED_ON = "2026-07-24 15:59 UTC"
DECISION = "reviews/decisions/DD-006.md (applied after reviews/decisions/DD-006-opus.md)"
# C1 (DD-006 applied after DD-006-REV): weights_revision stays null for this API model; the note names the documented
# open-weight release without claiming that the API serves exactly those weights (dated: the alias can move)
OPEN_WEIGHTS_NOTE = ("on 2026-11-16 the documented version of deepseek-flash, DeepSeek-V4.1-Flash-1017, had a "
                     "provider-announced open-weight release of the same name (S8); that the API serves exactly those "
                     "weights is not claimed, and no Hugging Face revision is recorded as the served weights")
# S1 of DD-006: the provider's pricing page, whose "MODEL VERSION" row names the version each id serves
VERSION_DOC = "https://api-docs.deepseek.com/quick_start/pricing"
# plan price (USD per M tokens, cache-miss input / output) at the provider's PEAK rate, S1 as read 2026-11-16 (DD-006
# §2 item 8, §7): planning uses the peak price because the run time is not controlled. Not in ops/budget.yaml (the
# owner adds the model and the `noncl` workspace on the account day); used by the sandbox and the generated tables.
PRICE_ASSUMED = {ID_SENT: {"input": 0.30, "output": 1.20, "shrink_rank": 1,
                           "note": "DD-006 §7: S1 peak price read 2026-11-16 (off-peak 0.15 / 0.60); owner verifies"}}
# documented concurrency limits on S1: 2,500 (deepseek-flash) and 500 (deepseek-v4-pro, fallback 3 of DD-006 §4.5).
# The lower one, so the cap holds on every fallback branch without a code change; it changes wall time only.
MAX_CONNECTIONS = 500
TEMPERATURE_NOTE = ("temperature 0.1 sent to the API; any server-side mapping to the model temperature is not "
                    "documented for deepseek-flash (DD-006-REV §6)")
CONTENT_CHECKS = "provider default content checks (safety_check not sent; S5: omitted means the default checks)"
RETRY_NOTE = ("429 and transient errors retried by Inspect with backoff, no max_retries / timeout set (inspect-ai "
              "0.3.289 openai_classify_retry, model/_retry.py): throttling delays requests, it is not counted as an error")
# models whose raw responses are kept and checked (C2, review §6)
CAPTURE = {NONCLAUDE: dict(log_model_api=True, max_connections=MAX_CONNECTIONS, id_sent=ID_SENT, temperature=0.1,
                           max_tokens=256)}
FORBIDDEN_REQUEST_FIELDS = ("safety_check", "tools", "tool_choice", "response_format", "top_p")
MOCK_VERSION = "MOCK-DOCUMENTED-VERSION"


def capture_for(model: str | None) -> dict | None:
    return dict(CAPTURE[model]) if model in CAPTURE else None


# ----------------------------------------------------------------------------- per-response markers (C2)
def response_markers(sample) -> dict:
    """system_fingerprint and response model of the raw response that produced the sample's output, from its model
    events (kept for every request when the run had log_model_api=True), plus the number of model events and the
    retried attempts: inspect-ai 0.3.289 logs every attempt of a retried generate (e.g. after a 429) as its own model
    event (`retries` stays unset), so retries = events - 1 for the single generate of this task, or the events'
    `retries` if a version records them there. raw_response False = no raw response was kept for this sample."""
    evs = [e for e in (getattr(sample, "events", None) or []) if getattr(e, "event", None) == "model"]
    resp = None
    for e in evs:
        call = getattr(e, "call", None)
        r = getattr(call, "response", None) if call is not None else None
        if isinstance(r, dict) and not getattr(call, "error", None) and "choices" in r:
            resp = r
    return dict(system_fingerprint=(resp or {}).get("system_fingerprint"), response_model=(resp or {}).get("model"),
                model_events=len(evs),
                api_retries=max(sum(int(getattr(e, "retries", 0) or 0) for e in evs), len(evs) - 1, 0),
                raw_response=resp is not None)


def logged_requests(sample) -> list[dict]:
    """Raw request bodies of the sample's model events that were answered (log_model_api=True)."""
    out = []
    for e in (getattr(sample, "events", None) or []):
        if getattr(e, "event", None) != "model":
            continue
        call = getattr(e, "call", None)
        if call is not None and isinstance(getattr(call, "request", None), dict) and not getattr(call, "error", None):
            out.append(call.request)
    return out


def _present(v) -> bool:
    # Inspect logs the SDK's NOT_GIVEN as null; an empty container is not a field that was sent
    return v not in (None, "NOT_GIVEN", "NotGiven") and v != {} and v != []


def request_problems(req: dict, cfg: dict | None = None) -> list[str]:
    """What in one logged request differs from the fixed comparator request (DD-006 §4.2, review §6). The SDK merges
    `extra_body` into the JSON body, so its keys count as sent."""
    cfg = cfg or CAPTURE[NONCLAUDE]
    body = {k: v for k, v in req.items() if k != "extra_body"}
    body.update(req.get("extra_body") or {})
    p = []
    if body.get("model") != cfg["id_sent"]:
        p.append(f"model {body.get('model')!r} sent, not {cfg['id_sent']!r}")
    if body.get("thinking") != {"type": "disabled"} and body.get("reasoning_effort") != "none":
        p.append(f"thinking not disabled (thinking {body.get('thinking')!r}, reasoning_effort "
                 f"{body.get('reasoning_effort')!r})")
    if body.get("temperature") != cfg["temperature"]:
        p.append(f"temperature {body.get('temperature')!r} sent, not {cfg['temperature']}")
    if body.get("max_tokens") != cfg["max_tokens"]:
        p.append(f"max_tokens {body.get('max_tokens')!r} sent, not {cfg['max_tokens']}")
    p += [f"{k} sent" for k in FORBIDDEN_REQUEST_FIELDS if _present(body.get(k))]
    return p


# ----------------------------------------------------------------------------- documented version (C3, S1)
class _Rows(HTMLParser):
    """Table rows as lists of (text, colspan); enough for the S1 model table (no rowspan before its MODEL VERSION
    row)."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[tuple[str, int]]] = []
        self._row: list | None = None
        self._cell: list | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            span = dict(attrs).get("colspan") or "1"
            self._cell = ["", int(span) if str(span).isdigit() else 1]

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append((" ".join(self._cell[0].split()), self._cell[1]))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell[0] += data


def _positions(row: list[tuple[str, int]]) -> list[tuple[int, int, str]]:
    out, col = [], 0
    for text, span in row:
        out.append((col, col + span, text))
        col += span
    return out


def parse_model_version(html: str, id_sent: str = ID_SENT) -> tuple[str | None, str | None]:
    """(version, problem): the cell of the row labelled "MODEL VERSION" under the column whose "MODEL" header names the
    id sent (a footnote marker such as "(1)" after the id is ignored)."""
    p = _Rows()
    p.feed(html)
    want = re.compile(rf"{re.escape(id_sent)}(\s*\(\d+\))?")
    head = col = None
    for r in p.rows:
        if r and r[0][0].strip().upper() == "MODEL":
            for a, b, text in _positions(r)[1:]:
                if want.fullmatch(text.strip()):
                    head, col = r, a
                    break
            if head:
                break
    if head is None:
        return None, f"no MODEL column for {id_sent!r} on the page"
    for r in p.rows:
        if r and r[0][0].strip().upper() == "MODEL VERSION":
            for a, b, text in _positions(r):
                if a <= col < b and text.strip():
                    return text.strip(), None
            return None, f"MODEL VERSION row has no cell under {id_sent!r}"
    return None, "no MODEL VERSION row on the page"


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def read_documented_version(point: str, id_sent: str = ID_SENT, url: str = VERSION_DOC, tries: int = 3,
                            wait_s: float = 5.0, timeout_s: float = 30.0) -> dict:
    """One read of S1 (a public documentation page; no model, no key). The body is hashed in memory, not stored."""
    rec = dict(point=point, url=url, id_sent=id_sent, source="network", fetched_at_utc=None, http_status=None,
               sha256=None, bytes=None, version=None, problem=None, attempts=0)
    for i in range(tries):
        rec["attempts"] = i + 1
        rec["fetched_at_utc"] = now_utc()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "oracle-replication-version-read/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_s) as r:  # noqa: S310 - fixed https documentation URL
                body = r.read()
                rec["http_status"] = r.status
            rec["sha256"], rec["bytes"] = hashlib.sha256(body).hexdigest(), len(body)
            rec["version"], rec["problem"] = parse_model_version(body.decode("utf-8", "replace"), id_sent)
            if rec["version"]:
                return rec
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            rec["problem"] = f"{type(e).__name__}: {str(e)[:160]}"
        if i + 1 < tries:
            time.sleep(wait_s)
    return rec


class MockVersionReader:
    """Offline stand-in for read_documented_version (mock batches, tests): the i-th read returns the i-th entry of the
    sequence (the last entry repeats); an entry "FAIL" is a failed read."""

    def __init__(self, sequence: list[str] | None = None, id_sent: str = ID_SENT) -> None:
        self.sequence = [s for s in (sequence or [MOCK_VERSION]) if s] or [MOCK_VERSION]
        self.id_sent = id_sent
        self.n = 0

    def __call__(self, point: str) -> dict:
        v = self.sequence[min(self.n, len(self.sequence) - 1)]
        self.n += 1
        fail = v.upper() == "FAIL"
        return dict(point=point, url=VERSION_DOC, id_sent=self.id_sent, source="mock (no network)",
                    fetched_at_utc=now_utc(), http_status=None, sha256=None, bytes=None,
                    version=None if fail else v, problem="mock read failure" if fail else None, attempts=1)


# ----------------------------------------------------------------------------- the C3 rule
MARKERS = ("served_model", "system_fingerprint")


def _missing(v) -> bool:
    return v is None or str(v) in ("", "None")


def _sensitivity(rows: list[dict], versions: list[str], pair_of: dict) -> dict:
    """Prespecified per-version split (C3 item 4, operational reading in DD-006 "Applied after DD-006-REV")."""
    base = dict(registered=True, rule="C3 item 4: only if a per-response marker lines up with the documented versions; "
                "only pairs whose members fall in one group")
    if len(versions) < 2:
        return dict(base, runs=False, reason=("one documented version read: no split" if versions else
                                              "no documented version read: no split"))
    order = sorted(rows, key=lambda r: (r["_sub_i"], str(r.get("drawn_at") or ""), str(r.get("id")), int(r["pv"])))
    checked = {}
    for marker in MARKERS:
        vals = [r.get(marker) for r in order]
        if any(_missing(v) for v in vals):
            checked[marker] = "missing on some non-error responses"
            continue
        distinct = list(dict.fromkeys(str(v) for v in vals))
        if len(distinct) != len(versions):
            checked[marker] = f"{len(distinct)} distinct value(s) for {len(versions)} documented versions"
            continue
        changes = sum(1 for a, b in zip(vals, vals[1:]) if str(a) != str(b))
        if changes != len(distinct) - 1:
            checked[marker] = f"values interleave in draw order ({changes} changes for {len(distinct)} groups)"
            continue
        groups = {v: versions[i] for i, v in enumerate(distinct)}
        units: dict = defaultdict(set)
        for r in order:
            pid = pair_of.get(str(r.get("id")))
            if pid is not None:
                units[(r["_subrun"], int(r["pv"]), pid)].add(str(r[marker]))
        kept: Counter = Counter()
        across = 0
        for vs in units.values():
            if len(vs) == 1:
                kept[groups[next(iter(vs))]] += 1
            else:
                across += 1
        return dict(base, runs=True, marker=marker, groups=groups, pair_units_by_version=dict(kept),
                    pair_units_across_versions=across, checked=checked)
    return dict(base, runs=False, reason="no per-response marker lines up with the documented versions",
                checked=checked)


def version_record(reads: list[dict], subrun_rows: dict[str, list[dict]], pair_of: dict,
                   id_sent: str = ID_SENT) -> dict:
    """C3 rule over the S1 reads (in read order) and the sample rows of each sub-run (in run order). Rows are those of
    samples.tsv; errors are left out (they are not responses). Nothing here looks at hits or accuracy."""
    ok = [r for r in reads if r.get("version")]
    versions = list(dict.fromkeys(r["version"] for r in ok))
    unread = [r.get("point") for r in reads if not r.get("version")]
    crossing = len(versions) > 1
    rows = [dict(r, _subrun=name, _sub_i=i) for i, (name, rs) in enumerate(subrun_rows.items()) for r in rs
            if r.get("outcome") != "error"]
    fps = Counter((r["_subrun"], str(r.get("served_model") or ""), str(r.get("system_fingerprint") or ""))
                  for r in rows)
    fp_values = sorted({k[2] for k in fps})
    label = f"{id_sent}, documented version " + (" → ".join(versions) if versions else "not read")
    if crossing:
        label += " (crossing versions)"
    if unread:
        label += f"; version not read at: {', '.join(map(str, unread))}"
    return dict(
        rule="DD-006 C3 (reviews/decisions/DD-006.md, section 'Applied after DD-006-REV')",
        id_sent=id_sent, retired_placeholder=f"{RETIRED_PLACEHOLDER} (retired by the provider {RETIRED_ON})",
        reads=reads, versions_read=versions, unread_points=unread, crossing_versions=crossing, label=label,
        primary=dict(rows="the whole run as designed (main and repeat)", pairs="every pair kept",
                     responses=len(rows), flag="crossing versions" if crossing else None),
        repeat_agreement=dict(flag="crossing versions" if crossing else None),
        fingerprints=[dict(subrun=s, served_model=m, system_fingerprint=f or None, responses=n)
                      for (s, m, f), n in sorted(fps.items())],
        fingerprint_note=("one documented version and more than one system_fingerprint: reported as counts, splits "
                          "nothing (C3 item 5)") if (not crossing and len(fp_values) > 1) else None,
        sensitivity=_sensitivity(rows, versions, pair_of),
        temperature=TEMPERATURE_NOTE,
    )


def request_check(log_paths: list) -> dict:
    """review §6 on a real run: every logged (answered) request of the run's logs against the fixed request."""
    from inspect_ai.log import read_eval_log

    n, bad, problems = 0, 0, Counter()
    for lp in log_paths:
        for s in read_eval_log(str(lp)).samples or []:
            for req in logged_requests(s):
                n += 1
                p = request_problems(req)
                bad += bool(p)
                problems.update(p)
    return dict(checked=n, requests_with_problems=bad, problems=[f"{k} ({v}x)" for k, v in problems.most_common(10)])
