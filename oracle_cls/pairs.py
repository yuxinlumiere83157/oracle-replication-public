"""Paired CC+CA / WC+CA (+ CC+WA) draw (protocol.md §5; review finding 2).

Every WC+CA record is an original (CC+CA) EvoSuite test whose method under test was mutated: it carries
the same package, test class, test prefix and assertion as one CC+CA record. The primary estimate
compares the two members of such a pair, so a difference in difficulty between "tests that have
mutants" and "all tests" cannot enter Δ.

Pairing key (exact strings, no normalisation): (package_name, test_class, tp, assertion).
CC+WA partner (optional, "where pairable"): a CC+WA record with the same (package_name, test_class, tp)
as the pair's CC+CA record (same test prefix, GPT-generated wrong assertion, original code).

Pair construction per repository (deterministic, seed = DEFAULT_SEED of oracle_cls.data):
  1. walk the filtered WC+CA records in seeded rank order (the same rank as the ≤1000 manifest:
     sha256("<seed>|<repo>|WC+CA|<ordinal>")); this keeps the WC+CA side a uniform draw of mutants,
     i.e. the paper's WC+CA record population;
  2. take a record only if (a) a CC+CA record with the same key passes the §3.4.3 filter (if several
     do, the one with the smallest CC+CA rank), (b) its MUT text differs from the CC+CA MUT after
     whitespace collapsing (a mutant whose MUT is unchanged shows no wrong code in PV1/PV2), and
     (c) that CC+CA test is not yet used (at most one mutant per test);
  3. attach the smallest-rank unused filtered CC+WA record with the same test prefix, if any.
The result is the list of eligible pairs of the repository in draw order (`pos` 0, 1, 2, ...).
Stages (pilot, main, extension) take consecutive, disjoint blocks of that order (oracle_cls.sampler).
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path

from .data import DEFAULT_SEED, classify_file, iter_file, passes_filter, rank_key
from .prompt import render_v1  # PAID-FORMAT: the pair design is a pinned artefact built with cls-v1

PAIR_SCENARIOS = ("CC+CA", "WC+CA", "CC+WA")


def _h(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode())
        h.update(b"\x00")
    return h.hexdigest()[:20]


def pair_key(it) -> str:
    return _h(it.package_name, it.test_class, it.tp, it.assertion)


def loose_key(it) -> str:
    """Key without package_name (the reviewer's probe key: test_class + tp + assertion)."""
    return _h(it.test_class, it.tp, it.assertion)


def test_key(it) -> str:
    return _h(it.package_name, it.test_class, it.tp)


def mut_hash(text: str) -> str:
    return _h(" ".join(text.split()))


def scan_file(path: str | Path, seed: str = DEFAULT_SEED) -> dict:
    """Compact per-record rows of one input CSV (all records; `ok` = passes the §3.4.3 filter)."""
    path = Path(path)
    repo, scen, _, _ = classify_file(path.stem)
    rows = []
    for it in iter_file(path):
        ok = passes_filter(it)
        d = it.__dict__
        rows.append(dict(
            ordinal=it.ordinal, ok=ok, rank=rank_key(seed, repo, scen, it.ordinal),
            key=pair_key(it), lkey=loose_key(it), tkey=test_key(it), mut_h=mut_hash(it.mut),
            chars=[len(render_v1(d, pv)) for pv in (0, 1, 2, 3)] if ok else None,
        ))
    return dict(repo=repo, scenario=scen, path=path.name, rows=rows)


def build_repo_pairs(scans: dict[str, dict]) -> tuple[list[dict], dict]:
    """scans: scenario -> scan_file() result for one repository. Returns (pairs in draw order, coverage)."""
    cc = scans["CC+CA"]["rows"]
    wc = scans["WC+CA"]["rows"]
    wa = scans.get("CC+WA", {"rows": []})["rows"]
    repo = scans["WC+CA"]["repo"]

    cc_all = defaultdict(list)
    cc_loose = set()
    for r in cc:
        cc_all[r["key"]].append(r)
        cc_loose.add(r["lkey"])
    cc_ok = {k: sorted((r for r in v if r["ok"]), key=lambda r: r["rank"]) for k, v in cc_all.items()}
    wa_by_t = defaultdict(list)
    for r in wa:
        if r["ok"]:
            wa_by_t[r["tkey"]].append(r)
    for v in wa_by_t.values():
        v.sort(key=lambda r: r["rank"])

    wc_ok = sorted((r for r in wc if r["ok"]), key=lambda r: r["rank"])
    cov = dict(repo=repo, cc_records=len(cc), cc_filtered=sum(r["ok"] for r in cc),
               cc_duplicate_keys=sum(1 for v in cc_all.values() if len(v) > 1),
               wc_records=len(wc), wc_filtered=len(wc_ok),
               wc_partner_any=0, wc_partner_loose=0, wc_partner_filtered=0, wc_identical_mut=0,
               wc_extra_mutant=0, pairs=0, pairs_with_ccwa=0, ccwa_filtered=sum(r["ok"] for r in wa),
               max_mutants_per_test=0)
    mutants_per_test = defaultdict(int)
    used_cc, used_wa = set(), set()
    pairs = []
    for w in wc_ok:
        if w["key"] in cc_all:
            cov["wc_partner_any"] += 1
        if w["lkey"] in cc_loose:
            cov["wc_partner_loose"] += 1
        cands = cc_ok.get(w["key"]) or []
        if not cands:
            continue
        cov["wc_partner_filtered"] += 1
        c = cands[0]
        mutants_per_test[c["ordinal"]] += 1
        if w["mut_h"] == c["mut_h"]:
            cov["wc_identical_mut"] += 1
            continue
        if c["ordinal"] in used_cc:
            cov["wc_extra_mutant"] += 1
            continue
        used_cc.add(c["ordinal"])
        a = next((r for r in wa_by_t.get(c["tkey"], []) if r["ordinal"] not in used_wa), None)
        if a is not None:
            used_wa.add(a["ordinal"])
        pairs.append(dict(
            pair_id=f"{repo}|PAIR|{w['ordinal']}", repo=repo, pos=len(pairs),
            cc_id=f"{repo}|CC+CA|{c['ordinal']}", wc_id=f"{repo}|WC+CA|{w['ordinal']}",
            ccwa_id=f"{repo}|CC+WA|{a['ordinal']}" if a else "",
            wc_rank=w["rank"][:16],
            cc_chars_pv0=c["chars"][0], cc_chars_pv3=c["chars"][3], wc_chars_pv3=w["chars"][3],
            ccwa_chars_pv3=a["chars"][3] if a else "",
            cc_chars_pv1=c["chars"][1], cc_chars_pv2=c["chars"][2],
            wc_chars_pv1=w["chars"][1], wc_chars_pv2=w["chars"][2],
        ))
    cov["pairs"] = len(pairs)
    cov["pairs_with_ccwa"] = sum(1 for p in pairs if p["ccwa_id"])
    cov["tests_with_mutant"] = len(mutants_per_test)
    cov["max_mutants_per_test"] = max(mutants_per_test.values(), default=0)
    return pairs, cov
