"""Fetched batch results as sample rows (READY-ORACLE-REV2, FR2-READY-ORACLE finding 1). No network access here.

Problem (review finding 1): a batch whose results never reached the run's logs (crash with the batch in flight, or
Inspect failing a provider-completed batch "obtaining results") is billed in full; `scripts/batch_fetch.py` retrieves
its results, but they used to stay in a side directory, so `RESUME=1` re-sent every request of the batch: the first
answers (refusals included) never became data and the sub-run was paid twice.

Now the fetched results ARE the data:
  request map   every request a paid run puts into a provider batch is written to <run>/batch_requests.jsonl BEFORE
                the batch is created: custom id -> (item id, PV), resolved from the sha256 of the request's prompt text
                against the run's own items x PVs (`RequestMap`; real runs: `install_anthropic_hook` wraps Inspect's
                AnthropicBatcher._create_batch; the offline mock writes the same rows when it announces its batch).
  scoring       scripts/batch_fetch.py maps each fetched result to its sample through that map and scores it with
                Inspect's own Anthropic message conversion (`model_output_from_message`) and the task's own scorer
                (`oracle_cls.task.oracle_accuracy`, decoder d2): one row per result, the same fields as
                `aggregate.sample_rows`, marked source=fetched, written to <run>/fetched_batches/<id>.rows.jsonl.
                errored / expired / canceled results are rows with outcome "error" (transport failures, not data).
  first draw    for every (item id, PV) the datum is its FIRST non-error draw (earliest `drawn_at`; a fetched row is
                drawn when its batch was created). `merge_rows` keeps it and reports any later non-error draw as a
                second draw (never used; with this module a resume does not produce one).
  done keys     `done_keys` = keys with a non-error row in samples.tsv or in a fetched rows file; resumes send only the
                other keys (oracle_cls.paid.remaining_requests, scripts/run_classification.py keyed mode).
"""
from __future__ import annotations

import asyncio
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from .prompt import render

REQUEST_MAP = "batch_requests.jsonl"
FETCH_DIR = "fetched_batches"
Key = tuple[str, int]


def prompt_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def request_text(params: dict) -> str:
    """Prompt text of one Messages API request: the text blocks of its user messages, in order."""
    parts: list[str] = []
    for m in params.get("messages") or []:
        if m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            parts.append(c)
        else:
            for blk in c or []:
                if isinstance(blk, dict) and blk.get("type") == "text":
                    parts.append(blk.get("text") or "")
    return "".join(parts)


def all_keys(items: list[dict], pvs: list[int]) -> list[Key]:
    """Every request key of a run, in send order (PV by PV, items in file order)."""
    return [(str(it["id"]), int(pv)) for pv in pvs for it in items]


class RequestMap:
    """custom id -> (item id, PV) for one run dir, appended to <run>/batch_requests.jsonl."""

    def __init__(self, out: Path, items: list[dict], pvs: list[int], eval_model: str, requested: str,
                 items_path: str, items_sha256: str, render_fn=None):
        # X-FORMAT-BUILD: render_fn = the template the run sends (oracle_cls.xfmt.render_x1 for a cls-x1 run); default
        # the current registered template (unchanged)
        render_ = render if render_fn is None else render_fn
        self.out = Path(out)
        self.lookup: dict[str, list[Key]] = {}
        self.lookup_stripped: dict[str, list[Key]] = {}
        for pv in pvs:
            for it in items:
                text = render_(it, pv)
                self.lookup.setdefault(prompt_sha256(text), []).append((str(it["id"]), int(pv)))
                self.lookup_stripped.setdefault(prompt_sha256(text.strip()), []).append((str(it["id"]), int(pv)))
        self.assigned: set[Key] = set()
        self.meta = dict(kind="meta", eval_model=eval_model, requested=requested, items_path=str(items_path),
                         items_sha256=items_sha256, pvs=list(pvs))
        self._write([dict(self.meta)])

    def resolve(self, text: str) -> Key | None:
        """The key of a prompt text: the first candidate not yet assigned in this invocation (identical prompts of
        different keys are the same request; each gets one), else the first candidate; None if unknown."""
        cands = self.lookup.get(prompt_sha256(text)) or self.lookup_stripped.get(prompt_sha256(text.strip())) or []
        for k in cands:
            if k not in self.assigned:
                self.assigned.add(k)
                return k
        return cands[0] if cands else None

    def request_rows(self, reqs: list[tuple[str, str]], source: str, batch_id: str | None = None) -> list[dict]:
        """reqs = [(custom id, prompt text)] -> rows (written)."""
        rows = []
        for cid, text in reqs:
            k = self.resolve(text)
            rows.append(dict(kind="request", custom_id=cid, id=k[0] if k else None, pv=k[1] if k else None,
                             prompt_sha256=prompt_sha256(text), source=source,
                             **({"batch_id": batch_id} if batch_id else {})))
        self._write(rows)
        return rows

    def key_rows(self, keys: list[Key], ids: list[str], source: str, batch_id: str | None = None) -> list[dict]:
        """Rows for requests whose keys are known (the offline mock)."""
        rows = [dict(kind="request", custom_id=cid, id=k[0], pv=k[1], source=source,
                     **({"batch_id": batch_id} if batch_id else {})) for cid, k in zip(ids, keys)]
        self._write(rows)
        return rows

    def batch_row(self, batch_id: str, custom_ids: list[str], note: str | None = None) -> None:
        self._write([dict(kind="batch", batch_id=batch_id, custom_ids=custom_ids, **({"note": note} if note else {}))])

    def _write(self, rows: list[dict]) -> None:
        t = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        self.out.mkdir(parents=True, exist_ok=True)
        with open(self.out / REQUEST_MAP, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(dict(t=t, **r)) + "\n")


def install_anthropic_hook(rmap: RequestMap) -> None:
    """Write the request map of every Anthropic Message Batch BEFORE the batch is created (so a crash right after the
    create call still leaves the map), then one `batch` row naming the created id. Wraps Inspect's
    AnthropicBatcher._create_batch (inspect-ai 0.3.289); the custom id is computed exactly as Inspect's
    pop_batch_headers does (the request-id header if set, else the request's own uuid) and checked after the call."""
    from inspect_ai.model._providers import _anthropic_batch as ab
    from inspect_ai.model._providers.util.hooks import HttpxHooks

    cur = ab.AnthropicBatcher._create_batch
    orig = getattr(cur, "_oracle_original", cur)

    async def _create_batch(self, batch):  # noqa: ANN001
        reqs = []
        for r in batch:
            eh = r.request.get("extra_headers") or {}
            reqs.append((eh.get(HttpxHooks.REQUEST_ID_HEADER) or r.custom_id, request_text(r.request)))
        rmap.request_rows(reqs, source="anthropic-batcher")
        bid = await orig(self, batch)
        after = [r.custom_id for r in batch]
        rmap.batch_row(bid, after, note=None if after == [c for c, _ in reqs] else
                       "custom ids changed inside _create_batch: the request rows above do not match this batch")
        return bid

    _create_batch._oracle_original = orig  # type: ignore[attr-defined]
    ab.AnthropicBatcher._create_batch = _create_batch


def load_request_map(run: str | Path) -> tuple[dict[str, dict], dict]:
    """(custom id -> request row, latest meta row) of a run dir."""
    p = Path(run) / REQUEST_MAP
    reqs: dict[str, dict] = {}
    meta: dict = {}
    if p.exists():
        for x in p.read_text(encoding="utf-8").splitlines():
            if not x.strip():
                continue
            r = json.loads(x)
            if r.get("kind") == "request":
                reqs[r["custom_id"]] = r
            elif r.get("kind") == "meta":
                meta = r
    return reqs, meta


def run_items(run: str | Path, meta: dict) -> dict[str, dict]:
    """Items of a run by id: <sub-run>/items.jsonl next to the run dir (scripts/paid_batch.py layout), else the items
    path in the request map's meta row; checked against the meta's sha256 when both exist."""
    from .data import load_items
    run = Path(run)
    p = run.parent / "items.jsonl"
    if not p.exists() and meta.get("items_path"):
        p = Path(meta["items_path"])
    if not p.exists():
        return {}
    if meta.get("items_sha256") and hashlib.sha256(p.read_bytes()).hexdigest() != meta["items_sha256"]:
        raise ValueError(f"{p}: sha256 differs from the run's request map (items_sha256 {meta['items_sha256'][:12]}…)")
    return {str(it["id"]): it for it in load_items(p)}


def _error_row(base: dict, kind: str, err) -> dict:
    return dict(base, served_model=None, answer="", outcome="error", decoded=None, decode_rule=None, normalised=None,
                hit=False, refusal=False, refusal_category=None, stop_reason=None, input_tokens=0, output_tokens=0,
                reasoning_tokens=None, error=f"batch result {kind}: {json.dumps(err)[:150]}", fallback=False)


def score_result(result: dict, item: dict, pv: int, eval_model: str, batch_id: str, drawn_at: str | None) -> dict:
    """One fetched batch result (Message Batches results line, as dumped by scripts/batch_fetch.py) -> one sample row
    with the fields of aggregate.sample_rows, scored by the task's own scorer on Inspect's own conversion of the
    message (the same ModelOutput the live path would have produced), marked source=fetched."""
    from anthropic.types import Message
    from inspect_ai.model._providers.anthropic import model_output_from_message
    from inspect_ai.scorer import Target

    from .task import oracle_accuracy

    res = result.get("result") or {}
    kind = res.get("type", "unknown")
    base = dict(log=f"fetched:{batch_id}", model=eval_model, pv=int(pv), id=str(item["id"]), repo=item.get("repo"),
                scenario=item.get("scenario"), label=item.get("label"), prompt_chars=len(render(item, int(pv))),
                source="fetched", batch_id=batch_id, custom_id=result.get("custom_id"), drawn_at=drawn_at)
    if kind != "succeeded":
        return _error_row(base, kind, res.get("error"))
    raw = res.get("message") or {}
    msg = Message.model_validate(raw)
    out, _ = asyncio.run(model_output_from_message(None, None, msg, []))
    sc = asyncio.run(oracle_accuracy()(SimpleNamespace(output=out), Target(item["label"])))
    md = sc.metadata or {}
    u = out.usage
    outcome = md.get("outcome")
    return dict(base, served_model=out.model, answer=sc.answer or "", outcome=outcome, decoded=md.get("decoded"),
                decode_rule=md.get("decode_rule"), normalised=md.get("normalised"),
                hit=bool(sc.value == "C" and outcome == "answered"), refusal=outcome == "refusal",
                refusal_category=md.get("refusal_category"), stop_reason=md.get("stop_reason"),
                input_tokens=int((u.input_tokens or 0) + (u.input_tokens_cache_read or 0)
                                 + (u.input_tokens_cache_write or 0)) if u else 0,
                output_tokens=int(u.output_tokens or 0) if u else 0,
                reasoning_tokens=u.reasoning_tokens if u else None, error=None,
                fallback=any((b or {}).get("type") == "fallback" for b in raw.get("content") or []))


def fetched_rows(run: str | Path) -> list[dict]:
    """Every row scored from fetched batches of a run dir (batch creation order of their files)."""
    rows: list[dict] = []
    for f in sorted((Path(run) / FETCH_DIR).glob("*.rows.jsonl")):
        rows += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    return rows


def _key(r: dict) -> Key:
    return (str(r["id"]), int(r["pv"]))


def _t(s) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def merge_rows(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """(one row per key, later non-error draws). Per (item id, PV): the earliest non-error draw is the datum (by
    `drawn_at`; rows without a time keep their input order behind timed ones of the same key only when compared with
    each other); a key with no non-error draw keeps its last error row. Identical copies of one draw (Inspect copies
    completed samples into a retried log) collapse into one. Order: first appearance of each key."""
    order: list[Key] = []
    best: dict[Key, dict] = {}
    draws: dict[Key, list[dict]] = {}
    for r in rows:
        k = _key(r)
        if k not in best:
            order.append(k)
        if r.get("outcome") == "error":
            if k not in best or best[k].get("outcome") == "error":
                best[k] = r
            continue
        sig = (r.get("drawn_at"), r.get("answer"), r.get("output_tokens"), r.get("input_tokens"), r.get("source"))
        seen = draws.setdefault(k, [])
        if any((d.get("drawn_at"), d.get("answer"), d.get("output_tokens"), d.get("input_tokens"), d.get("source"))
               == sig for d in seen):
            continue
        seen.append(r)
    later: list[dict] = []
    for k, ds in draws.items():
        if not ds:
            continue
        first = ds[0]
        for d in ds[1:]:
            td, tf = _t(d.get("drawn_at")), _t(first.get("drawn_at"))
            if td is not None and tf is not None and td < tf:
                first = d
        best[k] = first
        later += [d for d in ds if d is not first]
    return [best[k] for k in order], later


def samples_tsv_rows(run: str | Path) -> list[dict]:
    p = Path(run) / "samples.tsv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def done_keys(run: str | Path) -> set[Key]:
    """Keys with a non-error result: in the run's samples.tsv (an earlier invocation aggregated it) or scored from a
    fetched batch (READY-ORACLE-REV2 finding 1)."""
    done = {(str(r["id"]), int(r["pv"])) for r in samples_tsv_rows(run)
            if r.get("outcome") and r["outcome"] != "error" and r.get("pv")}
    done |= {_key(r) for r in fetched_rows(run) if r.get("outcome") != "error"}
    return done


def keyed_log_dirs(log_dir: Path) -> list[Path]:
    """Log dirs of keyed invocations (<log dir>-k<n>), in invocation order."""
    log_dir = Path(log_dir)
    ds = [p for p in log_dir.parent.glob(f"{log_dir.name}-k*") if p.is_dir() and p.name[len(log_dir.name) + 2:].isdigit()]
    return sorted(ds, key=lambda p: int(p.name[len(log_dir.name) + 2:]))


def collect_log_rows(log_dirs: list[Path], reader=None) -> tuple[list[dict], list[str]]:
    """Sample rows of every Inspect log in these dirs (aggregate.sample_rows), plus logs that could not be read (a
    crash can leave an incomplete log: its requests are then missing, i.e. still to send or fetched). reader
    (X-FORMAT-BUILD): the row reader of a cls-x1 run (oracle_cls.xfmt.sample_rows_x); default aggregate.sample_rows."""
    from inspect_ai.log import list_eval_logs

    from .aggregate import sample_rows as _registered_reader
    sample_rows = _registered_reader if reader is None else reader
    rows: list[dict] = []
    problems: list[str] = []
    for d in log_dirs:
        if not Path(d).exists():
            continue
        infos = sorted(list_eval_logs(str(d), recursive=False), key=lambda i: str(i.name))
        for info in infos:
            try:
                rows += sample_rows(info.name)
            except Exception as e:  # noqa: BLE001 - an unreadable log is reported, never fatal
                problems.append(f"{info.name}: {type(e).__name__}: {str(e)[:120]}")
    return rows, problems


def load_keys(path: str | Path) -> list[Key]:
    return [(str(i), int(pv)) for i, pv in json.loads(Path(path).read_text(encoding="utf-8"))]
