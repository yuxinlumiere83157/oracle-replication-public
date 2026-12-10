"""Run the Inspect AI classification task (PV1-3) on an items JSONL, aggregate, write a run manifest.

Examples
  # mock pipeline (no network): deterministic mock answers exercising decoder + refusal handling
  .venv/bin/python -I scripts/run_classification.py --items tests/fixtures/smoke_items.jsonl \
      --model mock --out runs/<date>/smoke-<time> --task-id P4 --split smoke

  # local open model (pinned HF revision, offline once downloaded)
  .venv/bin/python -I scripts/run_classification.py --items <items.jsonl> --model hf-local \
      --hf-repo Qwen/Qwen2.5-Coder-1.5B-Instruct --hf-revision <sha> --out runs/<date>/local-qwen

  # B-LADDER Claude tier (P10): print the exact command and the budget-plan item, no model call
  .venv/bin/python -I scripts/run_classification.py --items runs/2026-11-13/pilot_paired_items.jsonl \
      --model anthropic/claude-opus-5-5 --pvs 1,2,3 --out runs/<date>/pilot-claude-opus-5-5 \
      --log-dir logs/pilot/claude-opus-5-5 --task-id P10-pilot --dry-run

  # same run on the offline mock, exercising the paid code path (eval-set, batch flag, fixed Opus settings,
  # refusal with stop_details.category, thinking tokens) without any network call
  ... --model mock --mock-as anthropic/claude-opus-5-5 --eval-set ...

Paid models (`anthropic/...` in oracle_cls/settings.py) run only with `--approval <workspace>/ops/budget_approvals/
<task>-<ts>.json` written by `ops/budget_check.py check` (approved, < 6 h old, same task, one row of this model
covering the request count, bound to this run: run id = resolved --out dir, sha256 of --items, max_tokens ceiling,
PVs, effort) that has not been used before; otherwise the script exits 5 before any model is constructed. The
approval row is marked used in <ops>/ledger/used_approvals.jsonl before the model exists, so every approval row
licenses exactly one run (XR-ORACLE F3). `--max-tokens` may only lower the approved ceiling; `--temperature` and
`--no-record-batches` are refused for paid models (F3, F7); a $P15_OPS naming a non-sandbox config other than the
workspace ops/ is refused (F2). Paid runs always use Inspect eval-set (resumable: completed samples are not re-sent;
a resumed run needs a fresh approval), Message Batches (`--batch`, default on), no fallback models, fixed settings
from oracle_cls/settings.py (temperature never sent to Claude). Batch ids are appended to <out>/batch_ids.jsonl as
soon as Inspect creates them and recorded in the workspace ledger (always for paid runs; ops/budget_check.py
refuses duplicates).

READY-ORACLE-REV (FR-READY-ORACLE review): every batch lifecycle line goes to <out>/batch_events.jsonl (created,
provider completed, failed, create retried, run ended); a run is "partial" (exit 2) when a PV log did not succeed,
when >= 2% of the requests errored (Inspect's fail_on_error gets the same fraction with continue_on_fail, so such a
log ends with status "error" and a `--resume` re-sends exactly its errored samples), when a model x PV x scenario cell
has no non-error sample, or when samples are missing; a paid (or --mock-as) run whose non-error samples report a
served model id other than the requested one ends "failed" (exit 4); `model.fallbacks_enabled` is read from the
logs (configured fallback models or any sample served through a fallback), never written as a constant; the cost
computed from tokens prices each request at its own tier (Haiku long context). A resumed paid run needs an approval
row covering only the requests it still has to send (oracle_cls.paid.remaining_requests).

READY-ORACLE-REV2 (FR2-READY-ORACLE round-2 review):
  request map  every batched request of a paid / --mock-as run is written to <out>/batch_requests.jsonl (custom id ->
               item id, PV) before its batch is created (oracle_cls.fetched), so scripts/batch_fetch.py can score a
               fetched batch into sample rows (finding 1).
  keyed mode   `--only-keys <json>` (a canary tranche from scripts/paid_batch.py), and every `--resume` of a run dir
               that holds fetched rows or keyed logs, send an explicit key set with a plain Inspect eval into
               <log dir>-k<n> (one attempt); the run's rows are then merged over all its logs and fetched batches
               (first draw = datum). A key with a fetched result is never re-sent. Nothing left to send -> no approval
               is needed, no model is constructed, the run is only re-aggregated. Keys outside a tranche are "pending by
               design": the run stays "partial" but the invocation exits 0 when its own requests completed (finding 1,
               2b).
  served model the requested id or the id plus a -YYYYMMDD suffix only; a non-error sample without a served id is a
               mismatch (finding 8).
  cost         computed_from_tokens covers the rows drawn through this run's logs; fetched batches are priced from
               their raw results (`cost.fetched_usd`, oracle_cls.paid.fetched_cost) and settled separately.
ORACLE-NONCL-PREP (DD-006 as applied after DD-006-REV; oracle_cls/noncl.py):
  comparator   the non-Claude comparator sends `deepseek/deepseek-flash` (the retired placeholder deepseek-chat is never
               sent); it runs with log_model_api=True, so the raw response of every request is kept and its
               system_fingerprint lands in samples.tsv (column `system_fingerprint`) and in run_manifest.json
               (`model.system_fingerprints`); every logged request is checked against the fixed request (no
               safety_check / tools / tool_choice / response_format / top_p; `model.request_check`); connections are
               capped at noncl.MAX_CONNECTIONS; the manifest says "temperature 0.1 sent" (no documented server mapping).
  mock         `--model mock --mock-as deepseek/deepseek-flash` runs on the `mockcompat` model API
               (oracle_cls/mock_compat.py): mockllm answers plus a raw response in the provider's documented shape, so the
               capture path runs offline; `--mock-fingerprint` sets its system_fingerprint, `--mock-rate-limit SHARE`
               answers that share of requests with three simulated 429s first (retried by Inspect, not errors).
Exit codes: 0 completed (or: this invocation's requests completed, the rest pending by design); 2 partial; 3
run_manifest invalid; 4 served model mismatch (paid path) or, for the comparator, a request not as fixed; 5 refused.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# mock answers exercise every outcome: one-word answers, strings pending human audit ("Maybe", "No issues" -
# d1 decoded the latter as incorrect), a refusal and a truncated answer (stop_reason max_tokens). The mock run
# is expected to FAIL the decode gate (pending strings, parse-fail > 5%): it shows the gate works. Transport errors
# are opt-in since READY-ORACLE-REV (`--mock-errors SHARE`): a run with >= 2% errors is partial (exit 2), so the
# default mock (smoke, ready-check) has none and the error paths are tested with explicit shares (tests).
MOCK_ANSWERS = ["Correct", "Incorrect", "True.", "False", "**Correct**", "incorrect", "Maybe", "<REFUSAL>",
                "Correct.", "No issues", "<TRUNCATED>", "false"]
# --mock-as <claude tier>: refusals carry an Anthropic-style stop_details category (as the Messages API /
# Batches results do: HTTP 200, stop_reason "refusal", stop_details.category) and thinking tiers report
# reasoning tokens inside the billed output tokens, so the per-sample token and refusal fields are exercised.
MOCK_REFUSAL_CATEGORIES = ["cyber", "reasoning_extraction", None]
# X-FORMAT-BUILD (DD-122, D29; exploratory, template cls-x1): mock answers of the X runs (`--template cls-x1`). "clean"
# replies all decode under rule x1 (one word, a final "Answer: <word>" line after reasoning, bold, punctuation), so a
# clean mock X run passes its X-gate; "mixed" adds unparsed replies, a refusal and a truncation, so the gate fails.
MOCK_X_ANSWERS = {
    "clean": ["Correct", "Incorrect", "Answer: Correct", "The assertion checks the return value.\n\nAnswer: Incorrect",
              "**Answer: Correct**", "answer: incorrect", "False", "Reasoning line.\nAnswer: Correct."],
    "mixed": ["Correct", "Incorrect", "Answer: Correct", "The assertion checks the return value.\n\nAnswer: Incorrect",
              "**Answer: Correct**", "answer: incorrect", "False", "Reasoning line.\nAnswer: Correct.", "Maybe",
              "Answer: Correct because x", "<REFUSAL>", "<TRUNCATED>"],
}


def mock_outputs(as_model: str | None = None, thinking: bool = False, announce_batch: int = 0,
                 errors: float = 0.0, served_as: str | None = None, crash_after_create: bool = False,
                 state: dict | None = None, request_map=None, planned: list | None = None, compat: bool = False,
                 fingerprint: str | None = None, rate_limit: float = 0.0, answers: list[str] | None = None):
    """answers (X-FORMAT-BUILD): the answer list to draw from (default MOCK_ANSWERS). announce_batch > 0: on the first request, announce one simulated batch of that many requests through
    Inspect's batch log (the hook the real Batcher uses), so batch-id capture and ledger recording run offline.
    Simulated ids start with `mockbatch-` and only ever reach a sandbox ledger (run_classification refuses
    recording a mock into the workspace ledger). Test hooks (READY-ORACLE-REV): errors = share of requests that raise
    a transport error (>= 1: all; deterministic per prompt); served_as = model id the outputs report (served-model
    mismatch); crash_after_create = the process dies right after the batch id is announced (a crash with a batch in
    flight). state collects the announced ids and the number of requests answered. request_map / planned
    (READY-ORACLE-REV2 finding 1): when the batch is announced, the request map gets one row per planned request key
    (custom id `<batch id>-r<n>`), as the real AnthropicBatcher hook writes before its create call, so a mock batch can
    be fetched and scored offline with a stand-in client. compat (ORACLE-NONCL-PREP, the DeepSeek comparator on the
    `mockcompat` model API): refusals carry no category (the provider gives none), every output carries a raw response
    in the provider's documented shape with system_fingerprint = fingerprint, and a share rate_limit of the prompts
    (deterministic per prompt) is answered only after three simulated 429s."""
    import uuid

    from inspect_ai.model import ModelOutput, ModelUsage, StopDetails

    served = served_as or (as_model.split("/", 1)[1] if as_model else "mockllm/model")
    pending = {"announce": announce_batch}
    state = state if state is not None else {}
    state.setdefault("ids", [])
    state.setdefault("calls", 0)
    state.setdefault("rate_limited", {})

    def gen(input, tools, tool_choice, config):  # noqa: A002
        if pending["announce"]:
            from inspect_ai.model._providers.util.batch_log import log_batch
            bid = f"mockbatch-{uuid.uuid4().hex[:12]}"
            if request_map is not None and planned:
                cids = [f"{bid}-r{i:05d}" for i in range(len(planned))]
                request_map.key_rows(list(planned), cids, source="mock", batch_id=bid)
                request_map.batch_row(bid, cids)
            log_batch(f"Created batch {bid} with {pending['announce']} requests")
            state["ids"].append(bid)
            pending["announce"] = 0
            if crash_after_create:
                os._exit(9)  # simulated hard crash: the batch id is recorded, its results never reach the logs
        text = "".join(m.text for m in input)
        h = int(hashlib.sha256(text.encode()).hexdigest(), 16)
        if compat and rate_limit and ((h >> 96) % 10_000) < rate_limit * 10_000:
            from oracle_cls.mock_compat import MockRateLimitError
            seen = state["rate_limited"].get(h, 0)
            if seen < 3:
                state["rate_limited"][h] = seen + 1
                raise MockRateLimitError("mock HTTP 429: rate limit reached")
        state["calls"] += 1
        pool = answers or MOCK_ANSWERS
        ans = pool[h % len(pool)]
        if errors >= 1 or ((h >> 64) % 10_000) < errors * 10_000:
            raise RuntimeError("mock transport error")
        if ans == "<REFUSAL>":
            cat = MOCK_REFUSAL_CATEGORIES[(h // 7) % len(MOCK_REFUSAL_CATEGORIES)] if as_model else None
            sd = StopDetails(type="refusal", category=cat) if (as_model and not compat) else None
            out = ModelOutput.from_content(model=served, content="", stop_reason="content_filter", stop_details=sd)
        elif ans == "<TRUNCATED>":
            out = ModelOutput.from_content(model=served, content="The assertion", stop_reason="max_tokens")
        else:
            out = ModelOutput.from_content(model=served, content=ans)
        if as_model:
            think = (100 + h % 400) if thinking else 0
            n_in = max(1, len(text) // 4)
            out.usage = ModelUsage(input_tokens=n_in, output_tokens=think + 2, total_tokens=n_in + think + 2,
                                   reasoning_tokens=think or None)
        if compat:
            from oracle_cls.mock_compat import RAW_KEY, raw_response
            out.metadata = {RAW_KEY: raw_response(out, served, fingerprint)}
        return out

    return gen


def batch_ids_from(out: Path) -> list[str]:
    """All batch ids created for this run dir (including earlier invocations of a resumed run)."""
    p = out / "batch_ids.jsonl"
    if not p.exists():
        return []
    return [json.loads(x)["batch_id"] for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git_info() -> tuple[str, bool]:
    """HEAD commit and whether tracked code/docs differ from it (run outputs under runs/ are ignored)."""
    try:
        c = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        d = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", ".", ":(exclude)runs"], capture_output=True, text=True).stdout
        return c or "0000000", bool(d.strip())
    except OSError:
        return "0000000", True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", required=True)
    from oracle_cls.settings import MODEL_SETTINGS
    ap.add_argument("--model", choices=sorted(MODEL_SETTINGS), required=True)
    ap.add_argument("--mock-as", default=None, help="with --model mock: use this paid model's fixed settings and "
                    "Anthropic-like mock outputs (offline check of the paid path)")
    ap.add_argument("--eval-set", action="store_true", help="use inspect eval_set (always on for paid models)")
    ap.add_argument("--log-dir", default=None, help="eval-set / log directory (default <out>/logs)")
    ap.add_argument("--batch", action=argparse.BooleanOptionalAction, default=None,
                    help="Message Batches (default: on for paid models and --mock-as, off otherwise)")
    ap.add_argument("--approval", default=None, help="ops/budget_approvals/<task>-<ts>.json (paid models; with "
                    "--mock-as it is checked the same way, against a sandbox ops dir)")
    ap.add_argument("--approval-item", default=None, help="sub-run name of the approval row this run uses "
                    "(multi-run batches from scripts/paid_batch.py)")
    ap.add_argument("--effort-profile", default=None, choices=["low", "medium", "high"],
                    help="effort-sweep settings (oracle_cls.settings.effort_profile: thinking on at this effort)")
    ap.add_argument("--workspace", default="oracle")
    ap.add_argument("--record-batches", action=argparse.BooleanOptionalAction, default=None,
                    help="record created batch ids in the workspace ledger (always on for paid models: "
                    "--no-record-batches is refused there)")
    ap.add_argument("--resume", action="store_true", help="paid/eval-set runs: continue an existing --out dir")
    ap.add_argument("--dry-run", action="store_true", help="print the exact command and the budget-plan item; "
                    "no model is constructed or called")
    ap.add_argument("--hf-repo", default="Qwen/Qwen2.5-Coder-1.5B-Instruct")
    ap.add_argument("--hf-revision", default=None)
    ap.add_argument("--hf-dtype", default="bfloat16")
    ap.add_argument("--device", default=None)
    ap.add_argument("--pvs", default="1,2,3", help="comma list of 1,2,3 and/or 0 (no-code control)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--temperature", type=float, default=None, help="default: oracle_cls/settings.py")
    ap.add_argument("--max-tokens", type=int, default=None, help="default: oracle_cls/settings.py")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--task-id", default="P4")
    ap.add_argument("--split", default="smoke", choices=["development", "validation", "exploratory", "smoke", "n/a"])
    ap.add_argument("--notes", default="")
    # offline test hooks of the mock (READY-ORACLE-REV); refused with any other model
    ap.add_argument("--mock-errors", type=float, default=0.0, help="mock only: share of requests that raise a "
                    "transport error (1 = all)")
    ap.add_argument("--mock-served", default=None, help="mock only: model id the mock outputs report as served")
    ap.add_argument("--mock-crash-after-create", action="store_true", help="mock only: die right after the batch "
                    "id is announced (a crash with a batch in flight)")
    # ORACLE-NONCL-PREP: comparator mock (mockcompat) hooks; refused with any other model
    ap.add_argument("--mock-fingerprint", default="mock-fp-0", help="mock comparator only: system_fingerprint of its "
                    "raw responses")
    ap.add_argument("--mock-rate-limit", type=float, default=0.0, help="mock comparator only: share of requests "
                    "answered after three simulated HTTP 429s")
    # READY-ORACLE-REV2: send only these request keys (a canary tranche, scripts/paid_batch.py); keyed mode
    ap.add_argument("--only-keys", default=None, help="JSON list of [item id, PV]: this invocation sends only these "
                    "(minus those with a result already); the other keys stay pending by design")
    # X-FORMAT-BUILD (DD-122, D29): the exploratory template cls-x1 (oracle_cls/xfmt.py) with rule x1 and scorer
    # x_accuracy; the default (no --template) is the registered path, unchanged
    ap.add_argument("--template", default=None, choices=["cls-x1"], help="exploratory X-FORMAT template (DD-122)")
    ap.add_argument("--mock-x-answers", default="clean", choices=sorted(MOCK_X_ANSWERS),
                    help="mock X runs only: clean (passes the X-gate) or mixed (fails it)")
    a = ap.parse_args()
    xmode = a.template == "cls-x1"
    if xmode:
        if a.effort_profile:
            ap.error("--effort-profile is not used with --template cls-x1 (X settings: oracle_cls/xfmt.py)")
        if any(int(x) == 0 for x in a.pvs.split(",")):
            ap.error("--template cls-x1 is defined for PV1-PV3 only (PV0 refused)")
    X = None
    if xmode:  # X path only: the registered path never imports the X module
        from oracle_cls import xfmt as X

    from oracle_cls import paid as paidmod
    from oracle_cls.data import load_items as _load
    from oracle_cls.settings import effort_profile as _profile
    from oracle_cls.settings import settings_for as _settings_for

    def _settings(m):
        if xmode:
            return X.x_settings_for(m)
        return _profile(m, a.effort_profile) if a.effort_profile else _settings_for(m)

    paid = paidmod.is_paid(a.model)
    if a.mock_as and a.model != "mock":
        ap.error("--mock-as needs --model mock")
    if a.mock_as and not paidmod.is_paid(a.mock_as):
        ap.error("--mock-as must name a paid model in oracle_cls/settings.py")
    if a.model != "mock" and (a.mock_errors or a.mock_served or a.mock_crash_after_create or a.mock_rate_limit):
        ap.error("--mock-errors / --mock-served / --mock-crash-after-create / --mock-rate-limit need --model mock")
    eff_model = a.mock_as or a.model  # whose fixed settings apply
    from oracle_cls import noncl
    capture = noncl.capture_for(eff_model)  # ORACLE-NONCL-PREP: raw responses kept, requests checked (comparator)
    compat = a.model == "mock" and capture is not None  # its mock runs on the mockcompat model API
    if a.mock_rate_limit and not compat:
        ap.error("--mock-rate-limit needs --model mock --mock-as <comparator> (oracle_cls/noncl.py CAPTURE)")
    use_eval_set = paid or a.eval_set
    use_batch = a.batch if a.batch is not None else bool(paid or a.mock_as)
    if capture is not None and use_batch:
        ap.error(f"{eff_model} has no batch API: run it with --no-batch (one nobatch ledger row per run)")
    pvs_ = [int(x) for x in a.pvs.split(",")]
    n_total = len(_load(a.items)) * len(pvs_)

    out = (ROOT / a.out) if not os.path.isabs(a.out) else Path(a.out)
    log_dir = Path(a.log_dir) if a.log_dir else out / "logs"
    if not log_dir.is_absolute():
        log_dir = ROOT / log_dir
    from oracle_cls import fetched as F
    items_all = _load(a.items)
    universe = F.all_keys(items_all, pvs_)
    only = None
    if a.only_keys:
        only = F.load_keys(a.only_keys)
        if set(only) - set(universe):
            ap.error(f"--only-keys names {len(set(only) - set(universe))} key(s) that are not requests of this run")
    # READY-ORACLE-REV2 (finding 1, 2b): KEYED mode = this invocation sends an explicit set of request keys with a
    # plain Inspect eval into its own log dir (<log dir>-k<n>), and the run's rows are merged over every log and every
    # fetched batch (first draw = datum, oracle_cls.fetched). Used for a canary tranche (--only-keys) and for every
    # resume of a run dir that holds fetched rows or keyed logs, so a request whose result was fetched is never
    # re-sent (Inspect's eval_set resume would re-send every errored sample of its logs).
    keyed = bool(only) or bool(a.resume and out.exists()
                               and (F.fetched_rows(out) or F.keyed_log_dirs(log_dir)))
    done_before: set = set()
    send: list = []
    log_problems: list = []
    if keyed:
        prev_rows, log_problems = F.collect_log_rows([log_dir, *F.keyed_log_dirs(log_dir)],
                                                     reader=X.sample_rows_x if xmode else None) if out.exists() \
            else ([], [])
        prev, _ = F.merge_rows(prev_rows + F.fetched_rows(out))
        done_before = {(str(r["id"]), int(r["pv"])) for r in prev if r["outcome"] != "error"}
        only_set = set(only) if only else None
        send = [k for k in universe if k not in done_before and (only_set is None or k in only_set)]
        n_requests = len(send)
    else:
        # a resumed run only sends what an earlier invocation left without a non-error result (READY-ORACLE-REV)
        n_requests = paidmod.remaining_requests(out, n_total) if (a.resume and out.exists()) else n_total
        done_before = F.done_keys(out) if (a.resume and out.exists()) else set()
        send = [k for k in universe if k not in done_before]
    nothing_to_send = keyed and n_requests == 0  # e.g. every remaining request was answered by a fetched batch
    items_sha = sha256_file(Path(a.items))
    cfg = _settings(eff_model)
    if a.max_tokens is not None:
        cfg["max_tokens"] = a.max_tokens
    if a.temperature is not None:
        cfg["temperature"] = a.temperature
    # what an approval row must license (XR-ORACLE F3): this run dir, these items, at most this max_tokens, PVs, effort
    run_bind = dict(run_id=paidmod.run_id_for(out), items_sha256=items_sha, max_tokens=cfg["max_tokens"], pvs=pvs_,
                    effort=cfg["effort"])

    if a.dry_run:
        # exact command of the real run (approval placeholder), plus this model's budget-plan item; no model call
        argv = [x for x in sys.argv[1:] if x != "--dry-run"]
        if paid and "--approval" not in argv:
            argv += ["--approval", "<workspace>/ops/budget_approvals/<task>-<ts>.json"]
        print(json.dumps(dict(command=" ".join([".venv/bin/python", "-I", "scripts/run_classification.py"] + argv),
                              model=a.model, paid=paid, requests=n_requests, requests_total=n_total, batch=use_batch,
                              eval_set=use_eval_set,
                              settings=cfg,
                              plan_item=paidmod.plan_item(eff_model, _load(a.items), pvs_, run_id=run_bind["run_id"],
                                                          items_sha256=items_sha)
                              if paidmod.is_paid(eff_model) and not xmode else None,
                              **({"template": X.X_VERSION, "label": X.FIXED_SENTENCE} if xmode else {})),
                         indent=1))
        return 0
    approval = None
    ops_dir = paidmod.workspace_ops(ROOT)  # $P15_OPS only if it is a sandbox (XR-ORACLE F2)
    if paid:
        refuse = paidmod.ops_env_problem(ROOT)
        if a.record_batches is False:
            refuse = "--no-record-batches is not allowed on a paid run: every batch id goes to the ledger (XR-ORACLE F7)"
        if a.temperature is not None:
            refuse = "--temperature is fixed per model for paid runs (oracle_cls/settings.py; D16)"
        if refuse:
            print(f"refusing paid run: {refuse}", file=sys.stderr)
            return 5
    if (paid or (a.mock_as and a.approval)) and not nothing_to_send:  # no request is sent: nothing to license
        ok, why = True, "ok"
        if a.approval and Path(a.approval).exists():  # scope first: a sandbox approval never licenses a paid run
            ok, why = paidmod.approval_scope_ok(a.approval, real=paid, ops_dir=ops_dir)
        if ok:
            ok, why, approval = paidmod.check_approval(a.approval, a.task_id, eff_model, n_requests,
                                                       subrun=a.approval_item, run=run_bind)
        if not ok:
            print(f"refusing {'paid' if paid else 'mock paid-path'} run: {why}", file=sys.stderr)
            return 5
    record = True if paid else bool(a.record_batches)
    if record and not paid and not paidmod.is_sandbox(ops_dir):
        print("refusing: a mock run may only record batch ids into a sandbox ledger (set P15_OPS to a sandbox)",
              file=sys.stderr)
        return 5

    if (use_eval_set or keyed) and a.resume:
        out.mkdir(parents=True, exist_ok=True)
    else:
        out.mkdir(parents=True, exist_ok=False)  # never overwrite an existing run directory
    if approval is not None:
        # single use: the row is consumed before any model is constructed, so a crash cannot leave it reusable
        paidmod.consume_approval(a.approval, approval, eff_model, a.approval_item, run_bind, n_requests)
    os.environ.setdefault("INSPECT_LOG_DIR", str(log_dir))

    from inspect_ai import eval as inspect_eval

    from oracle_cls import aggregate
    from oracle_cls.data import load_items
    from oracle_cls.decode import DECODER_VERSION
    from oracle_cls.prompt import TEMPLATE_ID, TEMPLATE_VERSION, template_sha256
    from oracle_cls.task import SCORER_VERSION, oracle_classification, scorer_sha256

    items_path = Path(a.items).resolve()
    items = load_items(items_path)
    pvs = [int(x) for x in a.pvs.split(",")]
    task_fn = X.x_classification if xmode else oracle_classification
    tasks = [task_fn(items=str(items_path), pv=pv, max_tokens=cfg["max_tokens"],
                     temperature=cfg["temperature"], effort=cfg["effort"],
                     reasoning_effort=cfg["reasoning_effort"]) for pv in pvs]

    weights_revision = None
    mock_state: dict = {}
    # READY-ORACLE-REV2 (finding 1): request map custom id -> (item id, PV) of every batched request of a paid (or
    # --mock-as) run, written before the batch is created, so fetched results can be scored into sample rows
    rmap = None
    if use_batch and (paid or a.mock_as) and n_requests:
        rmap = F.RequestMap(out, items_all, pvs_, eval_model="mockllm/model" if a.model == "mock" else a.model,
                            requested=paidmod.short_name(eff_model), items_path=str(Path(a.items).resolve()),
                            items_sha256=items_sha, render_fn=X.render_x1 if xmode else None)
        if paid:
            F.install_anthropic_hook(rmap)
    if a.model == "mock":
        if compat:
            import oracle_cls.mock_compat  # noqa: F401  (registers the mockcompat model API)
        model = "mockcompat/model" if compat else "mockllm/model"
        thinks = str(cfg["thinking"] or "").startswith("adaptive")
        model_args = {"custom_outputs": mock_outputs(a.mock_as, bool(a.mock_as) and thinks,
                                                     announce_batch=n_requests if (a.mock_as and use_batch) else 0,
                                                     errors=a.mock_errors, served_as=a.mock_served,
                                                     crash_after_create=a.mock_crash_after_create, state=mock_state,
                                                     request_map=rmap, planned=send, compat=compat,
                                                     fingerprint=a.mock_fingerprint, rate_limit=a.mock_rate_limit,
                                                     answers=MOCK_X_ANSWERS[a.mock_x_answers] if xmode else None)}
        provider, label = ("mockllm" + (f" (as {a.mock_as}, offline" + ("; mockcompat: OpenAI-compatible raw "
                                                                         "responses" if compat else "") + ")"
                                        if a.mock_as else "")), "mock"
    elif paid:
        model, model_args = a.model, {}
        provider = a.model.split("/", 1)[0] + (" (Message Batches)" if use_batch else "")
        label = "contemporary model"
    else:
        if not a.hf_revision:
            ap.error("--hf-revision is required for hf-local (pin the weights)")
        from huggingface_hub import snapshot_download
        os.environ["HF_HUB_OFFLINE"] = "1"  # weights must already be downloaded at the pinned revision
        path = snapshot_download(a.hf_repo, revision=a.hf_revision, local_files_only=True)
        model = f"hf/{a.hf_repo}"
        model_args = {"model_path": path, "dtype": a.hf_dtype}
        if a.device:
            model_args["device"] = a.device
        provider, label, weights_revision = "hf (transformers, local)", "local anchor", f"{a.hf_repo}@{a.hf_revision}"

    started = dt.datetime.now(dt.timezone.utc).astimezone()
    commit, dirty = git_info()  # before the run: later edits must not change the recorded state
    recorder = None
    if use_batch or paid or record:
        from inspect_ai.model._providers.util.batch_log import set_batch_log_callback
        rows_ = paidmod.approval_rows(approval, eff_model, a.approval_item)
        n_appr = sum(int(i["n"]) for i in rows_) or n_requests
        per_req = paidmod.approved_estimate(approval, eff_model, a.approval_item) / max(1, n_appr)
        recorder = paidmod.BatchRecorder(out, a.task_id, a.workspace, per_req, ops_dir, record)
        set_batch_log_callback(recorder)
        if record and not use_batch and not (out / "batch_ids.jsonl").exists():
            # paid run without a batch API (e.g. the non-Claude comparator): one ledger row per run dir, before
            # any request, so a resumed run cannot be counted twice
            run_key = hashlib.sha256(str(out.resolve()).encode()).hexdigest()[:12]
            recorder.note(f"nobatch-{a.task_id}-{out.parent.name}-{run_key}", n_requests)
    gen_cfg = dict(batch=True if use_batch else None, fallback_models=None)  # no refusal fallbacks, ever
    # ORACLE-NONCL-PREP (DD-006 C2): keep the raw response of EVERY request (Inspect's default keeps only the first few
    # per model), so the per-sample system_fingerprint can be read back and every request checked
    log_cfg = dict(log_model_api=True) if capture else {}
    # paid (or batched) requests go out concurrently; the comparator (and its mock) at most noncl.MAX_CONNECTIONS at a
    # time (review §6: the documented concurrency limits; before, max_connections was the request count)
    parallel = paid or use_batch or compat

    def _cap(n: int) -> int:
        return max(1, min(n, capture["max_connections"])) if capture else max(1, n)
    # READY-ORACLE-REV (finding 1): a PV log with >= MAX_RUN_ERROR_SHARE errored samples ends with status "error" (all
    # samples still run: continue_on_fail), so a later --resume re-sends exactly its errored samples
    err_cfg = dict(fail_on_error=paidmod.MAX_RUN_ERROR_SHARE, continue_on_fail=True)
    keyed_dir = None
    if keyed:
        logs = []
        if n_requests:
            keyed_dir = log_dir.parent / f"{log_dir.name}-k{len(F.keyed_log_dirs(log_dir)) + 1}"
            ktasks = []
            for t, pv in zip(tasks, pvs):
                ids_pv = {i for i, p_ in send if p_ == pv}
                if ids_pv:
                    t.dataset = t.dataset.filter(lambda smp, ids_pv=ids_pv: str(smp.id) in ids_pv)
                    ktasks.append(t)
            per_task = max(len(t.dataset) for t in ktasks)
            conc = dict(max_connections=1, max_samples=1) if not parallel else \
                dict(max_connections=_cap(n_requests), max_samples=max(1, per_task), max_tasks=len(ktasks))
            # one attempt: plain eval, no task retry, no sample retry (re-sends only through a new approval)
            logs = inspect_eval(ktasks, model=model, model_args=model_args, log_dir=str(keyed_dir), seed=a.seed,
                                display="plain", **err_cfg, **conc, **gen_cfg, **log_cfg)
    elif use_eval_set:
        from inspect_ai import eval_set
        conc = dict(max_connections=1, max_samples=1) if not parallel else \
            dict(max_connections=_cap(n_requests), max_samples=max(1, n_requests // len(pvs_)), max_tasks=len(pvs_))
        # retry_attempts=1 AND retry_immediate=False: exactly one attempt. With Inspect's default retry_immediate=True a
        # task whose log ends "error" is retried at once inside this call, re-sending its errored requests under the
        # same approval; re-sends happen only through --resume with a fresh approval (READY-ORACLE-REV)
        ok, logs = eval_set(tasks, log_dir=str(log_dir), model=model, model_args=model_args,
                            seed=a.seed, display="plain", retry_attempts=1, retry_immediate=False, **err_cfg,
                            **conc, **gen_cfg, **log_cfg)
    else:
        logs = inspect_eval(tasks, model=model, model_args=model_args, log_dir=str(log_dir),
                            max_connections=1, max_samples=1, seed=a.seed, display="plain",
                            **err_cfg, **gen_cfg, **log_cfg)
    if recorder is not None:
        if a.model == "mock":
            # the simulated provider completes every mock batch once the run is back (real batches: Inspect logs it)
            from inspect_ai.model._providers.util.batch_log import log_batch
            for bid in mock_state.get("ids", []):
                log_batch(f"Batch {bid} completed ({mock_state.get('calls', 0)} requests answered by the mock)")
        recorder.finish()  # eval_set returned normally: completed batches have their results in the logs
    logs_ok = all(lg.status == "success" for lg in logs)

    second_draws: list = []
    # CACHEWRITE-FIX (D30): log rows also carry the cache parts of their input, for computed_from_tokens only
    reader = paidmod.with_cache_parts(X.sample_rows_x if xmode else aggregate.sample_rows)
    if keyed:
        # every log of the run dir (eval_set logs + keyed logs) and every fetched batch; first draw = datum
        lr, log_problems = F.collect_log_rows([log_dir, *F.keyed_log_dirs(log_dir)], reader=reader)
        rows, second_draws = F.merge_rows(lr + F.fetched_rows(out))
    else:
        rows = []
        for lg in logs:
            rows += reader(lg.location)
    if xmode:  # X-FORMAT: x_gate.json, no decode_gate.json, no unique-answer audit sheet; validity-only table
        summ = X.write_x_outputs(rows, out)
        table = X.x_format_table(summ)
    else:
        summ = aggregate.write_outputs(rows, out)
        table = aggregate.format_table(summ)
    (out / "summary.txt").write_text(table)
    print(table)

    ids = [it["id"] for it in items]
    (out / "sample_ids.txt").write_text("\n".join(ids) + "\n")
    n_err = sum(1 for r in rows if r["outcome"] == "error")
    err_share = n_err / max(1, len(rows))
    missing = max(0, n_total - len(rows))
    pending_by_design = 0
    if keyed:
        expected = set(universe) if only is None else (done_before | set(only))
        have = {(str(r["id"]), int(r["pv"])) for r in rows}
        missing = len(expected - have)
        pending_by_design = len(set(universe) - expected - have)  # outside this tranche: not sent yet, by design
    gate_ = summ["x_gate"] if xmode else summ["decode_gate"]
    empty_cells = gate_.get("empty_cells", 0)
    partial_why = ([] if logs_ok else ["a PV log did not end with status success"]) + \
        ([f"{n_err} of {len(rows)} requests errored (>= {paidmod.MAX_RUN_ERROR_SHARE:.0%})"]
         if n_err and n_err >= paidmod.MAX_RUN_ERROR_SHARE * len(rows) else []) + \
        ([f"{empty_cells} model x PV x scenario cell(s) with no non-error sample"] if empty_cells else []) + \
        ([f"{missing} of {n_total} samples missing"] if missing else [])
    status = "partial" if (partial_why or pending_by_design) else "completed"
    served_ok = sorted({str(r["served_model"]) for r in rows if r["outcome"] != "error"})
    want = paidmod.short_name(eff_model) if (paid or a.mock_as) else None
    # READY-ORACLE-REV (finding 5): any non-error sample served by another model fails the run (no substitution);
    # READY-ORACLE-REV2 (finding 8): only the requested id or the id plus a -YYYYMMDD suffix, and a missing id is a
    # mismatch too (fetched rows included)
    served_mismatch = [m for m in served_ok if want and not paidmod.served_model_ok(m, want)]
    if served_mismatch:
        status = "failed"
    # fallbacks read from the run, not written as a constant: configured fallback models or a sample served via one
    from inspect_ai.log import read_eval_log
    fb_configured, fb_samples = aggregate.fallbacks_in_run(
        [read_eval_log(str(lg.location), header_only=True) for lg in logs], rows)
    fallbacks_enabled = bool(fb_configured) or fb_samples > 0
    tok_in, tok_out = summ["tokens"]["input_total"], summ["tokens"]["output_total"]
    # tokens drawn through this run's own logs (fetched batches are priced from their raw results by
    # oracle_cls.paid.fetched_cost in the settlement; counting them here too would double them)
    billed = [r for r in rows + second_draws if r.get("source", "log") != "fetched"]
    # CACHEWRITE-FIX (D30): per request, base input, cache writes and cache reads priced apart (paid.request_tokens)
    computed = paidmod.cost_from_tokens(paidmod.load_prices(ops_dir), eff_model, tok_in, tok_out, use_batch,
                                        per_request=[paidmod.request_tokens(r) for r in billed]) \
        if (paid or a.mock_as) else None
    # ORACLE-NONCL-PREP (DD-006 C2, review §6): per-response markers and the request check of the comparator
    fp_counts: dict[str, int] = {}
    raw_missing = 0
    req_check = None
    if capture:
        for r in rows:
            if r["outcome"] == "error" or r.get("source", "log") != "log":
                continue
            k = f"{r['served_model']} | {r.get('system_fingerprint') or '(none)'}"
            fp_counts[k] = fp_counts.get(k, 0) + 1
            raw_missing += not r.get("raw_response")
        req_check = noncl.request_check([lg.location for lg in logs]) if paid else dict(
            checked=0, requests_with_problems=0, problems=[],
            note="mock: no provider request is built (checked on real runs; provider test in tests/test_noncl_prep.py)")
        if req_check["problems"]:
            status = "failed"
    refusal_cats: dict[str, int] = {}
    for r in rows:
        if r["refusal"]:
            k = r["refusal_category"] or "unspecified"
            refusal_cats[k] = refusal_cats.get(k, 0) + 1
    manifest = {
        "run_id": out.name,
        "task_id": a.task_id,
        "repo": "oracle-replication",
        "commit": commit,
        "dirty_worktree": dirty,
        "run_date": started.isoformat(timespec="seconds"),
        "data": {"name": (items[0].get("fresh_dataset") if items else None) or "zenodo-23347378 classification items",
                 "version": items_path.name,
                 "sha256": sha256_file(items_path), "path": str(items_path)},
        "prompt": ({"template_id": X.X_TEMPLATE_ID, "version": X.X_VERSION, "sha256": X.x_template_sha256(),
                    "exploratory": True, "decode_rule": X.X_DECODE_RULE, "x_build_commit": X.x_build_commit(),
                    "label": X.FIXED_SENTENCE} if xmode else
                   {"template_id": TEMPLATE_ID, "version": TEMPLATE_VERSION, "sha256": template_sha256()}),
        "scorer": ({"name": X.X_SCORE_KEY, "version": X.X_SCORER_VERSION, "sha256": X.x_scorer_sha256()} if xmode else
                   {"name": "oracle_accuracy", "version": SCORER_VERSION, "sha256": scorer_sha256()}),
        "samples": {"count": len(ids) * len(pvs), "ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest(),
                    "ids_file": "sample_ids.txt", "split": a.split, "errors": n_err, "error_share": round(err_share, 6),
                    "missing": missing, "empty_cells": empty_cells, "partial_reasons": partial_why,
                    "requests_this_invocation": n_requests,
                    # READY-ORACLE-REV2: keyed invocations, fetched rows, tranches
                    "mode": "keyed" if keyed else ("eval_set" if use_eval_set else "eval"),
                    "keyed_log_dir": str(keyed_dir) if keyed_dir else None,
                    "pending_by_design": pending_by_design,
                    "rows_fetched": sum(1 for r in rows if r.get("source") == "fetched"),
                    "second_draws": len(second_draws), "log_problems": log_problems},
        "model": {"requested_id": model, "served_ids": summ["served_models"], "provider": provider,
                  "weights_revision": weights_revision, "label": label, "fallbacks_enabled": fallbacks_enabled,
                  "served_ids_nonerror": served_ok, "served_mismatch": served_mismatch,
                  "fallback_models_configured": fb_configured, "fallback_samples": fb_samples,
                  **({"id_record": {"sent": noncl.ID_SENT, "retired_placeholder": noncl.RETIRED_PLACEHOLDER,
                                    "retired_on": noncl.RETIRED_ON, "decision": noncl.DECISION,
                                    "open_weights_note": noncl.OPEN_WEIGHTS_NOTE},
                      "response_capture": "log_model_api=True: the raw response of every request is kept",
                      "system_fingerprints": fp_counts, "raw_responses_missing": raw_missing,
                      "request_check": req_check, "content_checks": noncl.CONTENT_CHECKS} if capture else {})},
        "settings": {"effort": cfg["effort"], "temperature": cfg["temperature"], "max_tokens": cfg["max_tokens"],
                     "thinking": cfg["thinking"], "batch": bool(use_batch),
                     **({"temperature_note": noncl.TEMPERATURE_NOTE, "max_connections": capture["max_connections"],
                         "retries": noncl.RETRY_NOTE} if capture else {})},
        "tokens": {"input": summ["tokens"]["input_total"], "billed_output": summ["tokens"]["output_total"],
                   "thinking": summ["tokens"]["reasoning_total"] or None, "cache_read": None},
        "batch_ids": batch_ids_from(out),
        "cost": {"estimated_usd": paidmod.approved_estimate(approval, a.model, a.approval_item) if paid else 0.0,
                 "actual_usd": None if paid else 0.0,
                 "budget_approval_file": str(a.approval) if paid else None,
                 "computed_from_tokens": computed,
                 "fetched_usd": paidmod.fetched_cost(out) if (paid or a.mock_as) else None},
        "refusals": {"count": sum(refusal_cats.values()), "by_category": refusal_cats},
        "parse_failures": sum(1 for r in rows if r["outcome"] == "unparsed"),
        "status": status,
        "deviations": ["see docs/deviations.md (D1-D20)", f"decoder {DECODER_VERSION}",
                       f"settings of {eff_model} (oracle_cls/settings.py"
                       + (f", effort profile {a.effort_profile}" if a.effort_profile else "")
                       + f"); fallbacks none; eval_set {use_eval_set}",
                       (f"served model ids (non-error samples) not matching {want}: {served_mismatch}"
                        if want else "served-model check n/a"),
                       f"PVs run: {pvs}", f"seed {a.seed}",
                       *([f"DD-006: id sent {noncl.ID_SENT}; registered placeholder {noncl.RETIRED_PLACEHOLDER} retired "
                          f"by the provider {noncl.RETIRED_ON}, never sent; {noncl.TEMPERATURE_NOTE}",
                          f"request check: {req_check['checked']} requests, problems {req_check['problems'] or 'none'}"]
                         if capture else []),
                       *([f"{X.X_DEVIATION} (docs/deviations.md): exploratory template {X.X_VERSION}, decode rule "
                          f"{X.X_DECODE_RULE}, scorer {X.X_SCORE_KEY}; outside the registered analysis (DD-122)",
                          X.x_gate_line(summ["x_gate"])] if xmode else
                        [f"decode gate H2 {'passed' if summ['decode_gate']['passed'] else 'FAILED'}"]),
                       f"outcomes: truncated {sum(r['outcome'] == 'truncated' for r in rows)}, "
                       f"errors {sum(r['outcome'] == 'error' for r in rows)}"],
        "notes": ((X.FIXED_SENTENCE + " ") if xmode else "") + (a.notes or f"{label} run; prompts per PV = {len(ids)}"),
    }
    (out / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    try:
        import jsonschema
        schema_p = ROOT / "ops" / "run_manifest_schema.json"  # byte copy of the workspace schema
        jsonschema.validate(manifest, json.loads(schema_p.read_text()))
        print(f"run_manifest.json valid against {schema_p.relative_to(ROOT)}")
    except Exception as e:  # validation failure must fail the run
        print(f"run_manifest validation failed: {e}", file=sys.stderr)
        return 3
    print(f"status={status} out={out}" + (f" ({'; '.join(partial_why)})" if partial_why else "")
          + (f" ({pending_by_design} requests pending by design: later tranche)" if pending_by_design else "")
          + (f" SERVED MODEL MISMATCH {served_mismatch}" if served_mismatch else ""))
    if served_mismatch:
        print(f"served model mismatch: requested {want}, non-error samples served by {served_mismatch}",
              file=sys.stderr)
        return 4
    if req_check and req_check["problems"]:
        print(f"request settings not as fixed (DD-006, review §6): {req_check['problems']}", file=sys.stderr)
        return 4
    # a tranche whose own requests all completed exits 0 although the run dir is still partial (pending by design)
    return 0 if not partial_why else 2


if __name__ == "__main__":
    sys.exit(main())
