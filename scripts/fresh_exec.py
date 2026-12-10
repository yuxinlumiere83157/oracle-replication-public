"""FRESH-PROBE-EXEC: execution check of the fresh probe's 50 pairs (model-free; rules: docs/fresh_exec_rules.md).

Run with `python -I`. The bare clones in ~/data/oracle-replication/fresh_probe/git are untrusted data: on the host they
are only read with git object commands (ls-tree / cat-file / show / rev-parse, lazy fetch disabled); every build and
test run happens inside an `oracle-fresh-*` container (--network none, read-only root, no capabilities, non-root).

  export    write each fix commit's pom.xml + src/main + src/test to <exec>/src/<repo>@<commit12>/ (git objects only)
  resolve   NETWORK STEP: per distinct pom, resolve the test class path from a sanitised pom in a container that
            mounts no repository code (Maven Central, strict checksums) + junit-platform-launcher
  run       build + run the four variants (CC/WC x REC/ORIG) of every pair in network-less containers -> one run
  freeze    apply K1-K5 to two runs and write fresh-probe-v2 (items, meta, diff to v1)
  summary   print the per-run outcome table

No model calls. Outputs that matter go to runs/<date>/fresh_exec/ and runs/<date>/fresh_probe_v2/ (the raw job
directories stay in <exec>/runs/).
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from oracle_cls import fresh as F  # noqa: E402
from oracle_cls import fresh_exec as X  # noqa: E402

import fresh_probe as FP  # noqa: E402

IMAGE = "maven@sha256:99e61abcff91a9b1333463bd8451fb18495d6eba9250ac66a338b518f8278320"
IMAGE_TAG = "maven:3.9-eclipse-temurin-21"
DEP_PLUGIN = "org.apache.maven.plugins:maven-dependency-plugin:3.8.1"
DATA = Path.home() / "data" / "oracle-replication" / "fresh_probe"
CLONES = DATA / "git"
EXEC = DATA / "exec"
V1 = ROOT / "runs" / "2026-11-14" / "fresh_probe"
OUT = ROOT / "runs" / "2026-11-14" / "fresh_exec"
V2 = ROOT / "runs" / "2026-11-14" / "fresh_probe_v2"
RULES = "docs/fresh_exec_rules.md"
JVM_BASE = ["-Duser.language=en", "-Duser.country=US", "-Duser.timezone=UTC", "-Djava.io.tmpdir=/tmp"]
VARIANTS = ("cc_rec", "wc_rec", "cc_orig", "wc_orig")
GIT_ENV = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
UIDGID = f"{os.getuid()}:{os.getgid()}"
HARDEN = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", UIDGID, "-e", "HOME=/tmp",
          "--read-only", "--entrypoint", "bash"]


def git(d: Path, *args: str, inp: bytes | None = None) -> bytes:
    r = subprocess.run(["git", "-C", str(d), *args], input=inp, capture_output=True, env=GIT_ENV)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {r.stderr.decode(errors='replace')[:300]}")
    return r.stdout


def show(d: Path, rev: str, path: str) -> str | None:
    """File text at a revision; None if absent. Strict UTF-8 (a non-UTF-8 source fails the construction check)."""
    r = subprocess.run(["git", "-C", str(d), "show", f"{rev}:{path}"], capture_output=True, env=GIT_ENV)
    if r.returncode != 0:
        return None
    try:
        return r.stdout.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError(f"{path} at {rev[:12]} is not UTF-8") from e


def clone_dir(repo: str) -> Path:
    return CLONES / (repo.replace("/", "__") + ".git")


def src_dir(repo: str, commit: str) -> Path:
    return EXEC / "src" / f"{repo.replace('/', '__')}@{commit[:12]}"


ITEMS = {"path": V1 / "fresh_probe_items.jsonl"}   # FRESH-REV: --items selects another candidate file


def load_pairs() -> list[dict]:
    items = [json.loads(x) for path in str(ITEMS["path"]).split(",")
             for x in Path(path).read_text(encoding="utf-8").splitlines() if x]
    by: dict[str, dict] = collections.OrderedDict()
    for it in items:
        by.setdefault(it["fresh_pair_id"], {})["cc" if it["scenario"] == "CC+CA" else "wc"] = it
    return [dict(pair_id=k, **v) for k, v in by.items()]


# ----------------------------------------------------------------------------- export (git objects only)
def export_tree(repo: str, commit: str) -> dict:
    d, out = clone_dir(repo), src_dir(repo, commit)
    man = out / ".export_manifest.json"
    if man.exists():
        return json.loads(man.read_text())
    listing = git(d, "ls-tree", "-r", "-z", "--full-tree", commit, "--", "pom.xml", "src/main", "src/test")
    entries = []
    for rec in listing.decode("utf-8", errors="surrogateescape").split("\0"):
        if not rec:
            continue
        meta, path = rec.split("\t", 1)
        mode, typ, oid = meta.split()
        entries.append((mode, typ, oid, path))
    blobs = [e for e in entries if e[1] == "blob" and e[0] in ("100644", "100755")]
    skipped = [e[3] for e in entries if not (e[1] == "blob" and e[0] in ("100644", "100755"))]
    raw = git(d, "cat-file", "--batch", inp=("\n".join(e[2] for e in blobs) + "\n").encode())
    pos, missing, written = 0, [], 0
    for mode, typ, oid, path in blobs:
        nl = raw.index(b"\n", pos)
        head = raw[pos:nl].decode()
        pos = nl + 1
        if head.endswith(" missing"):
            missing.append(path)
            continue
        size = int(head.split()[2])
        data = raw[pos:pos + size]
        pos += size + 1
        parts = Path(path).parts
        if Path(path).is_absolute() or ".." in parts or ".git" in parts:
            skipped.append(path)
            continue
        f = out / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        written += 1
    pom_oid = git(d, "rev-parse", f"{commit}:pom.xml").decode().strip()
    res = dict(repo=repo, commit=commit, files=written, missing=missing, skipped=skipped, pom_oid=pom_oid,
               exported_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    man.write_text(json.dumps(res, indent=1) + "\n")
    return res


def cmd_export(a) -> int:
    seen, rows = set(), []
    for p in load_pairs():
        key = (p["cc"]["fresh_gh_repo"], p["cc"]["fresh_commit"])
        if key in seen:
            continue
        seen.add(key)
        rows.append(export_tree(*key))
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "sources.tsv", "w") as f:
        f.write("repo\tcommit\tfiles\tmissing_blobs\tskipped\tpom_oid\n")
        for r in rows:
            f.write(f"{r['repo']}\t{r['commit']}\t{r['files']}\t{len(r['missing'])}\t{len(r['skipped'])}\t{r['pom_oid']}\n")
    print(json.dumps(dict(commits=len(rows), files=sum(r["files"] for r in rows),
                          missing=sum(len(r["missing"]) for r in rows)), indent=1))
    return 0


# ----------------------------------------------------------------------------- resolve (network step, no repo code)
def pom_dir(pom_oid: str) -> Path:
    return EXEC / "poms" / pom_oid[:12]


def docker(args: list[str], timeout: int, name: str) -> int:
    try:
        return subprocess.run(["docker", "run", "--rm", "--name", name, *args], timeout=timeout,
                              capture_output=True).returncode
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True)
        return 124


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else -1 for x in re.split(r"[.\-]", v))


def parent_poms(pom_text: str, m2: Path) -> list[tuple[str, str]]:
    """The parent chain as downloaded into the local cache (for inherited encoding / argLine properties). A version
    range resolves to the highest cached version inside it."""
    out, text = [], pom_text
    for _ in range(4):
        m = re.search(r"<parent>(.*?)</parent>", text, re.S)
        if not m:
            break
        g, a, v = (re.search(rf"<{t}>([^<]+)</{t}>", m.group(1)) for t in ("groupId", "artifactId", "version"))
        if not (g and a and v):
            break
        g, a, v = g.group(1).strip(), a.group(1).strip(), v.group(1).strip()
        base = m2 / "repository" / Path(*g.split(".")) / a
        if v.startswith("["):
            lo, hi = v.strip("[)").split(",")
            cands = [d.name for d in base.glob("*") if d.is_dir() and (d / f"{a}-{d.name}.pom").exists()
                     and _vkey(lo) <= _vkey(d.name) < _vkey(hi)]
            if not cands:
                break
            v = max(cands, key=_vkey)
        p = base / v / f"{a}-{v}.pom"
        if not p.exists():
            break
        text = p.read_text(encoding="utf-8", errors="replace")
        out.append((f"{g}:{a}:{v}", text))
    return out


def resolve_one(repo: str, commit: str, pom_oid: str) -> dict:
    pd = pom_dir(pom_oid)
    pd.mkdir(parents=True, exist_ok=True)
    full = pd / "cp_full.txt"
    if full.exists():
        return json.loads((pd / "resolve.json").read_text())
    pom_text = (src_dir(repo, commit) / "pom.xml").read_text(encoding="utf-8", errors="replace")
    clean, info = X.sanitise_pom(pom_text)
    (pd / "pom.xml").write_text(clean, encoding="utf-8")
    m2 = EXEC / "m2"
    m2.mkdir(parents=True, exist_ok=True)
    base = [*HARDEN, "--tmpfs", "/tmp:rw,exec,size=512m", "--memory", "2g", "-v", f"{m2}:/m2", "-v", f"{pd}:/p",
            "-w", "/p", IMAGE, "-c"]
    mvn = "mvn -B -ntp -C -Dmaven.repo.local=/m2/repository"
    rc1 = docker([*base, f"{mvn} {DEP_PLUGIN}:build-classpath -DincludeScope=test -Dmdep.outputFile=/p/cp.txt "
                         f"> /p/resolve.log 2>&1"], 1800, f"oracle-fresh-resolve-{pom_oid[:12]}")
    cp = (pd / "cp.txt").read_text().strip() if (pd / "cp.txt").exists() else ""
    jars = [j for j in cp.split(":") if j]
    pv = next((re.search(r"junit-platform-commons-([^/]+)\.jar$", j).group(1) for j in jars
               if re.search(r"junit-platform-commons-[^/]+\.jar$", j)), "")
    rc2, launcher = None, ""
    if rc1 == 0 and pv:
        rc2 = docker([*base, f"{mvn} {DEP_PLUGIN}:get -Dartifact=org.junit.platform:junit-platform-launcher:{pv} "
                             f"-Dtransitive=false > /p/resolve_launcher.log 2>&1"], 900,
                     f"oracle-fresh-resolve-l-{pom_oid[:12]}")
        launcher = f"/m2/repository/org/junit/platform/junit-platform-launcher/{pv}/junit-platform-launcher-{pv}.jar"
    parents = parent_poms(clean, m2)
    chain = [pom_text] + [t for _, t in parents]
    encoding = next((X.pom_property(t, "project.build.sourceEncoding") for t in chain
                     if X.pom_property(t, "project.build.sourceEncoding")), "UTF-8")
    if encoding.startswith("${"):
        encoding = next((X.pom_property(t, encoding[2:-1]) for t in chain if X.pom_property(t, encoding[2:-1])), "UTF-8")
    jvm = next((X.jvm_args_from_pom(t) for t in chain if X.pom_property(t, "surefire.argLine")
                or X.pom_property(t, "argLine")), [])
    res = dict(repo=repo, commit=commit, pom_oid=pom_oid, rc_classpath=rc1, rc_launcher=rc2, platform_version=pv,
               jars=len(jars), parent_range=info["parent_range"], dropped=info["dropped"], encoding=encoding,
               jvm_args=jvm, group=info["group"], artifact=info["artifact"], version=info["version"],
               parents=[c for c, _ in parents])
    (pd / "resolve.json").write_text(json.dumps(res, indent=1) + "\n")
    if rc1 == 0 and rc2 == 0 and (m2 / launcher[len("/m2/"):]).exists():
        full.write_text(":".join(jars + [launcher]))
    return res


def cmd_resolve(a) -> int:
    seen, rows = {}, []
    for p in load_pairs():
        repo, commit = p["cc"]["fresh_gh_repo"], p["cc"]["fresh_commit"]
        man = json.loads((src_dir(repo, commit) / ".export_manifest.json").read_text())
        if man["pom_oid"] in seen:
            continue
        seen[man["pom_oid"]] = 1
        r = resolve_one(repo, commit, man["pom_oid"])
        rows.append(r)
        print(r["repo"], r["pom_oid"][:12], "classpath rc", r["rc_classpath"], "launcher rc", r["rc_launcher"],
              "jars", r["jars"], "platform", r["platform_version"], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "resolve.tsv", "w") as f:
        f.write("repo\tpom_oid\trc_classpath\trc_launcher\tplatform_version\tjars\tparent_range\tencoding\tjvm_args\tdropped\n")
        for r in rows:
            f.write(f"{r['repo']}\t{r['pom_oid']}\t{r['rc_classpath']}\t{r['rc_launcher']}\t{r['platform_version']}\t"
                    f"{r['jars']}\t{r['parent_range'] or ''}\t{r['encoding']}\t{' '.join(r['jvm_args'])}\t"
                    f"{';'.join(r['dropped'])}\n")
    # provenance of every resolved jar (sha256 of the file in the local cache)
    jars = sorted({j for r in rows for j in (pom_dir(r["pom_oid"]) / "cp_full.txt").read_text().split(":")
                   if (pom_dir(r["pom_oid"]) / "cp_full.txt").exists()})
    with open(OUT / "dependency_jars.tsv", "w") as f:
        f.write("jar\tsha256\n")
        for j in jars:
            p = EXEC / "m2" / j[len("/m2/"):]
            f.write(f"{j[len('/m2/repository/'):]}\t{hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else 'MISSING'}\n")
    bad = [r for r in rows if r["rc_classpath"] != 0 or r["rc_launcher"] != 0]
    return 1 if bad else 0


# ----------------------------------------------------------------------------- FRESH-REV: class path routes (no network)
# docs/fresh_exec_rules.md amendment 6: cached (resolved by FRESH-PROBE-EXEC) -> offline (mvn -o from the existing cache,
# network-less container, cache read-only as a tail repository) -> nearest (same repository, closest commit date).
ROUTES = EXEC / "routes"


def route_path(repo: str, commit: str) -> Path:
    return ROUTES / f"{repo.replace('/', '__')}@{commit[:12]}.json"


def resolve_offline_one(repo: str, commit: str, pom_oid: str) -> dict:
    """Route `cached` if FRESH-PROBE-EXEC (or an earlier offline call) resolved this pom, else try `offline`."""
    pd = pom_dir(pom_oid)
    if (pd / "cp_full.txt").exists():
        info = json.loads((pd / "resolve.json").read_text())
        return dict(route=info.get("route", "cached"), pom_oid=pom_oid, encoding=info["encoding"],
                    jvm_args=info["jvm_args"])
    pd.mkdir(parents=True, exist_ok=True)
    pom_text = (src_dir(repo, commit) / "pom.xml").read_text(encoding="utf-8", errors="replace")
    clean, info = X.sanitise_pom(pom_text)
    (pd / "pom.xml").write_text(clean, encoding="utf-8")
    m2 = EXEC / "m2"
    base = ["--network", "none", *HARDEN, "--tmpfs", "/tmp:rw,exec,size=1g", "--memory", "2g", "-v", f"{m2}:/m2:ro",
            "-v", f"{pd}:/p", "-w", "/p", IMAGE, "-c"]
    mvn = "mvn -B -ntp -o -Dmaven.repo.local=/tmp/m2head -Dmaven.repo.local.tail=/m2/repository"
    rc = docker([*base, f"{mvn} {DEP_PLUGIN}:build-classpath -DincludeScope=test -Dmdep.outputFile=/p/cp_offline.txt "
                        f"> /p/resolve_offline.log 2>&1"], 900, f"oracle-fresh-offres-{pom_oid[:12]}")
    cp = (pd / "cp_offline.txt").read_text().strip() if (pd / "cp_offline.txt").exists() else ""
    jars = [j for j in cp.split(":") if j]
    pv = next((re.search(r"junit-platform-commons-([^/]+)\.jar$", j).group(1) for j in jars
               if re.search(r"junit-platform-commons-[^/]+\.jar$", j)), "")
    launcher = f"/m2/repository/org/junit/platform/junit-platform-launcher/{pv}/junit-platform-launcher-{pv}.jar"
    in_cache = all(j.startswith("/m2/repository/") and (m2 / j[len("/m2/"):]).exists() for j in jars)
    ok = rc == 0 and bool(jars) and bool(pv) and in_cache and (m2 / launcher[len("/m2/"):]).exists()
    parents = parent_poms(clean, m2)
    chain = [pom_text] + [t for _, t in parents]
    encoding = next((X.pom_property(t, "project.build.sourceEncoding") for t in chain
                     if X.pom_property(t, "project.build.sourceEncoding")), "UTF-8")
    if encoding.startswith("${"):
        encoding = next((X.pom_property(t, encoding[2:-1]) for t in chain if X.pom_property(t, encoding[2:-1])), "UTF-8")
    jvm = next((X.jvm_args_from_pom(t) for t in chain if X.pom_property(t, "surefire.argLine")
                or X.pom_property(t, "argLine")), [])
    res = dict(repo=repo, commit=commit, pom_oid=pom_oid, route="offline" if ok else "unresolved", rc_offline=rc,
               platform_version=pv, jars=len(jars), jars_outside_cache=sum(1 for j in jars if not (
                   j.startswith("/m2/repository/") and (m2 / j[len("/m2/"):]).exists())),
               parent_range=info["parent_range"], dropped=info["dropped"], encoding=encoding, jvm_args=jvm,
               group=info["group"], artifact=info["artifact"], version=info["version"],
               parents=[c for c, _ in parents])
    if ok:
        (pd / "resolve.json").write_text(json.dumps(res, indent=1) + "\n")
        (pd / "cp_full.txt").write_text(":".join(jars + [launcher]))
    else:
        (pd / "resolve_offline.json").write_text(json.dumps(res, indent=1) + "\n")
    return dict(route=res["route"], pom_oid=pom_oid, encoding=encoding, jvm_args=jvm, detail=res)


def cmd_resolve_offline(a) -> int:
    """Routes for every (repo, commit) of the item files, plus FRESH-PROBE-EXEC's v1 commits as `cached` candidates for
    `nearest`; one call over all files so that `nearest` does not depend on an order of calls."""
    commits: dict[tuple, str] = {}
    for p in load_pairs():
        commits[(p["cc"]["fresh_gh_repo"], p["cc"]["fresh_commit"])] = p["cc"]["fresh_commit_date"]
    v1 = [json.loads(x) for x in (V1 / "fresh_probe_items.jsonl").read_text(encoding="utf-8").splitlines() if x]
    for it in v1:
        commits.setdefault((it["fresh_gh_repo"], it["fresh_commit"]), it["fresh_commit_date"])
    poms = {k: json.loads((src_dir(*k) / ".export_manifest.json").read_text())["pom_oid"] for k in commits}
    by_pom: dict[str, tuple] = {}
    for k, oid in sorted(poms.items()):
        by_pom.setdefault(oid, k)
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        res_pom = dict(zip(by_pom, ex.map(lambda oid: resolve_offline_one(*by_pom[oid], oid), by_pom)))
    ROUTES.mkdir(parents=True, exist_ok=True)
    resolved = {k: res_pom[poms[k]] for k in commits if res_pom[poms[k]]["route"] in ("cached", "offline")}
    rows = []
    for k in sorted(commits):
        r = res_pom[poms[k]]
        row = dict(repo=k[0], commit=k[1], commit_date=commits[k], own_pom=poms[k], route=r["route"])
        if r["route"] in ("cached", "offline"):
            row.update(cp_pom=poms[k], via_commit=k[1], encoding=r["encoding"], jvm_args=r["jvm_args"])
        else:
            t0 = dt.datetime.fromisoformat(commits[k]).timestamp()
            cands = [(abs(dt.datetime.fromisoformat(commits[j]).timestamp() - t0),
                      -dt.datetime.fromisoformat(commits[j]).timestamp(), j) for j in resolved if j[0] == k[0]]
            if cands:
                _, _, j = min(cands)
                rj = resolved[j]
                row.update(route="nearest", cp_pom=poms[j], via_commit=j[1], encoding=rj["encoding"],
                           jvm_args=rj["jvm_args"])
            else:
                row.update(route="none", cp_pom="", via_commit="", encoding="", jvm_args=[])
        route_path(*k).write_text(json.dumps(row, indent=1) + "\n")
        rows.append(row)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "routes.tsv", "w") as f:
        f.write("repo\tcommit\tcommit_date\troute\town_pom\tcp_pom\tvia_commit\tencoding\tjvm_args\n")
        for r in rows:
            f.write(f"{r['repo']}\t{r['commit']}\t{r['commit_date']}\t{r['route']}\t{r['own_pom'][:12]}\t"
                    f"{r['cp_pom'][:12]}\t{r['via_commit'][:12]}\t{r['encoding']}\t{' '.join(r['jvm_args'])}\n")
    with open(OUT / "routes_poms.tsv", "w") as f:
        f.write("pom_oid\trepo\tcommit\troute\trc_offline\tplatform_version\tjars\tjars_outside_cache\n")
        for oid, r in sorted(res_pom.items()):
            d = r.get("detail") or {}
            f.write(f"{oid}\t{by_pom[oid][0]}\t{by_pom[oid][1]}\t{r['route']}\t{d.get('rc_offline', '')}\t"
                    f"{d.get('platform_version', '')}\t{d.get('jars', '')}\t{d.get('jars_outside_cache', '')}\n")
    print(json.dumps(collections.Counter(r["route"] for r in rows), indent=1))
    return 0


# ----------------------------------------------------------------------------- run (network-less containers)
def prepare_pair(p: dict, job: Path) -> dict:
    """Construction checks (K1) and the job directory: overlays per attempt, job files, class path."""
    cc, wc = p["cc"], p["wc"]
    repo, commit, parent = cc["fresh_gh_repo"], cc["fresh_commit"], cc["fresh_parent"]
    cut_class = Path(cc["fresh_main_path"]).stem
    meta = dict(pair_id=p["pair_id"], repo=repo, commit=commit, test_class=cc["test_class"],
                test_method=cc["fresh_test_method"], mixed=cc["fresh_methods_changed_in_class"] > 1,
                methods_changed=cc["fresh_methods_changed_in_class"], construction_ok=False)
    d = clone_dir(repo)
    try:
        post_cut, pre_cut = show(d, commit, cc["fresh_main_path"]), show(d, parent, cc["fresh_main_path"])
        post_test = show(d, commit, cc["fresh_test_path"])
        if post_cut is None or pre_cut is None or post_test is None:
            raise ValueError("source file missing at the commit")
        if F.normalise_cut(post_cut) != cc["cut"]:
            raise ValueError("CC source does not normalise to the item's cut")
        wc_src = X.splice_wc(post_cut, pre_cut, cut_class, cc["mut"], wc["mut"])
        if F.normalise_cut(wc_src) != wc["cut"]:
            raise ValueError("WC source does not normalise to the item's WC cut")
        rec = X.splice_record(post_test, cc["test_class"], cc["fresh_test_method"], cc["tp"], cc["assertion"])
        methods = X.methods_to_run(post_test, cc["test_class"], cc["fresh_test_method"])
        if not methods:
            raise ValueError("no JUnit test method runs the record")
    except ValueError as e:
        meta["construction_error"] = str(e)
        return meta
    orig_start, orig_end = X.method_lines(post_test, cc["test_class"], cc["fresh_test_method"])
    test_pkg = F.package_of(post_test)
    top = f"{test_pkg}.{Path(cc['fresh_test_path']).stem}" if test_pkg else Path(cc["fresh_test_path"]).stem
    meta.update(construction_ok=True, methods=methods, top=top, record_method=cc["fresh_test_method"],
                rec_lines=[rec["start_line"], rec["assert_line"], rec["end_line"]], orig_lines=[orig_start, orig_end],
                helper_record=methods != [cc["fresh_test_method"]])
    man = json.loads((src_dir(repo, commit) / ".export_manifest.json").read_text())
    res = json.loads((pom_dir(man["pom_oid"]) / "resolve.json").read_text()) if (
        pom_dir(man["pom_oid"]) / "resolve.json").exists() else {}
    rp = route_path(repo, commit)
    if rp.exists():  # FRESH-REV amendment 6
        rt = json.loads(rp.read_text())
        meta["cp_route"] = rt["route"]
        if rt["route"] == "none":
            meta.update(construction_ok=False, construction_error="no class path route")
            return meta
        cp_oid = rt["cp_pom"]
        res = dict(json.loads((pom_dir(cp_oid) / "resolve.json").read_text()), encoding=rt["encoding"],
                   jvm_args=rt["jvm_args"])
    else:
        cp_oid = man["pom_oid"]
        own = X.sanitise_pom((src_dir(repo, commit) / "pom.xml").read_text(encoding="utf-8", errors="replace"))[1]
        res.update(group=own["group"], artifact=own["artifact"], version=own["version"])  # templates: own pom
    job.mkdir(parents=True, exist_ok=True)
    (job / "cp.txt").write_text((pom_dir(cp_oid) / "cp_full.txt").read_text())
    (job / "encoding").write_text(res["encoding"])
    (job / "jvmargs").write_text(" ".join(JVM_BASE + res["jvm_args"]) + "\n")
    tpath, mpath = cc["fresh_test_path"], cc["fresh_main_path"]

    def put(att: str, variant: str, rel: str, text: str) -> None:
        f = job / "overlay" / att / variant / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")

    wc2 = X.import_union(wc_src, pre_cut)
    # attempt 2 only: replacer templates -> sources (src/main/java-templates/**, and **/*.java.in under src/main/java,
    # where jackson 3 keeps PackageVersion.java.in; rules amendment 1)
    templates = {}
    for tdir, pat in (("java-templates", "*"), ("java", "*.java.in")):
        base = src_dir(repo, commit) / "src" / "main" / tdir
        if not base.is_dir():
            continue
        for t in sorted(base.rglob(pat)):
            if t.is_file() and t.name.endswith((".java", ".java.in")):
                rel = t.relative_to(base)
                pkg = ".".join(rel.parts[:-1])
                name = t.name[: -len(".in")] if t.name.endswith(".in") else t.name
                templates[str(Path("src/main/java") / rel.parent / name)] = X.render_template(
                    t.read_text(encoding="utf-8", errors="replace"), pkg, res["group"], res["artifact"],
                    res["version"])
    for att, wsrc in (("a1", wc_src), ("a2", wc2)):
        for v in VARIANTS:
            if att == "a2":
                for rel, text in templates.items():
                    put(att, v, rel, text)
            if v.startswith("wc"):
                put(att, v, mpath, wsrc)
            if v.endswith("rec"):
                put(att, v, tpath, rec["src"])
        lines = [f"{v}\t{1 if att == 'a1' else 2}\t{tpath}\t{top}\t{','.join(methods)}" for v in VARIANTS]
        (job / f"{att}.tsv").write_text("\n".join(lines) + "\n")
    # Overlay files are written back as UTF-8: every source involved decodes as strict UTF-8 (checked above), so the
    # unchanged parts keep their original bytes, and javac reads them with the project's own -encoding as a real
    # build would (some ISO-8859-1 projects hold UTF-8 test files).
    meta["templates"] = sorted(templates)
    (job / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def read_variant(job: Path, att: str, v: str) -> dict:
    o = job / "out" / att / v
    rd = lambda n: (o / n).read_text().strip() if (o / n).exists() else None  # noqa: E731
    events, summary = [], {}
    if (o / "run.jsonl").exists():
        for line in (o / "run.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("kind") == "summary":
                summary = e
            else:
                events.append(e)
    compile_rc = rd("compile.rc")
    run_rc = rd("run.rc")
    found = bool(summary.get("found")) and not summary.get("missing")
    return dict(compile_rc=None if compile_rc is None else int(compile_rc),
                run_rc=None if run_rc is None else int(run_rc), events=events, found=found,
                built=compile_rc == "0" and found, timed_out=run_rc == "137", summary_line=bool(summary))


def run_container(job: Path, meta: dict, att: str, run_id: str) -> int:
    repo, commit = meta["repo"], meta["commit"]
    args = ["--network", "none", *HARDEN, "--tmpfs", "/tmp:rw,exec,size=1200m", "--memory", "2500m", "--cpus", "3",
            "--pids-limit", "1024", "-v", f"{src_dir(repo, commit)}:/src:ro", "-v", f"{EXEC / 'm2'}:/m2:ro",
            "-v", f"{ROOT / 'scripts' / 'fresh_exec'}:/runner:ro", "-v", f"{job}:/pair", "-w", "/tmp", IMAGE,
            "/runner/run_pair.sh", att]
    return docker(args, 2400, f"oracle-fresh-{meta['pair_id']}-{run_id}-{att}")


def run_pair(p: dict, run_id: str) -> dict:
    job = EXEC / "runs" / run_id / p["pair_id"]
    meta = prepare_pair(p, job)
    res = dict(meta, attempts={}, built={}, attempt_used=None)
    if not meta["construction_ok"]:
        return res
    for att in ("a1", "a2"):
        rc = run_container(job, meta, att, run_id)
        vs = {v: read_variant(job, att, v) for v in VARIANTS}
        res["attempts"][att] = dict(container_rc=rc, **{v: {k: x for k, x in r.items() if k != "events"}
                                                         for v, r in vs.items()})
        if all(r["built"] for r in vs.values()):
            break
    for att in res["attempts"]:
        vs = {v: read_variant(job, att, v) for v in VARIANTS}
        if vs["cc_rec"]["built"] and vs["wc_rec"]["built"]:
            res["attempt_used"] = att
            break
    att = res["attempt_used"] or list(res["attempts"])[-1]
    vs = {v: read_variant(job, att, v) for v in VARIANTS}
    res["built"] = {v: vs[v]["built"] for v in VARIANTS}
    s, a, e = meta["rec_lines"]
    os_, oe = meta["orig_lines"]
    for v in VARIANTS:
        if not vs[v]["built"]:
            res[v] = None
            continue
        if v.endswith("rec"):
            res[v] = X.variant_summary(vs[v]["events"], meta["top"], meta["record_method"], s, a, e,
                                       vs[v]["timed_out"])
        else:  # ORIG: diagnostic, no assertion line; any failure counts
            sm = X.variant_summary(vs[v]["events"], meta["top"], meta["record_method"], os_, -1, oe,
                                   vs[v]["timed_out"])
            res[v] = dict(counts=sm["counts"], invocations=sm["invocations"], passes=sm["cc_pass"],
                          fails=sm["invocations"] > 0 and not sm["cc_pass"])
    res["verdict"] = X.verdict(res)
    return res


def copy_logs(run_id: str, res: dict) -> None:
    job = EXEC / "runs" / run_id / res["pair_id"]
    dst = OUT / run_id / "logs" / res["pair_id"]
    for att in res.get("attempts", {}):
        for v in VARIANTS:
            o = job / "out" / att / v
            if not o.exists():
                continue
            t = dst / att / v
            t.mkdir(parents=True, exist_ok=True)
            for n in ("compile.rc", "run.rc", "run.jsonl"):
                if (o / n).exists():
                    shutil.copyfile(o / n, t / n)
            for n in ("compile.log", "run.log"):
                if (o / n).exists():
                    lines = (o / n).read_text(encoding="utf-8", errors="replace").splitlines()
                    (t / n).write_text("\n".join(lines[:80] + (["... (truncated)"] if len(lines) > 80 else [])) + "\n")
    if (job / "meta.json").exists():
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(job / "meta.json", dst / "meta.json")


def cmd_run(a) -> int:
    pairs = load_pairs()
    if a.pairs:
        want = set(a.pairs.split(","))
        pairs = [p for p in pairs if p["pair_id"] in want]
    run_id = a.run_id
    if (EXEC / "runs" / run_id).exists() or (OUT / run_id).exists():
        raise SystemExit(f"run {run_id} exists; raw outputs are append-only, pick a new run id")
    (OUT / run_id).mkdir(parents=True)
    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "scripts", "oracle_cls"],
                                capture_output=True, text=True).stdout.strip())
    dinfo = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}} {{.OperatingSystem}} ncpu={{.NCPU}} "
                            "mem={{.MemTotal}}"], capture_output=True, text=True).stdout.strip()
    results = {}
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(run_pair, p, run_id): p["pair_id"] for p in pairs}
        for f in cf.as_completed(futs):
            r = f.result()
            results[r["pair_id"]] = r
            copy_logs(run_id, r)
            v = r.get("verdict") or {}
            print(r["pair_id"], r.get("attempt_used"), json.dumps(r.get("built")), v.get("reason",
                  r.get("construction_error")), flush=True)
    order = [p["pair_id"] for p in pairs]
    with open(OUT / run_id / "results.jsonl", "w") as f:
        for pid in order:
            f.write(json.dumps(results[pid], sort_keys=True) + "\n")
    write_table(run_id, [results[p] for p in order])
    jv = next((p for p in sorted((EXEC / "runs" / run_id).glob("*/out/a1/java_version.txt"))), None)
    (OUT / run_id / "run_info.json").write_text(json.dumps(dict(
        run_id=run_id, started=started, finished=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        harness_commit=head, harness_dirty=dirty, image=IMAGE, image_tag=IMAGE_TAG, docker=dinfo,
        java=jv.read_text().strip().splitlines() if jv else [], rules=RULES, pairs=len(order), workers=a.workers,
        container_flags="--network none --read-only --cap-drop ALL --security-opt no-new-privileges --user "
                        f"{UIDGID} --memory 2500m --cpus 3 --pids-limit 1024 --tmpfs /tmp (1200m)"), indent=1) + "\n")
    return 0


def rec_outcome(s: dict | None) -> str:
    if not s:
        return "not built"
    c = s["counts"]
    return ",".join(f"{k}={c[k]}" for k in sorted(c))


def write_table(run_id: str, rows: list[dict]) -> None:
    cols = ["pair_id", "repo", "mixed", "construction", "attempt", "cc_rec_built", "wc_rec_built", "cc_rec", "wc_rec",
            "cc_orig", "wc_orig", "verdict"]
    with open(OUT / run_id / "pairs.tsv", "w") as f:
        f.write("\t".join(cols) + "\n")
        for r in rows:
            b = r.get("built") or {}
            orig = lambda s: "not built" if not s else ("pass" if s["passes"] else "fail")  # noqa: E731
            f.write("\t".join(str(x) for x in (
                r["pair_id"], r["repo"], r["mixed"], "ok" if r["construction_ok"] else r.get("construction_error"),
                r.get("attempt_used") or "none", b.get("cc_rec", False), b.get("wc_rec", False),
                rec_outcome(r.get("cc_rec")), rec_outcome(r.get("wc_rec")), orig(r.get("cc_orig")),
                orig(r.get("wc_orig")), (r.get("verdict") or {}).get("reason", "K1 construction check failed"))) + "\n")


# ----------------------------------------------------------------------------- freeze v2
def load_run(run_id: str) -> dict:
    return {json.loads(x)["pair_id"]: json.loads(x) for x in (OUT / run_id / "results.jsonl").read_text().splitlines() if x}


def cmd_freeze(a) -> int:
    r1, r2 = load_run(a.runs[0]), (load_run(a.runs[1]) if len(a.runs) > 1 else {})
    v1_items = [json.loads(x) for x in (V1 / "fresh_probe_items.jsonl").read_text(encoding="utf-8").splitlines() if x]
    v1_meta = json.loads((V1 / "fresh_probe_meta.json").read_text())
    decisions = {pid: X.keep_decision(r1[pid], r2.get(pid)) for pid in r1}
    pairs_v1 = list(dict.fromkeys(it["fresh_pair_id"] for it in v1_items))
    missing = [p for p in pairs_v1 if p not in decisions]
    if missing:
        raise SystemExit(f"run {a.runs[0]} lacks pairs {missing}")
    V2.mkdir(parents=True, exist_ok=True)
    items = []
    for it in v1_items:
        d, r = decisions[it["fresh_pair_id"]], r1[it["fresh_pair_id"]]
        if not d["keep"]:
            continue
        new = dict(it)
        new.update(fresh_dataset="fresh-probe-v2", fresh_execution_verified=True,
                   fresh_exec_attempt=int(r["attempt_used"][1]),
                   fresh_exec_cc=rec_outcome(r["cc_rec"]), fresh_exec_wc=rec_outcome(r["wc_rec"]),
                   fresh_exec_wc_strict=bool(r["wc_rec"]["wc_assert_fails_strict"]))
        items.append(new)
    ipath = V2 / "fresh_probe_items.jsonl"
    with open(ipath, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    rules_commits = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%H", "--", RULES],
                                   capture_output=True, text=True).stdout.split()
    reasons = collections.Counter(d["reason"] for d in decisions.values())
    mixed = {pid: r1[pid]["mixed"] for pid in r1}
    meta = dict(
        dataset="fresh-probe-v2",
        built_from=dict(v1_file="runs/2026-11-14/fresh_probe/fresh_probe_items.jsonl", v1_file_sha256=v1_meta["file_sha256"],
                        v1_ids_sha256=v1_meta["ids_sha256"], rules=RULES, rules_first_commit=rules_commits[-1] if rules_commits else "",
                        rules_last_commit=rules_commits[0] if rules_commits else "",
                        runs=[f"runs/2026-11-14/fresh_exec/{x}" for x in a.runs], image=IMAGE,
                        cutoff_month=FP.CUTOFF_MONTH, fresh_from=FP.FRESH_FROM),
        keep_rule="K1 construction, K2 builds (<= 2 attempts), K3 record passes on CC, K4 record assertion fails on WC "
                  "(assert_fail or error_at_assertion), K5 same verdict in the second run",
        v1_pairs=len(pairs_v1), selected_pairs=len(items) // 2, items=len(items),
        decisions=dict(sorted(reasons.items())),
        mixed_class_pairs=dict(v1=sum(mixed.values()),
                               kept=sum(1 for p, d in decisions.items() if d["keep"] and mixed[p])),
        selected_by_repo=dict(sorted(collections.Counter(it["fresh_gh_repo"] for it in items
                                                         if it["scenario"] == "CC+CA").items())),
        commits=len({it["fresh_commit"] for it in items}),
        ids_sha256=FP.ids_sha([it["id"] for it in items]),
        file=ipath.name, file_sha256=hashlib.sha256(ipath.read_bytes()).hexdigest(),
        item_sha256={it["id"]: F.sha(*(it[k] for k in ("cut", "docstring", "mut", "tp", "assertion", "package_name",
                                                         "test_class")))[:16] for it in items},
    )
    for k in meta["item_sha256"]:
        if v1_meta["item_sha256"].get(k) != meta["item_sha256"][k]:
            raise SystemExit(f"content hash of {k} differs from v1")
    (V2 / "fresh_probe_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    with open(V2 / "v1_to_v2_diff.tsv", "w") as f:
        f.write("pair_id\trepo\tmixed\tv1\tv2\treason\trun1_cc_rec\trun1_wc_rec\tk5\n")
        for pid in pairs_v1:
            d, r = decisions[pid], r1[pid]
            f.write(f"{pid}\t{r['repo']}\t{r['mixed']}\tin\t{'kept' if d['keep'] else 'removed'}\t{d['reason']}\t"
                    f"{rec_outcome(r.get('cc_rec'))}\t{rec_outcome(r.get('wc_rec'))}\t{d.get('k5', '')}\n")
    print(json.dumps({k: v for k, v in meta.items() if k != "item_sha256"}, indent=1))
    return 0


def _group_counts(rows: list[dict], dec: dict) -> dict:
    c = collections.Counter()
    for r in rows:
        d = dec[r["pair_id"]]
        c["pairs"] += 1
        c["construction_ok"] += bool(r["construction_ok"])
        b = r.get("built") or {}
        both = bool(b.get("cc_rec") and b.get("wc_rec"))
        c["rec_built_both"] += both
        c["built_attempt2"] += r.get("attempt_used") == "a2"
        c["cc_rec_passes"] += both and r["cc_rec"]["cc_pass"]
        c["wc_rec_assertion_fails"] += both and r["cc_rec"]["cc_pass"] and r["wc_rec"]["wc_assert_fails"]
        c["wc_rec_assertion_fails_strict"] += both and r["cc_rec"]["cc_pass"] and r["wc_rec"]["wc_assert_fails_strict"]
        c["kept"] += d["keep"]
        c["cc_orig_passes"] += bool(r.get("cc_orig") and r["cc_orig"]["passes"])
        c["wc_orig_fails"] += bool(r.get("wc_orig") and r["wc_orig"]["fails"])
        c["wc_orig_passes"] += bool(r.get("wc_orig") and r["wc_orig"]["passes"])
        c["wc_orig_not_built"] += not (r.get("built") or {}).get("wc_orig")
    return dict(c)


def cmd_report(a) -> int:
    """Counts over the reported runs (first run's results, K5 against the second) -> fresh_exec/summary.{json,md}."""
    r1, r2 = load_run(a.runs[0]), (load_run(a.runs[1]) if len(a.runs) > 1 else {})
    dec = {pid: X.keep_decision(r1[pid], r2.get(pid)) for pid in r1}
    rows = list(r1.values())
    mixed = [r for r in rows if r["mixed"]]
    single = [r for r in rows if not r["mixed"]]
    wc_out = collections.Counter()
    for r in rows:
        if r.get("wc_rec"):
            wc_out.update(r["wc_rec"]["counts"])
    cross = collections.Counter()
    for r in rows:
        b = r.get("built") or {}
        if not (b.get("cc_rec") and b.get("wc_rec") and r["cc_rec"]["cc_pass"]):
            continue
        orig = "not built" if not r.get("wc_orig") else ("developer test fails on WC" if r["wc_orig"]["fails"]
                                                         else "developer test passes on WC")
        cross[(orig, "record assertion fails on WC" if r["wc_rec"]["wc_assert_fails"] else "record passes on WC")] += 1
    not_built = {r["pair_id"]: [v for v in ("cc_rec", "wc_rec") if not (r.get("built") or {}).get(v)]
                 for r in rows if not ((r.get("built") or {}).get("cc_rec") and (r.get("built") or {}).get("wc_rec"))}
    k5 = collections.Counter(d.get("k5") for d in dec.values())
    res = dict(runs=a.runs, rules=RULES, reasons=dict(sorted(collections.Counter(d["reason"] for d in dec.values()).items())),
               k5=dict(k5), all=_group_counts(rows, dec), mixed_class=_group_counts(mixed, dec),
               single_method=_group_counts(single, dec), wc_rec_invocation_outcomes=dict(wc_out),
               wc_orig_vs_rec={f"{k[0]} / {k[1]}": v for k, v in sorted(cross.items())}, rec_not_built=not_built,
               by_repo={repo: dict(pairs=sum(1 for r in rows if r["repo"] == repo),
                                   kept=sum(1 for r in rows if r["repo"] == repo and dec[r["pair_id"]]["keep"]))
                        for repo in sorted({r["repo"] for r in rows})})
    (OUT / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
    keys = ["pairs", "construction_ok", "rec_built_both", "built_attempt2", "cc_rec_passes", "wc_rec_assertion_fails",
            "wc_rec_assertion_fails_strict", "kept", "cc_orig_passes", "wc_orig_fails", "wc_orig_passes",
            "wc_orig_not_built"]
    md = [f"# FRESH-PROBE-EXEC summary (generated by `scripts/fresh_exec.py report {' '.join(a.runs)}`; do not edit)",
          "", f"Rules: `{RULES}`. Counts are cumulative: each row counts pairs that also passed the rows above it "
          "(the ORIG rows are diagnostic and stand alone).", "",
          "| count | all | mixed-class (> 1 method changed) | single-method |", "|---|---|---|---|"]
    for k in keys:
        md.append(f"| {k} | {res['all'].get(k, 0)} | {res['mixed_class'].get(k, 0)} | {res['single_method'].get(k, 0)} |")
    md += ["", "Exclusion reasons (first failing rule): " + "; ".join(f"{k}: {v}" for k, v in res["reasons"].items()),
           "", f"K5 (second run): {dict(k5)}", "", "WC-REC invocation outcomes: " + json.dumps(dict(wc_out)), "",
           "| developer test on WC (ORIG) | record on WC (REC) | pairs (CC-REC passes) |", "|---|---|---|"]
    for (o, rr), v in sorted(cross.items()):
        md.append(f"| {o} | {rr} | {v} |")
    md += ["", "| repository | pairs | kept |", "|---|---|---|"]
    for repo, v in res["by_repo"].items():
        md.append(f"| {repo} | {v['pairs']} | {v['kept']} |")
    md += ["", "Not built (REC variants that did not compile within two attempts): " +
           "; ".join(f"{p} {'/'.join(v)}" for p, v in not_built.items())]
    (OUT / "summary.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


def cmd_summary(a) -> int:
    rows = list(load_run(a.run_id).values())
    c = collections.Counter((r.get("verdict") or {}).get("reason", "K1 construction check failed") for r in rows)
    print(json.dumps(dict(c), indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("export")
    sp.add_parser("resolve")
    p = sp.add_parser("run")
    p.add_argument("--run-id", required=True)
    p.add_argument("--pairs", default="")
    p.add_argument("--workers", type=int, default=3)
    p = sp.add_parser("freeze")
    p.add_argument("runs", nargs="+")
    p = sp.add_parser("summary")
    p.add_argument("run_id")
    p = sp.add_parser("report")
    p.add_argument("runs", nargs="+")
    p = sp.add_parser("resolve-offline")
    p.add_argument("--workers", type=int, default=4)
    ap.add_argument("--items", default="", help="FRESH-REV: candidate item file(s), comma-separated (default: v1)")
    ap.add_argument("--out", default="", help="FRESH-REV: output root instead of runs/2026-11-14/fresh_exec")
    a = ap.parse_args()
    global OUT
    if a.items:
        ITEMS["path"] = a.items
    if a.out:
        OUT = Path(a.out)
    return {"export": cmd_export, "resolve": cmd_resolve, "run": cmd_run, "freeze": cmd_freeze,
            "summary": cmd_summary, "report": cmd_report, "resolve-offline": cmd_resolve_offline}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
