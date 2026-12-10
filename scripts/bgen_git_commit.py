"""B-GEN-NEXT: find the commits of a git-only repository whose sources match the package's code-under-test text.

The replication package names 7 of its 24 repositories without a version (JSON-java, http-request, joda-time,
jsoup, scribejava, spark, springside4). Each input row carries the class under test (`cut`: the class body as the
TOGA/EvoSuite dataset stored it). This script narrows the candidate commits before any build: for every commit of
<git_repo> (all refs), it checks each distinct (package, class, cut text) of the CSV against the commit's
<Class>.java (any non-test path whose `package` line equals the row's package). A cut text matches when it occurs
in the file verbatim, or after removing comments and all whitespace from both (reported separately as
"ws_only"; the dataset's cut text has its comments removed, so this is the usual case), or -- third level, added in
B-GEN-NEXT2 -- after also removing every `import ...;` and `package ...;` statement from both ("imports_ignored"):
the dataset's cut text drops the package line and the single-type imports but keeps wildcard imports that precede
the class (spark's RouteContext cut starts with `import spark.route.*;` while the file has a further
`import spark.route.Routes;` before the class). Candidate commits are those
where every class matches; they are grouped by the tree of their main-source directory (identical main sources
give identical PIT mutants), and the PIT mutant count (bgen/pit_versions.sh or run_pit.sh) then confirms a group.

Usage: python -I scripts/bgen_git_commit.py <inputs_csv> <git_repo> <out_tsv> [--main-dir DIR]
  --main-dir: directory (relative to the repo root) whose tree hash groups candidates; default: the common parent
              of the matched files' package roots in the newest candidate.
Writes <out_tsv> (one row per commit: date, sha, classes matched verbatim / whitespace-normalised / with imports
ignored / missing, main tree) and prints a summary: number of distinct classes, best match count, candidate commits, groups.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import os
import re
import subprocess
import sys

csv.field_size_limit(sys.maxsize)
WS = re.compile(r"\s+")
# `import` and `package` are keywords, so outside literals these only match the statements themselves
IMPORT = re.compile(r"\b(?:import\s+(?:static\s+)?|package\s+)[\w$]+(?:\s*\.\s*[\w$]+)*(?:\s*\.\s*\*)?\s*;")
RANK = {"no": 0, "imp": 1, "ws": 2, "verbatim": 3}


def strip_comments(text: str) -> str:
    """Java source without // and /* */ comments (string and char literals respected)."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def flat(text: str) -> str:
    """Comment-free, whitespace-free form used for the second comparison."""
    return WS.sub("", strip_comments(text))


LITERAL = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'')


def flat_noimports(text: str) -> str:
    """flat() after removing every import and package statement outside string/char literals (third level)."""
    code, out, i = strip_comments(text), [], 0
    for m in LITERAL.finditer(code):
        out += [IMPORT.sub(" ", code[i:m.start()]), m.group(0)]
        i = m.end()
    out.append(IMPORT.sub(" ", code[i:]))
    return WS.sub("", "".join(out))


def git(repo: str, *args: str) -> str:
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True).stdout


def read_cuts(path: str) -> dict:
    """(package, class) -> {cut text: row count}."""
    cuts: dict = collections.defaultdict(collections.Counter)
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            cls = row["test_class"]
            cls = cls[: -len("_ESTest")] if cls.endswith("_ESTest") else cls
            cuts[(row["package_name"], cls)][row["cut"]] += 1
    return cuts


class Blobs:
    """Blob contents through one `git cat-file --batch` process."""

    def __init__(self, repo: str):
        self.p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        self.cache: dict = {}

    def get(self, sha: str) -> str:
        if sha not in self.cache:
            self.p.stdin.write((sha + "\n").encode())
            self.p.stdin.flush()
            hdr = self.p.stdout.readline().split()
            size = int(hdr[2])
            data = self.p.stdout.read(size)
            self.p.stdout.read(1)
            self.cache[sha] = data.decode("utf-8", "replace")
        return self.cache[sha]


def main() -> int:
    args = sys.argv[1:]
    main_dir = None
    if "--main-dir" in args:
        i = args.index("--main-dir")
        main_dir = args[i + 1]
        del args[i:i + 2]
    src, repo, out = args
    cuts = read_cuts(src)
    keys = sorted(cuts)
    texts = {k: list(cuts[k]) for k in keys}
    n_text = sum(len(v) for v in texts.values())
    commits = [ln.split("\t") for ln in git(repo, "log", "--all", "--format=%H\t%cI").splitlines()]
    blobs = Blobs(repo)
    verdict: dict = {}  # (blob, key) -> "verbatim" | "ws" | "imp" | "no"
    rows = []
    for sha, date in commits:
        files = collections.defaultdict(list)
        for ln in git(repo, "ls-tree", "-r", sha).splitlines():
            meta, path = ln.split("\t", 1)
            if not path.endswith(".java") or "/test/" in f"/{path}" or "/tests/" in f"/{path}":
                continue
            files[os.path.basename(path)[:-5]].append((meta.split()[2], path))
        ok = ws = imp = 0
        missing = []
        paths = []
        for key in keys:
            pkg, cls = key
            best = "no"
            for blob, path in files.get(cls, []):
                v = verdict.get((blob, key))
                if v is None:
                    text = blobs.get(blob)
                    if not re.search(r"^\s*package\s+" + re.escape(pkg) + r"\s*;", text, re.M):
                        v = "no"
                    elif all(t in text for t in texts[key]):
                        v = "verbatim"
                    else:
                        ft = flat(text)
                        if all(flat(t) in ft for t in texts[key]):
                            v = "ws"
                        else:
                            fi = flat_noimports(text)
                            v = "imp" if all(flat_noimports(t) in fi for t in texts[key]) else "no"
                    verdict[(blob, key)] = v
                if v != "no":
                    best = v if RANK[v] > RANK[best] else best
                    paths.append(path)
                    if v == "verbatim":
                        break
            if best == "verbatim":
                ok += 1
            elif best == "ws":
                ws += 1
            elif best == "imp":
                imp += 1
            else:
                missing.append(f"{pkg}.{cls}")
        rows.append(dict(date=date, sha=sha, verbatim=ok, ws_only=ws, imports_ignored=imp, missing=len(missing),
                         missing_classes=",".join(missing[:3]) + (f",+{len(missing) - 3}" if len(missing) > 3 else ""), paths=paths))
    full = [r for r in rows if r["missing"] == 0]
    md = main_dir
    if md is None and full:  # common parent of the package roots of the newest candidate's matched files
        roots = set()
        for p in full[0]["paths"]:
            d = os.path.dirname(p)
            pkg_part = None
            for (pkg, _cls) in keys:
                tail = pkg.replace(".", "/")
                if d.endswith(tail):
                    pkg_part = d[: len(d) - len(tail)].rstrip("/")
                    break
            roots.add(pkg_part or d)
        md = os.path.commonpath(sorted(roots)) if len(roots) > 1 else (roots.pop() if roots else "")
    for r in rows:
        r["main_tree"] = ""
        if r["missing"] == 0:
            spec = f"{r['sha']}:{md}" if md else f"{r['sha']}^{{tree}}"
            try:
                r["main_tree"] = git(repo, "rev-parse", spec).strip()
            except subprocess.CalledProcessError:
                r["main_tree"] = "?"
    with open(out, "w") as f:
        f.write("date\tsha\tclasses_verbatim\tclasses_ws_only\tclasses_imports_ignored\tclasses_missing\tmain_tree\t"
                "missing_classes\n")
        for r in rows:
            f.write(f"{r['date']}\t{r['sha']}\t{r['verbatim']}\t{r['ws_only']}\t{r['imports_ignored']}\t{r['missing']}\t"
                    f"{r['main_tree']}\t"
                    f"{r['missing_classes']}\n")
    best = max(r["verbatim"] + r["ws_only"] + r["imports_ignored"] for r in rows) if rows else 0
    groups = collections.OrderedDict()
    for r in sorted(full, key=lambda r: r["date"]):
        groups.setdefault(r["main_tree"], []).append(r)
    print(f"classes={len(keys)} cut_texts={n_text} commits={len(rows)} best_match={best}/{len(keys)} "
          f"candidates={len(full)} main_dir={md!r} groups={len(groups)} csv_sha1="
          f"{hashlib.sha1(open(src, 'rb').read(1 << 20)).hexdigest()[:12]}(first MiB)")
    for tree, rs in groups.items():
        print(f"group main_tree={tree} commits={len(rs)} first={rs[0]['date']} {rs[0]['sha'][:12]} "
              f"last={rs[-1]['date']} {rs[-1]['sha'][:12]} verbatim={rs[-1]['verbatim']} ws_only={rs[-1]['ws_only']} "
              f"imports_ignored={rs[-1]['imports_ignored']}")
    if not full:
        top = sorted(rows, key=lambda r: (-(r["verbatim"] + r["ws_only"] + r["imports_ignored"]), r["date"]))[:5]
        for r in top:
            print(f"near {r['date']} {r['sha'][:12]} matched={r['verbatim'] + r['ws_only'] + r['imports_ignored']} missing={r['missing_classes']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
