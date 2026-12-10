"""LAYER2-RUN-PREP: materialise the sample's items once and count every request's input tokens exactly, locally.

  python -I scripts/layer2_prepare.py --data <package input_datasets> --items-out <dir outside git>/items.jsonl.gz \
      --out runs/<date>/layer2-gpt4omini-prep

Reads the repository's seeded sample (runs/2026-11-13/sample/sample_manifest.tsv.gz), fetches the full items from the
Zenodo 23347378 package (oracle_cls.data.materialise; every item's content hash must equal the manifest's), renders
each item at PV1-PV3 with template cls-v1 and counts tokens with tiktoken o200k_base from the local cache
(oracle_cls.layer2.local_encoder: a local tokenizer, never a download, never a provider call).

Writes (repository):  token_counts.tsv.gz (custom_id, manifest id, scenario, pv, chars, o200k_tokens), index.tsv.gz
                      (idx -> manifest id), prepare_meta.json (hashes, totals, cost table at the US$45 cap),
                      cost_table.md
Writes (outside git): items.jsonl.gz (the materialised items; the runner renders each wave's input files from it)
No network.

  python -I scripts/layer2_prepare.py --mock --items-out <tmp>/items.jsonl.gz --out <tmp>/prep

--mock (L2-SCAN-NAMES): the same outputs for the runner's synthetic mock sample (oracle_cls.layer2_client.
synthetic_sample, counted with the mock tokenizer), with no package data and no tokenizer cache; the mock manifest is
written beside items.jsonl.gz. For tests (the runner reads it with --mock --prep); never for a real run.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import io
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import data as D  # noqa: E402
from oracle_cls import layer2 as L  # noqa: E402
from oracle_cls import layer2_client as LC  # noqa: E402

SAMPLE = ROOT / "runs" / "2026-11-13" / "sample" / "sample_manifest.tsv.gz"
ESTIMATE_TOTAL = 359_444_865  # runs/2026-11-13/budget/estimate.json o200k_input_tokens_total (calibrated estimate)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--mock", action="store_true", help="synthetic mock sample, mock tokenizer (tests only)")
    ap.add_argument("--items-out", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", default=str(SAMPLE))
    a = ap.parse_args(argv)
    if not a.mock and not a.data:
        ap.error("--data is required (or --mock)")
    out = Path(a.out)
    ip = Path(a.items_out)
    if a.mock:
        out.mkdir(parents=True, exist_ok=False)
        ip.parent.mkdir(parents=True, exist_ok=True)
        t0 = dt.datetime.now(dt.timezone.utc)
        rows, mock_items = LC.synthetic_sample()
        a.manifest = str(ip.parent / "mock_manifest.tsv.gz")
        cols = [k for k in rows[0] if k != "idx"]
        Path(a.manifest).write_bytes(gzip.compress(("\t".join(cols) + "\n" + "".join(
            "\t".join(str(r[k]) for k in cols) + "\n" for r in rows)).encode(), mtime=0))
        rows = L.load_manifest(a.manifest)
        items = [type("MockItem", (), it)() for it in mock_items]
        enc, tokenizer = None, "mock (oracle_cls.layer2_client.mock_tokens)"
    else:
        # real path, as before L2-SCAN-NAMES: manifest and encoder checks before the output dir and the time stamp
        rows = L.load_manifest(a.manifest)
        enc, tokenizer = L.local_encoder(), "tiktoken o200k_base (local cache)"
        out.mkdir(parents=True, exist_ok=False)
        t0 = dt.datetime.now(dt.timezone.utc)
        items = D.materialise(a.data, [r["id"] for r in rows])
        bad = [r["id"] for r, it in zip(rows, items) if D.content_sha(it) != r["content_sha"]]
        if bad:
            print(f"content hash differs from the manifest for {len(bad)} items, e.g. {bad[:3]}", file=sys.stderr)
            return 3
        ip.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(ip, "wt", encoding="utf-8") as f:
        for r, it in zip(rows, items):
            d = {k: getattr(it, k) for k in ("id", "repo", "scenario", "label", "cut", "docstring", "mut", "tp",
                                             "assertion")}
            d["idx"] = r["idx"]
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    counts: dict[str, int] = {}
    buf = io.StringIO()
    w = csv.writer(buf, delimiter="\t", lineterminator="\n")
    w.writerow(["custom_id", "id", "scenario", "pv", "chars", "o200k_tokens"])
    chars_mismatch = 0
    for r, it in zip(rows, items):
        d = {k: getattr(it, k) for k in ("cut", "docstring", "mut", "tp", "assertion")}
        texts = [L.render_request(d, pv) for pv in L.PVS]
        toks = [LC.mock_tokens(t) for t in texts] if a.mock else L.count_tokens(texts, enc)
        for pv, t, n in zip(L.PVS, texts, toks):
            cid = L.custom_id(r["idx"], pv)
            counts[cid] = n
            if r.get(f"chars_pv{pv}") and int(r[f"chars_pv{pv}"]) != len(t):
                chars_mismatch += 1
            w.writerow([cid, r["id"], r["scenario"], pv, len(t), n])
    (out / "token_counts.tsv.gz").write_bytes(gzip.compress(buf.getvalue().encode(), mtime=0))
    (out / "index.tsv.gz").write_bytes(gzip.compress(
        ("idx\tid\n" + "".join(f"{r['idx']}\t{r['id']}\n" for r in rows)).encode(), mtime=0))
    reqs = L.ordered_requests(rows)
    total = sum(counts.values())
    table = L.cost_table(reqs, counts)
    by_step = defaultdict(lambda: [0, 0])
    for q in reqs:
        by_step[q["step"]][0] += 1
        by_step[q["step"]][1] += counts[q["custom_id"]]
    meta = dict(task="LAYER2-RUN-PREP", made_utc=t0.isoformat(timespec="seconds"),
                manifest=str(Path(a.manifest).resolve().relative_to(ROOT)) if Path(a.manifest).resolve().is_relative_to(ROOT) else a.manifest,
                manifest_sha256=L.sha256_file(Path(a.manifest)), items_file=str(ip), items_sha256=L.sha256_file(ip),
                n_items=len(rows), n_requests=len(counts), tokenizer=tokenizer,
                o200k_content_tokens_total=total, framing_allowance_per_request=L.FRAMING_ALLOWANCE,
                planned_input_total=total + L.FRAMING_ALLOWANCE * len(counts),
                calibrated_estimate_total=ESTIMATE_TOTAL,
                exact_vs_estimate=round(total / ESTIMATE_TOTAL - 1, 6), chars_mismatch_vs_manifest=chars_mismatch,
                by_step={k: dict(requests=v[0], content_tokens=v[1]) for k, v in by_step.items()},
                cap_usd=L.CAP_USD, public_batch_price=L.PUBLIC_BATCH_PRICE, cost_table=table,
                **{L.COUNTS_DIGEST_FIELD: L.sha256_file(out / "token_counts.tsv.gz")},
                **(dict(mock=True) if a.mock else {}))   # real metas keep their fields; a real run refuses mock=True
    (out / "prepare_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    (out / "cost_table.md").write_text(
        f"Cost table at the US${L.CAP_USD:.0f} cap (Batch US$0.075 / US$0.30 per 1M; exact local o200k counts + "
        f"{L.FRAMING_ALLOWANCE} framing tokens per request)\n\n" + L.cost_table_md(table) + "\n")
    print(json.dumps({k: meta[k] for k in ("n_requests", "o200k_content_tokens_total", "exact_vs_estimate",
                                          "chars_mismatch_vs_manifest")}))
    print(L.cost_table_md(table))
    return 0


if __name__ == "__main__":
    sys.exit(main())
