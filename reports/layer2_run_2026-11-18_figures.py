"""Read-only figures for reports/layer2_run_2026-11-18.md (task LAYER2-REPORT, 2026-11-19).

Reads, never writes: the run directory runs/2026-11-18/layer2-gpt4omini (state.json, batch_ids.jsonl,
batch_events.jsonl, settlements.jsonl, waves/wave-NNN/{checks,budget_check}.json, .paid_batch.lock.released), the
run's data directory as the runner locates it (DATA_ROOT / run-dir parent name: waves/*.ids, results.jsonl,
batches/*.ended.json, the names in outputs/), and the layer-2 rows of the workspace ledger. Every other ledger row is
dropped as soon as it is parsed. No provider call, no credential, no runner command. From results.jsonl only
custom_id, wave, batch_id, status_code, error, code, model, finish_reason, the presence of refusal, prompt_tokens,
completion_tokens and reasoning_tokens are read; no response content is read or printed.

Prints one JSON object of counts and sums (the report's figures) to stdout, or writes it with --out (outside the run
and data directories only).

  oracle-replication/.venv/bin/python -I reports/layer2_run_2026-11-18_figures.py [--out FILE]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from oracle_cls import layer2 as L  # noqa: E402  (the runner's own outcome_of / base_id / constants)

WS = Path("<workspace>")
RUN = WS / "oracle-replication" / "runs" / "2026-11-18" / "layer2-gpt4omini"
DATA = Path.home() / "data" / "oracle-replication" / "layer2" / RUN.parent.name     # scripts/layer2_run.py Ctx
LEDGER = WS / "ops" / "ledger" / "batches.jsonl"


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    a = ap.parse_args()
    out: dict = {}
    st = json.loads((RUN / "state.json").read_text(encoding="utf-8"))
    waves = st["waves"]

    # ---- state.json
    out["state"] = dict(
        model=st["model"], mode=st["mode"], created=st["created"], cap_usd=st["cap_usd"], n_requests=st["n_requests"],
        queue_limit=st["queue_limit"], queue_limit_changes=st.get("queue_limit_changes"), sample=st["sample"],
        basis=st["basis"], stop=st["stop"], hold=st["hold"], acks=st["acks"], not_run_time=st["not_run_time"],
        resubmit_key_present="resubmit" in st, notices=st.get("notices"),
        waves=len(waves), wave_status=dict(Counter(w["status"] for w in waves)),
        wave_kinds=dict(Counter(w["kind"] for w in waves)),
        sum_wave_n=sum(w["n"] for w in waves), sum_file_n=sum(f["n"] for w in waves for f in w["files"]),
        files=sum(len(w["files"]) for w in waves),
        file_batch_status=dict(Counter(f.get("batch_status") for w in waves for f in w["files"])),
        waves_with_resubmit_of=[w["wave"] for w in waves if "resubmit_of" in w],
        waves_with_note=[w["wave"] for w in waves if "note" in w or "not_created" in w],
        sum_measured_usd=round(sum(f.get("measured_usd") or 0 for w in waves for f in w["files"]), 6),
        sum_file_est_usd=round(sum(f.get("est_usd") or 0 for w in waves for f in w["files"]), 6),
        truncated_by_wave=[w.get("truncated") for w in waves],
        max_planned_input_waves_0_2=max(w["planned_input"] for w in waves[:3]),
        max_planned_input_waves_3_on=max(w["planned_input"] for w in waves[3:]),
    )
    out["waves"] = [dict(wave=w["wave"], kind=w["kind"], steps=w["steps"], n=w["n"], status=w["status"],
                         out_bound=w["out_bound"], planned_input=w["planned_input"], files=len(w["files"]),
                         batch_status=[f.get("batch_status") for f in w["files"]],
                         held_at_bound=[f.get("held_at_bound") for f in w["files"]],
                         released=[f.get("released") for f in w["files"]],
                         zero_unrun=[f.get("zero_unrun") for f in w["files"]],
                         est_usd=w.get("est_usd"), measured_usd=round(sum(f.get("measured_usd") or 0 for f in w["files"]), 6),
                         checks=w.get("checks"), truncated=w.get("truncated")) for w in waves]

    # ---- the waves' id lists (data dir waves/wave-NNN.ids)
    ids_by_wave: dict[int, list[str]] = {}
    sha_ok, n_ok = [], []
    for w in waves:
        p = DATA / "waves" / f"wave-{w['wave']:03d}.ids"
        ids = p.read_text(encoding="utf-8").split()
        ids_by_wave[w["wave"]] = ids
        sha_ok.append(sha(p) == w["ids_sha256"])
        n_ok.append(len(ids) == w["n"])
    all_ids = [c for w in waves for c in ids_by_wave[w["wave"]]]
    r2_ids = [c for c in all_ids if c.endswith("-r2")]
    base_mult = Counter(L.base_id(c) for c in all_ids)
    twice = {c for c, k in base_mult.items() if k == 2}
    w2 = set(ids_by_wave[2])
    again: dict[int, int] = defaultdict(int)
    for w in waves:
        if w["wave"] > 2:
            for c in ids_by_wave[w["wave"]]:
                if L.base_id(c) in w2:
                    again[w["wave"]] += 1
    w2_list = ids_by_wave[2]
    resent_in_order = [L.base_id(c) for w in waves if w["wave"] > 2 for c in ids_by_wave[w["wave"]]
                       if L.base_id(c) in w2]
    out["ids"] = dict(
        files=len(ids_by_wave), sha256_equal_state_all=all(sha_ok), line_count_equal_wave_n_all=all(n_ok),
        total_ids=len(all_ids), distinct_ids=len(set(all_ids)), distinct_base_ids=len(base_mult),
        ids_with_r2_suffix=len(r2_ids), base_id_multiplicity=dict(Counter(base_mult.values())),
        wave2_ids=len(w2_list), wave2_distinct=len(w2), ids_sent_twice=len(twice),
        ids_sent_twice_equal_wave2_set=twice == w2,
        wave2_ids_sent_again_by_wave=dict(again), wave2_resent_same_order=resent_in_order == w2_list,
        excess_total_minus_plan=len(all_ids) - st["n_requests"],
    )

    # ---- results.jsonl (data dir): fields named in the docstring only
    res_rows = 0
    by_cid: Counter = Counter()
    by_wave: Counter = Counter()
    outcome: Counter = Counter()
    finish: Counter = Counter()
    model: Counter = Counter()
    status_code: Counter = Counter()
    comp_tok: Counter = Counter()
    over_cap = reasoning = r2_rows = 0
    pt_sum = ct_sum = 0
    pt_none = ct_none = 0
    batch_of_row: Counter = Counter()
    with open(DATA / "results.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            res_rows += 1
            cid = r["custom_id"]
            by_cid[cid] += 1
            by_wave[r.get("wave")] += 1
            batch_of_row[r.get("batch_id")] += 1
            r2_rows += cid.endswith("-r2")
            oc = L.outcome_of(r)
            outcome[oc] += 1
            finish[r.get("finish_reason")] += 1
            status_code[r.get("status_code")] += 1
            if oc != "error":
                model[r.get("model")] += 1
                ct = r.get("completion_tokens")
                pt = r.get("prompt_tokens")
                comp_tok[ct] += 1
                if ct is None:
                    ct_none += 1
                else:
                    ct_sum += int(ct)
                    over_cap += int(ct) > L.OUTPUT_CAP
                if pt is None:
                    pt_none += 1
                else:
                    pt_sum += int(pt)
                reasoning += (r.get("reasoning_tokens") or 0) != 0
            r.clear()
    res_base = Counter(L.base_id(c) for c in by_cid.elements())
    out["results"] = dict(
        rows=res_rows, distinct_custom_ids=len(by_cid), duplicate_custom_ids=sum(1 for k in by_cid.values() if k > 1),
        rows_with_r2_suffix=r2_rows, distinct_base_ids=len(res_base),
        base_ids_equal_all_wave_base_ids=set(res_base) == set(base_mult),
        rows_by_wave={str(k): v for k, v in sorted(by_wave.items())},
        rows_wave2=by_wave.get(2, 0),
        rows_equal_wave_n_except_wave2=all(by_wave.get(w["wave"], 0) == w["n"] for w in waves if w["wave"] != 2),
        outcome=dict(outcome), finish_reason={str(k): v for k, v in finish.items()},
        status_code={str(k): v for k, v in status_code.items()}, served_model={str(k): v for k, v in model.items()},
        finish_reason_length=finish.get("length", 0), completion_tokens_over_32=over_cap,
        completion_tokens_max=max((k for k in comp_tok if k is not None), default=None),
        completion_tokens_hist={str(k): v for k, v in sorted(comp_tok.items(), key=lambda kv: (kv[0] is None, kv[0]))},
        reasoning_tokens_nonzero=reasoning, prompt_tokens_sum=pt_sum, completion_tokens_sum=ct_sum,
        prompt_tokens_missing=pt_none, completion_tokens_missing=ct_none,
        cost_at_public_batch_price_usd=round((pt_sum * L.PUBLIC_BATCH_PRICE["input"]
                                              + ct_sum * L.PUBLIC_BATCH_PRICE["output"]) / 1e6, 6),
    )

    # ---- batches/*.ended.json (the provider's end records as stored) and outputs/ names
    ended = []
    for w in waves:
        for f in w["files"]:
            b = json.loads((DATA / "batches" / f"{f['batch_id']}.ended.json").read_text(encoding="utf-8"))
            errs = (b.get("errors") or {}).get("data") if isinstance(b.get("errors"), dict) else None
            ended.append(dict(wave=w["wave"], status=b.get("status"), request_counts=b.get("request_counts"),
                              output_file=bool(b.get("output_file_id")), error_file=bool(b.get("error_file_id")),
                              error_codes=[e.get("code") for e in errs] if isinstance(errs, list) else None,
                              endpoint=b.get("endpoint"), completion_window=b.get("completion_window"),
                              metadata_wave=(b.get("metadata") or {}).get("wave"),
                              metadata_input_sha256_equal=(b.get("metadata") or {}).get("input_sha256") == f["sha256"]))
    names = sorted(p.name for p in (DATA / "outputs").iterdir())
    out["batches"] = dict(
        ended_records=len(ended), status=dict(Counter(e["status"] for e in ended)),
        completed_sum=sum((e["request_counts"] or {}).get("completed", 0) for e in ended),
        failed_sum=sum((e["request_counts"] or {}).get("failed", 0) for e in ended),
        total_sum=sum((e["request_counts"] or {}).get("total", 0) for e in ended),
        error_files=sum(e["error_file"] for e in ended), output_files=sum(e["output_file"] for e in ended),
        outputs_dir_output_files=sum(n.endswith(".output.jsonl") for n in names),
        outputs_dir_error_files=sum(n.endswith(".error.jsonl") for n in names),
        endpoints=dict(Counter(e["endpoint"] for e in ended)), windows=dict(Counter(e["completion_window"] for e in ended)),
        metadata_wave_equal_all=all(e["metadata_wave"] == str(e["wave"]) for e in ended),
        metadata_input_sha256_equal_all=all(e["metadata_input_sha256_equal"] for e in ended),
        not_completed=[e for e in ended if e["status"] != "completed"],
        counts_equal_file_n_completed=all((e["request_counts"] or {}).get("completed") == f["n"]
                                          for e, f in zip(ended, [f for w in waves for f in w["files"]])
                                          if e["status"] == "completed"),
    )

    # ---- run directory logs
    bids = jl(RUN / "batch_ids.jsonl")
    evs = jl(RUN / "batch_events.jsonl")
    sett = jl(RUN / "settlements.jsonl")
    out["run_logs"] = dict(
        batch_ids_rows=len(bids), batch_ids_requests_sum=sum(r["requests"] for r in bids),
        batch_ids_how=dict(Counter(r["how"] for r in bids)),
        events=dict(Counter(e["event"] for e in evs)),
        record_exit=dict(Counter(str(e.get("record_exit")) for e in evs if "record_exit" in e)),
        settlements_rows=len(sett),
        settlements_kinds={f"{k[0]} held={k[1]} zero_unrun={k[2]} released={k[3]}": v for k, v in Counter(
            (s["status"], s.get("held_at_bound"), s.get("zero_unrun"), s.get("released")) for s in sett).items()},
        settlements_record_exit=dict(Counter(str(s.get("record_exit")) for s in sett)),
        settlements_bound_sum=round(sum(s["bound_usd"] for s in sett if not s.get("released")), 6),
        settlements_measured_sum=round(sum(s.get("measured_usd", 0.0) for s in sett), 6),
        settlements_actual_sum=round(sum(s["actual_usd"] for s in sett), 6),
        settlements_actual_sum_excl_release=round(sum(s["actual_usd"] for s in sett if not s.get("released")), 6),
        settlements_release_rows=[dict(t=s["t"], bound_usd=s["bound_usd"], actual_usd=s["actual_usd"]) for s in sett
                                  if s.get("released")],
        settlements_wave2_hold_row=[dict(t=s["t"], bound_usd=s["bound_usd"], actual_usd=s["actual_usd"],
                                         held_at_bound=s["held_at_bound"]) for s in sett
                                    if s["status"] == "failed" and not s.get("released")],
        lock_released_file=json.loads((RUN / ".paid_batch.lock.released").read_text(encoding="utf-8")),
        lock_file_present=(RUN / ".paid_batch.lock").exists(),
        owner_stop_file_present=(RUN / "OWNER_STOP.md").exists(),
    )

    # ---- per-wave check files and budget checks (run dir waves/wave-NNN/)
    chk_names: Counter = Counter()
    chk_fail = []
    trunc_by_wave = {}
    rows_by_check_file = {}
    budget_exit: Counter = Counter()
    approved = 0
    for w in waves:
        d = RUN / "waves" / f"wave-{w['wave']:03d}"
        c = json.loads((d / "checks.json").read_text(encoding="utf-8"))
        for k, v in c["checks"].items():
            chk_names[k] += 1
            if not v["ok"]:
                chk_fail.append((w["wave"], k))
        trunc_by_wave[w["wave"]] = c["truncation"]["overall"]["truncated"]
        rows_by_check_file[w["wave"]] = c["n"]
        b = json.loads((d / "budget_check.json").read_text(encoding="utf-8"))
        budget_exit[str(b["exit"])] += 1
        approved += isinstance(b["result"], dict) and b["result"].get("approved") is True and b["result"].get("ok") is True
    out["checks"] = dict(
        files=len(waves), check_names=dict(chk_names), failed=chk_fail,
        truncated_by_wave=trunc_by_wave, truncated_total=sum(trunc_by_wave.values()),
        rows_checked_total=sum(rows_by_check_file.values()), rows_checked_wave2=rows_by_check_file[2],
        wave0_checks=json.loads((RUN / "waves" / "wave-000" / "checks.json").read_text(encoding="utf-8"))["checks"],
        budget_check_exit=dict(budget_exit), budget_check_approved=approved,
    )

    # ---- workspace ledger: layer-2 rows only
    led = []
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("workspace") == L.WORKSPACE or r.get("task") == L.TASK:
            led.append(r)
    bound = [r for r in led if not r["batch_id"].startswith("settle-")]
    setl = [r for r in led if r["batch_id"].startswith("settle-") and not r["batch_id"].endswith("-release")]
    rel = [r for r in led if r["batch_id"].endswith("-release")]
    state_batches = {f["batch_id"] for w in waves for f in w["files"]}
    sett_by_id = {s["batch_id"]: s for s in sett}
    out["ledger"] = dict(
        rows=len(led), task_workspace=dict(Counter(f"{r.get('task')}/{r.get('workspace')}" for r in led)),
        bound_rows=len(bound), settlement_rows=len(setl), release_rows=len(rel),
        estimated_usd_sum=round(sum(r.get("estimated_usd", 0.0) for r in led), 6),
        bound_estimated_usd_sum=round(sum(r["estimated_usd"] for r in bound), 6),
        settlement_actual_usd_sum=round(sum(r["actual_usd"] for r in setl), 6),
        release_actual_usd_sum=round(sum(r["actual_usd"] for r in rel), 6),
        adjustments_actual_usd_sum=round(sum(r.get("actual_usd", 0.0) for r in led), 6),
        net_usd=round(sum(r.get("actual_usd", r.get("estimated_usd", 0.0)) for r in led), 6),
        cap_usd=L.CAP_USD,
        bound_batches_equal_state_batches={r["batch_id"] for r in bound} == state_batches,
        every_bound_row_settled=all(f"settle-{L.TASK}-{r['batch_id']}" in {x["batch_id"] for x in setl} for r in bound),
        duplicate_ids=len(led) - len({r["batch_id"] for r in led}),
        settlements_file_matches_ledger=all(
            s["batch_id"] in {x["batch_id"] for x in led}
            and abs(next(x for x in led if x["batch_id"] == s["batch_id"])["actual_usd"] - s["actual_usd"]) < 1e-9
            for s in sett) and len(sett) == len(setl) + len(rel),
        bound_rows_match_settlement_bounds=all(
            abs(sett_by_id[f"settle-{L.TASK}-{r['batch_id']}"]["bound_usd"] - r["estimated_usd"]) < 1e-9 for r in bound),
        first_t=min(r["t"] for r in led), last_t=max(r["t"] for r in led),
    )
    out["ledger"]["net_left_of_cap_usd"] = round(L.CAP_USD - out["ledger"]["net_usd"], 6)
    text = json.dumps(out, indent=1, sort_keys=False, default=str)
    if a.out:
        p = Path(a.out).resolve()
        if RUN in p.parents or DATA in p.parents:
            raise SystemExit("refused: --out inside the run or data directory")
        p.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
