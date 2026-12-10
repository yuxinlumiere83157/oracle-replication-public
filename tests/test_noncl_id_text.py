"""ORACLE-SEQ-FIX (2026-12-01): the comparator id is readable as text from oracle_cls/batches.py.

ops/owner_1120.py item 44 compares the owner's budget.yaml DeepSeek row with the id the oracle comparator requests by
reading the line `NONCLAUDE = "<provider>/<id>"` of oracle_cls/batches.py as text (oracle_requested_id). The alias
form `NONCLAUDE = NONCL_ID` did not match, so the check fell back to `deepseek-chat` although the runner sent
`deepseek-flash`. These tests keep the line literal, equal to oracle_cls.noncl, and the doc table on the owner's row.
No model call, no network.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import batches as B  # noqa: E402
from oracle_cls import noncl  # noqa: E402

# the pattern of ops/owner_1120.py oracle_requested_id (2026-12-01), copied so the test runs without the workspace
OWNER_1120_PATTERN = r'^NONCLAUDE\s*=\s*"[^"/]+/([^"]+)"'


def test_batches_line_is_text_readable_and_names_the_id_sent():
    text = (ROOT / "oracle_cls" / "batches.py").read_text(encoding="utf-8")
    hits = re.findall(OWNER_1120_PATTERN, text, re.M)
    assert hits == [noncl.ID_SENT] == ["deepseek-flash"]
    assert B.NONCLAUDE == noncl.NONCLAUDE == "deepseek/deepseek-flash"
    assert B.BATCHES["noncl-comparator"].model == noncl.NONCLAUDE
    assert noncl.RETIRED_PLACEHOLDER.split("/", 1)[1] not in hits


def test_owner_1120_pattern_matches_the_workspace_copy_when_present():
    """If the workspace ops/owner_1120.py is reachable, its pattern is still the one copied above (skip otherwise)."""
    for d in [ROOT, *ROOT.parents]:
        f = d / "ops" / "owner_1120.py"
        if f.is_file() and (d / "ops" / "budget.yaml").exists():
            src = f.read_text(encoding="utf-8")
            assert "oracle_requested_id" in src
            assert OWNER_1120_PATTERN.replace("\\", "") in src.replace("\\", "")
            return
    import pytest
    pytest.skip("workspace ops/owner_1120.py not reachable from this checkout")


def _doc_tables(models: dict, noncl_cap: float | None):
    sys.path.insert(0, str(ROOT / "scripts"))
    import paid_batches_doc as doc
    import yaml
    ops = None
    for d in [ROOT, *ROOT.parents]:
        if (d / "ops" / "budget.yaml").exists():
            ops = d / "ops"
            break
    if ops is None:
        import pytest
        pytest.skip("workspace budget.yaml not reachable")
    cfg = yaml.safe_load((ops / "budget.yaml").read_text(encoding="utf-8"))
    cfg["models"] = {k: v for k, v in cfg["models"].items() if not k.startswith("deepseek")} | models
    ws = {k: v for k, v in cfg["workspaces"].items() if k != "noncl"}
    if noncl_cap is not None:
        ws["noncl"] = {"cap_usd": noncl_cap}
    cfg["workspaces"] = ws
    return doc.tables(cfg)


def test_doc_uses_the_owner_row_once_it_exists():
    row = {"deepseek-flash": {"input": 0.3, "output": 1.2, "shrink_rank": 1,
                              "model_version": "DeepSeek-V4.1-Flash-1017", "checked_on": "2026-12-01"}}
    out = _doc_tables(row, 8.0)
    lines = [ln for ln in out.splitlines() if ln.startswith("| deepseek-flash")]
    assert len(lines) == 1 and "owner's row" in lines[0] and "DeepSeek-V4.1-Flash-1017" in lines[0]
    assert "not in budget.yaml" not in out
    assert "owner's `noncl` workspace cap $8.00" in out


def test_doc_keeps_the_plan_price_row_before_the_owner_row():
    out = _doc_tables({}, None)
    lines = [ln for ln in out.splitlines() if ln.startswith("| deepseek-flash")]
    assert len(lines) == 1 and "(comparator)" in lines[0] and "not in budget.yaml" in lines[0]
    assert "owner's account cap (not set)" in out
