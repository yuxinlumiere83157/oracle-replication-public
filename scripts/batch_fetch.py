"""Fetch the results of a batch whose run did not log them, or mark it abandoned (READY-ORACLE-REV, FR-READY-ORACLE
finding 4). Needed before `RESUME=1` when a sub-run's batch id is not finished (scripts/paid_batch.py refuses the
resume until then): a crash or an interrupted run leaves the batch running at the provider, which completes and bills
it, while the run's logs never get its outputs (refusals included).

  .venv/bin/python -I scripts/batch_fetch.py <sub-run run dir> --batch-id <id>            # fetch (after it ended)
  .venv/bin/python -I scripts/batch_fetch.py <sub-run run dir> --batch-id <id> --abandon "<reason>"

fetch    only an id listed in <run>/batch_ids.jsonl; asks the provider (Anthropic Message Batches: retrieve + results;
         retrieval is not billed; the SDK reads its key from the environment of this process, the script never reads
         or prints it) and writes <run>/fetched_batches/<id>.jsonl (one raw result per line, refusals and errors as
         returned) and <id>.summary.json (counts by result type, tokens, cost computed at ops/budget.yaml prices with
         the Batches discount, per request tier, cache writes and reads priced apart: CACHEWRITE-FIX, D30); then a `fetched` event in <run>/batch_events.jsonl. Its cost enters
         the next settlement row of the sub-run (oracle_cls.paid.settle). A batch still processing -> exit 2.
abandon  no network: an `abandoned` event with the reason (use it only when the provider shows the batch was never
         created, canceled before any request ran, or cannot be retrieved). Its recorded estimate stays in the ledger
         (the settlement keeps it: its cost is unknown, not zero).
Mock ids (`mockbatch-...`) and `nobatch-...` rows have no provider batch: only --abandon applies.
Not run in READY-ORACLE-REV (no network before 2026-11-20); the offline path is tested with a stand-in client
(tests/test_ready_oracle_rev.py).

READY-ORACLE-REV2 (FR2-READY-ORACLE findings 1, 8):
  rows     every fetched result is mapped to its sample through <run>/batch_requests.jsonl (custom id -> item id, PV;
           written by the runner before the batch was created) and scored with Inspect's own message conversion and
           the task's own scorer (oracle_cls.fetched.score_result) into <run>/fetched_batches/<id>.rows.jsonl, rows
           marked source=fetched. They are data: the first draw of a request is the datum; `RESUME=1` never re-sends a
           request with a fetched non-error result (oracle_cls.paid.remaining_requests; runner keyed mode). Results
           whose custom id is not in the map are counted (`unmapped_succeeded`) and make `RESUME=1` refuse (exit 4).
  served   the served ids of the succeeded results are recorded; one that is not the requested id (or the id plus
           -YYYYMMDD), or a missing id, fails the fetch with exit 3 (the rows and the cost are still written, so the
           settlement counts the batch; the resume then stops with exit 3: no substitution).
PAID-FORMAT (DD-103, review C2): a fetch scores the results with this checkout's prompt rendering, so it is refused
(exit 4, before the SDK is loaded) when the checkout's TEMPLATE_VERSION or template_sha256() differs from the one
recorded for the sub-run (its plan row in <batch dir>/batch_result.json, else the run's run_manifest.json) or when
none is recorded. --abandon does not score anything and is not checked.
X-FORMAT-BUILD (DD-122, D29): an exploratory sub-run (template cls-x1 in its plan row or run_manifest.json) is checked
against the cls-x1 template and its results are scored by rule x1 (oracle_cls.xfmt.score_result_x).
Exit codes: 0 done; 2 batch not ended yet; 3 served-model mismatch in the fetched results; 4 bad input (id not in this
run, mock id without --abandon, no SDK, template of the sub-run not the checkout's).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import batches as B  # noqa: E402
from oracle_cls import fetched as F  # noqa: E402
from oracle_cls import paid  # noqa: E402


def _dump(o) -> dict:
    if hasattr(o, "model_dump"):
        return o.model_dump(mode="json")
    if hasattr(o, "to_dict"):
        return o.to_dict()
    return dict(o)


def run_ids(run: Path) -> list[str]:
    p = run / "batch_ids.jsonl"
    return [json.loads(x)["batch_id"] for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] \
        if p.exists() else []


def price_key(prices: dict | None, served: str | None) -> str | None:
    """budget.yaml model key for a served model id (the longest key it starts with)."""
    keys = sorted((prices or {}).get("models", {}), key=len, reverse=True)
    return next((k for k in keys if served and served.startswith(k)), None)


def batch_created_at(run: Path, batch_id: str) -> str | None:
    """When the batch was created (its batch_ids.jsonl row): the draw time of its fetched rows (first draw = datum)."""
    p = run / "batch_ids.jsonl"
    for x in (p.read_text(encoding="utf-8").splitlines() if p.exists() else []):
        if x.strip() and json.loads(x).get("batch_id") == batch_id:
            return json.loads(x).get("t")
    return None


def requested_model(run: Path, meta: dict) -> str | None:
    """Short name of the model the run requested: request-map meta, else the batch's batch_result.json."""
    if meta.get("requested"):
        return meta["requested"]
    br = run.parent.parent / "batch_result.json"
    if br.exists():
        return paid.short_name(json.loads(br.read_text(encoding="utf-8")).get("model") or "") or None
    return None


def fetch(run: Path, batch_id: str, client, prices: dict | None, score=None) -> tuple[int, dict]:
    """score (X-FORMAT-BUILD): the row scorer, default oracle_cls.fetched.score_result (registered); an exploratory
    cls-x1 sub-run is scored with oracle_cls.xfmt.score_result_x (rule x1). Retrieve one ended batch through `client` (the Anthropic SDK client, or a stand-in with the same two calls),
    keep the raw results, score every result into a sample row (READY-ORACLE-REV2 finding 1) and check the served
    model ids (finding 8)."""
    api = client.messages.batches
    info = api.retrieve(batch_id)
    status = getattr(info, "processing_status", None)
    if status != "ended":
        return 2, dict(batch_id=batch_id, processing_status=status, note="not ended yet: fetch again later")
    dest = run / "fetched_batches"
    dest.mkdir(parents=True, exist_ok=True)
    reqs, meta = F.load_request_map(run)
    items = F.run_items(run, meta)
    want = requested_model(run, meta)
    eval_model = meta.get("eval_model") or (f"anthropic/{want}" if want else None)
    drawn_at = batch_created_at(run, batch_id)
    by_type: dict[str, int] = {}
    per_req: list[tuple[int, int, int, int]] = []   # (all input, billed output, cache writes, cache reads)
    served_all: list[str | None] = []
    rows: list[dict] = []
    unmapped = dict(succeeded=0, other=0)
    with open(dest / f"{batch_id}.jsonl", "w", encoding="utf-8") as f:
        for r in api.results(batch_id):
            d = _dump(r)
            f.write(json.dumps(d) + "\n")
            res = d.get("result") or {}
            kind = res.get("type", "unknown")
            by_type[kind] = by_type.get(kind, 0) + 1
            msg = res.get("message") or {}
            u = msg.get("usage") or {}
            if kind == "succeeded":
                served_all.append(msg.get("model"))
                if u:
                    # CACHEWRITE-FIX (D30): all input for the tier and the summary; cache writes and reads priced apart
                    cw, cr = int(u.get("cache_creation_input_tokens") or 0), int(u.get("cache_read_input_tokens") or 0)
                    tin = int(u.get("input_tokens") or 0) + cr + cw
                    per_req.append((tin, int(u.get("output_tokens") or 0), cw, cr))
            m = reqs.get(str(d.get("custom_id")))
            if not m or m.get("id") is None or str(m["id"]) not in items or m.get("pv") is None:
                unmapped["succeeded" if kind == "succeeded" else "other"] += 1
                continue
            rows.append((score or F.score_result)(d, items[str(m["id"])], int(m["pv"]), eval_model, batch_id, drawn_at))
    served = sorted({str(x) for x in served_all})
    # without a known requested model nothing can be checked, and nothing is scored either (no request map): the
    # results then count as unmapped and RESUME=1 refuses (exit 4) until they are attributed
    mismatch = sorted({str(x) for x in served_all if not paid.served_model_ok(x, want)}) if want else []
    served_one = next((x for x in served_all if x), None)
    key = price_key(prices, served_one) or price_key(prices, want)
    computed = paid.cost_from_tokens(prices, key, 0, 0, True, per_request=per_req) if key else None
    with open(dest / f"{batch_id}.rows.jsonl", "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    oc: dict[str, int] = {}
    for row in rows:
        oc[row["outcome"]] = oc.get(row["outcome"], 0) + 1
    summ = dict(batch_id=batch_id, fetched_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                processing_status=status, results=sum(by_type.values()), by_type=by_type, served_model=served_one,
                served_models=served, requested=want, served_mismatch=mismatch,
                served_check="ok" if want and not mismatch else ("MISMATCH" if mismatch else
                                                                 "not possible: requested model unknown"),
                input_tokens=sum(r[0] for r in per_req), billed_output_tokens=sum(r[1] for r in per_req),
                computed=computed if computed is not None else dict(usd=None, note="no price for the served model"),
                rows_file=f"fetched_batches/{batch_id}.rows.jsonl", rows=len(rows), outcomes=oc,
                refusals=sum(1 for row in rows if row["outcome"] == "refusal"),
                unmapped_succeeded=unmapped["succeeded"], unmapped_other=unmapped["other"],
                drawn_at=drawn_at, request_map=bool(reqs))
    (dest / f"{batch_id}.summary.json").write_text(json.dumps(summ, indent=1) + "\n", encoding="utf-8")
    paid.append_event(run, batch_id=batch_id, event="fetched", results=summ["results"], by_type=by_type,
                      file=f"fetched_batches/{batch_id}.jsonl", rows=len(rows),
                      unmapped_succeeded=unmapped["succeeded"], served_mismatch=mismatch)
    return (3 if mismatch else 0), summ


def is_x(run: Path) -> bool:
    """X-FORMAT-BUILD (DD-122, D29): the sub-run is an exploratory cls-x1 run (its run_manifest.json or plan row)."""
    from oracle_cls.template_versions import run_template
    br = run.parent.parent / "batch_result.json"
    row = (json.loads(br.read_text(encoding="utf-8")).get("plan_rows") or {}).get(run.parent.name) \
        if br.exists() else None
    return (row or {}).get("template_version") == "cls-x1" or run_template(run)[0] == "cls-x1"


def template_problem(run: Path) -> str | None:
    """The sub-run's recorded template against this checkout's (oracle_cls.batches.subrun_template_problem; an X
    sub-run against the cls-x1 template, oracle_cls.xfmt.x_subrun_template_problem)."""
    br = run.parent.parent / "batch_result.json"
    row = None
    if br.exists():
        row = (json.loads(br.read_text(encoding="utf-8")).get("plan_rows") or {}).get(run.parent.name)
    if is_x(run):
        from oracle_cls import xfmt
        return xfmt.x_subrun_template_problem(row, run)
    return B.subrun_template_problem(row, run)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", help="sub-run run dir (<batch dir>/<sub-run>/run)")
    ap.add_argument("--batch-id", required=True)
    ap.add_argument("--abandon", default=None, metavar="REASON", help="mark the id abandoned instead of fetching")
    a = ap.parse_args(argv)
    run = Path(a.run) if Path(a.run).is_absolute() else ROOT / a.run
    if a.batch_id not in run_ids(run):
        print(f"refusing: {a.batch_id} is not in {run / 'batch_ids.jsonl'}", file=sys.stderr)
        return 4
    if a.abandon is not None:
        if not a.abandon.strip():
            print("refusing: --abandon needs a reason", file=sys.stderr)
            return 4
        paid.append_event(run, batch_id=a.batch_id, event="abandoned", reason=a.abandon.strip())
        print(json.dumps(dict(batch_id=a.batch_id, abandoned=True, reason=a.abandon.strip())))
        return 0
    if a.batch_id.startswith(("mockbatch-", "nobatch-")):
        print(f"refusing: {a.batch_id} has no provider batch to fetch (use --abandon '<reason>')", file=sys.stderr)
        return 4
    tp = template_problem(run)
    if tp:
        print(f"refusing: {run}: {tp}", file=sys.stderr)
        return 4
    try:
        import anthropic  # noqa: PLC0415
    except ImportError:
        print("refusing: the anthropic SDK is not installed in this environment", file=sys.stderr)
        return 4
    client = anthropic.Anthropic()  # key from this process's environment (never read or printed here)
    try:
        score = None
        if is_x(run):  # X-FORMAT (D29): rule x1 / x_accuracy rows, never the registered d2 scorer
            from oracle_cls.xfmt import score_result_x as score
        rc, summ = fetch(run, a.batch_id, client, paid.load_prices(paid.workspace_ops(ROOT)), score=score)
    except ValueError as e:  # e.g. the items file differs from the run's request map
        print(f"refusing: {e}", file=sys.stderr)
        return 4
    print(json.dumps(summ, indent=1))
    if rc == 3:
        print(f"served model mismatch in the fetched results: requested {summ.get('requested')}, served "
              f"{summ.get('served_mismatch')} (no substitution: the resume stops with exit 3)", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
