"""Select a small subset of the seeded sample and materialise it as an items JSONL.

Used for the smoke fixture (tests/fixtures/smoke_items.jsonl) and the local-model run.
Selection is deterministic: walk the sample manifest in rank order (seeded hash, see oracle_cls.data),
per scenario take the first `--per-scenario` items whose rendered PV3 prompt has at most
`--max-chars-pv3` characters, at most one item per repository per scenario.
The length cap keeps a laptop run feasible; it biases towards short classes (docs/deviations.md D8).

  .venv/bin/python -I scripts/select_items.py runs/2026-11-13/sample/sample_manifest.tsv.gz \
      ~/data/oracle-replication/23347378-extracted/input_datasets/input_datasets \
      --per-scenario 4 --max-chars-pv3 16000 --out <items.jsonl>

Paired design (protocol §5): materialise one stage of runs/<date>/pairs/design_items.tsv instead:
  .venv/bin/python -I scripts/select_items.py runs/2026-11-13/sample/sample_manifest.tsv.gz <root> \
      --design runs/2026-11-13/pairs/design_items.tsv --stage pilot --out <items.jsonl>
Items keep the design order (pair by pair); --max-chars-pv3 is ignored with --design (no length selection
of paired items; the local-anchor subset is defined in oracle_cls.stats / protocol §5, not here).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls.data import materialise  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("root")
    ap.add_argument("--out", required=True)
    ap.add_argument("--per-scenario", type=int, default=4)
    ap.add_argument("--max-chars-pv3", type=int, default=16000)
    ap.add_argument("--scenarios", default="CC+CA,WC+CA,CC+WA,WC+WA")
    ap.add_argument("--design", default=None, help="design_items.tsv from scripts/build_pairs.py")
    ap.add_argument("--stage", default=None, help="stage name in --design (pilot, main, ext1000)")
    a = ap.parse_args()
    if a.design:
        with open(a.design) as f:
            drows = [r for r in csv.DictReader(f, delimiter="\t") if r["stage"] == a.stage]
        if not drows:
            ap.error(f"no rows for stage {a.stage!r} in {a.design}")
        ids = [r["item_id"] for r in drows]
        items = materialise(a.root, ids)
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            for it in items:
                f.write(it.to_json() + "\n")
        print(f"wrote {len(items)} items of stage {a.stage} to {out}")
        return 0
    scen = a.scenarios.split(",")
    with gzip.open(a.manifest, "rt") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    rows.sort(key=lambda r: r["rank"])
    picked: dict[str, list[dict]] = {s: [] for s in scen}
    for r in rows:
        s = r["scenario"]
        if s not in picked or len(picked[s]) >= a.per_scenario:
            continue
        if int(r["chars_pv3"]) > a.max_chars_pv3 or any(p["repo"] == r["repo"] for p in picked[s]):
            continue
        picked[s].append(r)
    ids = [r["id"] for s in scen for r in picked[s]]
    items = materialise(a.root, ids)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for it in items:
            f.write(it.to_json() + "\n")
    for s in scen:
        print(s, [(r["repo"], r["ordinal"], r["chars_pv3"]) for r in picked[s]])
    print(f"wrote {len(items)} items to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
