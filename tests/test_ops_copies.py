"""COPY-SYNC-ORACLE: the repo's ops/ copies stay byte-identical to their workspace sources, and every committed
run manifest validates against the (copied) run_manifest schema.

  copies     ops/budget_check.py and ops/run_manifest_schema.json are byte copies of the
             workspace files <workspace>/ops/<name> ("勿改"). Each is compared with its source when that
             path exists; on a machine without the workspace the comparison is skipped.
  manifests  every tracked runs/**/run_manifest.json is validated with the validator scripts/run_classification.py
             uses (jsonschema.validate -> the $schema draft, formats not enforced); run_date is additionally checked
             as an RFC 3339 date-time, because jsonschema only enforces `format: date-time` with an optional package
             that is not installed here. A control shows the schema's single-study-model conditional block is active.
Offline; reads only; touches nothing in the repository or the workspace.
"""
from __future__ import annotations

import copy
import json
import re
import subprocess
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_OPS = Path("<workspace>/ops")  # the documented source of the byte copies
COPIES = ("budget_check.py", "run_manifest_schema.json")
SCHEMA_P = ROOT / "ops" / "run_manifest_schema.json"
RFC3339 = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})$")


@pytest.mark.parametrize("name", COPIES)
def test_copy_is_byte_identical_to_workspace_source(name):
    src = WORKSPACE_OPS / name
    if not src.exists():
        pytest.skip(f"workspace source {src} not present on this machine")
    dst = ROOT / "ops" / name
    assert dst.read_bytes() == src.read_bytes(), (
        f"ops/{name} has drifted from {src}: re-copy it byte-identically (cp {src} ops/{name}) and re-run make test")


def _committed_manifests() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--", "*run_manifest.json"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:  # not a git checkout (e.g. an exported tarball)
        pytest.skip(f"git ls-files unavailable: {e}")
    return [ROOT / p for p in out.split("\0") if p]


def _validator():
    schema = json.loads(SCHEMA_P.read_text(encoding="utf-8"))
    cls = jsonschema.validators.validator_for(schema)
    cls.check_schema(schema)
    return cls(schema)


def test_every_committed_run_manifest_validates():
    files = _committed_manifests()
    assert files, "no committed run_manifest.json found"
    v = _validator()
    bad = {}
    for f in files:
        m = json.loads(f.read_text(encoding="utf-8"))
        errs = [e.message for e in v.iter_errors(m)]
        if not RFC3339.match(str(m.get("run_date", ""))):
            errs.append(f"run_date {m.get('run_date')!r} is not an RFC 3339 date-time")
        if errs:
            bad[str(f.relative_to(ROOT))] = errs[:3]
    assert not bad, f"{len(bad)} of {len(files)} committed run manifests do not validate: {bad}"


def test_single_study_model_block_is_enforced():
    """Control: the schema's conditional block (single-study-model runs, not used by oracle runs) is active."""
    files = _committed_manifests()
    v = _validator()
    base = json.loads(files[0].read_text(encoding="utf-8"))
    assert not list(v.iter_errors(base))
    m = copy.deepcopy(base)
    m["model"]["label"] = "single-study-model"
    assert list(v.iter_errors(m)), "a single-study-model manifest without study_record fields must be rejected"
    # FR2-MODEL F4 (2026-11-14): the block also pins the requested model and API version, needs served_id_mismatch, a real
    # SDK version string and non-empty request-body digests (inputs changed, assertions unchanged)
    m["model"].update(requested_id="claude-sonnet-5-5", served_id_mismatch={"count": 0, "custom_ids": [], "refusals": 0})
    m["settings"].update(study_record="config/study_model_v1.json", api_version="2026-10-21", sdk_version="0.99.0",
                         study_record_sha256="61ad62880a5acffba1192a7ffe17d3c3286dea4a0461a240e56406eaa09f0b7d")
    m["prompt"]["submitted_request_bodies"] = {"sha256_by_custom_id": {"c1": "b" * 64}}
    assert not list(v.iter_errors(m)), [e.message for e in v.iter_errors(m)]
    m["settings"]["study_record_sha256"] = "0" * 64
    assert list(v.iter_errors(m)), "a wrong study_record_sha256 must be rejected"


def test_repo_copy_refuses_foreign_non_sandbox_ops_so_checks_run_the_ops_dir_script(tmp_path):
    """Why scripts call paid.budget_check_script(ops) (the script stored in that ops dir) instead of ROOT/ops: the
    synced budget_check.py honours $P15_OPS only for a `sandbox: true` config or its own directory."""
    import os
    import sys
    sys.path.insert(0, str(ROOT))
    from oracle_cls import paid
    ws = tmp_path / "ws" / "ops"
    ws.mkdir(parents=True)
    (ws / "budget.yaml").write_text("workspaces: {}\nmodels: {}\n", encoding="utf-8")
    env = {**os.environ, "P15_OPS": str(ws)}
    r = subprocess.run([sys.executable, str(ROOT / "ops" / "budget_check.py"), "spent"], capture_output=True,
                       text=True, env=env)
    assert r.returncode != 0 and "P15_OPS override refused" in (r.stdout + r.stderr)
    assert paid.budget_check_script(ws) == ws / "budget_check.py"
    assert sorted(p.name for p in ws.iterdir()) == ["budget.yaml"]  # nothing written by the refused call
