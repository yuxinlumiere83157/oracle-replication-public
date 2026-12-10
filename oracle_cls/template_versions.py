"""Template versions recorded by runs (PAID-FORMAT, DD-103; docs/deviations.md D23).

Every run records its prompt template in run_manifest.json (`prompt.version`, `prompt.sha256`). Layer-3 runs from
2026-12-01 use `cls-v2`; earlier layer-3 runs (the cls-v1 pilots, the local anchor's cls-v1 runs) and layer 2 use
`cls-v1`. `cls-v1` and `cls-v2` rows are never pooled in one comparison: the analysis scripts call `mixed_versions` on
the runs of one comparison and stop with its one line when it is not None.
"""
from __future__ import annotations

import json
from pathlib import Path


def run_template(run: str | Path) -> tuple[str | None, str | None]:
    """(prompt.version, prompt.sha256) recorded in a run's run_manifest.json; (None, None) without a manifest."""
    man = Path(run) / "run_manifest.json"
    if not man.exists():
        return None, None
    pr = json.loads(man.read_text(encoding="utf-8")).get("prompt") or {}
    return pr.get("version"), pr.get("sha256")


def mixed_versions(runs: list[str | Path]) -> str | None:
    """One line when the runs of one comparison record different template versions, else None. A run without a
    run_manifest.json records none and is not counted (the caller decides what an unrecorded template means)."""
    vers = {}
    for r in runs:
        v, _ = run_template(r)
        if v is not None:
            vers.setdefault(v, []).append(str(r))
    if len(vers) > 1:
        return ("refusing: the runs of one comparison record different template versions ("
                + "; ".join(f"{v}: {', '.join(rs)}" for v, rs in sorted(vers.items()))
                + "); cls-v1 and cls-v2 rows are never pooled (docs/deviations.md D23)")
    return None


# X-FORMAT-BUILD (DD-122, X-MEMO B7; docs/deviations.md D29): the exploratory template. A registered analysis script
# calls exploratory_problem on its runs before it reads any row and stops with the one line when it is not None.
EXPLORATORY_VERSION = "cls-x1"


def exploratory_problem(runs) -> str | None:
    """One line when any of the runs (a path or a list of paths) is an exploratory X-FORMAT run (its run_manifest.json
    records prompt.version cls-x1 or prompt.exploratory true), else None. Reads only the manifest's prompt block."""
    if isinstance(runs, (str, Path)):
        runs = [runs]
    for r in runs:
        man = Path(r) / "run_manifest.json"
        if not man.exists():
            continue
        pr = json.loads(man.read_text(encoding="utf-8")).get("prompt") or {}
        if pr.get("version") == EXPLORATORY_VERSION or pr.get("exploratory") is True:
            return (f"refusing: {r} is an exploratory X-FORMAT run (template {EXPLORATORY_VERSION}, decode rule x1): "
                    "outside the registered analysis (DD-122, docs/deviations.md D29); use scripts/xfmt_analyse.py")
    return None
