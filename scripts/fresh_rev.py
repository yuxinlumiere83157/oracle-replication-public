"""FRESH-REV: revision of the fresh probe after the FR-FRESH review (rules: docs/fresh_exec_rules.md amendments 2-7).

Model-free. Run with `python -I`. The bare clones in ~/data/oracle-replication/fresh_probe/git are untrusted data: on the
host they are only read with git object commands (lazy fetch disabled); building and running happens only inside
network-less `oracle-fresh-*` containers through scripts/fresh_exec.py.

  deepen      NETWORK STEP (the only one): logged `git fetch --deepen=<n>` on the existing bare clones of the 12
              repositories until their history reaches before the control window (amendment 5); refs stay unchanged
  pools       fresh pool (frozen candidates, amendment 3's F5) and control pool (mined in the control window), the
              execution candidate sets E / E_c (one pair per test method), candidate item files
  freeze-v3   CC-valid / type decisions over r1+r2 (v1 pairs) and r3+r4 (new pairs), caps, order -> fresh_probe_v3
  waves       next control wave (candidate ids in rank order) for the quotas of the frozen v3
  freeze-control   matched control from the executed control candidates -> fresh_control_v1
  units       the paid unit file (fresh + matched control, unit order) for oracle_cls.batches
  flags       static extraction flags (overload / arity / bracket balance) for every stratum, package records included
  verify      re-check v3 / control / units files against their meta

No model calls. Outputs: runs/2026-11-14/fresh_rev/, runs/2026-11-14/fresh_probe_v3/, runs/2026-11-14/fresh_control_v1/.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from oracle_cls import fresh as F  # noqa: E402
from oracle_cls import fresh_exec as X  # noqa: E402
from oracle_cls import fresh_rev as R  # noqa: E402

import fresh_probe as FP  # noqa: E402

csv.field_size_limit(sys.maxsize)

DATE = "2026-11-14"
DATA = Path.home() / "data" / "oracle-replication" / "fresh_probe"
CLONES = DATA / "git"
REV = ROOT / "runs" / DATE / "fresh_rev"
V1 = ROOT / "runs" / DATE / "fresh_probe"
V2 = ROOT / "runs" / DATE / "fresh_probe_v2"
V3 = ROOT / "runs" / DATE / "fresh_probe_v3"
CTRL = ROOT / "runs" / DATE / "fresh_control_v1"
EXEC_OUT = ROOT / "runs" / DATE / "fresh_exec"
GIT_ENV = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")

# amendment 5: the 12 repositories with eligible fresh pairs; control window; seed
CONTROL_REPOS = ("FasterXML/jackson-core", "apache/commons-beanutils", "apache/commons-cli", "apache/commons-codec",
                 "apache/commons-collections", "apache/commons-csv", "apache/commons-io", "apache/commons-lang",
                 "apache/commons-text", "apache/commons-validator", "jhy/jsoup", "networknt/json-schema-validator")
CONTROL_FROM, CONTROL_TO = "2025-07-01", "2026-05-31"      # inclusive, UTC date part of author and committer date
CONTROL_SEED = "fresh-control-2026-11-14"


def git(d: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(d), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=GIT_ENV)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])} in {d.name}: {r.stderr.strip()[:300]}")
    return r.stdout


def clone_dir(slug: str) -> Path:
    return CLONES / (slug.replace("/", "__") + ".git")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ----------------------------------------------------------------------------- deepen (network step, logged)
def history_state(d: Path) -> dict:
    head = git(d, "rev-parse", "HEAD").strip()
    dates = git(d, "log", "--format=%cI", "HEAD").split()
    shallow = (d / "shallow").read_text().split() if (d / "shallow").exists() else []
    before = git(d, "rev-list", "-1", f"--before={CONTROL_FROM}T00:00:00Z", "HEAD", check=False).strip()
    size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
    return dict(head=head, commits=len(dates), oldest=min(dates) if dates else "", shallow=len(shallow),
                snapshot_before_window=before, bytes=size)


def cmd_deepen(a) -> int:
    REV.mkdir(parents=True, exist_ok=True)
    log = REV / "deepen_log.tsv"
    new = not log.exists()
    fields = ["utc", "repo", "command", "rc", "head_before", "head_after", "commits_before", "commits_after",
              "oldest_before", "oldest_after", "bytes_before", "bytes_after", "snapshot_before_window", "stderr_tail"]
    with open(log, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter="\t")
        if new:
            w.writeheader()
        for slug in (a.only.split(",") if a.only else CONTROL_REPOS):
            d = clone_dir(slug)
            for _ in range(a.max_rounds):
                s0 = history_state(d)
                if s0["snapshot_before_window"]:
                    break
                n = max(a.min_depth, int(s0["commits"] * a.factor))
                cmd = ["git", "-C", str(d), "fetch", f"--deepen={n}", "--no-tags", "origin"]
                r = subprocess.run(cmd, capture_output=True, text=True, env=GIT_ENV)
                s1 = history_state(d)
                row = dict(utc=now(), repo=slug, command=" ".join(["git", "fetch", f"--deepen={n}", "--no-tags",
                                                                   "origin"]), rc=r.returncode,
                           head_before=s0["head"], head_after=s1["head"], commits_before=s0["commits"],
                           commits_after=s1["commits"], oldest_before=s0["oldest"], oldest_after=s1["oldest"],
                           bytes_before=s0["bytes"], bytes_after=s1["bytes"],
                           snapshot_before_window=s1["snapshot_before_window"],
                           stderr_tail=" ".join(r.stderr.strip().split())[-160:])
                w.writerow(row)
                f.flush()
                print(slug, n, r.returncode, s1["oldest"], s1["snapshot_before_window"][:12], flush=True)
                if s1["head"] != s0["head"]:
                    raise SystemExit(f"{slug}: HEAD moved during deepen")
                if r.returncode != 0:
                    break
    return 0


# ----------------------------------------------------------------------------- pools and candidate sets (git only)
PR_ISSUE_RE = re.compile(r"#\d+|/pull/\d+|\b[A-Z][A-Z0-9]+-\d+\b")


def snapshot_rev(d: Path, day: str) -> str | None:
    """Last commit before `day` (same rev-list rule as scripts/fresh_probe.py cutoff_rev)."""
    rev = git(d, "rev-list", "-1", f"--before={day}T00:00:00Z", "HEAD", check=False).strip()
    return rev or None


def utc_day(iso: str) -> str:
    return dt.datetime.fromisoformat(iso).astimezone(dt.timezone.utc).date().isoformat()


def mine_control(repos: list[dict]) -> list[dict]:
    """Candidates of the control window (amendment 5): the mining rule of scripts/fresh_probe.py mine, with author AND
    committer date (UTC day) in CONTROL_FROM .. CONTROL_TO."""
    out = []
    for r in repos:
        if r["slug"] not in CONTROL_REPOS:
            continue
        d = CLONES / r["clone_dir"]
        log = git(d, "log", "--no-merges", "--since=2025-06-28", "--until=2026-06-03",
                  "--format=%H%x1f%P%x1f%aI%x1f%cI%x1f%s%x1f%b%x1e")
        for rec in log.split("\x1e"):
            parts = rec.strip("\n").split("\x1f")
            if len(parts) < 6:
                continue
            sha, parents, adate, cdate, subj, body = parts[:6]
            if len(parents.split()) != 1:
                continue
            if not all(CONTROL_FROM <= utc_day(x) <= CONTROL_TO for x in (adate, cdate)):
                continue
            ns = git(d, "diff-tree", "--no-commit-id", "-r", "--name-status", "--no-renames", sha)
            main, test = {}, {}
            for line in ns.splitlines():
                st, _, path = line.partition("\t")
                m = re.match(r"(?:.*/)?src/main/java/(.+/)?(\w+)\.java$", path)
                t = re.match(r"(?:.*/)?src/test/java/(.+/)?(\w+)Test\.java$", path)
                if m and st == "M":
                    main[m.group(2)] = path
                elif t and st in ("A", "M"):
                    test[t.group(2)] = (path, st)
            for cls in sorted(set(main) & set(test)):
                out.append(dict(repo=r["slug"], clone_dir=r["clone_dir"], spdx=r["spdx_api"], commit=sha,
                                parent=parents.split()[0], author_date=adate, commit_date=cdate,
                                cut_class=cls, main_path=main[cls], test_path=test[cls][0], test_status=test[cls][1],
                                fix_keyword=str(bool(FP.FIX_RE.search(subj + "\n" + body))), subject=subj[:160]))
    return out


def build_pool(cands: list[dict], snapshot_day: str, seed: str | None) -> tuple[list[dict], collections.Counter, int]:
    """All eligible pairs of the candidates (scripts/fresh_probe.py build_pairs; F5 = amendment 3), snapshot of F2 / F4
    at `snapshot_day`; rank re-seeded with `seed` (None = v1's seed, as build_pairs computes it)."""
    pairs: list[dict] = []
    why: collections.Counter = collections.Counter()
    excluded = 0
    snaps: dict[str, str | None] = {}
    for c in cands:
        if R.EXCLUDE_SUBJECT_V2.search(c["subject"]):
            excluded += 1
            continue
        d = CLONES / c["clone_dir"]
        if c["clone_dir"] not in snaps:
            snaps[c["clone_dir"]] = snapshot_rev(d, snapshot_day)
        ps, w = FP.build_pairs(d, c, snaps[c["clone_dir"]])
        why.update(w)
        for p in ps:
            if seed is not None:
                r = p["row"]
                p["rank"] = hashlib.sha256(f"{seed}|{c['repo']}|{c['commit']}|{r.test_class}|{r.tp}|{r.assertion}"
                                           .encode()).hexdigest()
        pairs += ps
    return pairs, why, excluded


def pair_extras(p: dict, cache: dict) -> dict:
    """Per-pair provenance FRESH-REV adds: is the WC (pre-fix) MUT text in the window-start snapshot of the class
    (finding 4), does the commit message name a pull request or issue (finding 7)."""
    c = p["cand"]
    d = CLONES / c["clone_dir"]
    key = (c["clone_dir"], p["cutoff_rev"], c["main_path"])
    if key not in cache:
        src = FP.show(d, p["cutoff_rev"], c["main_path"]) if p["cutoff_rev"] else None
        cache[key] = F.ws(F.normalise_cut(src)) if src else ""
    msg_key = (c["clone_dir"], c["commit"])
    if msg_key not in cache:
        cache[msg_key] = git(d, "log", "-1", "--format=%B", c["commit"])
    return dict(wc_mut_in_snapshot=bool(cache[key]) and F.ws(p["pre_mut"]) in cache[key],
                cut_class_in_snapshot=bool(cache[key]),
                names_pr_or_issue=bool(PR_ISSUE_RE.search(cache[msg_key])))


def tm_key(p: dict) -> tuple:
    return (p["cand"]["repo"], p["cand"]["test_path"], p["row"].test_method)


def write_pool(path: Path, pairs: list[dict], e_ids: dict[int, str], extras: dict[int, dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["rank", "repo", "commit", "author_date", "commit_date", "test_path", "test_method", "mut_name",
                    "methods_changed", "wc_mut_in_snapshot", "names_pr_or_issue", "candidate_id", "assertion"])
        for p in sorted(pairs, key=lambda p: (p["cand"]["repo"], p["rank"])):
            c, r = p["cand"], p["row"]
            ex = extras.get(id(p), {})
            w.writerow([p["rank"][:16], c["repo"], c["commit"][:12], c["author_date"], c["commit_date"],
                        c["test_path"], r.test_method, r.mut_name, p["changed_methods"],
                        ex.get("wc_mut_in_snapshot", ""), ex.get("names_pr_or_issue", ""), e_ids.get(id(p), ""),
                        r.assertion[:160]])


def candidate_items(E: list[dict], ids: list[str], dataset: str, stratum: str, prefix: str,
                    extras: dict[int, dict]) -> list[dict]:
    items = FP.item_dicts(E, dataset=dataset, stratum=stratum, prefix=prefix, pair_ids=ids)
    for it in items:
        p = E[it["ordinal"]]
        ex = extras[id(p)]
        it.update(fresh_wc_mut_in_snapshot=ex["wc_mut_in_snapshot"], fresh_names_pr_or_issue=ex["names_pr_or_issue"],
                  fresh_test_path_key="|".join(tm_key(p)))
    return items


def cmd_pools(a) -> int:
    REV.mkdir(parents=True, exist_ok=True)
    repos = FP.read_repos(V1 / "repos.tsv")
    cache: dict = {}
    # fresh: the frozen candidates, amendment 3's F5, v1 seed, snapshot at the cutoff
    with open(V1 / "candidates.tsv", newline="") as f:
        fc = list(csv.DictReader(f, delimiter="\t"))
    fpairs, fwhy, fexcl = build_pool(fc, FP.FRESH_FROM, None)
    # control: mined in the window, same rules, snapshot at the window start, control seed
    cc = mine_control(repos)
    with open(REV / "candidates_control.tsv", "w", newline="") as f:
        fields = ["repo", "clone_dir", "spdx", "commit", "parent", "author_date", "commit_date", "cut_class",
                  "main_path", "test_path", "test_status", "fix_keyword", "subject"]
        w = csv.DictWriter(f, fieldnames=fields, delimiter="\t")
        w.writeheader()
        w.writerows(cc)
    cpairs, cwhy, cexcl = build_pool(cc, CONTROL_FROM, CONTROL_SEED)
    v1 = [json.loads(x) for x in (V1 / "fresh_probe_items.jsonl").read_text(encoding="utf-8").splitlines() if x]
    v1_by_tm = {(i["fresh_gh_repo"], i["fresh_test_path"], i["fresh_test_method"]): i for i in v1
                if i["scenario"] == "CC+CA"}
    meta: dict = dict(built=now(), rules="docs/fresh_exec_rules.md amendments 3-6")
    for name, pairs, why, excl, ncand in (("fresh", fpairs, fwhy, fexcl, len(fc)), ("control", cpairs, cwhy, cexcl,
                                                                                    len(cc))):
        E = R.best_per_key(pairs, tm_key)
        extras = {id(p): pair_extras(p, cache) for p in pairs}
        ids = []
        for p in E:
            v = v1_by_tm.get(tm_key(p)) if name == "fresh" else None
            if v is not None:
                if v["fresh_rank"] != p["rank"]:
                    raise SystemExit(f"v1 pair {v['fresh_pair_id']} is not the best-ranked pair of its test method")
                ids.append(v["fresh_pair_id"])
            else:
                ids.append(("fx-" if name == "fresh" else "cx-") + p["rank"][:10])
        e_ids = {id(p): i for p, i in zip(E, ids)}
        write_pool(REV / f"pool_{name}.tsv", pairs, e_ids, extras)
        items = candidate_items(E, ids, f"fresh-rev-candidates-{name}",
                                "post-cutoff (fresh)" if name == "fresh" else "pre-cutoff control (same pipeline)",
                                "fresh" if name == "fresh" else "control", extras)
        if name == "fresh":
            # v1 pairs: the frozen v1 items' content must be what the pool rebuilds (deterministic build)
            for it in items:
                if not it["fresh_pair_id"].startswith("fresh-"):
                    continue
                ref = next(i for i in v1 if i["fresh_pair_id"] == it["fresh_pair_id"] and i["scenario"] == it["scenario"])
                if any(ref[k] != it[k] for k in ("cut", "docstring", "mut", "tp", "assertion", "package_name",
                                                  "test_class")):
                    raise SystemExit(f"v1 pair {it['fresh_pair_id']} content differs from the rebuilt pool")
        # amendment 6: harness development only on pairs no selection can pick (not best-ranked of their test method)
        e_set = {id(p) for p in E}
        dev = sorted((p for p in pairs if id(p) not in e_set), key=lambda p: p["rank"])
        dev_items = candidate_items(dev, [f"dev-{name[0]}-" + p["rank"][:10] for p in dev], f"fresh-rev-dev-{name}",
                                    "development only (not selectable)", "dev", extras)
        with open(REV / f"dev_candidates_{name}.jsonl", "w", encoding="utf-8") as f:
            for it in dev_items:
                f.write(json.dumps(it, ensure_ascii=False) + "\n")
        ipath = REV / f"exec_candidates_{name}.jsonl"
        with open(ipath, "w", encoding="utf-8") as f:
            for it in items:
                f.write(json.dumps(it, ensure_ascii=False) + "\n")
        meta[name] = dict(
            candidates=ncand, candidates_subject_excluded=excl, record_outcomes=dict(why), eligible_pairs=len(pairs),
            eligible_by_repo=dict(sorted(collections.Counter(p["cand"]["repo"] for p in pairs).items())),
            test_methods=len(E), E_by_repo=dict(sorted(collections.Counter(p["cand"]["repo"] for p in E).items())),
            E_commits=len({p["cand"]["commit"] for p in E}),
            E_in_v1=sum(1 for i in ids if i.startswith("fresh-")), file=ipath.name,
            file_sha256=hashlib.sha256(ipath.read_bytes()).hexdigest(),
            wc_mut_in_snapshot=sum(extras[id(p)]["wc_mut_in_snapshot"] for p in E),
            names_pr_or_issue=sum(extras[id(p)]["names_pr_or_issue"] for p in E))
    meta["control"].update(window=[CONTROL_FROM, CONTROL_TO], seed=CONTROL_SEED, repos=list(CONTROL_REPOS))
    (REV / "pools_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps(meta, indent=1))
    return 0


# ----------------------------------------------------------------------------- freeze: shared parts
CONTENT_KEYS = ("cut", "docstring", "mut", "tp", "assertion", "package_name", "test_class")
JULY_END = "2026-08-01"   # amendment 7: fresh commits before this date form the July-2026 margin flag


def item_hash(it: dict) -> str:
    return F.sha(*(it[k] for k in CONTENT_KEYS))[:16]


def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def load_run(root: Path, run_id: str) -> dict:
    return {json.loads(x)["pair_id"]: json.loads(x) for x in (root / run_id / "results.jsonl").read_text()
            .splitlines() if x}


def candidate_pairs(path: Path) -> list[dict]:
    """Candidate pairs (cc / wc items) in file order, with the fields the selection needs."""
    by: dict[str, dict] = collections.OrderedDict()
    for it in load_jsonl(path):
        d = by.setdefault(it["fresh_pair_id"], {})
        d["cc" if it["scenario"] == "CC+CA" else "wc"] = it
    out = []
    for pid, d in by.items():
        cc = d["cc"]
        out.append(dict(pair_id=pid, repo=cc["fresh_gh_repo"], commit=cc["fresh_commit"], rank=cc["fresh_rank"],
                        cc=cc, wc=d["wc"]))
    return out


def routes() -> dict[tuple, str]:
    with open(REV / "exec" / "routes.tsv", newline="") as f:
        return {(r["repo"], r["commit"]): r["route"] for r in csv.DictReader(f, delimiter="\t")}


def rec_outcome(s: dict | None) -> str:
    if not s:
        return "not built"
    c = s["counts"]
    return ",".join(f"{k}={c[k]}" for k in sorted(c))


def flag_fields(it: dict) -> dict:
    f = R.static_flags(it["cut"], it["mut"], it["tp"], it["assertion"])
    return dict(fresh_static_overloaded=f["overloaded"], fresh_static_call_args=f["call_args"],
                fresh_static_mut_params=f["mut_params"], fresh_static_arity_matches=f["arity_matches"],
                fresh_static_prefix_balanced=f["prefix_balanced"])


def freshness_text(stratum: str, wc: bool, wc_in_snap: bool) -> str:
    if stratum == "fresh":
        if not wc:
            return "record and fixed method first committed on the default branch after 2026-06-30"
        return ("record first committed after 2026-06-30; pre-fix method text already in the pre-cutoff snapshot"
                if wc_in_snap else "record and pre-fix method text first committed after 2026-06-30")
    if not wc:
        return "record and fixed method first committed 2025-07-01 .. 2026-05-31 (pre-cutoff)"
    return ("record first committed 2025-07-01 .. 2026-05-31; pre-fix method text already in the 2025-07-01 snapshot"
            if wc_in_snap else "record and pre-fix method text first committed 2025-07-01 .. 2026-05-31")


def build_items(units: list[dict], dataset: str, stratum: str, runs_of: dict, route_of: dict, extra: dict) -> list:
    """Items of selected pairs in unit order: CC+CA always, WC+CA for `paired` pairs. `units`: dicts with pair_id
    (final), cand (candidate pair), type, k4, unit, repo_capped, and the run-1 result in runs_of[cand id]."""
    out = []
    for u in units:
        c = u["cand"]
        r = runs_of[c["pair_id"]]
        ordinal = int(u["pair_id"].split("-")[-1])
        wc_snap = bool(c["cc"]["fresh_wc_mut_in_snapshot"])
        for scen in (("CC+CA", "WC+CA") if u["type"] == "paired" else ("CC+CA",)):
            base = dict(c["cc"] if scen == "CC+CA" else c["wc"])
            for k in ("fresh_wc_mut_in_snapshot", "fresh_names_pr_or_issue", "fresh_test_path_key"):
                base.pop(k, None)
            prefix = base["repo"]
            it = dict(base, id=f"{prefix}|{scen}|{ordinal}", ordinal=ordinal, index=str(ordinal))
            it.update(fresh_dataset=dataset, fresh_pair_id=u["pair_id"], fresh_execution_verified=True,
                      fresh_exec_attempt=int((r.get("attempt_used") or list(r["attempts"])[-1])[1]),
                      fresh_exec_cc=rec_outcome(r.get("cc_rec")), fresh_exec_wc=rec_outcome(r.get("wc_rec")),
                      fresh_exec_wc_strict=bool((r.get("wc_rec") or {}).get("wc_assert_fails_strict")),
                      fresh_set=u["type"], fresh_k4=u["k4"], fresh_unit=u["unit"], fresh_repo_capped=u["repo_capped"],
                      fresh_exec_runs=u["runs"], fresh_exec_cp_route=route_of.get((c["repo"], c["commit"]), ""),
                      fresh_wc_mut_in_snapshot=wc_snap,
                      fresh_names_pr_or_issue=bool(c["cc"]["fresh_names_pr_or_issue"]),
                      fresh_item_freshness=freshness_text(stratum, scen == "WC+CA", wc_snap),
                      **flag_fields(it), **extra)
            if stratum == "fresh":
                it["fresh_wc_mut_in_cutoff_snapshot"] = wc_snap
                it["fresh_july_2026"] = c["cc"]["fresh_commit_date"][:10] < JULY_END or \
                    c["cc"]["fresh_author_date"][:10] < JULY_END
            if u.get("matched_to") is not None:
                it["fresh_matched_to"] = u["matched_to"]
            out.append(it)
    return out


def write_items(d: Path, items: list[dict]) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    ipath = d / "fresh_probe_items.jsonl"
    with open(ipath, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    return ipath


def set_stats(sel: list[dict], cands_by: dict) -> dict:
    """Cluster and composition figures of a set of selected pairs (reading rules, amendment 7)."""
    repos = collections.Counter(u["repo"] for u in sel)
    units = {(u["repo"], u["commit"], cands_by[u["cand_id"]]["cc"]["fresh_main_path"],
              F.ws(cands_by[u["cand_id"]]["cc"]["mut"])) for u in sel}
    n = len(sel)
    return dict(pairs=n, repositories=len(repos), largest_repository=(repos.most_common(1)[0] if repos else None),
                largest_share=round(repos.most_common(1)[0][1] / n, 3) if n else None,
                commits=len({u["commit"] for u in sel}), distinct_class_mut_units=len(units),
                by_repo=dict(sorted(repos.items())),
                mixed_class=sum(1 for u in sel if cands_by[u["cand_id"]]["cc"]["fresh_methods_changed_in_class"] > 1))


def half_widths(n: int) -> dict:
    """Normal-approximation 95% half-widths in points, before clustering (planning figures, not a simulation):
    one acceptance rate near 0.7; a paired delta with rates 0.7 / 0.5 and no within-pair covariance (upper end);
    a difference of two such quantities from independent strata of the same size."""
    if n <= 0:
        return {}
    import math
    one = 196 * math.sqrt(0.7 * 0.3 / n)
    pd = 196 * math.sqrt((0.7 * 0.3 + 0.5 * 0.5) / n)
    return dict(n=n, rate=round(one, 1), paired_delta=round(pd, 1), rate_difference=round(one * math.sqrt(2), 1),
                delta_difference=round(pd * math.sqrt(2), 1))


# ----------------------------------------------------------------------------- freeze v3
def cmd_freeze_v3(a) -> int:
    cands = candidate_pairs(REV / "exec_candidates_fresh.jsonl")
    cands_by = {c["pair_id"]: c for c in cands}
    r1, r2 = load_run(EXEC_OUT, "r1"), load_run(EXEC_OUT, "r2")
    r3, r4 = load_run(REV / "exec", "r3"), load_run(REV / "exec", "r4")
    dec, runs_of, run_ids, regress = {}, {}, {}, []
    for c in cands:
        pid = c["pair_id"]
        if pid.startswith("fresh-"):           # v1 pair: verdicts of r1 + r2 (the basis of v2); r3 + r4 = regression
            dec[pid] = R.cc_decision(r1[pid], r2[pid])
            runs_of[pid], run_ids[pid] = r1[pid], "r1+r2"
            chk = R.cc_decision(r3[pid], r4[pid])
            if (chk["cc_valid"], chk["type"], chk["k4"]) != (dec[pid]["cc_valid"], dec[pid]["type"], dec[pid]["k4"]):
                regress.append(dict(pair_id=pid, r1_r2=dec[pid]["reason"], r3_r4=chk["reason"]))
        else:
            dec[pid] = R.cc_decision(r3[pid], r4[pid])
            runs_of[pid], run_ids[pid] = r3[pid], "r3+r4"
    sel = R.select_cc_set([dict(pair_id=c["pair_id"], repo=c["repo"], commit=c["commit"], rank=c["rank"])
                           for c in cands], dec)
    order = R.unit_order(sel)
    capped = R.repo_capped(sel)
    # ids: v1 pairs keep theirs; new pairs fresh-050 ... in unit order
    nxt, units = 50, []
    for i, u in enumerate(order):
        cid = u["pair_id"]
        if cid.startswith("fresh-"):
            fid = cid
        else:
            fid, nxt = f"fresh-{nxt:03d}", nxt + 1
        units.append(dict(u, cand_id=cid, pair_id=fid, cand=cands_by[cid], unit=i, repo_capped=cid in capped,
                          runs=run_ids[cid]))
    v2 = load_jsonl(V2 / "fresh_probe_items.jsonl")
    v2_pairs = list(dict.fromkeys(it["fresh_pair_id"] for it in v2))
    paired_ids = {u["pair_id"] for u in units if u["type"] == "paired"}
    missing_v2 = [p for p in v2_pairs if p not in paired_ids and p != "fresh-044"]
    if missing_v2:
        raise SystemExit(f"v2 pairs not in the v3 paired set: {missing_v2}")
    items = build_items(units, "fresh-probe-v3", "fresh", runs_of, routes(), {})
    v1_meta = json.loads((V1 / "fresh_probe_meta.json").read_text())
    for it in items:   # v1 pairs: same item id and content as v1
        if it["fresh_pair_id"] in v1_meta.get("item_sha256", {}) or it["id"] in v1_meta["item_sha256"]:
            if v1_meta["item_sha256"].get(it["id"]) != item_hash(it):
                raise SystemExit(f"{it['id']}: content differs from v1")
    ipath = write_items(V3, items)
    rt = routes()
    route_stats = collections.Counter()
    for c in cands:
        d = dec[c["pair_id"]]
        key = rt.get((c["repo"], c["commit"]), "")
        route_stats[(key, "executed")] += 1
        route_stats[(key, "cc_valid")] += d["cc_valid"]
        route_stats[(key, "paired")] += d["type"] == "paired"
    paired = [u for u in units if u["type"] == "paired"]
    single_paired = [u for u in paired if u["cand"]["cc"]["fresh_methods_changed_in_class"] == 1]
    meta = dict(
        dataset="fresh-probe-v3",
        built_from=dict(candidates="runs/2026-11-14/fresh_rev/exec_candidates_fresh.jsonl",
                        candidates_sha256=hashlib.sha256((REV / "exec_candidates_fresh.jsonl").read_bytes()).hexdigest(),
                        rules="docs/fresh_exec_rules.md amendments 3, 4, 6, 7",
                        runs_v1_pairs=["runs/2026-11-14/fresh_exec/r1", "runs/2026-11-14/fresh_exec/r2"],
                        runs_new_pairs=["runs/2026-11-14/fresh_rev/exec/r3", "runs/2026-11-14/fresh_rev/exec/r4"],
                        cutoff_month=FP.CUTOFF_MONTH, fresh_from=FP.FRESH_FROM),
        date_window=[FP.FRESH_FROM, None], max_items=len(items),
        executed_pairs=len(cands), executed_v1=sum(1 for c in cands if c["pair_id"].startswith("fresh-")),
        decisions=dict(sorted(collections.Counter(d["reason"] for d in dec.values()).items())),
        cc_valid=sum(d["cc_valid"] for d in dec.values()),
        cc_valid_types=dict(collections.Counter(d["k4"] for d in dec.values() if d["cc_valid"])),
        regression_v1_r3_r4=dict(checked=sum(1 for c in cands if c["pair_id"].startswith("fresh-")),
                                 disagreements=regress),
        cc_set=set_stats(units, cands_by), paired_set=set_stats(paired, cands_by),
        paired_single_method=len(single_paired),
        cc_set_k4=dict(collections.Counter(u["k4"] for u in units)),
        repo_capped_subset=dict(cc_set=sum(u["repo_capped"] for u in units),
                                paired=sum(u["repo_capped"] for u in paired)),
        wc_mut_in_cutoff_snapshot=dict(paired=sum(bool(u["cand"]["cc"]["fresh_wc_mut_in_snapshot"]) for u in paired),
                                       paired_not=sum(not u["cand"]["cc"]["fresh_wc_mut_in_snapshot"] for u in paired)),
        july_2026=dict(cc_set=sum(1 for it in items if it["scenario"] == "CC+CA" and it["fresh_july_2026"]),
                       paired=sum(1 for it in items if it["scenario"] == "WC+CA" and it["fresh_july_2026"])),
        no_pr_or_issue_named=sorted({it["fresh_commit"][:12] for it in items if not it["fresh_names_pr_or_issue"]}),
        route_kept_rates={f"{k[0]}:{k[1]}": v for k, v in sorted(route_stats.items())},
        half_widths=dict(cc_set=half_widths(len(units)), paired=half_widths(len(paired)),
                         paired_single=half_widths(len(single_paired))),
        selected_pairs=len(units), paired_pairs=len(paired), items=len(items),
        ids_sha256=FP.ids_sha([it["id"] for it in items]), file=ipath.name,
        file_sha256=hashlib.sha256(ipath.read_bytes()).hexdigest(),
        item_sha256={it["id"]: item_hash(it) for it in items})
    (V3 / "fresh_probe_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    # per-candidate decisions
    unit_of = {u["cand_id"]: u for u in units}
    with open(V3 / "sets.tsv", "w") as f:
        f.write("candidate_id\tpair_id\trepo\tcommit\trank16\truns\tdecision\tcc_valid\ttype\tk4\tselected\tunit\t"
                "repo_capped\troute\tmixed\twc_mut_in_cutoff_snapshot\n")
        for c in cands:
            d, u = dec[c["pair_id"]], unit_of.get(c["pair_id"])
            f.write("\t".join(str(x) for x in (
                c["pair_id"], u["pair_id"] if u else "", c["repo"], c["commit"][:12], c["rank"][:16],
                run_ids[c["pair_id"]], d["reason"], d["cc_valid"], d["type"] or "", d["k4"] or "", bool(u),
                u["unit"] if u else "", u["repo_capped"] if u else "", rt.get((c["repo"], c["commit"]), ""),
                c["cc"]["fresh_methods_changed_in_class"] > 1, c["cc"]["fresh_wc_mut_in_snapshot"])) + "\n")
    with open(V3 / "v2_to_v3_diff.tsv", "w") as f:
        f.write("pair_id\tv2\tv3\treason\n")
        for pid in v2_pairs:
            if pid == "fresh-044":
                f.write(f"{pid}\tpaired\tremoved\tamendment 3 (F5 stems): commit subject 'HTML TreeBuilder "
                        f"optimizations (#2646)'\n")
            else:
                f.write(f"{pid}\tpaired\tpaired\tkept (same verdicts r1 + r2)\n")
        for u in units:
            if u["pair_id"] in v2_pairs:
                continue
            why = "v1 pair, K3 passes, not kept in v2 (CC+CA set only)" if u["cand_id"].startswith("fresh-") else \
                f"refill (amendment 4), {u['runs']}"
            f.write(f"{u['pair_id']}\t-\t{u['type']}\t{why}; k4 {u['k4']}\n")
    print(json.dumps({k: v for k, v in meta.items() if k != "item_sha256"}, indent=1))
    return 0


# ----------------------------------------------------------------------------- matched control
def control_state() -> tuple[list[dict], dict, dict, dict]:
    cands = candidate_pairs(REV / "exec_candidates_control.jsonl")
    ex = REV / "exec"
    c1 = {}
    c2 = {}
    for d in sorted(ex.glob("c1*")):
        c1.update(load_run(ex, d.name))
    for d in sorted(ex.glob("c2*")):
        c2.update(load_run(ex, d.name))
    return cands, c1, c2, {c["pair_id"]: c for c in cands}


def executed_prefix(cands: list[dict], c1: dict, c2: dict) -> list[dict]:
    """Per repository, the candidates up to the first one not executed in both runs (rank order): only these may be
    selected (amendment 5, waves)."""
    out = []
    by: dict[str, list[dict]] = collections.defaultdict(list)
    for c in sorted(cands, key=lambda c: (c["repo"], c["rank"])):
        by[c["repo"]].append(c)
    for repo, lst in by.items():
        for c in lst:
            if c["pair_id"] not in c1 or c["pair_id"] not in c2:
                break
            out.append(c)
    return out


def fresh_units_from_v3() -> list[dict]:
    items = load_jsonl(V3 / "fresh_probe_items.jsonl")
    seen, out = set(), []
    for it in sorted(items, key=lambda i: i["fresh_unit"]):
        if it["fresh_pair_id"] in seen:
            continue
        seen.add(it["fresh_pair_id"])
        out.append(dict(pair_id=it["fresh_pair_id"], repo=it["fresh_gh_repo"], type=it["fresh_set"],
                        unit=it["fresh_unit"]))
    return out


def cmd_waves(a) -> int:
    """Next control wave: per repository, the next candidates in rank order while a quota is still open."""
    cands, c1, c2, _ = control_state()
    pre = executed_prefix(cands, c1, c2)
    dec = {c["pair_id"]: R.cc_decision(c1[c["pair_id"]], c2[c["pair_id"]]) for c in pre}
    sel = R.select_cc_set([dict(pair_id=c["pair_id"], repo=c["repo"], commit=c["commit"], rank=c["rank"])
                           for c in pre], dec)
    have = collections.Counter((s["repo"], s["type"]) for s in sel)
    need = R.quotas(fresh_units_from_v3())
    done_ids = {c["pair_id"] for c in pre}
    nxt = []
    for repo in sorted({r for r, _ in need}):
        deficit = {t: need.get((repo, t), 0) - have.get((repo, t), 0) for t in ("paired", "cc_only")}
        if max(deficit.values()) <= 0:
            continue
        rest = [c for c in sorted(cands, key=lambda c: c["rank"]) if c["repo"] == repo and c["pair_id"] not in done_ids]
        k = max(2, int(max(deficit["paired"] / 0.35, deficit["cc_only"] / 0.4)) + 1)
        nxt += [c["pair_id"] for c in rest[:k]]
    print(",".join(nxt))
    print(json.dumps(dict(executed=len(pre), need={f"{k[0]}|{k[1]}": v for k, v in need.items()},
                          have={f"{k[0]}|{k[1]}": v for k, v in have.items()}, next=len(nxt)), indent=1),
          file=sys.stderr)
    return 0


def cmd_freeze_control(a) -> int:
    cands, c1, c2, cands_by = control_state()
    pre = executed_prefix(cands, c1, c2)
    dec = {c["pair_id"]: R.cc_decision(c1[c["pair_id"]], c2[c["pair_id"]]) for c in pre}
    sel = R.select_cc_set([dict(pair_id=c["pair_id"], repo=c["repo"], commit=c["commit"], rank=c["rank"])
                           for c in pre], dec)
    fresh_units = fresh_units_from_v3()
    need = R.quotas(fresh_units)
    pre_ids = {c["pair_id"] for c in pre}
    exhausted = {repo: all(c["pair_id"] in pre_ids for c in cands if c["repo"] == repo)
                 for repo in {c["repo"] for c in cands}}
    have = collections.Counter((s["repo"], s["type"]) for s in sel)
    for (repo, t), n in need.items():   # the waves must have run far enough
        if have.get((repo, t), 0) < n and not exhausted.get(repo, True):
            raise SystemExit(f"control quota {repo}/{t} open and candidates left: run another wave")
    matched = R.match(fresh_units, sel)
    units, nxt = [], 0
    for m in matched:
        if m["control"] is None:
            continue
        cid = m["control"]["pair_id"]
        units.append(dict(m["control"], cand_id=cid, pair_id=f"control-{nxt:03d}", cand=cands_by[cid],
                          unit=m["fresh"]["unit"], repo_capped=False, runs="c1+c2", matched_to=m["fresh"]["pair_id"]))
        nxt += 1
    runs_of = {c["pair_id"]: c1[c["pair_id"]] for c in pre}
    items = build_items(units, "fresh-control-v1", "control", runs_of, routes(), {})
    ipath = write_items(CTRL, items)
    rt = routes()
    paired = [u for u in units if u["type"] == "paired"]
    shortfall = {f"{r}|{t}": n - sum(1 for u in units if u["repo"] == r and u["type"] == t)
                 for (r, t), n in sorted(need.items())}
    route_stats = collections.Counter()
    for c in pre:
        d = dec[c["pair_id"]]
        key = rt.get((c["repo"], c["commit"]), "")
        route_stats[(key, "executed")] += 1
        route_stats[(key, "cc_valid")] += d["cc_valid"]
        route_stats[(key, "paired")] += d["type"] == "paired"
    meta = dict(
        dataset="fresh-control-v1",
        built_from=dict(candidates="runs/2026-11-14/fresh_rev/exec_candidates_control.jsonl",
                        candidates_sha256=hashlib.sha256((REV / "exec_candidates_control.jsonl").read_bytes())
                        .hexdigest(),
                        rules="docs/fresh_exec_rules.md amendments 3, 5, 6, 7",
                        runs=sorted({f"runs/2026-11-14/fresh_rev/exec/{d.name}" for d in (REV / "exec").glob("c[12]*")}),
                        window=[CONTROL_FROM, CONTROL_TO], seed=CONTROL_SEED,
                        v3_file_sha256=json.loads((V3 / "fresh_probe_meta.json").read_text())["file_sha256"]),
        date_window=[CONTROL_FROM, CONTROL_TO], max_items=len(items),
        executed_pairs=len(pre), candidates=len(cands), exhausted=dict(sorted(exhausted.items())),
        decisions=dict(sorted(collections.Counter(d["reason"] for d in dec.values()).items())),
        cc_valid=sum(d["cc_valid"] for d in dec.values()),
        control_cc_set_before_matching=len(sel),
        control_cc_set_by_repo_type={f"{k[0]}|{k[1]}": v for k, v in sorted(have.items())},
        quotas={f"{k[0]}|{k[1]}": v for k, v in sorted(need.items())}, shortfall=shortfall,
        matched_units=len(units), matched_paired=len(paired),
        matched_paired_single_method=sum(1 for u in paired if u["cand"]["cc"]["fresh_methods_changed_in_class"] == 1),
        unmatched_fresh_units=len(fresh_units) - len(units),
        cc_set=set_stats(units, cands_by), paired_set=set_stats(paired, cands_by),
        wc_mut_in_window_snapshot=dict(paired=sum(bool(u["cand"]["cc"]["fresh_wc_mut_in_snapshot"]) for u in paired),
                                       paired_not=sum(not u["cand"]["cc"]["fresh_wc_mut_in_snapshot"] for u in paired)),
        route_kept_rates={f"{k[0]}:{k[1]}": v for k, v in sorted(route_stats.items())},
        half_widths=dict(matched_cc=half_widths(len(units)), matched_paired=half_widths(len(paired))),
        selected_pairs=len(units), items=len(items),
        ids_sha256=FP.ids_sha([it["id"] for it in items]), file=ipath.name,
        file_sha256=hashlib.sha256(ipath.read_bytes()).hexdigest(),
        item_sha256={it["id"]: item_hash(it) for it in items})
    (CTRL / "fresh_probe_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    unit_of = {u["cand_id"]: u for u in units}
    sel_ids = {s["pair_id"] for s in sel}
    with open(CTRL / "sets.tsv", "w") as f:
        f.write("candidate_id\tpair_id\trepo\tcommit\trank16\tdecision\tcc_valid\ttype\tk4\tin_capped_order\t"
                "matched_to\troute\tmixed\twc_mut_in_window_snapshot\n")
        for c in sorted(cands, key=lambda c: (c["repo"], c["rank"])):
            d, u = dec.get(c["pair_id"]), unit_of.get(c["pair_id"])
            f.write("\t".join(str(x) for x in (
                c["pair_id"], u["pair_id"] if u else "", c["repo"], c["commit"][:12], c["rank"][:16],
                d["reason"] if d else "not executed", d["cc_valid"] if d else "", (d or {}).get("type") or "",
                (d or {}).get("k4") or "", c["pair_id"] in sel_ids, u["matched_to"] if u else "",
                rt.get((c["repo"], c["commit"]), ""), c["cc"]["fresh_methods_changed_in_class"] > 1,
                c["cc"]["fresh_wc_mut_in_snapshot"])) + "\n")
    with open(REV / "units.tsv", "w") as f:
        f.write("unit\trepo\ttype\tfresh_pair\tcontrol_pair\n")
        ctrl_of = {u["matched_to"]: u["pair_id"] for u in units}
        for fu in fresh_units:
            f.write(f"{fu['unit']}\t{fu['repo']}\t{fu['type']}\t{fu['pair_id']}\t{ctrl_of.get(fu['pair_id'], '')}\n")
    print(json.dumps({k: v for k, v in meta.items() if k != "item_sha256"}, indent=1))
    return 0


# ----------------------------------------------------------------------------- paid unit file
UNITS_FILE = REV / "probe_batch_items.jsonl"


def cmd_units(a) -> int:
    """fresh + matched control items in unit order (the paid unit = one fresh pair and its matched control pair)."""
    fresh = load_jsonl(V3 / "fresh_probe_items.jsonl")
    ctrl = load_jsonl(CTRL / "fresh_probe_items.jsonl")
    by_unit: dict[int, list[dict]] = collections.defaultdict(list)
    for it in fresh + ctrl:
        by_unit[it["fresh_unit"]].append(it)
    matched = {it["fresh_unit"] for it in ctrl}
    # amendment 8: matched units first (v3 unit order), then the unmatched fresh units (v3 unit order)
    order = sorted(by_unit, key=lambda u: (u not in matched, u))
    items = [it for u in order for it in sorted(by_unit[u], key=lambda i: (
        i["fresh_dataset"] != "fresh-probe-v3", i["scenario"]))]
    with open(UNITS_FILE, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    meta = dict(file=UNITS_FILE.name, units=len(by_unit), matched_units=len(matched), items=len(items),
                order="matched units first (v3 unit order), then unmatched fresh units (amendment 8)",
                fresh_items=len(fresh), control_items=len(ctrl),
                v3_file_sha256=hashlib.sha256((V3 / "fresh_probe_items.jsonl").read_bytes()).hexdigest(),
                control_file_sha256=hashlib.sha256((CTRL / "fresh_probe_items.jsonl").read_bytes()).hexdigest(),
                ids_sha256=FP.ids_sha([it["id"] for it in items]),
                file_sha256=hashlib.sha256(UNITS_FILE.read_bytes()).hexdigest())
    (REV / "probe_batch_items_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps(meta, indent=1))
    return 0


# ----------------------------------------------------------------------------- static flags (finding 6)
PKG = Path.home() / "data" / "oracle-replication" / "23347378-extracted"
FLAGS = REV / "static_flags"
STRATA_FILES = {
    "layerA-pilot": "runs/2026-11-13/pilot_paired_items.jsonl",
    "layerA-main": "runs/2026-11-13/main_paired_items.jsonl",
    "layerA-ext1000": "runs/2026-11-14/batch_items/ext1000_paired_items.jsonl",
    "gitbug100": "runs/2026-11-14/batch_items/gitbug100_items.jsonl",
    "fresh-v2": "runs/2026-11-14/fresh_probe_v2/fresh_probe_items.jsonl",
    "fresh-v3": "runs/2026-11-14/fresh_probe_v3/fresh_probe_items.jsonl",
    "control-v1": "runs/2026-11-14/fresh_control_v1/fresh_probe_items.jsonl",
}
FLAG_COLS = ("overloaded", "mut_params", "call_args", "arity_matches", "other_overload_fits", "prefix_balanced")


def flag_summary(rows: list[dict]) -> dict:
    n = len(rows)
    c = collections.Counter()
    for r in rows:
        f = r["flags"]
        c["overloaded"] += bool(f["overloaded"])
        c["not_called"] += f["call_args"] is None
        c["arity_mismatch"] += f["call_args"] is not None and not f["arity_matches"]
        c["arity_mismatch_overloaded"] += f["call_args"] is not None and not f["arity_matches"] and bool(f["overloaded"])
        c["arity_mismatch_other_overload_fits"] += bool(f["other_overload_fits"])
        c["arity_mismatch_single_declaration"] += f["call_args"] is not None and not f["arity_matches"] and \
            not f["overloaded"]
        c["prefix_unbalanced"] += not f["prefix_balanced"]
        c["flagged_any"] += (not f["arity_matches"]) or (not f["prefix_balanced"])
    return dict(n=n, **{k: dict(n=v, pct=round(100 * v / n, 1) if n else None) for k, v in sorted(c.items())})


def gitbug_projects() -> dict[tuple, str]:
    """(package, test class) -> GitBug-Java project (owner-repo of the bug directory), from gitbug_classes/."""
    out: dict[tuple, set] = collections.defaultdict(set)
    base = PKG / "gitbug_classes" / "gitbug_classes"
    for bug in sorted(os.listdir(base)):
        proj = re.sub(r"-[0-9a-f]{7,}$", "", bug)
        for tf in os.listdir(base / bug):
            if tf.endswith("Test.java"):
                pkg = F.package_of((base / bug / tf).read_text(encoding="utf-8", errors="replace"))
                out[(pkg, tf[:-5])].add(proj)
    return {k: "|".join(sorted(v)) for k, v in out.items()}


def cmd_flags(a) -> int:
    FLAGS.mkdir(parents=True, exist_ok=True)
    summary: dict = {}
    strata: dict[str, list[dict]] = {}
    pkg_csv = PKG / "input_datasets" / "input_datasets" / "inputs_gitbug_java.csv"
    if pkg_csv.exists():
        seen, recs = set(), []
        for d in FP.read_pkg_rows(PKG):
            k = (d["test_class"], d["tp"], d["assertion"])
            if k in seen:
                continue
            seen.add(k)
            recs.append(dict(id=f"pkg-gitbug-{len(recs):04d}", scenario="record", cut=d["cut"],
                             mut=d["mut"], tp=d["tp"], assertion=d["assertion"], test_class=d["test_class"]))
        strata["package-gitbug-java-records"] = recs
    for name, f in STRATA_FILES.items():
        if (ROOT / f).exists():
            strata[name] = load_jsonl(ROOT / f)
    for name, rows in strata.items():
        out = []
        for it in rows:
            out.append(dict(id=it["id"], scenario=it["scenario"], test_class=it.get("test_class", ""),
                            flags=R.static_flags(it["cut"], it["mut"], it["tp"], it["assertion"])))
        with open(FLAGS / f"{name}.tsv", "w") as fh:
            fh.write("id\tscenario\ttest_class\tmut_name\t" + "\t".join(FLAG_COLS) + "\n")
            for r in out:
                fh.write("\t".join([r["id"], r["scenario"], r["test_class"], r["flags"]["mut_name"]] +
                                   [str(r["flags"][c]) for c in FLAG_COLS]) + "\n")
        scen = sorted({r["scenario"] for r in out})
        summary[name] = dict(all=flag_summary(out), **{s_: flag_summary([r for r in out if r["scenario"] == s_])
                                                      for s_ in scen if len(scen) > 1})
    # GitBug-Java cluster key (finding 5): project of each gitbug100 item
    if pkg_csv.exists() and "gitbug100" in strata:
        proj = gitbug_projects()
        with open(REV / "gitbug100_cluster_keys.tsv", "w") as fh:
            fh.write("id\tpackage_name\ttest_class\tproject\n")
            cnt = collections.Counter()
            for it in strata["gitbug100"]:
                pj = proj.get((it["package_name"], it["test_class"]), "unknown")
                cnt[pj] += 1
                fh.write(f"{it['id']}\t{it['package_name']}\t{it['test_class']}\t{pj}\n")
        summary["gitbug100_clusters"] = dict(projects=len(cnt), by_project=dict(cnt.most_common()),
                                             test_classes=len({it["test_class"] for it in strata["gitbug100"]}))
    (FLAGS / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


# ----------------------------------------------------------------------------- verify
def verify_set(d: Path) -> list[str]:
    meta = json.loads((d / "fresh_probe_meta.json").read_text())
    ipath = d / meta["file"]
    items = load_jsonl(ipath)
    errs = []
    if hashlib.sha256(ipath.read_bytes()).hexdigest() != meta["file_sha256"]:
        errs.append("file sha256 differs from meta")
    if FP.ids_sha([it["id"] for it in items]) != meta["ids_sha256"]:
        errs.append("ids sha256 differs from meta")
    if len(items) != meta["items"] or len({it["id"] for it in items}) != len(items):
        errs.append("item count / duplicate ids")
    lo, hi = meta["date_window"]
    for it in items:
        if meta["item_sha256"].get(it["id"]) != item_hash(it):
            errs.append(f"content hash {it['id']}")
        if it["label"] != "correct":
            errs.append(f"label {it['id']}")
        for k in ("fresh_author_date", "fresh_commit_date"):
            day = utc_day(it[k]) if hi else it[k][:10]
            if day < lo or (hi and day > hi):
                errs.append(f"date {it['id']}")
        if it["fresh_licence"] not in FP.PERMISSIVE:
            errs.append(f"licence {it['id']}")
        if R.EXCLUDE_SUBJECT_V2.search(it["fresh_commit_subject"]):
            errs.append(f"F5 {it['id']}")
    by: dict[str, list[dict]] = collections.defaultdict(list)
    for it in items:
        by[it["fresh_pair_id"]].append(it)
    for pid, its in by.items():
        sc = sorted(i["scenario"] for i in its)
        want = ["CC+CA", "WC+CA"] if its[0]["fresh_set"] == "paired" else ["CC+CA"]
        if sc != want:
            errs.append(f"pair {pid} roles {sc} for set {its[0]['fresh_set']}")
            continue
        if len(its) == 2:
            cc, wc = sorted(its, key=lambda i: i["scenario"])
            if any(cc[k] != wc[k] for k in ("tp", "assertion", "package_name", "test_class", "docstring")):
                errs.append(f"pair {pid} key fields differ")
            if wc["cut"] != cc["cut"].replace(cc["mut"], wc["mut"], 1):
                errs.append(f"pair {pid} WC cut is not the CC cut with the MUT swapped")
    return errs


def cmd_verify(a) -> int:
    res = {}
    for name, d in (("fresh-probe-v3", V3), ("fresh-control-v1", CTRL)):
        if (d / "fresh_probe_meta.json").exists():
            res[name] = verify_set(d)
    if (REV / "probe_batch_items_meta.json").exists():
        m = json.loads((REV / "probe_batch_items_meta.json").read_text())
        e = []
        if hashlib.sha256(UNITS_FILE.read_bytes()).hexdigest() != m["file_sha256"]:
            e.append("unit file sha256 differs from meta")
        items = load_jsonl(UNITS_FILE)
        src = {it["id"]: it for d in (V3, CTRL) for it in load_jsonl(d / "fresh_probe_items.jsonl")}
        if sorted(it["id"] for it in items) != sorted(src) or any(src[it["id"]] != it for it in items):
            e.append("unit file is not exactly v3 + control")
        res["probe_batch_items"] = e
    ok = all(not v for v in res.values())
    print(json.dumps(dict(ok=ok, checked=sorted(res), errors={k: v[:20] for k, v in res.items() if v}), indent=1))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("pools")
    sp.add_parser("freeze-v3")
    sp.add_parser("waves")
    sp.add_parser("freeze-control")
    sp.add_parser("units")
    sp.add_parser("flags")
    sp.add_parser("verify")
    p = sp.add_parser("deepen")
    p.add_argument("--only", default="")
    p.add_argument("--factor", type=float, default=2.5)
    p.add_argument("--min-depth", type=int, default=300)
    p.add_argument("--max-rounds", type=int, default=4)
    a = ap.parse_args()
    return {"deepen": cmd_deepen, "pools": cmd_pools, "freeze-v3": cmd_freeze_v3, "waves": cmd_waves,
            "freeze-control": cmd_freeze_control, "units": cmd_units, "flags": cmd_flags,
            "verify": cmd_verify}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
