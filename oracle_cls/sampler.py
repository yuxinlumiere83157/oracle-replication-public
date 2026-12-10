"""Stratified, staged item design (protocol.md §5; review findings 2, 5, 8).

Strata = the 24 RQ1 repositories. Each stage asks for a total number of pairs; `allocate` splits it as
equally as capacity allows (water-filling: every repository gets floor(total / R); the remainder goes one
each to repositories in a seeded order; a repository with too few eligible pairs gives its shortfall to
the others). Stages take consecutive blocks of each repository's pair order (oracle_cls.pairs), so the
pilot, main and extension sets are disjoint and the main set never contains pilot items.

Per selected pair the stage also gets one CC+WA item (the pair's attached CC+WA partner when it has one,
otherwise the next unused CC+WA record of the same repository in the ≤1000 manifest's rank order) and one
WC+WA item (next unused WC+WA record of the repository in rank order; WC+WA cannot be paired, D10).
Stages flagged `ca_only` (the Haiku 5.5 extension to 1,000 pairs) get no WA items.
"""
from __future__ import annotations

import hashlib

DEFAULT_STAGES = (
    # name, pairs, ca_only
    ("pilot", 13, False),
    ("main", 300, False),
    ("ext1000", 700, True),  # Haiku 5.5 only: main + ext1000 = 1,000 pairs (protocol §5)
)


def repo_order(repos, seed: str, stage: str = "") -> list[str]:
    return sorted(repos, key=lambda r: hashlib.sha256(f"{seed}|alloc|{stage}|{r}".encode()).hexdigest())


def allocate(total: int, capacity: dict[str, int], seed: str, stage: str = "") -> dict[str, int]:
    """Split `total` over repositories as equally as `capacity` allows. Deterministic for a seed."""
    order = repo_order(capacity, seed, stage)
    alloc = {r: 0 for r in order}
    remaining = total
    while remaining > 0:
        avail = [r for r in order if alloc[r] < capacity[r]]
        if not avail:
            break
        share = remaining // len(avail)
        if share == 0:
            for r in avail[:remaining]:
                alloc[r] += 1
            remaining = 0
            break
        for r in avail:
            add = min(share, capacity[r] - alloc[r])
            alloc[r] += add
            remaining -= add
    return alloc


def draw_stages(pairs_by_repo: dict[str, list[dict]], seed: str, stages=DEFAULT_STAGES) -> dict[str, list[dict]]:
    """Return stage -> selected pairs (consecutive disjoint blocks of each repo's draw order)."""
    offset = {r: 0 for r in pairs_by_repo}
    out = {}
    for name, n, _ in stages:
        cap = {r: len(p) - offset[r] for r, p in pairs_by_repo.items()}
        alloc = allocate(n, cap, seed, name)
        sel = []
        for r in sorted(pairs_by_repo):
            k = alloc[r]
            sel += pairs_by_repo[r][offset[r]: offset[r] + k]
            offset[r] += k
        out[name] = sel
    return out


def stage_items(staged: dict[str, list[dict]], manifest_by_repo_scen: dict[tuple[str, str], list[str]],
                stages=DEFAULT_STAGES) -> list[dict]:
    """Expand staged pairs into item rows: stage, repo, pair_id, role, item_id, ccwa_paired.

    manifest_by_repo_scen[(repo, scenario)] = item ids of the ≤1000 manifest in rank order (filler source).
    """
    attached = {p["ccwa_id"] for sel in staged.values() for p in sel if p["ccwa_id"]}
    used = set(attached)
    ptr: dict[tuple[str, str], int] = {}

    def next_free(repo: str, scen: str) -> str:
        ids = manifest_by_repo_scen.get((repo, scen), [])
        i = ptr.get((repo, scen), 0)
        while i < len(ids) and ids[i] in used:
            i += 1
        if i >= len(ids):
            raise ValueError(f"no unused {scen} item left in {repo}")
        used.add(ids[i])
        ptr[(repo, scen)] = i + 1
        return ids[i]

    rows = []
    ca_only = {name: flag for name, _, flag in stages}
    for name, _, _ in stages:
        for p in staged.get(name, []):
            base = dict(stage=name, repo=p["repo"], pair_id=p["pair_id"])
            rows.append(dict(base, role="CC+CA", item_id=p["cc_id"], ccwa_paired=""))
            rows.append(dict(base, role="WC+CA", item_id=p["wc_id"], ccwa_paired=""))
            if ca_only[name]:
                continue
            if p["ccwa_id"]:
                rows.append(dict(base, role="CC+WA", item_id=p["ccwa_id"], ccwa_paired="1"))
            else:
                rows.append(dict(base, role="CC+WA", item_id=next_free(p["repo"], "CC+WA"), ccwa_paired="0"))
            rows.append(dict(base, role="WC+WA", item_id=next_free(p["repo"], "WC+WA"), ccwa_paired=""))
    return rows
