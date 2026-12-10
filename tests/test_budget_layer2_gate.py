"""DD-050 (oracle-replication; owner note 2026-11-18 ~05:00 NZ): the layer-2 run on
gpt-4o-mini-2024-07-18 has a gate of its own in ops/budget_check.py, opened only by a key the OWNER writes into
budget.yaml; every other paid run keeps the global gate (date floor 2026-11-20, owner prerequisites, prices_verified).

The same file is kept in two places, byte for byte: oracle-replication tests/ (it tests the repository's byte copy
ops/budget_check.py) and the workspace ops/tests/ (it tests the workspace gate). Sandbox ops directories under tmp_path
only (`sandbox: true`, P15_OPS, P15_NOW); an invented budget file with the structure of the real one; invented plans;
no model, no provider, no network. The guard hook is run read-only against an invented workspace (P15_WORKSPACE).

Each test of the group "leak" fails if the layer-2 opening reaches another task, workspace, model or provider.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "budget_check.py" if (HERE.parent / "budget_check.py").exists() \
    else HERE.parent / "ops" / "budget_check.py"
GUARD = next((p for p in (HERE.parent / "hooks" / "guard.py", Path("<workspace>/ops/hooks/guard.py"))
              if p.exists()), None)

KEY = "layer2_gate_20261118"
L2_DIR = "budget_approvals_layer2"
MODEL = "gpt-4o-mini-2024-07-18"
V2 = "952ff3b94e29058903d49f3fd1611354d9c03ea92e3dc5e4ea2d2bccb5db438b"   # study record 2 (budget_check.py)
D18 = "2026-11-18T12:00:00+13:00"      # the day of the owner's note
D19 = "2026-11-19T23:59:00+13:00"      # the last minute before the general floor
D21 = "2026-11-21T10:00:00+13:00"

GLOBAL_CLOSED = ["date gate: paid API not before 2026-11-20",
                 "owner prerequisite not confirmed: api_credits_linked",
                 "owner prerequisite not confirmed: auto_reload_disabled_confirmed",
                 "owner prerequisite not confirmed: workspace_keys_created",
                 "prices_verified is false: re-check the official pricing page first"]


def base_cfg() -> dict:
    """An invented budget file with the structure of the workspace's on 2026-11-18: every general gate closed."""
    return {
        "sandbox": True, "prices_verified": False, "batch_discount": 0.5, "paid_api_not_before": "2026-11-20",
        "owner_prerequisites": {"api_credits_linked": False, "auto_reload_disabled_confirmed": False,
                                "workspace_keys_created": False},
        "models": {"claude-fable-5-2": {"input": 8.0, "output": 40.0, "shrink_rank": 3},
                   "claude-opus-5-5": {"input": 4.0, "output": 20.0, "shrink_rank": 2},
                   "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "shrink_rank": 1},
                   "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "shrink_rank": 1},
                   "deepseek-flash": {"input": 0.30, "output": 1.20, "shrink_rank": 1},
                   "gpt-4o-mini": {"input": 0.15, "output": 0.60, "shrink_rank": 1}},   # the alias: never this run
        "workspaces": {"comp971": {"cap_usd": 60.0}, "oracle": {"cap_usd": 115.0}, "unallocated": {"cap_usd": 25.0},
                       "noncl": {"cap_usd": 5.0}},
        "defaults": {"retry_margin": 0.10, "safety_buffer": 0.15},
    }


def owner_lines(c: dict) -> dict:
    """What the owner adds for the layer-2 run (memo section 'Owner steps'): the price row, the cap, the gate key."""
    c["models"][MODEL] = {"input": 0.15, "output": 0.60, "shrink_rank": 1,
                          "model_version": "gpt-4o-mini-2024-07-18 (only snapshot listed; deprecated)",
                          "checked_on": "2026-11-18"}
    c["workspaces"]["layer2"] = {"cap_usd": 45.0}
    c[KEY] = {"task": "LAYER2-RUN", "workspace": "layer2", "model": MODEL, "not_before": "2026-11-18",
              "owner_confirmed": {"prepaid_usd_45": True, "auto_recharge_off": True, "price_row_checked": True}}
    return c


def make(tmp_path: Path, c: dict) -> Path:
    d = tmp_path / "ops"
    d.mkdir(parents=True, exist_ok=True)
    (d / "budget.yaml").write_text(yaml.safe_dump(c, sort_keys=False), encoding="utf-8")
    return d


@pytest.fixture
def closed(tmp_path):
    """General gates closed, no layer-2 lines at all (the workspace file as it is before the owner acts)."""
    return make(tmp_path, base_cfg())


@pytest.fixture
def opened(tmp_path):
    """General gates closed; the owner's three layer-2 additions in place."""
    return make(tmp_path, owner_lines(base_cfg()))


def bc(d: Path, *args, now: str = D18):
    r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                       env=dict(os.environ, P15_OPS=str(d), P15_NOW=now))
    return r.returncode, json.loads(r.stdout)


def plan(d: Path, task: str, workspace: str, items: list, cap=None, name: str = "plan.json") -> str:
    p = d / name
    p.write_text(json.dumps({"task": task, "workspace": workspace, "task_cap_usd": cap, "items": items}))
    return str(p)


def l2_items(n: int = 100, **kw) -> list:
    return [dict({"model": MODEL, "n": n, "in_tok": 1500, "out_tok": 32, "batch": True}, **kw)]


def l2_plan(d: Path, n: int = 100, **kw) -> str:
    return plan(d, "LAYER2-RUN", "layer2", l2_items(n, **kw), cap=45.0)


def approvals(d: Path) -> dict:
    return {name: sorted(p.name for p in (d / name).glob("*.json")) if (d / name).exists() else []
            for name in ("budget_approvals", L2_DIR)}


NOTHING = {"budget_approvals": [], L2_DIR: []}

# the other paid runs, as their own code would ask the gate (task, workspace, items)
OTHER_RUNS = {
    "oracle P10-pilot (Haiku)": ("P10-pilot", "oracle", [{"model": "claude-haiku-5-5", "n": 50, "in_tok": 2000, "out_tok": 5}]),
    "oracle P10-pilot (Opus)": ("P10-pilot", "oracle", [{"model": "claude-opus-5-5", "n": 50, "in_tok": 2000, "out_tok": 2000}]),
    "oracle P10-pilot (Fable)": ("P10-pilot", "oracle", [{"model": "claude-fable-5-2", "n": 50, "in_tok": 2000, "out_tok": 2000}]),
    "oracle P10-expand": ("P10-expand", "oracle", [{"model": "claude-opus-5-5", "n": 100, "in_tok": 2000, "out_tok": 2000}]),
    "oracle P9-step5": ("P9-step5", "oracle", [{"model": "claude-sonnet-5-5", "n": 50, "in_tok": 2000, "out_tok": 5}]),
    "oracle FRESH-PROBE": ("FRESH-PROBE", "oracle", [{"model": "claude-haiku-5-5", "n": 50, "in_tok": 2000, "out_tok": 5}]),
    "oracle DeepSeek comparator": ("P10-noncl", "noncl", [{"model": "deepseek-flash", "n": 50, "in_tok": 2000, "out_tok": 5}]),
    "COMP971 A11": ("A11", "comp971", [{"model": "claude-sonnet-5-5", "n": 6, "in_tok": 3000, "out_tok": 2000,
                                        "study_record_sha256": V2}]),
    "COMP971 P7-step4": ("P7-step4", "comp971", [{"model": "claude-sonnet-5-5", "n": 6, "in_tok": 3000, "out_tok": 2000,
                                                  "study_record_sha256": V2}]),
    "COMP971 STUDY-COLLECTION": ("STUDY-COLLECTION", "comp971", [{"model": "claude-sonnet-5-5", "n": 6, "in_tok": 3000,
                                                                  "out_tok": 2000, "study_record_sha256": V2}]),
    "COMP971 XCB-STEP3": ("XCB-STEP3", "comp971", [{"model": "claude-sonnet-5-5", "n": 20, "in_tok": 3000, "out_tok": 500}]),
    "an unallocated task": ("ANY-OTHER", "unallocated", [{"model": "claude-haiku-5-5", "n": 5, "in_tok": 100, "out_tok": 10}]),
}


# ------------------------------------------------------------------------------------------------ the opening itself
def test_without_the_owners_key_layer2_is_held_by_the_general_gate(tmp_path):
    """No default: the price row and the cap alone open nothing before 2026-11-20."""
    c = owner_lines(base_cfg())
    del c[KEY]
    d = make(tmp_path, c)
    rc, out = bc(d, "check", l2_plan(d))
    assert rc == 2 and out["approved"] is False and out["gate"] == "global"
    assert out["gate_reasons"] == GLOBAL_CLOSED
    assert approvals(d) == NOTHING


@pytest.mark.parametrize("now", [D18, D19])
def test_with_the_owners_key_layer2_is_approved_before_the_general_floor(opened, now):
    rc, out = bc(opened, "check", l2_plan(opened), now=now)
    assert rc == 0 and out["approved"] is True and out["gate"] == KEY and out["gate_reasons"] == []
    assert out["workspace"] == "layer2" and out["workspace_cap"] == 45.0
    ap = approvals(opened)
    assert ap["budget_approvals"] == [] and len(ap[L2_DIR]) == 1 and ap[L2_DIR][0].startswith("LAYER2-RUN-")
    assert Path(out["approval_file"]).parent == opened / L2_DIR
    assert not (opened / "budget_approvals").exists()      # the directory the guard hook reads is not even created


def test_dry_run_never_approves_under_the_own_gate(opened):
    rc, out = bc(opened, "check", l2_plan(opened), "--dry-run")
    assert rc == 0 and out["approved"] is False and out["gate"] == KEY and out["gate_reasons"] == []
    assert approvals(opened) == NOTHING


def test_the_cap_still_binds_under_the_own_gate(opened):
    rc, out = bc(opened, "check", l2_plan(opened, n=400_000))      # about US$56 with the margins
    assert rc == 1 and out["approved"] is False and out["estimate_usd"] > 45.0
    assert approvals(opened) == NOTHING


def test_committed_and_record_read_the_layer2_directory(opened):
    """The ledger and the commitment rule work as before for this run: a fresh, unrecorded approval is committed money
    for the next check; `record --approval` finds the file; a duplicate batch id is refused."""
    rc, a = bc(opened, "check", l2_plan(opened, n=100_000))
    assert rc == 0
    rc, b = bc(opened, "check", l2_plan(opened, n=100_000), now="2026-11-18T12:00:01+13:00")
    assert rc == 0 and b["workspace_spent"] == pytest.approx(a["estimate_usd"])
    name = Path(a["approval_file"]).name
    rc, r = bc(opened, "record", "--batch-id", "batch_x", "--task", "LAYER2-RUN", "--workspace", "layer2",
               "--estimated-usd", "1.5", "--approval", name, now="2026-11-18T12:00:02+13:00")
    assert rc == 0 and r["recorded"] is True and r["approval"] == name
    rc, r = bc(opened, "record", "--batch-id", "batch_x", "--task", "LAYER2-RUN", "--workspace", "layer2",
               "--estimated-usd", "1.5", now="2026-11-18T12:00:03+13:00")
    assert rc == 3
    rc, r = bc(opened, "record", "--batch-id", "batch_y", "--task", "LAYER2-RUN", "--workspace", "layer2",
               "--estimated-usd", "1.5", "--approval", "LAYER2-RUN-nope.json")
    assert rc == 4
    rc, s = bc(opened, "spent")
    assert s["layer2"] == 1.5 and s["oracle"] == 0 and s["comp971"] == 0


def test_one_rule_on_both_paths_after_the_general_floor(tmp_path):
    """Without the key and with the general gate open (on or after 2026-11-20, flags set), the layer-2 plan is approved
    by the general gate and its approval still goes to the layer-2 directory."""
    c = owner_lines(base_cfg())
    del c[KEY]
    c["prices_verified"] = True
    c["owner_prerequisites"] = {k: True for k in c["owner_prerequisites"]}
    d = make(tmp_path, c)
    rc, out = bc(d, "check", l2_plan(d), now=D21)
    assert rc == 0 and out["gate"] == "global"
    assert approvals(d)["budget_approvals"] == [] and len(approvals(d)[L2_DIR]) == 1


# ------------------------------------------------------------------------------------------------ the key, fail closed
def _mut(fn):
    def cfg():
        c = owner_lines(base_cfg())
        fn(c)
        return c
    return cfg


BAD_KEYS = {
    "another task": (_mut(lambda c: c[KEY].update(task="P10-pilot")), "task must be 'LAYER2-RUN'"),
    "another workspace": (_mut(lambda c: c[KEY].update(workspace="oracle")), "workspace must be 'layer2'"),
    "the alias": (_mut(lambda c: c[KEY].update(model="gpt-4o-mini")), "model must be"),
    "a Claude model": (_mut(lambda c: c[KEY].update(model="claude-haiku-5-5")), "model must be"),
    "no date": (_mut(lambda c: c[KEY].pop("not_before")), "not_before must be a date"),
    "a word for the date": (_mut(lambda c: c[KEY].update(not_before="now")), "not_before must be a date"),
    "a later date": (_mut(lambda c: c[KEY].update(not_before="2026-11-19")), "not before 2026-11-19"),
    "no confirmations": (_mut(lambda c: c[KEY].pop("owner_confirmed")), "owner confirmation not set: prepaid_usd_45"),
    "one confirmation false": (_mut(lambda c: c[KEY]["owner_confirmed"].update(auto_recharge_off=False)),
                               "owner confirmation not set: auto_recharge_off"),
    "a confirmation as text": (_mut(lambda c: c[KEY]["owner_confirmed"].update(price_row_checked="yes")),
                               "owner confirmation not set: price_row_checked"),
    "an unknown confirmation": (_mut(lambda c: c[KEY]["owner_confirmed"].update(everything=True)), "unknown confirmation"),
    "an unknown field": (_mut(lambda c: c[KEY].update(tasks=["P10-pilot"])), "unknown field"),
    "true instead of a mapping": (_mut(lambda c: c.update({KEY: True})), "must be a mapping"),
    "a cap above 45": (_mut(lambda c: c["workspaces"]["layer2"].update(cap_usd=46.0)), "cap_usd must be 45.0"),
    "a cap below 45": (_mut(lambda c: c["workspaces"]["layer2"].update(cap_usd=35.0)), "cap_usd must be 45.0"),
    "a price row without its date": (_mut(lambda c: c["models"][MODEL].pop("checked_on")), "price row"),
    "a price of zero": (_mut(lambda c: c["models"][MODEL].update(input=0)), "price row"),
}


@pytest.mark.parametrize("name", sorted(BAD_KEYS))
def test_a_wrong_or_incomplete_key_opens_nothing(tmp_path, name):
    cfg, needle = BAD_KEYS[name]
    d = make(tmp_path, cfg())
    rc, out = bc(d, "check", l2_plan(d))
    assert rc == 2 and out["approved"] is False, out
    assert any(needle in r for r in out["gate_reasons"]), out["gate_reasons"]
    assert approvals(d) == NOTHING
    # and whatever the key says, a Claude plan gets exactly the general refusal
    rc, out = bc(d, "check", plan(d, *OTHER_RUNS["oracle P10-pilot (Haiku)"], name="other.json"))
    assert rc == 2 and out["gate"] == "global" and out["gate_reasons"] == GLOBAL_CLOSED
    assert approvals(d) == NOTHING


def test_a_missing_row_or_workspace_is_refused_as_bad_input(tmp_path):
    for drop in ("models", "workspaces"):
        c = owner_lines(base_cfg())
        c[drop].pop(MODEL if drop == "models" else "layer2")
        d = make(tmp_path, c)
        rc, out = bc(d, "check", l2_plan(d))
        assert rc == 4 and out["ok"] is False
        assert approvals(d) == NOTHING


# ------------------------------------------------------------------------------------------------ leak: other runs
@pytest.mark.parametrize("name", sorted(OTHER_RUNS))
@pytest.mark.parametrize("now", [D18, D19])
def test_leak_every_other_paid_run_still_refuses_before_the_floor(opened, name, now):
    """With the owner's layer-2 key in place and a fresh layer-2 approval on disk, every other paid run gets the same
    refusal as before DD-050: exit 2, the date gate and the Claude prerequisites, and no approval file."""
    assert bc(opened, "check", l2_plan(opened), now=now)[0] == 0       # the layer-2 approval exists and is fresh
    before = approvals(opened)
    task, ws, items = OTHER_RUNS[name]
    rc, out = bc(opened, "check", plan(opened, task, ws, items, name="other.json"), now=now)
    assert rc == 2 and out["approved"] is False and out["gate"] == "global", out
    assert out["gate_reasons"] == GLOBAL_CLOSED
    assert approvals(opened) == before and before["budget_approvals"] == []


@pytest.mark.parametrize("name", sorted(OTHER_RUNS))
def test_leak_the_refusal_is_identical_with_and_without_the_key(tmp_path, name):
    task, ws, items = OTHER_RUNS[name]
    outs = []
    for sub, cfg in (("a", base_cfg()), ("b", owner_lines(base_cfg()))):
        (tmp_path / sub).mkdir()
        d = make(tmp_path / sub, cfg)
        rc, out = bc(d, "check", plan(d, task, ws, items))
        outs.append((rc, out["approved"], out["gate"], out["gate_reasons"], out["estimate_usd"], out["limit_usd"]))
    assert outs[0] == outs[1] and outs[0][0] == 2


LEAK_PLANS = {
    "a Claude model under the layer-2 task": ("LAYER2-RUN", "layer2", [{"model": "claude-haiku-5-5", "n": 5, "in_tok": 100, "out_tok": 10}]),
    "a Claude item beside a layer-2 item": ("LAYER2-RUN", "layer2", l2_items(5) + [{"model": "claude-sonnet-5-5", "n": 5, "in_tok": 100, "out_tok": 10}]),
    "DeepSeek under the layer-2 task": ("LAYER2-RUN", "layer2", [{"model": "deepseek-flash", "n": 5, "in_tok": 100, "out_tok": 10}]),
    "the alias under the layer-2 task": ("LAYER2-RUN", "layer2", [{"model": "gpt-4o-mini", "n": 5, "in_tok": 100, "out_tok": 10}]),
    "the layer-2 task in the oracle workspace": ("LAYER2-RUN", "oracle", l2_items(5)),
    "the layer-2 task in the comp971 workspace": ("LAYER2-RUN", "comp971", l2_items(5)),
    "the layer-2 task, not by the Batch API": ("LAYER2-RUN", "layer2", l2_items(5, batch=False)),
    "the layer-2 task without items": ("LAYER2-RUN", "layer2", []),
    "another task with the layer-2 model and workspace": ("P10-noncl", "layer2", l2_items(5)),
    "a task named like the run": ("LAYER2-RUN-2", "layer2", l2_items(5)),
    "the run's name in another case": ("layer2-run", "layer2", l2_items(5)),
    "a Claude model in the layer-2 workspace": ("P10-pilot", "layer2", [{"model": "claude-haiku-5-5", "n": 5, "in_tok": 100, "out_tok": 10}]),
    "the layer-2 model in the oracle workspace": ("P10-pilot", "oracle", l2_items(5)),
}


@pytest.mark.parametrize("name", sorted(LEAK_PLANS))
def test_leak_the_opening_reaches_no_other_task_workspace_model_or_provider(opened, name):
    task, ws, items = LEAK_PLANS[name]
    rc, out = bc(opened, "check", plan(opened, task, ws, items))
    assert rc == 2 and out["approved"] is False, out
    assert out["gate_reasons"], out
    if task != "LAYER2-RUN":
        assert out["gate"] == "global" and out["gate_reasons"] == GLOBAL_CLOSED
    assert approvals(opened) == NOTHING


def test_leak_gate_reasons_without_a_plan_is_the_general_gate(opened):
    """ops/owner_1120.py calls gate_reasons(c) without a plan (verify items 10-15): unchanged by the key."""
    code = ("import json, sys, importlib.util as u; s = u.spec_from_file_location('bc', sys.argv[1]); "
            "m = u.module_from_spec(s); s.loader.exec_module(m); print(json.dumps(m.gate_reasons(m.cfg())))")
    r = subprocess.run([sys.executable, "-c", code, str(SCRIPT)], capture_output=True, text=True,
                       env=dict(os.environ, P15_OPS=str(opened), P15_NOW=D18))
    assert json.loads(r.stdout) == GLOBAL_CLOSED, r.stderr


# ------------------------------------------------------------------------------------------------ leak: the guard hook
def hook(ws: Path, command: str) -> int:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(ws)}
    env = dict(os.environ, P15_WORKSPACE=str(ws))
    return subprocess.run([sys.executable, str(GUARD)], input=json.dumps(payload), capture_output=True, text=True,
                          env=env).returncode


@pytest.mark.skipif(GUARD is None, reason="the workspace guard hook is not on this machine")
def test_leak_a_layer2_approval_is_not_a_fresh_approval_for_the_guard_hook(tmp_path):
    """The hook (read only here, run against an invented workspace) lets a paid invocation through when a fresh
    approval lies in ops/budget_approvals/; a command that names no model is let through by ANY fresh file there. A
    layer-2 approval lies in ops/budget_approvals_layer2/, which the hook does not read: with it on disk the hook
    refuses the same commands it refused before."""
    ws = tmp_path / "ws"
    d = make(ws, owner_lines(base_cfg()))
    (d / "logs").mkdir()
    rc, out = bc(d, "check", l2_plan(d))
    assert rc == 0 and Path(out["approval_file"]).parent == d / L2_DIR
    os.utime(out["approval_file"])                                   # fresh on the real clock, as the hook reads it
    cmds = ["python -c 'import anthropic; anthropic.Anthropic()'",
            "inspect eval task.py --model anthropic/claude-haiku-5-5",
            "python run.py --model " + MODEL + " --url https://api.openai.com/v1/batches"]
    for c in cmds:
        assert hook(ws, c) == 2, c
    # control: the same file in the directory the hook reads would have opened the model-less command and this model
    (d / "budget_approvals").mkdir()
    (d / "budget_approvals" / "LAYER2-RUN-control.json").write_text(Path(out["approval_file"]).read_text())
    assert hook(ws, cmds[0]) == 0 and hook(ws, cmds[2]) == 0
    assert hook(ws, cmds[1]) == 2                                    # a named Claude model is never opened by it
