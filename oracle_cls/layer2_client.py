"""Provider side of the layer-2 run: the real Batch API adapter (pinned `openai` SDK) and an offline mock provider.

Only scripts/layer2_run.py constructs a client. The real adapter:
  * is built with base_url = oracle_cls.layer2.BASE_URL set explicitly; `redirect_problem` refuses an environment that
    points the SDK elsewhere (OPENAI_BASE_URL / OPENAI_API_BASE), memo §7.1 item 4;
  * takes the key as an argument (the runner reads OPENAI_API_KEY; no other runner in this repository passes it on,
    tests/test_layer2_run.py greps that) and never prints it;
  * has max_retries = 0: an SDK retry of a batch create after a lost connection could create a second batch; the
    runner instead lists the account's batches and matches metadata.input_sha256 (review R6).
The mock provider keeps its files and batches under a sandbox directory, so a mock run survives across runner
invocations exactly like a real one (exit 5 = pending, resume later). No network in this module except inside the
real adapter's SDK calls, which no test makes.

LAYER2-RETRY-FIX (owner note 2026-11-18 11:37 NZ, item 2): the runner wraps either client in `ReadRetry`. The three
READ-ONLY calls (batch retrieve, file content, one page of the batch list) are retried on a 5xx answer, a timeout or a
connection error, READ_ATTEMPTS times in all with the backoff READ_RETRY_DELAYS_S between them; when the bound is
reached `ReadUnavailable` names the call and the runner exits 5 (run again later). Any other error is raised as it is.
The CREATE calls (file upload, batch create) pass straight through: no retry, behaviour as before (the SDK client
keeps max_retries = 0 for every call).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from pathlib import Path

from . import layer2 as L

REDIRECT_VARS = ("OPENAI_BASE_URL", "OPENAI_API_BASE")
TERMINAL = {"completed", "failed", "expired", "cancelled"}


def _get(o, k, default=None):
    if isinstance(o, dict):
        return o.get(k, default)
    return getattr(o, k, default)


def batch_dict(b) -> dict:
    """The fields of a provider batch object the runner uses, as a plain dict (kept verbatim in the batch log)."""
    rc = _get(b, "request_counts")
    errs = _get(b, "errors")          # the provider's reason for a failed batch (LAYER2-RUN-FIX, review finding 1)
    if errs is not None and not isinstance(errs, (dict, list, str)):
        errs = errs.model_dump() if hasattr(errs, "model_dump") else str(errs)
    return dict(id=_get(b, "id"), status=_get(b, "status"), input_file_id=_get(b, "input_file_id"), errors=errs,
                output_file_id=_get(b, "output_file_id"), error_file_id=_get(b, "error_file_id"),
                metadata=dict(_get(b, "metadata") or {}), endpoint=_get(b, "endpoint"),
                request_counts=None if rc is None else {k: _get(rc, k) for k in ("total", "completed", "failed")},
                created_at=_get(b, "created_at"))


def redirect_problem(env=None) -> str | None:
    env = os.environ if env is None else env
    for k in REDIRECT_VARS:
        v = env.get(k)
        if v and v.rstrip("/") != L.BASE_URL:
            return f"{k} redirects the provider base URL; the layer-2 runner only talks to {L.BASE_URL}"
    return None


class OpenAIBatchClient:
    """Thin adapter over the pinned SDK (openai==3.51.0)."""

    def __init__(self, api_key: str):
        prob = redirect_problem()
        if prob:
            raise RuntimeError(prob)
        import openai
        self._c = openai.OpenAI(api_key=api_key, base_url=L.BASE_URL, max_retries=0)
        self.sdk_version = openai.__version__

    def upload(self, path: Path) -> str:
        with open(path, "rb") as fh:
            return self._c.files.create(file=fh, purpose="batch").id

    def create(self, input_file_id: str, metadata: dict) -> dict:
        return batch_dict(self._c.batches.create(input_file_id=input_file_id, endpoint=L.ENDPOINT,
                                                 completion_window=L.COMPLETION_WINDOW, metadata=metadata))

    def retrieve(self, batch_id: str) -> dict:
        return batch_dict(self._c.batches.retrieve(batch_id))

    def list_page(self, after: str | None = None, limit: int = 100) -> tuple[list[dict], bool]:
        kw = dict(limit=limit)
        if after:
            kw["after"] = after
        page = self._c.batches.list(**kw)
        return [batch_dict(b) for b in page.data], bool(page.has_more)

    def content(self, file_id: str) -> bytes:
        r = self._c.files.content(file_id)
        return r.content if hasattr(r, "content") else r.read()


def list_all(client, page_size: int = 100) -> list[dict]:
    """Every batch of the account, page by page (review R6: the list is paginated; the resume lookup must see all)."""
    out, after = [], None
    while True:
        rows, more = client.list_page(after=after, limit=page_size)
        out += rows
        if not more or not rows:
            return out
        after = rows[-1]["id"]


# ----------------------------------------------------------------------------------------------- read retries
READ_RETRY_DELAYS_S = (5, 15, 45, 120, 300)       # seconds slept before the 2nd .. 6th attempt (8 min 5 s in all)
READ_ATTEMPTS = len(READ_RETRY_DELAYS_S) + 1      # attempts of one read-only call before the runner exits 5


class ReadUnavailable(Exception):
    """A read-only provider call still failed (5xx, timeout, connection) after READ_ATTEMPTS attempts."""

    def __init__(self, call: str, attempts: int, last: BaseException):
        self.call, self.attempts, self.last = call, attempts, last
        status = getattr(last, "status_code", None)
        super().__init__(f"{call} failed {attempts} times ({type(last).__name__}"
                         f"{'' if status is None else f' {status}'}: {str(last)[:120]})")


def is_transient(e: BaseException) -> bool:
    """A 5xx answer, a timeout or a connection error of the pinned SDK (APITimeoutError is an APIConnectionError).
    4xx answers (429 included) and anything else are not transient."""
    try:
        import openai
    except ImportError:
        return False
    if isinstance(e, openai.APIConnectionError):
        return True
    return isinstance(e, openai.APIStatusError) and int(getattr(e, "status_code", 0) or 0) >= 500


class ReadRetry:
    """The runner's view of a provider client: bounded retries on the read-only calls only. `delays` are the sleeps
    between attempts (the mock path passes zeros, so no test sleeps); `sleep` can be injected."""

    def __init__(self, client, delays=READ_RETRY_DELAYS_S, sleep=None):
        self._client = client
        self.delays = tuple(delays)
        self._sleep = sleep

    def __getattr__(self, k):                     # sdk_version and anything else the adapter carries
        return getattr(self._client, k)

    # ---- create calls: straight through, no retry
    def upload(self, path: Path) -> str:
        return self._client.upload(path)

    def create(self, input_file_id: str, metadata: dict) -> dict:
        return self._client.create(input_file_id, metadata)

    # ---- read-only calls
    def retrieve(self, batch_id: str) -> dict:
        return self._read(f"batch retrieve {batch_id}", self._client.retrieve, batch_id)

    def content(self, file_id: str) -> bytes:
        return self._read(f"file content {file_id}", self._client.content, file_id)

    def list_page(self, after: str | None = None, limit: int = 100) -> tuple[list[dict], bool]:
        return self._read(f"batch list page after {after or '(first)'}", self._client.list_page, after=after,
                          limit=limit)

    def _read(self, call: str, fn, *args, **kw):
        for i in range(len(self.delays) + 1):
            try:
                return fn(*args, **kw)
            except Exception as e:  # noqa: BLE001 - only transient errors are retried; the rest are raised as they are
                if not is_transient(e):
                    raise
                if i == len(self.delays):
                    raise ReadUnavailable(call, i + 1, e) from e
                if self.delays[i] > 0:
                    (self._sleep or time.sleep)(self.delays[i])


# ----------------------------------------------------------------------------------------------- mock provider
class LostConnection(RuntimeError):
    """The mock's stand-in for a connection lost during batch create (the batch may or may not exist)."""


class MockProvider:
    """Offline stand-in for the Batch API, persisted in <root>/. Behaviour from <root>/behave.json:
      served_model         model reported in every response (default MODEL_ID)
      completion_tokens    tokens of every answer (default 1); over_cap_ids: custom ids answered with 40 tokens
      truncate_ids         custom ids that end with finish_reason length (32 tokens)
      refuse_ids           custom ids answered with message.refusal
      error_ids            custom ids that go to the error file (500)
      reasoning_tokens     reported completion_tokens_details.reasoning_tokens (default absent)
      framing              prompt_tokens = MOCK_TOKENS(content) + framing (default 7)
      final_status         {wave: status} terminal status of that wave's batches (default completed); expired keeps
                           the first half of the requests, failed and cancelled keep none
      pending_polls        retrieves that still answer in_progress (default 0)
      lose_create          number of creates that create the batch and then raise LostConnection (default 0)
      page_size            batches per list page (default 2, so pagination is exercised)
      read_errors          {"retrieve" | "content" | "list": [kind, ...]}: the n-th such call raises the pinned SDK's
                           error of that kind ("503", "timeout", "connection", "400", ...; "ok" lets it through);
                           counted afresh whenever the list changes (LAYER2-RETRY-FIX)
      upload_errors, create_errors   the same for the create calls; an erroring create creates no batch
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        (self.root / "files").mkdir(parents=True, exist_ok=True)
        self.state_p = self.root / "provider_state.json"

    def _load(self) -> dict:
        if self.state_p.exists():
            return json.loads(self.state_p.read_text())
        return {"files": {}, "batches": {}, "creates": 0, "polls": {}, "calls": []}

    def _save(self, s: dict) -> None:
        self.state_p.write_text(json.dumps(s, indent=1))

    def behave(self) -> dict:
        p = self.root / "behave.json"
        return json.loads(p.read_text()) if p.exists() else {}

    def _call(self, s, what, **kw):
        s["calls"].append(dict(what=what, **kw))

    def _fail(self, s: dict, call: str, kinds) -> None:
        """Raise the scripted error of this call, if any (recorded as `<call>-error`; the state is saved first)."""
        kinds = list(kinds or [])
        if not kinds:
            return
        ent = s.setdefault("fail", {}).get(call)
        if ent is None or ent["src"] != kinds:
            ent = s["fail"][call] = {"src": kinds, "n": 0}
        n = ent["n"]
        ent["n"] = n + 1
        kind = kinds[n] if n < len(kinds) else "ok"
        if kind != "ok":
            self._call(s, f"{call}-error", kind=kind)
        self._save(s)
        if kind != "ok":
            raise mock_error(kind, call)

    def _read_fail(self, s: dict, call: str) -> None:
        self._fail(s, call, (self.behave().get("read_errors") or {}).get(call))

    def upload(self, path: Path) -> str:
        s = self._load()
        self._fail(s, "upload", self.behave().get("upload_errors"))
        fid = f"file-mock{len(s['files']) + 1:05d}"
        data = Path(path).read_bytes()
        (self.root / "files" / fid).write_bytes(data)
        s["files"][fid] = dict(name=Path(path).name, sha256=hashlib.sha256(data).hexdigest())
        self._call(s, "upload", file=fid)
        self._save(s)
        return fid

    def create(self, input_file_id: str, metadata: dict) -> dict:
        s = self._load()
        b = self.behave()
        self._fail(s, "create", b.get("create_errors"))
        bid = f"batch_mock{len(s['batches']) + 1:05d}"
        s["batches"][bid] = dict(id=bid, status="validating", input_file_id=input_file_id, output_file_id=None,
                                 error_file_id=None, metadata=dict(metadata), endpoint=L.ENDPOINT,
                                 request_counts=None, created_at=len(s["batches"]) + 1)
        s["creates"] += 1
        self._call(s, "create", batch=bid, metadata=dict(metadata))
        self._save(s)
        if s["creates"] <= int(b.get("lose_create", 0)):
            raise LostConnection("connection lost during batch create (mock)")
        return dict(s["batches"][bid])

    def retrieve(self, batch_id: str) -> dict:
        s = self._load()
        self._read_fail(s, "retrieve")
        bt = s["batches"][batch_id]
        if bt["status"] not in TERMINAL:
            n = s["polls"].get(batch_id, 0)
            s["polls"][batch_id] = n + 1
            if n < int(self.behave().get("pending_polls", 0)):
                bt["status"] = "in_progress"
            else:
                self._finish(s, bt)
        self._call(s, "retrieve", batch=batch_id)
        self._save(s)
        return dict(bt)

    def list_page(self, after: str | None = None, limit: int = 100) -> tuple[list[dict], bool]:
        s = self._load()
        self._read_fail(s, "list")
        size = min(limit, int(self.behave().get("page_size", 2)))
        ids = sorted(s["batches"], reverse=True)          # newest first, like the provider
        start = ids.index(after) + 1 if after else 0
        page = ids[start:start + size]
        self._call(s, "list", after=after)
        self._save(s)
        return [dict(s["batches"][i]) for i in page], start + size < len(ids)

    def content(self, file_id: str) -> bytes:
        s = self._load()
        self._read_fail(s, "content")
        self._call(s, "content", file=file_id)
        self._save(s)
        return (self.root / "files" / file_id).read_bytes()

    # ---- answers
    def _finish(self, s: dict, bt: dict) -> None:
        b = self.behave()
        wave = str(bt["metadata"].get("wave"))
        final = (b.get("final_status") or {}).get(wave, "completed")
        lines = (self.root / "files" / bt["input_file_id"]).read_text(encoding="utf-8").splitlines()
        # LAYER2-REFUSED-APPLY (review, Section 4.5), behave keys for a failed batch, defaults unchanged:
        #   failed_code    the errors.data[].code (default "mock_failed")
        #   failed_counts  request_counts to store (a dict, or null for none); absent: total = lines, 0 completed, 0 failed
        #   failed_files   true: an error file is written (one empty line) and error_file_id set
        if final in ("failed", "cancelled"):
            keep = []
            if final == "failed":
                bt["errors"] = {"object": "list", "data": [{"code": b.get("failed_code", "mock_failed"),
                                                            "message": "batch failed (mock)", "param": None,
                                                            "line": None}]}
        elif final == "expired":
            keep = lines[: len(lines) // 2]
        else:
            keep = lines
        out, err = [], []
        for x in keep:
            d = json.loads(x)
            cid = d["custom_id"]
            base = cid.split("-r")[0]
            if base in set(b.get("error_ids", [])) and not cid.endswith("-r2"):
                err.append(json.dumps({"id": f"req_{cid}", "custom_id": cid, "response": {"status_code": 500, "body":
                                       {"error": {"message": "mock server error", "code": "server_error"}}},
                                       "error": None}))
                continue
            out.append(json.dumps(self.answer(d, b)))
        if final == "expired":
            for x in lines[len(lines) // 2:]:
                cid = json.loads(x)["custom_id"]
                err.append(json.dumps({"id": f"req_{cid}", "custom_id": cid, "response": None,
                                       "error": {"code": "batch_expired", "message": "expired (mock)"}}))
        for kind, rows in (("output", out), ("error", err)):
            if rows:
                fid = f"file-mock{len(s['files']) + 1:05d}"
                (self.root / "files" / fid).write_text("\n".join(rows) + "\n", encoding="utf-8")
                s["files"][fid] = dict(name=f"{bt['id']}-{kind}.jsonl")
                bt[f"{kind}_file_id"] = fid
        bt["status"] = final
        bt["request_counts"] = dict(total=len(lines), completed=len(out), failed=len(err))
        if final == "failed" and "failed_counts" in b:
            bt["request_counts"] = None if b["failed_counts"] is None else dict(b["failed_counts"])
        if final == "failed" and b.get("failed_files"):
            fid = f"file-mock{len(s['files']) + 1:05d}"
            (self.root / "files" / fid).write_text("\n", encoding="utf-8")
            s["files"][fid] = dict(name=f"{bt['id']}-error.jsonl")
            bt["error_file_id"] = fid

    def answer(self, req: dict, b: dict) -> dict:
        cid = req["custom_id"]
        base = cid.split("-r")[0]
        content = req["body"]["messages"][0]["content"]
        h = int(hashlib.sha256(cid.encode()).hexdigest()[:8], 16)
        text, finish, refusal, ct = ("Correct" if h % 2 else "Incorrect"), "stop", None, int(b.get("completion_tokens", 1))
        if base in set(b.get("truncate_ids", [])):
            text, finish, ct = "The assertion " + "is " * 30, "length", L.OUTPUT_CAP
        if base in set(b.get("over_cap_ids", [])):
            ct = 40
        if base in set(b.get("refuse_ids", [])):
            text, refusal = None, "I can't help with that."
        usage = {"prompt_tokens": mock_tokens(content) + int(b.get("framing", 7)), "completion_tokens": ct,
                 "total_tokens": 0}
        if b.get("reasoning_tokens") is not None:
            usage["completion_tokens_details"] = {"reasoning_tokens": int(b["reasoning_tokens"])}
        body = {"id": f"chatcmpl-{cid}", "object": "chat.completion", "model": b.get("served_model", L.MODEL_ID),
                "system_fingerprint": b.get("system_fingerprint", "fp_mock01"),
                "choices": [{"index": 0, "finish_reason": finish,
                             "message": {"role": "assistant", "content": text, "refusal": refusal}}],
                "usage": usage}
        return {"id": f"batch_req_{cid}", "custom_id": cid, "response": {"status_code": 200, "body": body},
                "error": None}


def mock_error(kind: str, call: str = "call") -> Exception:
    """The pinned SDK's own exception for `kind` ("500".."504", "400", "404", "429", "timeout", "connection"), built
    from local request / response objects: nothing is sent anywhere. Only the mock provider and tests use it."""
    import openai
    from openai._exceptions import httpx2   # the HTTP package the pinned SDK builds its errors from
    req = httpx2.Request("GET", f"{L.BASE_URL}/mock/{call}")
    if kind == "timeout":
        return openai.APITimeoutError(request=req)
    if kind == "connection":
        return openai.APIConnectionError(message="Connection error. (mock)", request=req)
    status = int(kind)
    cls = {400: openai.BadRequestError, 404: openai.NotFoundError, 429: openai.RateLimitError}.get(
        status, openai.InternalServerError if status >= 500 else openai.APIStatusError)
    return cls(f"Error code: {status} (mock {call})", response=httpx2.Response(status, request=req), body=None)


def mock_tokens(text: str) -> int:
    """The mock's tokenizer (4 characters per token, rounded up); used for both the plan and the mock's usage."""
    return max(1, math.ceil(len(text) / 4))


# ----------------------------------------------------------------------------------------------- synthetic sample
def synthetic_sample(n_repos: int = 3, per_cell: int = 6, rq2_per_variant: int = 12) -> tuple[list[dict], list[dict]]:
    """(manifest rows, items) of a small made-up sample with the shape of the real one: n_repos repositories x the
    four RQ1 scenarios x per_cell records, and the three RQ2 variants x rq2_per_variant records (repository
    gitbug_java). Text is generated, not taken from the package."""
    rows, items = [], []

    def add(repo, scen, k):
        iid = f"{repo}|{scen}|{k}"
        rank = hashlib.sha256(f"mock|{iid}".encode()).hexdigest()[:16]
        it = dict(id=iid, repo=repo, scenario=scen, label="correct" if scen.endswith("CA") or scen.startswith("RQ2")
                  else "incorrect", cut=f"class C{k} {{ int f() {{ return {k}; }} }}" * (1 + k % 3),
                  docstring=f"/** returns {k} */", mut=f"int f() {{ return {k}; }}",
                  tp=f"@Test void t{k}() {{ C{k} c = new C{k}();", assertion=f"assertEquals({k}, c.f());")
        r = dict(id=iid, repo=repo, scenario=scen, label=it["label"], ordinal=str(k), rank=rank, content_sha="mock",
                 **{f"chars_pv{pv}": str(len(L.render_request(it, pv))) for pv in L.PVS})
        rows.append(r)
        items.append(it)

    for i in range(n_repos):
        for scen in L.RQ1:
            for k in range(per_cell):
                add(f"repo{i}", scen, k)
    for scen in L.RQ2:
        for k in range(rq2_per_variant):
            add("gitbug_java", scen, k)
    for i, r in enumerate(rows):
        r["idx"] = i
        items[i]["idx"] = i
    return rows, items
