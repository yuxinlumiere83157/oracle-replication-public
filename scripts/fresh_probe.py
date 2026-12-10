"""FRESH-PROBE-PREP: post-cutoff 'fresh sample' classification probe (model-free; the paid run comes after 11/20).

Subcommands (run with `python -I`; inputs outside the repo are untrusted data and only read):

  fidelity  re-extract the package's GitBug-Java rows from `gitbug_classes/` with oracle_cls.fresh and compare them
            with `inputs_gitbug_java.csv` (how close is "the same pipeline as the package"?)
              fidelity <package-extracted-root> --out runs/<date>/fresh_probe/fidelity
  mine      list candidate bug-fix commits dated after the cutoff in local clones (git only, no build, no network)
              mine <clones-dir> --repos runs/<date>/fresh_probe/repos.tsv --out runs/<date>/fresh_probe/candidates.tsv
  build     build CC+CA / WC+CA pairs from the candidates (post-fix = correct code, pre-fix = wrong code), apply the
            freshness and filter checks, draw <= --max-items items in seeded order, freeze them with hashes
              build <clones-dir> --candidates ... --repos ... --out runs/<date>/fresh_probe
  verify    re-check a frozen item file against its meta (hashes, counts, pairing, labels, dates)

No model calls, no network (cloning is a separate, logged step: docs/fresh_probe.md §3).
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

from oracle_cls import fresh as F  # noqa: E402

csv.field_size_limit(sys.maxsize)


# ----------------------------------------------------------------------------- fidelity on the package
def read_pkg_rows(pkg_root: Path) -> list[dict]:
    p = pkg_root / "input_datasets" / "input_datasets" / "inputs_gitbug_java.csv"
    with open(p, newline="", encoding="utf-8", errors="replace") as f:
        r = csv.reader(f)
        h = next(r)
        return [dict(zip(h, x)) for x in r]


def balanced(tp: str) -> bool:
    """Quality filter Q1 of the probe: the test prefix is bracket-balanced once literals and comments are masked."""
    m = F.mask(tp)
    return all(m.count(x) == m.count(y) for x, y in ("()", "{}", "[]"))


def fidelity(a) -> int:
    pkg_root = Path(a.root).expanduser()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pkg = read_pkg_rows(pkg_root)
    classes = pkg_root / "gitbug_classes" / "gitbug_classes"
    key = lambda d: (d["test_class"], d["tp"], d["assertion"])  # noqa: E731
    pkg_by_key: dict[tuple, list[dict]] = collections.defaultdict(list)
    for d in pkg:
        pkg_by_key[key(d)].append(d)
    pkg_classes = {d["test_class"] for d in pkg}
    ours: dict[tuple, list[tuple[str, F.Row]]] = collections.defaultdict(list)
    per_dir = []
    for bug in sorted(os.listdir(classes)):
        files = set(os.listdir(classes / bug))
        for tf in sorted(files):
            if not tf.endswith("Test.java"):
                continue
            cut_class = tf[: -len("Test.java")]
            if f"{cut_class}.java" not in files:
                continue
            cut_src = (classes / bug / f"{cut_class}.java").read_text(encoding="utf-8", errors="replace")
            test_src = (classes / bug / tf).read_text(encoding="utf-8", errors="replace")
            rows = F.extract_rows(cut_src, test_src, cut_class, tf[:-5])
            per_dir.append((bug, tf[:-5], len(rows)))
            for r in rows:
                ours[(r.test_class, r.tp, r.assertion)].append((bug, r))
    P, O = set(pkg_by_key), set(ours)
    O_in = {k for k in O if k[0] in pkg_classes}
    both = P & O
    stats = collections.Counter()
    mism = []
    for k in sorted(both):
        prow = pkg_by_key[k][0]
        cand = [r for _, r in ours[k]]
        stats["matched_keys"] += 1
        stats["mut_name_equal"] += any(F.ws(r.mut).split("(")[0] == F.ws(prow["mut"]).split("(")[0] for r in cand)
        stats["mut_equal"] += any(r.mut == prow["mut"] for r in cand)
        stats["mut_equal_ws"] += any(F.ws(r.mut) == F.ws(prow["mut"]) for r in cand)
        pdoc = prow["docstring"] if prow["docstring"].strip().lower() not in ("", "nan") else ""
        stats["docstring_equal"] += any(r.docstring == pdoc for r in cand)
        stats["docstring_equal_ws"] += any(F.ws(r.docstring) == F.ws(pdoc) for r in cand)
        pc = {F.cut_from_type(d["cut"]) for d in pkg_by_key[k]}
        stats["cut_from_type_equal"] += any(F.cut_from_type(r.cut) in pc for r in cand)
        stats["cut_equal"] += any(r.cut in {d["cut"] for d in pkg_by_key[k]} for r in cand)
        stats["cut_equal_ws"] += any(F.ws(r.cut) in {F.ws(d["cut"]) for d in pkg_by_key[k]} for r in cand)
        stats["all_fields_equal_ws"] += any(
            F.ws(r.mut) == F.ws(prow["mut"]) and F.ws(r.docstring) == F.ws(pdoc)
            and F.cut_from_type(r.cut) in pc for r in cand)
        if not any(F.ws(r.mut) == F.ws(prow["mut"]) for r in cand) and len(mism) < 40:
            mism.append(dict(test_class=k[0], assertion=k[2], pkg_mut=F.ws(prow["mut"])[:120],
                             our_mut=F.ws(cand[0].mut)[:120]))
    res = dict(
        package_rows=len(pkg), package_keys=len(P), package_test_classes=len(pkg_classes),
        our_rows=sum(len(v) for v in ours.values()), our_keys=len(O), our_keys_in_package_test_classes=len(O_in),
        recall_keys=round(len(both) / len(P), 4), precision_keys=round(len(both) / max(1, len(O_in)), 4),
        # with the probe's extra quality filter Q1 (bracket-balanced prefix) applied to our records
        recall_keys_q1=round(len({k for k in both if balanced(k[1])}) / len(P), 4),
        precision_keys_q1=round(len({k for k in both if balanced(k[1])}) / max(1, len({k for k in O_in if balanced(k[1])})), 4),
        field_agreement_on_matched={k: dict(n=v, share=round(v / max(1, len(both)), 4)) for k, v in sorted(stats.items())},
        dirs_with_test_and_cut=len(per_dir),
    )
    (out / "fidelity.json").write_text(json.dumps(res, indent=1) + "\n")
    with open(out / "mut_mismatches.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["test_class", "assertion", "pkg_mut", "our_mut"], delimiter="\t")
        w.writeheader()
        w.writerows(mism)
    missed = sorted(P - O)
    with open(out / "missed_keys.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["test_class", "tp_first_line", "tp_last_line", "assertion"])
        for k in missed[:300]:
            lines = k[1].split("\n")
            w.writerow([k[0], lines[0].strip(), lines[-3].strip() if len(lines) > 2 else "", k[2]])
    extra = sorted(O_in - P)
    with open(out / "extra_keys.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["test_class", "tp_first_line", "tp_last_line", "assertion"])
        for k in extra[:300]:
            lines = k[1].split("\n")
            w.writerow([k[0], lines[0].strip(), lines[-3].strip() if len(lines) > 2 else "", k[2]])
    print(json.dumps(res, indent=1))
    return 0


# ----------------------------------------------------------------------------- repositories (clone = network step)
# Cutoff: Claude Fable 5.2 / Opus 5.5 / Sonnet 5.5 / Haiku 5.5 reliable knowledge + training data cutoff "Jun 2026"
# (month only; replication/contamination_split.md §2, checked 2026-11-13). Fresh = dated on/after the first day of the
# following month, by author AND committer date.
CUTOFF_MONTH = "2026-06"
FRESH_FROM = "2026-07-01"
SHALLOW_SINCE = "2026-05-01"   # enough history for the last pre-cutoff snapshot (freshness checks)
PERMISSIVE = ("Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause")
# Candidate repositories (A-level choice): public, actively maintained Java libraries with JUnit tests named
# <Class>Test next to src/main/java/<Class>.java, unit-level classes (no services / databases), GitHub licence field
# in PERMISSIVE. Includes projects the package already uses (jsoup: GitBug-Java; commons-*: layer A) so the fresh
# stratum can be read against the same projects' pre-cutoff items, and others that are not in the package.
REPOS = (
    "jhy/jsoup", "apache/commons-lang", "apache/commons-text", "apache/commons-collections", "apache/commons-io",
    "apache/commons-csv", "apache/commons-compress", "apache/commons-codec", "apache/commons-validator",
    "apache/commons-cli", "apache/commons-configuration", "apache/commons-beanutils", "apache/commons-jexl",
    "apache/commons-net", "google/gson", "FasterXML/jackson-core", "semver4j/semver4j", "assertj/assertj",
    "networknt/json-schema-validator", "JodaOrg/joda-time",
)
LICENCE_TEXT = (("Apache-2.0", r"Apache License\s*,?\s*Version 2\.0"), ("MIT", r"Permission is hereby granted, free of charge"),
                ("BSD", r"Redistribution and use in source and binary forms"))


def git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {repo}: {r.stderr.strip()[:300]}")
    return r.stdout


def repo_dir(clones: Path, slug: str) -> Path:
    return clones / (slug.replace("/", "__") + ".git")


def licence_from_text(text: str) -> str:
    for spdx, pat in LICENCE_TEXT:
        if re.search(pat, text):
            return spdx
    return "unknown"


def clone(a) -> int:
    """Network step: GitHub repository metadata (unauthenticated API, one request per repo) + bare shallow clones.
    Writes repos.tsv (licence from the API and from the LICENSE text at HEAD, HEAD sha/date, clone size)."""
    import urllib.request  # noqa: PLC0415
    clones = Path(a.clones).expanduser()
    clones.mkdir(parents=True, exist_ok=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    fetched_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    for slug in (a.only.split(",") if a.only else REPOS):
        url = f"https://api.github.com/repos/{slug}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"}),
                                        timeout=30) as resp:
                meta = json.loads(resp.read().decode())
        except Exception as e:  # noqa: BLE001
            rows.append(dict(slug=slug, status=f"api error: {e}"[:200]))
            continue
        spdx = (meta.get("license") or {}).get("spdx_id") or "none"
        row = dict(slug=slug, api_url=url, fetched_at=fetched_at, spdx_api=spdx, private=meta.get("private"),
                   fork=meta.get("fork"), archived=meta.get("archived"), default_branch=meta.get("default_branch"),
                   created_at=meta.get("created_at"), pushed_at=meta.get("pushed_at"))
        if spdx not in PERMISSIVE or meta.get("private") or meta.get("fork") or meta.get("archived"):
            row["status"] = "excluded: licence / private / fork / archived"
            rows.append(row)
            continue
        d = repo_dir(clones, slug)
        if not d.exists():
            r = subprocess.run(["git", "clone", "--bare", "--single-branch", "--no-tags", "--filter=blob:limit=2m",
                                f"--shallow-since={SHALLOW_SINCE}", "--branch", meta["default_branch"],
                                f"https://github.com/{slug}.git", str(d)], capture_output=True, text=True)
            if r.returncode != 0:
                row["status"] = f"clone failed: {r.stderr.strip()[-200:]}"
                rows.append(row)
                continue
        head = git(d, "rev-parse", "HEAD").strip()
        lic_files = [f for f in git(d, "ls-tree", "--name-only", "HEAD").split() if re.match(r"(?i)licen[sc]e", f)]
        lic_text = git(d, "show", f"HEAD:{lic_files[0]}") if lic_files else ""
        size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
        row.update(head=head, head_date=git(d, "log", "-1", "--format=%cI", "HEAD").strip(),
                   licence_file=lic_files[0] if lic_files else "", spdx_text=licence_from_text(lic_text),
                   clone_bytes=size, clone_dir=d.name,
                   status="ok" if licence_from_text(lic_text) in (spdx, "BSD" if spdx.startswith("BSD") else spdx)
                   else "excluded: LICENSE text does not match the API licence")
        rows.append(row)
        print(slug, row["status"], size, flush=True)
    fields = ["slug", "status", "spdx_api", "spdx_text", "licence_file", "default_branch", "head", "head_date",
              "created_at", "pushed_at", "private", "fork", "archived", "clone_dir", "clone_bytes", "api_url",
              "fetched_at"]
    with open(out / "repos.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return 0


# ----------------------------------------------------------------------------- mining (git only, offline)
FIX_RE = re.compile(r"(?i)\b(fix(e[sd])?|bug|issue|regression|incorrect|wrong|broken|npe|nullpointer|"
                    r"exception|error|crash|fail(s|ed|ure)?)\b|#\d+|\b[A-Z][A-Z0-9]+-\d+\b")


def read_repos(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return [r for r in csv.DictReader(f, delimiter="\t") if r["status"] == "ok"]


def mine(a) -> int:
    """Candidate commits: non-merge, author and committer date >= FRESH_FROM, touching src/main/java/**/X.java (M)
    and src/test/java/**/XTest.java (A or M) for the same simple name X. Fix-keyword match is recorded and required
    (GitBug-Java takes bug-fix commits; we cannot run tests, see docs/fresh_probe.md)."""
    clones = Path(a.clones).expanduser()
    out = []
    for r in read_repos(Path(a.repos)):
        d = clones / r["clone_dir"]
        log = git(d, "log", "--no-merges", f"--since={FRESH_FROM}", "--format=%H%x1f%P%x1f%aI%x1f%cI%x1f%s%x1f%b%x1e")
        for rec in log.split("\x1e"):
            parts = rec.strip("\n").split("\x1f")
            if len(parts) < 6:
                continue
            sha, parents, adate, cdate, subj, body = parts[:6]
            if adate[:10] < FRESH_FROM or cdate[:10] < FRESH_FROM or len(parents.split()) != 1:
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
                                fix_keyword=bool(FIX_RE.search(subj + "\n" + body)), subject=subj[:160]))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    fields = ["repo", "clone_dir", "spdx", "commit", "parent", "author_date", "commit_date", "cut_class", "main_path",
              "test_path", "test_status", "fix_keyword", "subject"]
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter="\t")
        w.writeheader()
        w.writerows(out)
    by = collections.Counter((c["repo"], c["fix_keyword"]) for c in out)
    print(json.dumps({f"{k[0]} fix={k[1]}": v for k, v in sorted(by.items())}, indent=1))
    print("candidates", len(out), "with fix keyword", sum(c["fix_keyword"] for c in out))
    return 0


# ----------------------------------------------------------------------------- build + freeze (git only, offline)
SEED = "fresh-probe-2026-11-14"
MAX_PAIRS = 50                 # <= 100 items = 50 CC+CA / WC+CA pairs
CAP_PER_REPO, CAP_PER_COMMIT, CAP_PER_TEST = 8, 3, 1
CUT_MAX_CHARS = 46440          # longest `cut` of the package's GitBug-Java rows (inputs_gitbug_java.csv)
EXCLUDE_SUBJECT = re.compile(r"(?i)\b(backport|cherry[- ]?pick|revert|merge|refactor|optimi[sz]e|performance|perf|"
                             r"javadoc|typo|clean ?up|checkstyle|sonar|format(ting)?|rename|deprecat\w*)\b")


def show(d: Path, rev: str, path: str) -> str | None:
    r = subprocess.run(["git", "-C", str(d), "show", f"{rev}:{path}"], capture_output=True)
    return r.stdout.decode("utf-8", errors="replace") if r.returncode == 0 else None


def code_ws(text: str) -> str:
    return F.code_only(text)


def header_sig(mem: F.Member) -> str:
    h = mem.header
    p = h.find(mem.name + "(") if mem.name + "(" in h else h.find(mem.name)
    return " ".join(h[p:].split())


def cutoff_rev(d: Path) -> str | None:
    rev = git(d, "rev-list", "-1", f"--before={FRESH_FROM}T00:00:00Z", "HEAD", check=False).strip()
    return rev or None


def build_pairs(d: Path, c: dict, cut_off: str | None) -> tuple[list[dict], collections.Counter]:
    """All eligible CC+CA / WC+CA pairs of one candidate (commit, class), with the reason counts of the rest."""
    why: collections.Counter = collections.Counter()
    post_cut = show(d, c["commit"], c["main_path"])
    pre_cut = show(d, c["parent"], c["main_path"])
    post_test = show(d, c["commit"], c["test_path"])
    pre_test = show(d, c["parent"], c["test_path"]) or ""
    if post_cut is None or pre_cut is None or post_test is None:
        why["source missing (shallow boundary)"] += 1
        return [], why
    test_class = c["cut_class"] + "Test"
    rows = F.extract_rows(post_cut, post_test, c["cut_class"], test_class)
    if not rows:
        why["no package-style rows"] += 1
        return [], why
    cut_norm = rows[0].cut
    pre_norm = F.normalise_cut(pre_cut)
    pre_members = F.members(pre_norm, c["cut_class"])
    post_members = F.members(cut_norm, c["cut_class"])
    changed = sum(1 for pm in post_members if not any(
        header_sig(q) == header_sig(pm) and code_ws(pre_norm[q.decl_start:q.end + 1]) == code_ws(cut_norm[pm.decl_start:pm.end + 1])
        for q in pre_members))
    pre_test_lines = {ln.strip() for ln in pre_test.replace("\r\n", "\n").split("\n")}
    co_keys: set = set()
    co_cut = ""
    if cut_off:
        co_test = show(d, cut_off, c["test_path"])
        co_cut_src = show(d, cut_off, c["main_path"])
        if co_test and co_cut_src:
            co_keys = {(r.tp, r.assertion) for r in F.extract_rows(co_cut_src, co_test, c["cut_class"], test_class)}
        co_cut = F.ws(F.normalise_cut(co_cut_src)) if co_cut_src else ""
    else:
        why["no pre-cutoff snapshot in clone"] += 1
        return [], why
    out = []
    for r in rows:
        if not (r.docstring and r.mut and r.cut):
            why["no docstring (package filter)"] += 1
            continue
        if not balanced(r.tp):
            why["prefix not bracket-balanced (Q1)"] += 1
            continue
        if len(r.cut) > CUT_MAX_CHARS:
            why["cut longer than package GitBug max"] += 1
            continue
        post_m = [m for m in post_members if r.mut == cut_norm[m.decl_start:m.end + 1]]
        if not post_m:
            why["mut not located"] += 1
            continue
        sig = header_sig(post_m[0])
        pre_m = [m for m in pre_members if header_sig(m) == sig]
        if not pre_m:
            why["mut absent before the commit (new or signature changed)"] += 1
            continue
        pre_mut = pre_norm[pre_m[0].decl_start:pre_m[0].end + 1]
        if code_ws(pre_mut) == code_ws(r.mut):
            why["mut code unchanged by the commit"] += 1
            continue
        if r.assertion.strip() in pre_test_lines:
            why["assertion line not new in the commit"] += 1
            continue
        if (r.tp, r.assertion) in co_keys:
            why["test record already in the pre-cutoff snapshot"] += 1
            continue
        if co_cut and F.ws(r.mut) in co_cut:
            why["post-fix mut already in the pre-cutoff snapshot"] += 1
            continue
        if r.cut.count(r.mut) != 1:
            why["mut text not unique in cut"] += 1
            continue
        wc_cut = r.cut.replace(r.mut, pre_mut, 1)
        rank = hashlib.sha256(f"{SEED}|{c['repo']}|{c['commit']}|{test_class}|{r.tp}|{r.assertion}".encode()).hexdigest()
        out.append(dict(rank=rank, cand=c, row=r, pre_mut=pre_mut, wc_cut=wc_cut, changed_methods=changed,
                        cutoff_rev=cut_off))
        why["eligible"] += 1
    return out, why


def select(pairs: list[dict], max_pairs: int) -> list[dict]:
    """Round-robin over repositories (name order), each repository's pairs in seeded rank order, with caps per
    repository, commit and test method."""
    by_repo: dict[str, list[dict]] = collections.defaultdict(list)
    for p in sorted(pairs, key=lambda p: p["rank"]):
        by_repo[p["cand"]["repo"]].append(p)
    used_c: collections.Counter = collections.Counter()
    used_t: collections.Counter = collections.Counter()
    used_r: collections.Counter = collections.Counter()
    seen_keys: set = set()
    chosen: list[dict] = []
    ptr = {k: 0 for k in by_repo}
    progress = True
    while len(chosen) < max_pairs and progress:
        progress = False
        for repo in sorted(by_repo):
            if len(chosen) >= max_pairs or used_r[repo] >= CAP_PER_REPO:
                continue
            lst = by_repo[repo]
            while ptr[repo] < len(lst):
                p = lst[ptr[repo]]
                ptr[repo] += 1
                c, r = p["cand"], p["row"]
                tkey = (repo, c["test_path"], r.test_method)
                key = (r.package_name, r.test_class, r.tp, r.assertion)
                if used_c[c["commit"]] >= CAP_PER_COMMIT or used_t[tkey] >= CAP_PER_TEST or key in seen_keys:
                    continue
                chosen.append(p)
                used_c[c["commit"]] += 1
                used_t[tkey] += 1
                used_r[repo] += 1
                seen_keys.add(key)
                progress = True
                break
    return chosen


def item_dicts(chosen: list[dict], dataset: str = "fresh-probe-v1", stratum: str = "post-cutoff (fresh)",
               prefix: str = "fresh", pair_ids: list[str] | None = None) -> list[dict]:
    """Items of the chosen pairs. Defaults = the frozen v1 build; FRESH-REV passes its own dataset / stratum / prefix
    (control: "control") and candidate pair ids (item id then ends with the pair id instead of the ordinal)."""
    items = []
    for n, p in enumerate(chosen):
        c, r = p["cand"], p["row"]
        repo = f"{prefix}-" + c["repo"].replace("/", "-")
        pid = pair_ids[n] if pair_ids else f"fresh-{n:03d}"
        prov = dict(dataset=dataset, stratum=stratum, pair_id=pid,
                    gh_repo=c["repo"], licence=c["spdx"], commit=c["commit"], parent=c["parent"],
                    author_date=c["author_date"], commit_date=c["commit_date"], cutoff_snapshot=p["cutoff_rev"],
                    main_path=c["main_path"], test_path=c["test_path"], test_method=r.test_method,
                    mut_name=r.mut_name, commit_subject=c["subject"], fix_keyword=c["fix_keyword"] == "True",
                    methods_changed_in_class=p["changed_methods"], rank=p["rank"],
                    execution_verified=False)
        common = dict(docstring=r.docstring, tp=r.tp, assertion=r.assertion, package_name=r.package_name,
                      test_class=r.test_class)
        for scen, cut, mut, case in (("CC+CA", r.cut, r.mut, None), ("WC+CA", p["wc_cut"], p["pre_mut"], "2")):
            items.append(dict(id=f"{repo}|{scen}|{pid if pair_ids else n}", repo=repo, scenario=scen, label="correct",
                              ordinal=n,
                              index=str(n), experiment_case=case, cut=cut, mut=mut, **common,
                              source_file=f"{c['repo']}@{c['commit'][:12]}:{c['main_path']}",
                              **{"fresh_" + k: v for k, v in prov.items()}))
    return items


def ids_sha(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(ids).encode()).hexdigest()


def build(a) -> int:
    clones = Path(a.clones).expanduser()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(a.candidates, newline="") as f:
        cands = list(csv.DictReader(f, delimiter="\t"))
    pairs: list[dict] = []
    why_all: collections.Counter = collections.Counter()
    skipped_subject = 0
    cut_offs: dict[str, str | None] = {}
    for c in cands:
        if EXCLUDE_SUBJECT.search(c["subject"]):
            skipped_subject += 1
            continue
        d = clones / c["clone_dir"]
        if c["clone_dir"] not in cut_offs:
            cut_offs[c["clone_dir"]] = cutoff_rev(d)
        ps, why = build_pairs(d, c, cut_offs[c["clone_dir"]])
        pairs += ps
        why_all.update(why)
    chosen = select(pairs, a.max_pairs)
    items = item_dicts(chosen)
    ipath = out / "fresh_probe_items.jsonl"
    with open(ipath, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    elig_by_repo = collections.Counter(p["cand"]["repo"] for p in pairs)
    meta = dict(
        dataset="fresh-probe-v1", built_from=dict(candidates=a.candidates, repos=a.repos, seed=SEED,
                                                  cutoff_month=CUTOFF_MONTH, fresh_from=FRESH_FROM),
        candidates=len(cands), candidates_subject_excluded=skipped_subject, record_outcomes=dict(why_all),
        eligible_pairs=len(pairs), eligible_pairs_by_repo=dict(sorted(elig_by_repo.items())),
        caps=dict(max_pairs=a.max_pairs, per_repo=CAP_PER_REPO, per_commit=CAP_PER_COMMIT, per_test=CAP_PER_TEST,
                  cut_max_chars=CUT_MAX_CHARS),
        selected_pairs=len(chosen), items=len(items),
        selected_by_repo=dict(sorted(collections.Counter(p["cand"]["repo"] for p in chosen).items())),
        commits=len({p["cand"]["commit"] for p in chosen}),
        ids_sha256=ids_sha([it["id"] for it in items]),
        file=ipath.name, file_sha256=hashlib.sha256(ipath.read_bytes()).hexdigest(),
        item_sha256={it["id"]: F.sha(*(it[k] for k in ("cut", "docstring", "mut", "tp", "assertion", "package_name",
                                                         "test_class")))[:16] for it in items},
    )
    (out / "fresh_probe_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    with open(out / "eligible_pairs.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["rank", "repo", "commit", "author_date", "test_class", "test_method", "mut_name", "assertion",
                    "selected"])
        sel = {id(p) for p in chosen}
        for p in sorted(pairs, key=lambda p: (p["cand"]["repo"], p["rank"])):
            w.writerow([p["rank"][:16], p["cand"]["repo"], p["cand"]["commit"][:12], p["cand"]["author_date"],
                        p["row"].test_class, p["row"].test_method, p["row"].mut_name, p["row"].assertion[:160],
                        id(p) in sel])
    print(json.dumps({k: v for k, v in meta.items() if k != "item_sha256"}, indent=1))
    return 0


def verify(a) -> int:
    """Re-check the frozen file against its meta: hashes, pairing, labels, dates, licences (exit 1 on any failure)."""
    out = Path(a.out)
    meta = json.loads((out / "fresh_probe_meta.json").read_text())
    ipath = out / meta["file"]
    items = [json.loads(x) for x in ipath.read_text(encoding="utf-8").splitlines() if x.strip()]
    errs = []
    if hashlib.sha256(ipath.read_bytes()).hexdigest() != meta["file_sha256"]:
        errs.append("file sha256 differs from meta")
    if ids_sha([it["id"] for it in items]) != meta["ids_sha256"]:
        errs.append("ids sha256 differs from meta")
    if len(items) > 100 or len(items) != meta["items"]:
        errs.append(f"item count {len(items)}")
    for it in items:
        h = F.sha(*(it[k] for k in ("cut", "docstring", "mut", "tp", "assertion", "package_name", "test_class")))[:16]
        if meta["item_sha256"].get(it["id"]) != h:
            errs.append(f"content hash {it['id']}")
        if it["label"] != "correct" or it["scenario"] not in ("CC+CA", "WC+CA"):
            errs.append(f"label/scenario {it['id']}")
        if it["fresh_author_date"][:10] < FRESH_FROM or it["fresh_commit_date"][:10] < FRESH_FROM:
            errs.append(f"date {it['id']}")
        if it["fresh_licence"] not in PERMISSIVE:
            errs.append(f"licence {it['id']}")
        if not all(it[k].strip() for k in ("cut", "docstring", "mut", "tp", "assertion")):
            errs.append(f"empty field {it['id']}")
    by_pair = collections.defaultdict(list)
    for it in items:
        by_pair[it["fresh_pair_id"]].append(it)
    for pid, its in by_pair.items():
        sc = sorted(i["scenario"] for i in its)
        if sc != ["CC+CA", "WC+CA"]:
            errs.append(f"pair {pid} roles {sc}")
            continue
        cc, wc = sorted(its, key=lambda i: i["scenario"])
        if any(cc[k] != wc[k] for k in ("tp", "assertion", "package_name", "test_class", "docstring")):
            errs.append(f"pair {pid} key fields differ")
        if F.ws(cc["mut"]) == F.ws(wc["mut"]):
            errs.append(f"pair {pid} mut identical")
        if wc["cut"] != cc["cut"].replace(cc["mut"], wc["mut"], 1):
            errs.append(f"pair {pid} WC cut is not the CC cut with the MUT swapped")
    res = dict(ok=not errs, items=len(items), pairs=len(by_pair), errors=errs[:50])
    print(json.dumps(res, indent=1))
    return 0 if not errs else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("fidelity")
    p.add_argument("root")
    p.add_argument("--out", required=True)
    p = sp.add_parser("clone")
    p.add_argument("clones")
    p.add_argument("--out", required=True)
    p.add_argument("--only", default="")
    p = sp.add_parser("mine")
    p.add_argument("clones")
    p.add_argument("--repos", required=True)
    p.add_argument("--out", required=True)
    p = sp.add_parser("build")
    p.add_argument("clones")
    p.add_argument("--candidates", required=True)
    p.add_argument("--repos", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--max-pairs", type=int, default=MAX_PAIRS)
    p = sp.add_parser("verify")
    p.add_argument("--out", required=True)
    a = ap.parse_args()
    return {"fidelity": fidelity, "clone": clone, "mine": mine, "build": build, "verify": verify}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
