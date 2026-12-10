"""U1 item files (U1-BUILD; DD-126, DD-127; protocol §3.4 paid-tier unpaired run, Haiku 5.5, template cls-v2).

Reads the frozen <=1000 manifest (runs/2026-11-13/sample/sample_manifest.tsv.gz, commit f4aedac) and the Zenodo package
(run with `python -I`); writes one JSONL item file per U1 sub-run plus a meta file with counts and hashes, so every U1
submission sends a frozen, hashed file (protocol §5.2 freeze rule). Deterministic: same manifest + package -> the same
bytes. No model call, no run output read.

Set:      every CC+CA and every WC+CA record of the manifest (21,125 + 21,982 = 43,107 records), each sent at PV1-PV3
          (129,321 requests), all or nothing.
Order:    within a scenario, manifest rank order (the 16-hex `rank` column, ties by id), as scripts/batch_items.py.
Sub-run 1 (DD-126 C4 (i)): the stratified slice, equal shares of the first records of each of the six scenario x PV
          cells: the first U1_FIRST_PER_SCENARIO (716) records of CC+CA and of WC+CA, each at PV1-PV3 = 4,296 requests,
          716 per cell.
Remainder: the other records of each scenario cut into U1_REST_SUBRUNS (30) contiguous rank-order chunks of near-equal
          size (sizes differ by at most one record); remainder sub-run i holds chunk i of CC+CA and chunk i of WC+CA, so
          each holds a rank-order slice of both scenarios; at most about 4,300 requests each (check C4).
Within a file: CC+CA and WC+CA interleaved by rank position (CC first), then the longer scenario's tail.

  .venv/bin/python -I scripts/u1_items.py build <package input_datasets dir> [--out runs/2026-12-02/u1_items]
  .venv/bin/python -I scripts/u1_items.py measure [--items-dir runs/2026-12-02/u1_items]

`measure` (brief item 5) prints ONLY aggregate prompt-character totals and means per scenario x PV cell (design data:
the manifest's cls-v1 character columns and the cls-v2 rendering of the frozen U1 files), the same for the main paired
items, and the character ratio the headroom plan used (1.3091). Nothing else is printed; no token count and no model
call.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MANIFEST = "runs/2026-11-13/sample/sample_manifest.tsv.gz"
MANIFEST_SHA256 = "4b1201c1"            # prefix recorded in HEADROOM-PLAN (full hash checked against the meta file)
OUT = "runs/2026-12-02/u1_items"
SCENARIOS = ("CC+CA", "WC+CA")
PVS = (1, 2, 3)
U1_FIRST_PER_SCENARIO = 716             # 716 x 2 scenarios x 3 PVs = 4,296 requests (<= about 4,300, check C4)
U1_REST_SUBRUNS = 30                    # 41,675 records / 30 -> <= 1,390 records = <= 4,170 requests per sub-run
MAX_FILE_BYTES = 50 * 1024 * 1024       # check F4: no committed file of 50 MB or more


def ids_sha(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(ids).encode()).hexdigest()


def file_name(i: int) -> str:
    return f"u1_{i:02d}.jsonl"


def manifest_rows(path: Path) -> list[dict]:
    with gzip.open(path, "rt") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def ranked(rows: list[dict]) -> dict[str, list[dict]]:
    return {s: sorted((r for r in rows if r["scenario"] == s), key=lambda r: (r["rank"], r["id"])) for s in SCENARIOS}


def chunks(seq: list, n: int) -> list[list]:
    """n contiguous chunks of near-equal size (the first len % n chunks one longer)."""
    q, r = divmod(len(seq), n)
    out, i = [], 0
    for j in range(n):
        k = q + (1 if j < r else 0)
        out.append(seq[i:i + k])
        i += k
    return out


def interleave(a: list, b: list) -> list:
    out = []
    for i in range(max(len(a), len(b))):
        if i < len(a):
            out.append(a[i])
        if i < len(b):
            out.append(b[i])
    return out


def plan_ids(rows: list[dict]) -> list[list[str]]:
    """Ids of every sub-run file, in file order (sub-run 1 first)."""
    by = ranked(rows)
    cc, wc = [r["id"] for r in by["CC+CA"]], [r["id"] for r in by["WC+CA"]]
    n1 = U1_FIRST_PER_SCENARIO
    subs = [interleave(cc[:n1], wc[:n1])]
    for c, w in zip(chunks(cc[n1:], U1_REST_SUBRUNS), chunks(wc[n1:], U1_REST_SUBRUNS)):
        subs.append(interleave(c, w))
    return subs


def build(a) -> int:
    from oracle_cls.data import materialise
    man = ROOT / a.manifest
    rows = manifest_rows(man)
    subs = plan_ids(rows)
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    scen = {r["id"]: r["scenario"] for r in rows}
    meta = dict(task="U1-BUILD", decisions=["DD-126", "DD-127"], manifest=a.manifest,
                manifest_sha256=hashlib.sha256(man.read_bytes()).hexdigest(), scenarios=list(SCENARIOS), pvs=list(PVS),
                order="manifest rank order within a scenario (rank, then id); CC+CA and WC+CA interleaved by position",
                first_per_scenario=U1_FIRST_PER_SCENARIO, rest_subruns=U1_REST_SUBRUNS,
                records=sum(len(s) for s in subs), requests=3 * sum(len(s) for s in subs), files={})
    all_ids = [i for s in subs for i in s]
    meta["ids_sha256_all"] = ids_sha(all_ids)
    for n, ids in enumerate(subs, 1):
        items = materialise(a.root, ids)
        p = out / file_name(n)
        with open(p, "w", encoding="utf-8") as f:
            for it in items:
                f.write(it.to_json() + "\n")
        size = p.stat().st_size
        if size >= MAX_FILE_BYTES:
            print(f"refusing: {p.name} is {size} bytes (>= 50 MB, check F4)", file=sys.stderr)
            return 4
        per = {s: sum(1 for i in ids if scen[i] == s) for s in SCENARIOS}
        meta["files"][f"u1-{n:02d}"] = dict(file=p.name, items=len(ids), requests=3 * len(ids), per_scenario=per,
                                            ids_sha256=ids_sha(ids),
                                            file_sha256=hashlib.sha256(p.read_bytes()).hexdigest(), bytes=size)
        print(f"u1-{n:02d}: {len(ids)} records ({per['CC+CA']} CC+CA, {per['WC+CA']} WC+CA), {size} bytes", flush=True)
    (out / "u1_items_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(f"total {meta['records']} records, {meta['requests']} requests; meta {out / 'u1_items_meta.json'}")
    return 0


def measure(a) -> int:
    """Aggregate prompt characters per cell (design data only)."""
    from oracle_cls.data import load_items
    from oracle_cls.prompt import render
    rows = manifest_rows(ROOT / a.manifest)
    by_id = {r["id"]: r for r in rows}
    u1 = [r for r in rows if r["scenario"] in SCENARIOS]
    print("U1 records x PV, manifest character columns (cls-v1 rendering, frozen 2026-11-13):")
    tot_v1 = n_v1 = 0
    for s in SCENARIOS:
        rs = [r for r in u1 if r["scenario"] == s]
        for pv in PVS:
            t = sum(int(r[f"chars_pv{pv}"]) for r in rs)
            tot_v1, n_v1 = tot_v1 + t, n_v1 + len(rs)
            print(f"  {s} PV{pv}: n {len(rs)}, total {t:,}, mean {t / len(rs):,.1f}")
    print(f"  all six cells: n {n_v1}, total {tot_v1:,}, mean {tot_v1 / n_v1:,.1f}")
    main = load_items(ROOT / "runs/2026-11-13/main_paired_items.jsonl")
    found = [it for it in main if it["id"] in by_id]
    t_main = sum(int(by_id[it["id"]][f"chars_pv{pv}"]) for it in found for pv in PVS)
    n_main = 3 * len(found)
    print(f"main paired items found in the manifest: {len(found)} of {len(main)}; x PV1-PV3: n {n_main}, total "
          f"{t_main:,}, mean {t_main / n_main:,.1f} (cls-v1 columns)")
    print(f"ratio U1 / main (cls-v1 columns): {(tot_v1 / n_v1) / (t_main / n_main):.4f} (plan: 1.3091)")
    d = ROOT / a.items_dir
    meta = json.loads((d / "u1_items_meta.json").read_text())
    print("U1 records x PV, cls-v2 rendering of the frozen U1 files (the prompts U1 sends):")
    cells = {(s, pv): [0, 0] for s in SCENARIOS for pv in PVS}
    for key, f in meta["files"].items():
        for it in load_items(d / f["file"]):
            for pv in PVS:
                c = cells[(it["scenario"], pv)]
                c[0] += len(render(it, pv))
                c[1] += 1
    tv2 = sum(c[0] for c in cells.values())
    nv2 = sum(c[1] for c in cells.values())
    for (s, pv), (t, n) in cells.items():
        print(f"  {s} PV{pv}: n {n}, total {t:,}, mean {t / n:,.1f}")
    print(f"  all six cells: n {nv2}, total {tv2:,}, mean {tv2 / nv2:,.1f}")
    t_m2 = sum(len(render(it, pv)) for it in main for pv in PVS)
    n_m2 = 3 * len(main)
    print(f"main paired items, cls-v2 rendering, x PV1-PV3: n {n_m2}, total {t_m2:,}, mean {t_m2 / n_m2:,.1f}")
    print(f"ratio U1 / main (cls-v2 rendering): {(tv2 / nv2) / (t_m2 / n_m2):.4f} (plan: 1.3091)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("root", help="input_datasets directory of the Zenodo package")
    b.add_argument("--out", default=OUT)
    b.add_argument("--manifest", default=MANIFEST)
    m = sp.add_parser("measure")
    m.add_argument("--items-dir", default=OUT)
    m.add_argument("--manifest", default=MANIFEST)
    a = ap.parse_args()
    return build(a) if a.cmd == "build" else measure(a)


if __name__ == "__main__":
    sys.exit(main())
