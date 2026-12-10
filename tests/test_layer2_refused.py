"""LAYER2-REFUSED-APPLY (review, Section 4; owner notes 2026-11-18 11:45 and 11:56): a failed
batch the provider refused before any request ran is settled at zero (owner 11:56 item 2, exact condition); the
one-time pass for a refused batch already settled at its bound (`settle-LAYER2-RUN-<batch id>-release`); automatic
re-submission after a `token_limit_exceeded` refusal (item 3a: 30, 60, 120 minutes, at most three per wave, each
through the normal submit path); a lower queue limit on resume (item 3b). The condition includes request_counts.total
== 0 (owner reply on DD-053, 2026-11-18 12:06 NZ, item 1; review finding F1).

Offline only: the mock provider and sandbox directories under pytest's tmp_path; no network, no key, no provider call.
In-process tests patch R._now, R._sleep and L.MOCK_RESUBMIT_WAITS_S."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from oracle_cls import layer2 as L  # noqa: E402
from oracle_cls import paid  # noqa: E402

RUN = ROOT / "scripts" / "layer2_run.py"
NZ = ZoneInfo("Pacific/Auckland")
TOKEN = "token_limit_exceeded"
ZERO = {"total": 0, "completed": 0, "failed": 0}
WAITS = (1800, 3600, 7200)
LEDGER_KEYS = {"t", "batch_id", "task", "workspace", "estimated_usd", "actual_usd", "approval"}


# LAYER2-TESTFIX: a mock run reads the real NZ clock unless given --today; after LAST_SUBMISSION (2026-12-04)
# it stops before any wave, so helpers pin a date inside the window when the test names none.
MOCK_TODAY = "2026-12-03"


def _pin(args) -> tuple:
    return tuple(args) if "--today" in args else (*args, "--today", MOCK_TODAY)


def run(sb: Path, *args, cmd="advance"):
    args = _pin(args)
    e = {k: v for k, v in os.environ.items() if k not in ("P15_OPS", "P15_NOW", "OPENAI_API_KEY")}
    return subprocess.run([sys.executable, "-I", str(RUN), cmd, "--mock", "--sandbox", str(sb), *args],
                          capture_output=True, text=True, env=e, timeout=600)


def _main(sb: Path, *extra):
    import layer2_run as R
    return R.main(["advance", "--mock", "--sandbox", str(sb), *_pin(extra)])


def behave(sb: Path, **kw):
    (sb / "provider").mkdir(parents=True, exist_ok=True)
    (sb / "provider" / "behave.json").write_text(json.dumps(kw))


def state(sb: Path) -> dict:
    return json.loads((sb / "run" / "state.json").read_text())


def ledger(sb: Path) -> list[dict]:
    p = sb / "ops" / "ledger" / "batches.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def provider(sb: Path) -> dict:
    return json.loads((sb / "provider" / "provider_state.json").read_text())


def settlements(sb: Path) -> list[dict]:
    p = sb / "run" / "settlements.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def results(sb: Path) -> list[dict]:
    p = sb / "data" / "results.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def net(rows: list[dict]) -> float:
    return sum(r.get("actual_usd", r.get("estimated_usd", 0.0)) for r in rows)


def l2_spend(sb: Path) -> float:
    return net([r for r in ledger(sb) if r.get("workspace") == L.WORKSPACE])


def batch_net(sb: Path, bid: str) -> float:
    return net([r for r in ledger(sb) if r["batch_id"] in (bid, f"settle-{L.TASK}-{bid}",
                                                             f"settle-{L.TASK}-{bid}-release")])


def ids(sb: Path, wave: int) -> list[str]:
    return (sb / "data" / "waves" / f"wave-{wave:03d}.ids").read_text().split()


def ctx_for(sb: Path):
    import layer2_run as R
    a = argparse.Namespace(mock=True, sandbox=str(sb), run_dir=None, data_dir=None, queue_limit=None, today=None,
                           prep=None, plan_out=None, wait=False, poll_seconds=0)
    return R, R.Ctx(a)


class Clock:
    def __init__(self):
        self.t = dt.datetime(2026, 11, 18, 12, 0, 0, tzinfo=NZ)

    def __call__(self):
        return self.t


@pytest.fixture
def R_clock(monkeypatch):
    import layer2_run as R
    clock = Clock()
    sleeps = []
    monkeypatch.setattr(R, "_now", clock, raising=False)
    monkeypatch.setattr(R, "_sleep", lambda s: sleeps.append(s), raising=False)
    monkeypatch.setattr(L, "MOCK_RESUBMIT_WAITS_S", WAITS, raising=False)
    return R, clock, sleeps


def token_behave(sb: Path, waves=("2",), **kw):
    behave(sb, final_status={w: "failed" for w in waves}, failed_code=TOKEN, failed_counts=ZERO, **kw)


def until_refused(sb: Path, capsys) -> str:
    """Without --wait: waves 0, 1, 2 submitted one per call; the fourth call fetches the refused wave 2."""
    for k in range(3):
        assert _main(sb) == 5
    capsys.readouterr()
    assert _main(sb) == 5
    return capsys.readouterr().out


# ------------------------------------------------------------------------------------------------ 1
def test_token_limit_refusal_is_resubmitted_and_nets_to_zero(tmp_path):
    sb, sb0 = tmp_path / "sb", tmp_path / "sb0"
    token_behave(sb)
    r = run(sb, "--wait")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (sb / "run" / "OWNER_STOP.md").exists()
    st = state(sb)
    assert st.get("hold") is None and not st.get("resubmit")
    w2, w3 = st["waves"][2], st["waves"][3]
    bid = w2["files"][0]["batch_id"]
    assert w2["files"][0]["batch_status"] == "failed" and not w2["files"][0]["held_at_bound"]
    assert abs(batch_net(sb, bid)) < 1e-9
    behave(sb0)
    r0 = run(sb0, "--wait")
    assert r0.returncode == 0, r0.stdout + r0.stderr
    assert abs(l2_spend(sb) - l2_spend(sb0)) < 1e-5
    assert w3["resubmit_of"] == 2 and w3["attempt"] == 1 and w3["kind"] == w2["kind"]
    assert ids(sb, 3) == ids(sb, 2)
    assert not [c for c in ids(sb, 3) if c.endswith("-r2") and c not in ids(sb, 2)]


# ------------------------------------------------------------------------------------------------ 2
def test_each_resubmission_has_its_own_approval_and_one_create_per_file(tmp_path):
    sb = tmp_path / "sb"
    token_behave(sb)
    assert run(sb, "--wait").returncode == 0
    st = state(sb)
    w2, w3 = st["waves"][2], st["waves"][3]
    assert w2["approval"] != w3["approval"]
    adir = sb / "ops" / L.APPROVALS_DIR
    assert L.sha256_file(adir / w2["approval"]) != L.sha256_file(adir / w3["approval"])
    used = [json.loads(x) for x in (sb / "ops" / paid.USED_LOG).read_text().splitlines() if x.strip()]
    assert [u["subrun"] for u in used].count("wave-2") == 1 and [u["subrun"] for u in used].count("wave-3") == 1
    assert provider(sb)["creates"] == sum(len(w["files"]) for w in st["waves"])


# ------------------------------------------------------------------------------------------------ 3
def test_three_resubmissions_then_the_fourth_refusal_stops_for_the_owner(tmp_path):
    sb = tmp_path / "sb"
    token_behave(sb, waves=("2", "3", "4", "5"))
    r = run(sb, "--wait")
    assert r.returncode == 6 and "batch-failed" in r.stderr, r.stdout + r.stderr
    st = state(sb)
    assert st["hold"]["check"] == "batch-failed"
    assert [(w.get("resubmit_of"), w.get("attempt")) for w in st["waves"][3:6]] == [(2, 1), (2, 2), (2, 3)]
    assert len(st["waves"]) == 6
    for w in st["waves"][2:6]:
        assert abs(batch_net(sb, w["files"][0]["batch_id"])) < 1e-9
    r = run(sb, "--wait", "--owner-ack", "batch-failed", "--note", "go on (test)")
    assert r.returncode == 0, r.stdout + r.stderr
    st = state(sb)
    assert st["waves"][6].get("resubmit_of") is None and set(ids(sb, 2)) <= set(ids(sb, 6))


# ------------------------------------------------------------------------------------------------ 4
def test_other_code_under_the_zero_condition_is_settled_at_zero_and_stops(tmp_path):
    sb = tmp_path / "sb"
    behave(sb, final_status={"2": "failed"}, failed_code="invalid_request", failed_counts=ZERO)
    r = run(sb, "--wait")
    assert r.returncode == 6 and "batch-failed" in r.stderr, r.stdout + r.stderr
    bid = state(sb)["waves"][2]["files"][0]["batch_id"]
    s = [x for x in settlements(sb) if x["batch"] == bid]
    assert s and s[0]["zero_unrun"] and not s[0]["held_at_bound"] and s[0]["actual_usd"] == -s[0]["bound_usd"]
    assert len(state(sb)["waves"]) == 3


# ------------------------------------------------------------------------------------------------ 5
def test_restart_between_refusal_and_resubmission_keeps_count_and_time(tmp_path, R_clock, capsys):
    R, clock, _ = R_clock
    sb = tmp_path / "sb"
    token_behave(sb, waves=("2", "3"))
    out = until_refused(sb, capsys)
    nb = (clock.t + dt.timedelta(seconds=1800)).isoformat(timespec="seconds")
    assert f"re-submission 1 of {L.RESUBMIT_MAX} not before {nb}" in out and "nothing was sent" in out
    creates = provider(sb)["creates"]
    n_appr = len(list((sb / "ops" / L.APPROVALS_DIR).iterdir()))
    clock.t += dt.timedelta(seconds=600)
    assert _main(sb) == 5
    assert f"not before {nb}" in capsys.readouterr().out
    assert provider(sb)["creates"] == creates and len(list((sb / "ops" / L.APPROVALS_DIR).iterdir())) == n_appr
    assert len(state(sb)["waves"]) == 3
    clock.t += dt.timedelta(seconds=1201)
    assert _main(sb) == 5
    st = state(sb)
    assert st["waves"][3]["attempt"] == 1 and st["waves"][3]["resubmit_of"] == 2 and not st.get("resubmit")
    assert _main(sb) == 5                         # wave 3 refused too
    st = state(sb)
    assert st["resubmit"]["attempt"] == 2 and st["resubmit"]["from_wave"] == 3
    assert st["resubmit"]["not_before"] == (clock.t + dt.timedelta(seconds=3600)).isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------------ 6
def test_wait_sleeps_the_remaining_time_then_creates(tmp_path, R_clock):
    R, clock, sleeps = R_clock
    sb = tmp_path / "sb"
    token_behave(sb)
    assert _main(sb, "--wait") == 0
    assert sleeps == [1800.0]
    assert state(sb)["waves"][3]["attempt"] == 1


# ------------------------------------------------------------------------------------------------ 7
def test_lower_queue_limit_on_resume(tmp_path):
    sb = tmp_path / "sb"
    behave(sb)
    assert run(sb).returncode == 5
    assert run(sb).returncode == 5
    w1 = state(sb)["waves"][1]
    files1 = [(f["name"], f["sha256"]) for f in w1["files"]]
    r = run(sb, "--queue-limit", "3000")
    assert r.returncode == 5, r.stdout + r.stderr
    st = state(sb)
    assert [(f["name"], f["sha256"]) for f in st["waves"][1]["files"]] == files1
    assert st["queue_limit"] == 3000 and st["waves"][2]["planned_input"] <= 0.9 * 3000
    ch = st["queue_limit_changes"]
    assert len(ch) == 1 and ch[0]["old"] == 6000 and ch[0]["new"] == 3000 and ch[0]["at"]
    before = (sb / "run" / "state.json").read_bytes()
    r = run(sb, "--queue-limit", "6000")
    assert r.returncode == 4 and "a started run takes only a lower limit" in r.stderr, r.stdout + r.stderr
    assert (sb / "run" / "state.json").read_bytes() == before
    r = run(sb, "--queue-limit", "3000")
    assert r.returncode == 5
    assert state(sb)["queue_limit"] == 3000 and len(state(sb)["queue_limit_changes"]) == 1


def test_lower_queue_limit_cuts_a_pending_resubmission(tmp_path, R_clock, capsys):
    R, clock, _ = R_clock
    sb = tmp_path / "sb"
    token_behave(sb)
    until_refused(sb, capsys)
    clock.t += dt.timedelta(seconds=1801)
    assert _main(sb, "--queue-limit", "2000", "--wait") == 0
    st = state(sb)
    w2, w3 = st["waves"][2], st["waves"][3]
    assert w3["resubmit_of"] == 2 and w3["n"] < w2["n"] and w3["planned_input"] <= 0.9 * 2000
    assert ids(sb, 3) == ids(sb, 2)[:w3["n"]]
    answered = {L.base_id(x["custom_id"]) for x in results(sb) if L.outcome_of(x) != "error"}
    assert {L.base_id(c) for c in ids(sb, 2)} <= answered


# ------------------------------------------------------------------------------------------------ 8
@pytest.mark.parametrize("kw", [
    dict(final_status={"2": "failed"}, failed_counts={"total": 5, "completed": 1, "failed": 0}),
    dict(final_status={"2": "failed"}, failed_counts=None),
    dict(final_status={"2": "failed"}, failed_counts=ZERO, failed_files=True),
    dict(final_status={"2": "cancelled"}),
], ids=["completed-1", "counts-null", "error-file", "cancelled"])
def test_held_at_the_bound_as_now(tmp_path, kw):
    sb = tmp_path / "sb"
    behave(sb, failed_code=TOKEN, **kw)
    r = run(sb, "--wait")
    status = kw["final_status"]["2"]
    assert r.returncode == 6 and f"batch-{status}" in r.stderr, r.stdout + r.stderr
    bid = state(sb)["waves"][2]["files"][0]["batch_id"]
    s = [x for x in settlements(sb) if x["batch"] == bid]
    assert s and s[0]["held_at_bound"] and s[0]["actual_usd"] == 0.0 and not s[0]["zero_unrun"]
    assert not state(sb).get("resubmit")


def test_expired_settled_at_measured_usage_as_now(tmp_path):
    sb = tmp_path / "sb"
    behave(sb, final_status={"2": "expired"})
    r = run(sb, "--wait")
    assert r.returncode == 0, r.stdout + r.stderr
    bid = state(sb)["waves"][2]["files"][0]["batch_id"]
    s = [x for x in settlements(sb) if x["batch"] == bid][0]
    assert s["status"] == "expired" and not s["held_at_bound"] and not s["zero_unrun"]
    assert abs(s["actual_usd"] - (s["measured_usd"] - s["bound_usd"])) < 2e-6


# ------------------------------------------------------------------------------------------------ 9
@pytest.mark.parametrize("counts", [{"total": 5, "completed": 0, "failed": 0}, {"completed": 0, "failed": 0},
                                    {"total": None, "completed": 0, "failed": 0}],
                         ids=["total-5", "total-missing", "total-null"])
def test_owner_condition_requires_total_zero(tmp_path, counts):
    """F1 as decided by the owner (reply on DD-053, 2026-11-18 12:06 NZ, item 1): total == 0 is part of the condition.
    A failed record with no files, 0 completed and 0 failed but a total above 0 (or no total) stays held at its bound
    and stops for the owner, with no automatic re-submission even for token_limit_exceeded."""
    sb = tmp_path / "sb"
    behave(sb, final_status={"2": "failed"}, failed_code=TOKEN, failed_counts=counts)
    r = run(sb, "--wait")
    assert r.returncode == 6 and "batch-failed" in r.stderr, r.stdout + r.stderr
    st = state(sb)
    bid = st["waves"][2]["files"][0]["batch_id"]
    s = [x for x in settlements(sb) if x["batch"] == bid][0]
    assert s["held_at_bound"] and s["actual_usd"] == 0.0 and not s["zero_unrun"]
    assert not st.get("resubmit") and len(st["waves"]) == 3


# ------------------------------------------------------------------------------------------------ 10
def test_one_time_release_of_an_already_settled_refused_batch(tmp_path, monkeypatch):
    import layer2_run as R
    sb = tmp_path / "sb"
    behave(sb, final_status={"2": "failed"}, failed_counts=ZERO)
    real = R.zero_unrun
    n = {"k": 0}

    def old_rule_first(b):
        n["k"] += 1
        return False if n["k"] == 1 else real(b)

    monkeypatch.setattr(R, "zero_unrun", old_rule_first)
    assert _main(sb, "--wait") == 6
    bid = state(sb)["waves"][2]["files"][0]["batch_id"]
    rel = R.release_id(bid)
    assert rel == f"settle-{L.TASK}-{bid}-release"
    s = [x for x in settlements(sb) if x["batch"] == bid][0]
    assert s["held_at_bound"] and s["actual_usd"] == 0.0
    assert _main(sb, "--wait") == 6                                    # held: no acknowledgement, no release
    assert not [r for r in ledger(sb) if r["batch_id"] == rel]
    assert _main(sb, "--wait", "--owner-ack", "batch-failed", "--note", "go on (test)") == 0
    bound = [r for r in ledger(sb) if r["batch_id"] == bid][0]
    rows = [r for r in ledger(sb) if r["batch_id"] == rel]
    assert len(rows) == 1 and rows[0]["actual_usd"] == -bound["estimated_usd"]
    assert set(rows[0]) <= LEDGER_KEYS
    assert abs(batch_net(sb, bid)) < 1e-9
    assert len([x for x in settlements(sb) if x["batch_id"] == rel]) == 1
    _R, ctx = ctx_for(sb)
    assert R.unsettled_rows(ctx) == []
    # rows of another task and of a layer-2 batch not in the state
    assert R.budget_check(ctx, "record", "--batch-id", "batch_other", "--task", "OTHER-TASK", "--workspace", "oracle",
                          "--estimated-usd", "1")[0] == 0
    assert R.record(ctx, "batch_foreign", 1.0) == 0 and R.record(ctx, R.settle_id("batch_foreign"), 0.0, actual=0.0) == 0
    led0 = (sb / "ops" / "ledger" / "batches.jsonl").read_bytes()
    st = state(sb)
    R.release_settled(ctx, st)                                          # a second call adds nothing
    assert (sb / "ops" / "ledger" / "batches.jsonl").read_bytes() == led0
    f = st["waves"][2]["files"][0]                                      # crash between the ledger row and the state
    f.pop("released")
    R.save_state(ctx, st)
    n_sett = len(settlements(sb))
    R.release_settled(ctx, st)
    assert (sb / "ops" / "ledger" / "batches.jsonl").read_bytes() == led0
    assert len(settlements(sb)) == n_sett and state(sb)["waves"][2]["files"][0]["released"] is True
    assert not [r for r in ledger(sb) if r["batch_id"].endswith("-release") and r["batch_id"] != rel]
    assert R.unsettled_rows(ctx) == []


# ------------------------------------------------------------------------------------------------ 11
def test_ledger_rows_keep_their_form(tmp_path):
    sb = tmp_path / "sb"
    token_behave(sb)
    assert run(sb, "--wait").returncode == 0
    rows = [r for r in ledger(sb) if r.get("workspace") == L.WORKSPACE]
    assert rows and all(set(r) <= LEDGER_KEYS for r in rows)


# ------------------------------------------------------------------------------------------------ 12
def test_token_limit_refusal_of_the_canary_still_stops_for_the_owner(tmp_path):
    sb = tmp_path / "sb"
    token_behave(sb, waves=("0",))
    r = run(sb, "--wait")
    assert r.returncode == 6 and "batch-failed" in r.stderr, r.stdout + r.stderr
    st = state(sb)
    assert st["waves"][0]["status"] == "superseded" and not st.get("resubmit") and len(st["waves"]) == 1


# ------------------------------------------------------------------------------------------------ 13
def test_lost_create_on_a_resubmission_is_adopted(tmp_path):
    sb = tmp_path / "sb"
    token_behave(sb)
    for _ in range(3):
        assert run(sb).returncode == 5
    token_behave(sb, lose_create=provider(sb)["creates"] + 1)
    r = run(sb)
    assert r.returncode == 5 and "returned no batch id" in r.stdout, r.stdout + r.stderr
    r = run(sb, "--wait")
    assert r.returncode == 0, r.stdout + r.stderr
    st = state(sb)
    assert st["waves"][3]["resubmit_of"] == 2 and st["waves"][3]["files"][0]["batch_id"]
    creates = [c for c in provider(sb)["calls"] if c["what"] == "create" and c["metadata"]["wave"] == "3"]
    assert len(creates) == 1


# ------------------------------------------------------------------------------------------------ 14
def test_report_counts_and_unverified_sentence(tmp_path):
    sb = tmp_path / "sb"
    token_behave(sb)
    assert run(sb, "--wait").returncode == 0
    r = run(sb, cmd="report")
    assert r.returncode == 0, r.stdout + r.stderr
    text = (sb / "run" / "report.md").read_text()
    assert "settled batches 5, held at their bound 0, settled at zero (refused before any request ran) 1" in text
    assert L.UNVERIFIED[0] in text
    assert "settles at zero a failed batch whose provider record shows no output file" in L.UNVERIFIED[0]


# ------------------------------------------------------------------------------------------------ check fixes (Fable)
def test_resubmission_count_survives_a_create_that_left_no_batch(tmp_path):
    sb = tmp_path / "sb"
    token_behave(sb, waves=("2", "4", "5", "6"), create_errors=["ok", "ok", "ok", "503"])
    assert run(sb, "--wait").returncode == 5                      # wave 3 = re-submission 1: the create answers 503
    r = run(sb, "--wait")
    assert r.returncode == 6 and "batch-failed" in r.stderr, r.stdout + r.stderr
    st = state(sb)
    assert [(w["status"], w.get("resubmit_of"), w.get("attempt")) for w in st["waves"][3:]] == \
        [("superseded", 2, 1), ("settled", 2, 1), ("settled", 2, 2), ("settled", 2, 3)]
    assert provider(sb)["creates"] == 6 and all(ids(sb, k) == ids(sb, 2) for k in (3, 4, 5, 6))


def test_refused_queue_limit_with_an_acknowledgement_records_nothing(tmp_path):
    sb = tmp_path / "sb"
    behave(sb, final_status={"2": "failed"})
    assert run(sb, "--wait").returncode == 6
    before = (sb / "run" / "state.json").read_bytes()
    r = run(sb, "--owner-ack", "batch-failed", "--note", "go on (test)", "--queue-limit", "6001")
    assert r.returncode == 4 and "the acknowledgement was not recorded" in r.stderr, r.stdout + r.stderr
    assert (sb / "run" / "state.json").read_bytes() == before
    assert run(sb).returncode == 6                                # still held
