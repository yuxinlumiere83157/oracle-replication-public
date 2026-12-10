"""Read the Zenodo 23347378 classification inputs, apply the paper's filter and a seeded <=1000 sample.

Paper rules (v2 §3.4.3, §3.6):
  * records missing any of cut / docstring / mut are excluded for every prompt variation;
  * at most 1000 records per experiment case (interpreted here as per repository x scenario,
    see docs/deviations.md D3);
  * expected label: correct assertion (CA) -> "correct", wrong assertion (WA) -> "incorrect".

Sampling (our choice, the paper publishes no IDs or seed): within each (repository, scenario) the
filtered records are ranked by sha256("<seed>|<repo>|<scenario>|<ordinal>") and the 1000 smallest
are kept. The rank only depends on the record's position, so it is reproducible and independent of
reading order. `ordinal` = 0-based position of the record in its CSV (csv-module records, so
multi-line Java source is one record).
"""
from __future__ import annotations

import csv
import hashlib
import heapq
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator

csv.field_size_limit(sys.maxsize)

DEFAULT_SEED = "p4-2026-11-13"
CAP = 1000

# (file suffix, scenario, expected label, experiment_case value in the CSV or None)
SCENARIOS = [
    ("_correct_code_wrong_assertions", "CC+WA", "incorrect", "3"),
    ("_wrong_code_correct_assertions", "WC+CA", "correct", "2"),
    ("_wrong_code_wrong_assertions", "WC+WA", "incorrect", "4"),
    ("_anonymous_methods_and_vars", "RQ2-names+vars", "correct", None),
    ("_anonymous_methods", "RQ2-names", "correct", None),
]
RQ1_SCENARIOS = ("CC+CA", "WC+CA", "CC+WA", "WC+WA")
EXCLUDED_REPOS = {"async_http_client"}  # dropped by the paper (§3.4.3)
FIELDS = ("cut", "docstring", "mut", "tp", "assertion", "package_name", "test_class")


def classify_file(stem: str) -> tuple[str, str, str, str | None]:
    """inputs_<repo>[_suffix] -> (repo, scenario, label, expected experiment_case)."""
    base = stem[len("inputs_"):] if stem.startswith("inputs_") else stem
    for suf, scen, label, case in SCENARIOS:
        if base.endswith(suf):
            return base[: -len(suf)], scen, label, case
    if base == "gitbug_java":
        return base, "RQ2-original", "correct", None
    return base, "CC+CA", "correct", None


def _ok(v: str | None) -> bool:
    return bool(v) and v.strip() != "" and v.strip().lower() != "nan"


def rank_key(seed: str, repo: str, scenario: str, ordinal: int) -> str:
    return hashlib.sha256(f"{seed}|{repo}|{scenario}|{ordinal}".encode()).hexdigest()


@dataclass
class Item:
    id: str
    repo: str
    scenario: str
    label: str
    ordinal: int
    index: str
    experiment_case: str | None
    cut: str
    docstring: str
    mut: str
    tp: str
    assertion: str
    package_name: str
    test_class: str
    source_file: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def item_id(repo: str, scenario: str, ordinal: int) -> str:
    return f"{repo}|{scenario}|{ordinal}"


def iter_file(path: str | os.PathLike) -> Iterator[Item]:
    """Yield every record of one input CSV as an Item (no filtering)."""
    path = Path(path)
    repo, scen, label, _ = classify_file(path.stem)
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        r = csv.reader(f)
        header = next(r, [])
        idx = {h: i for i, h in enumerate(header)}
        get = lambda rec, k: rec[idx[k]] if k in idx and idx[k] < len(rec) else ""  # noqa: E731
        for ordinal, rec in enumerate(r):
            yield Item(
                id=item_id(repo, scen, ordinal), repo=repo, scenario=scen, label=label, ordinal=ordinal,
                index=rec[0] if rec else "", experiment_case=get(rec, "experiment_case") or None,
                cut=get(rec, "cut"), docstring=get(rec, "docstring"), mut=get(rec, "mut"), tp=get(rec, "tp"),
                assertion=get(rec, "assertion"), package_name=get(rec, "package_name"),
                test_class=get(rec, "test_class"), source_file=path.name,
            )


def passes_filter(it: Item) -> bool:
    """§3.4.3: cut, docstring and mut all present (plus a non-empty prefix and assertion)."""
    return all(_ok(v) for v in (it.cut, it.docstring, it.mut, it.tp, it.assertion))


def list_input_files(root: str | os.PathLike) -> list[Path]:
    out = []
    for dp, _, fns in os.walk(root):
        if "__MACOSX" in dp:
            continue
        out += [Path(dp) / f for f in fns if f.endswith(".csv") and not f.startswith("._")]
    return sorted(out)


def content_sha(it: Item) -> str:
    h = hashlib.sha256()
    for k in FIELDS:
        h.update(getattr(it, k).encode())
        h.update(b"\x00")
    return h.hexdigest()[:16]


def sample_file(path: Path, seed: str = DEFAULT_SEED, cap: int = CAP, length_fn=None):
    """Return (n_records, n_filtered, n_case_mismatch, selected rows sorted by rank).

    Each selected row: dict(id, repo, scenario, label, ordinal, rank, content_sha, **length_fn(item)).
    """
    heap: list[tuple[str, dict]] = []  # max-heap via negated ordering on rank
    n = nf = mism = 0
    _, _, _, expected_case = classify_file(path.stem)
    for it in iter_file(path):
        n += 1
        if expected_case is not None and it.experiment_case != expected_case:
            mism += 1
        if not passes_filter(it):
            continue
        nf += 1
        rk = rank_key(seed, it.repo, it.scenario, it.ordinal)
        row = dict(id=it.id, repo=it.repo, scenario=it.scenario, label=it.label, ordinal=it.ordinal,
                   rank=rk, content_sha=content_sha(it))
        if length_fn:
            row.update(length_fn(it))
        # keep the `cap` smallest ranks: heap of (-rank) emulated with inverted hex
        inv = "".join("%x" % (15 - int(c, 16)) for c in rk)
        if len(heap) < cap:
            heapq.heappush(heap, (inv, row))
        elif inv > heap[0][0]:
            heapq.heapreplace(heap, (inv, row))
    rows = sorted((r for _, r in heap), key=lambda r: r["rank"])
    return n, nf, mism, rows


def load_items(path: str | os.PathLike) -> list[dict]:
    """Read an items JSONL (fixture or materialised sample)."""
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def materialise(root: str | os.PathLike, ids: list[str]) -> list[Item]:
    """Fetch full Items for the given ids from the package (streams only the files needed)."""
    want: dict[str, set[int]] = {}
    for i in ids:
        repo, scen, ordinal = i.rsplit("|", 2)
        want.setdefault(f"{repo}|{scen}", set()).add(int(ordinal))
    found: dict[str, Item] = {}
    for p in list_input_files(root):
        repo, scen, _, _ = classify_file(p.stem)
        ords = want.get(f"{repo}|{scen}")
        if not ords:
            continue
        top = max(ords)
        for it in iter_file(p):
            if it.ordinal in ords:
                found[it.id] = it
            if it.ordinal >= top:
                break
    missing = [i for i in ids if i not in found]
    if missing:
        raise KeyError(f"{len(missing)} ids not found, e.g. {missing[:3]}")
    return [found[i] for i in ids]
