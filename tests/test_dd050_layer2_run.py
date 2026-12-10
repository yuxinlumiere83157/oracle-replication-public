"""DD-050 (owner note 2026-11-18 ~05:00 NZ): the layer-2 runner under the run's own gate.

Offline only: the mock provider, sandbox ops directories under tmp_path with an invented budget file, no key, no
network. The sandbox's general gate is closed for good (date floor 2099-01-01, every owner prerequisite false,
prices_verified false), so anything the runner sends here was approved by the layer-2 gate alone; the calendar
proof (2026-11-18 and 2026-11-19 against a floor of 2026-11-20) is tests/test_budget_layer2_gate.py.
"""
from __future__ import annotations

import datetime as dt
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from oracle_cls import layer2 as L  # noqa: E402

RUN = ROOT / "scripts" / "layer2_run.py"
D = dt.date


def cfg(key: bool = True, general_open: bool = False) -> dict:
    c = {"sandbox": True, "prices_verified": general_open, "batch_discount": 0.5,
         "paid_api_not_before": "2026-11-01" if general_open else "2099-01-01",
         "owner_prerequisites": {k: general_open for k in ("api_credits_linked", "auto_reload_disabled_confirmed",
                                                           "workspace_keys_created")},
         "models": {"claude-haiku-5-5": {"input": 0.10, "output": 0.50, "shrink_rank": 1},
                    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "shrink_rank": 1},
                    L.MODEL_ID: {"input": 0.15, "output": 0.60, "shrink_rank": 1, "model_version": "invented",
                                 "checked_on": "2026-11-18"}},
         "workspaces": {"comp971": {"cap_usd": 60.0}, "oracle": {"cap_usd": 115.0}, L.WORKSPACE: {"cap_usd": L.CAP_USD}},
         "defaults": {"retry_margin": L.MARGINS[0], "safety_buffer": L.MARGINS[1]}}
    if key:
        c[L.GATE_KEY] = good_key()
    return c


def good_key() -> dict:
    return {"task": L.TASK, "workspace": L.WORKSPACE, "model": L.MODEL_ID, "not_before": "2026-11-18",
            "owner_confirmed": {k: True for k in L.GATE_CONFIRMATIONS}}


def sandbox(tmp_path: Path, c: dict) -> Path:
    """A sandbox the runner accepts as it is (scripts/layer2_run.py make_sandbox keeps an existing budget.yaml)."""
    sb = tmp_path / "sb"
    ops = sb / "ops"
    (ops / "ledger").mkdir(parents=True)
    (ops / "budget.yaml").write_text(yaml.safe_dump(c, sort_keys=False), encoding="utf-8")
    (ops / "budget_check.py").write_bytes((ROOT / "ops" / "budget_check.py").read_bytes())
    (ops / "ledger" / "batches.jsonl").write_text("", encoding="utf-8")
    return sb


# LAYER2-TESTFIX: a mock run reads the real NZ clock unless given --today; after LAST_SUBMISSION (2026-12-04)
# it stops before any wave, so helpers pin a date inside the window when the test names none.
MOCK_TODAY = "2026-12-03"


def _pin(args) -> tuple:
    return tuple(args) if "--today" in args else (*args, "--today", MOCK_TODAY)


def run(sb: Path, *args, cmd: str = "advance"):
    args = _pin(args)
    e = {k: v for k, v in os.environ.items() if k not in ("P15_OPS", "P15_NOW", "OPENAI_API_KEY")}
    return subprocess.run([sys.executable, "-I", str(RUN), cmd, "--mock", "--sandbox", str(sb), *args],
                          capture_output=True, text=True, env=e, timeout=900)


def state(sb: Path) -> dict:
    return json.loads((sb / "run" / "state.json").read_text())


def batches(sb: Path) -> dict:
    p = sb / "provider" / "provider_state.json"
    return json.loads(p.read_text())["batches"] if p.exists() else {}


def files(sb: Path, name: str) -> list:
    return sorted((sb / "ops" / name).glob("*.json")) if (sb / "ops" / name).exists() else []


# ------------------------------------------------------------------------------------------------ the runner's own floor
def test_floor_without_the_key_is_2026_11_20():
    c = cfg(key=False)
    assert "2026-11-20" in L.floor_problem(c, D(2026, 11, 18))
    assert "2026-11-20" in L.floor_problem(c, D(2026, 11, 19))
    assert L.floor_problem(c, D(2026, 11, 20)) is None
    assert L.NOT_BEFORE == D(2026, 11, 20)


def test_floor_with_the_owners_key_is_its_own_date():
    c = cfg()
    assert L.floor_problem(c, D(2026, 11, 18)) is None and L.floor_problem(c, D(2026, 11, 19)) is None
    assert "2026-11-18" in L.floor_problem(c, D(2026, 11, 17))
    c[L.GATE_KEY]["not_before"] = D(2026, 11, 19)          # YAML reads an unquoted date as a date
    assert "2026-11-19" in L.floor_problem(c, D(2026, 11, 18)) and L.floor_problem(c, D(2026, 11, 19)) is None


@pytest.mark.parametrize("change", [
    lambda k: k.update(task="P10-pilot"), lambda k: k.update(workspace="oracle"), lambda k: k.update(model="gpt-4o-mini"),
    lambda k: k.pop("not_before"), lambda k: k.update(not_before="soon"), lambda k: k.pop("owner_confirmed"),
    lambda k: k["owner_confirmed"].update(prepaid_usd_45=False), lambda k: k["owner_confirmed"].pop("auto_recharge_off"),
    lambda k: k["owner_confirmed"].update(price_row_checked="yes"), lambda k: k["owner_confirmed"].update(more=True),
    lambda k: k.update(also="P10-pilot")])
def test_a_wrong_key_refuses_on_every_day(change):
    """Fail closed: a key that is present but wrong sends nothing, on 2026-11-18 and after 2026-11-20 alike."""
    c = cfg()
    change(c[L.GATE_KEY])
    for day in (D(2026, 11, 18), D(2026, 11, 25)):
        assert "nothing is submitted" in L.floor_problem(c, day)
    c[L.GATE_KEY] = True
    assert "nothing is submitted" in L.floor_problem(c, D(2026, 11, 25))


def test_the_runner_has_no_other_date_floor_and_names_the_same_key_as_the_gate():
    import layer2_run as R
    src = inspect.getsource(R)
    assert "ctx.today < L.NOT_BEFORE" not in src.replace("before = ctx.today < L.NOT_BEFORE", "")
    assert src.count("L.floor_problem(") == 3              # preflight, main (before the run directory), check
    gate = (ROOT / "ops" / "budget_check.py").read_text(encoding="utf-8")
    for const in (f'LAYER2_GATE_KEY = "{L.GATE_KEY}"', f'LAYER2_TASK = "{L.TASK}"', f'LAYER2_WORKSPACE = "{L.WORKSPACE}"',
                  f'LAYER2_MODEL = "{L.MODEL_ID}"', f"LAYER2_CAP_USD = {L.CAP_USD}", f'LAYER2_APPROVALS = "{L.APPROVALS_DIR}"'):
        assert const in gate, const
    assert f"LAYER2_GATE_FIELDS = {L.GATE_FIELDS!r}".replace("'", '"') in gate
    assert f"LAYER2_CONFIRMATIONS = {L.GATE_CONFIRMATIONS!r}".replace("'", '"') in gate


def test_the_check_command_builds_no_client_and_writes_no_approval():
    import layer2_run as R
    src = inspect.getsource(R.check_cmd)
    assert "OpenAIBatchClient" not in src and "preflight(" not in src and "MockProvider" not in src
    assert src.count("budget_check(ctx, \"check\"") == 2 and src.count("--dry-run") >= 2
    assert "record(" not in src


# ------------------------------------------------------------------------------------------------ end to end on mocks
def test_under_the_own_gate_the_canary_is_the_first_and_only_first_submission(tmp_path):
    sb = sandbox(tmp_path, cfg())
    r = run(sb)                                            # one call, no --wait: the owner's first call
    assert r.returncode == 5 and "wave 0 submitted" in r.stdout, r.stdout + r.stderr
    st = state(sb)
    assert [w["kind"] for w in st["waves"]] == ["canary"]
    b = batches(sb)
    assert b and {x["metadata"]["wave"] for x in b.values()} == {"0"}
    ap = files(sb, L.APPROVALS_DIR)
    assert len(ap) == 1 and files(sb, "budget_approvals") == []
    d = json.loads(ap[0].read_text())
    assert d["gate"] == L.GATE_KEY and d["gate_reasons"] == [] and d["approved"] is True
    assert d["task"] == L.TASK and d["workspace"] == L.WORKSPACE and {i["model"] for i in d["items"]} == {L.MODEL_ID}
    led = [json.loads(x) for x in (sb / "ops" / "ledger" / "batches.jsonl").read_text().splitlines() if x.strip()]
    assert led and all(x["workspace"] == L.WORKSPACE and x["task"] == L.TASK and x["approval"] == ap[0].name for x in led)


def test_under_the_own_gate_the_whole_mock_run_ends_with_one_approval_per_wave(tmp_path):
    sb = sandbox(tmp_path, cfg())
    r = run(sb, "--wait")
    assert r.returncode == 0, r.stdout + r.stderr
    st = state(sb)
    live = [w for w in st["waves"] if w["status"] != "superseded"]
    assert live[0]["kind"] == "canary" and len(live) > 1
    ap = files(sb, L.APPROVALS_DIR)
    assert len(ap) == len(st["waves"]) and files(sb, "budget_approvals") == []
    assert all(json.loads(p.read_text())["gate"] == L.GATE_KEY for p in ap)
    used = [json.loads(x) for x in (sb / "ops" / "ledger" / "used_approvals.jsonl").read_text().splitlines()]
    assert len(used) == len(ap) and len({u["approval_sha256"] for u in used}) == len(ap)      # single use


@pytest.mark.parametrize("change", [
    lambda c: c.pop(L.GATE_KEY),
    lambda c: c[L.GATE_KEY]["owner_confirmed"].update(prepaid_usd_45=False),
    lambda c: c[L.GATE_KEY].update(not_before="2099-01-01"),
    lambda c: c[L.GATE_KEY].update(model="gpt-4o-mini"),
    lambda c: c["workspaces"][L.WORKSPACE].update(cap_usd=60.0)])
def test_without_a_complete_key_nothing_is_sent(tmp_path, change):
    c = cfg()
    change(c)
    sb = sandbox(tmp_path, c)
    r = run(sb, "--wait")
    assert r.returncode == 2 and "budget gate closed" in r.stderr, r.stdout + r.stderr
    assert batches(sb) == {} and files(sb, L.APPROVALS_DIR) == [] and files(sb, "budget_approvals") == []
    assert (sb / "ops" / "ledger" / "batches.jsonl").read_text() == ""
    assert not (sb / "ops" / "ledger" / "used_approvals.jsonl").exists()


def test_an_approval_from_the_general_directory_is_refused_by_the_runner(tmp_path):
    """The runner takes this task's approvals from budget_approvals_layer2/ only."""
    import layer2_run as R
    sb = sandbox(tmp_path, cfg())
    assert run(sb).returncode == 5
    st = state(sb)
    w = st["waves"][0]
    src = sb / "ops" / L.APPROVALS_DIR / w["approval"]
    (sb / "ops" / "budget_approvals").mkdir()
    moved = sb / "ops" / "budget_approvals" / src.name
    moved.write_text(src.read_text())

    class C:
        ops = sb / "ops"
    assert "not from this run's ops dir" in R.validate_approval(C, moved, st, w, w["out_bound"])


# ------------------------------------------------------------------------------------------------ the owner's check
def test_check_reports_ready_and_shows_every_other_run_refused(tmp_path):
    sb = sandbox(tmp_path, cfg())
    r = run(sb, "--today", "2026-11-18", cmd="check")
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout
    assert "nothing is sent by this command" in out and "first submission = canary" in out
    assert f"gate `{L.GATE_KEY}`: open" in out
    assert out.count("REFUSED  ") == 4 and "NOT REFUSED" not in out
    assert "date gate: paid API not before 2099-01-01" in out and "owner prerequisite not confirmed: api_credits_linked" in out
    assert "every item must name the model" in out
    assert batches(sb) == {} and files(sb, L.APPROVALS_DIR) == [] and not (sb / "run" / "state.json").exists()
    assert (sb / "ops" / "ledger" / "batches.jsonl").read_text() == ""


def test_check_without_the_key_is_not_ready(tmp_path):
    sb = sandbox(tmp_path, cfg(key=False))
    r = run(sb, "--today", "2026-11-18", cmd="check")
    assert r.returncode == 2 and "NO   budget gate (dry run)" in r.stdout and "gate `global`" in r.stdout
    assert "NOT REFUSED" not in r.stdout


def test_check_stops_when_another_run_is_not_refused_before_the_floor(tmp_path):
    """The alarm: if, before 2026-11-20, the budget gate would approve any other paid run, the check exits 3."""
    sb = sandbox(tmp_path, cfg(general_open=True))
    r = run(sb, "--today", "2026-11-18", cmd="check")
    assert r.returncode == 3 and "NOT REFUSED" in r.stdout and "STOP" in r.stderr
    r = run(sb, "--today", "2026-11-21", cmd="check")
    assert r.returncode == 0 and "follow the general gate" in r.stdout


# ------------------------------------------------------------------------------------------------ DD-050 review C2, C3
def _refusing_key(c: dict, which: str) -> dict:
    if which == "confirmation false":
        c[L.GATE_KEY]["owner_confirmed"]["prepaid_usd_45"] = False
    else:
        c[L.GATE_KEY]["not_before"] = "2099-01-01"
    return c


@pytest.mark.parametrize("which", ["confirmation false", "later not_before"])
def test_c2_the_mock_sandbox_drops_the_owners_block(tmp_path, monkeypatch, which):
    """Review DD-050-opus C2: the offline sandbox never inherits the owner's key. An invented workspace budget file
    (not a sandbox) carries the owner's block in a refusing state; the sandbox built from it has no block, and the
    mock run and the mock check pass, while the real-mode gate decision on that same invented file still refuses."""
    import importlib.util
    import layer2_run as R
    invented = _refusing_key(cfg(), which)
    invented.pop("sandbox")
    ws = tmp_path / "ws" / "ops"
    ws.mkdir(parents=True)
    (ws / "budget.yaml").write_text(yaml.safe_dump(invented, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(R.paid, "repo_workspace_ops", lambda start: ws)
    sb = tmp_path / "sb"
    ops = R.make_sandbox(sb)
    sb2 = tmp_path / "sb2"
    R.make_sandbox(sb2)
    # the mock run and the mock check do not depend on the owner's block
    r = run(sb, "--wait")
    assert r.returncode == 0, r.stdout + r.stderr
    r = run(sb2, cmd="check")
    assert r.returncode == 0, r.stdout + r.stderr
    copied = yaml.safe_load((ops / "budget.yaml").read_text(encoding="utf-8"))
    assert copied["sandbox"] is True and L.GATE_KEY not in copied
    # the real-mode decisions on the same invented file still refuse (in-process functions only; nothing is run)
    on_disk = yaml.safe_load((ws / "budget.yaml").read_text(encoding="utf-8"))
    assert on_disk[L.GATE_KEY] == invented[L.GATE_KEY]
    for day in (D(2026, 11, 18), D(2026, 11, 21)):
        assert L.floor_problem(on_disk, day)
    monkeypatch.delenv("P15_OPS", raising=False)
    spec = importlib.util.spec_from_file_location("bc_c2", ROOT / "ops" / "budget_check.py")
    bc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bc)
    plan = dict(task=L.TASK, workspace=L.WORKSPACE, task_cap_usd=L.CAP_USD,
                items=[dict(model=L.MODEL_ID, n=1, in_tok=100, out_tok=32, batch=True)])
    reasons = bc.gate_reasons(on_disk, plan)
    want = "owner confirmation not set: prepaid_usd_45" if which == "confirmation false" else "not before 2099-01-01"
    assert any(want in x for x in reasons), reasons


def test_c3_the_checks_canary_count_is_what_the_first_submission_sends(tmp_path):
    """Review DD-050-opus C3: the check counts the whole canary, the runner's first submission (next_wave_ids)."""
    import re
    sb = sandbox(tmp_path, cfg())
    r = run(sb, "--today", "2026-11-18", cmd="check")
    assert r.returncode == 0, r.stdout + r.stderr
    m = re.search(r"first submission = canary \((\d+) requests\)", r.stdout)
    assert m, r.stdout
    r = run(sb)
    assert r.returncode == 5, r.stdout + r.stderr
    w0 = state(sb)["waves"][0]
    assert w0["kind"] == "canary" and int(m.group(1)) == w0["n"]
