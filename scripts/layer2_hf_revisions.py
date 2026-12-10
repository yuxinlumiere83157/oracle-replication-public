#!/usr/bin/env python3
"""LAYER2: pin DeepSeek V3-family open-weight revisions on Hugging Face (public API, no account).

For each repo: fetch the public commit list of `main`, find the first commit at which the
weight shard set listed in model.safetensors.index.json is complete ("release" revision),
fingerprint the shard set (path + LFS sha256 + size) at that revision and at the current
head, and report whether the weights changed between them and which files did change.

Network only (huggingface.co/api, read-only, unauthenticated). Stdlib only. Run with -I.

  .venv/bin/python -I scripts/layer2_hf_revisions.py --out runs/2026-11-14/layer2
  .venv/bin/python -I scripts/layer2_hf_revisions.py --out runs/2026-11-14/layer2 --check

--check re-fetches and compares with the saved TSV (exit 1 if any row differs, 0 if equal).
"""
import argparse
import hashlib
import json
import pathlib
import sys
import tempfile
import time
import urllib.request

REPOS = [
    "deepseek-ai/DeepSeek-V3",
    "deepseek-ai/DeepSeek-V3-0324",
    "deepseek-ai/DeepSeek-V3.1",
    "deepseek-ai/DeepSeek-V3.1-Terminus",
    "deepseek-ai/DeepSeek-V3.2-Exp",
    "deepseek-ai/DeepSeek-V3.2",
]
API = "https://huggingface.co/api/models"
COLS = [
    "repo", "release_rev", "release_date", "head_rev", "head_date", "n_commits",
    "n_shards", "shard_bytes", "shard_manifest_sha256", "weights_same_release_vs_head",
    "files_changed_release_to_head", "generation_config_at_head",
]


def get_json_paged(url):
    out = []
    while url:
        req = urllib.request.Request(url, headers={"User-Agent": "oracle-replication-layer2/1.0"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.load(r)
                    link = r.headers.get("Link") or ""
                break
            except Exception:  # transient network error: retry, then give up
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))
        out += data if isinstance(data, list) else [data]
        url = None
        for part in link.split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
    return out


def tree(repo, rev):
    entries = get_json_paged(f"{API}/{repo}/tree/{rev}?recursive=true")
    return {
        e["path"]: ((e.get("lfs") or {}).get("oid") or e.get("oid"), e.get("size"))
        for e in entries if e.get("type") == "file"
    }


def raw(repo, rev, path):
    url = f"https://huggingface.co/{repo}/raw/{rev}/{path}"
    req = urllib.request.Request(url, headers={"User-Agent": "oracle-replication-layer2/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def shard_fingerprint(t):
    shards = sorted((p, v) for p, v in t.items() if p.endswith(".safetensors"))
    digest = hashlib.sha256("".join(f"{p}:{v[0]}:{v[1]}\n" for p, v in shards).encode()).hexdigest()
    return len(shards), sum(v[1] or 0 for _, v in shards), digest


def complete(repo, rev, t):
    if "model.safetensors.index.json" not in t:
        return False
    index = json.loads(raw(repo, rev, "model.safetensors.index.json"))
    needed = set(index["weight_map"].values())
    return needed <= set(t)


def analyse(repo, commits_dir):
    commits = get_json_paged(f"{API}/{repo}/commits/main")
    commits_dir.mkdir(parents=True, exist_ok=True)
    slim = [{"id": c["id"], "date": c["date"], "title": c["title"]} for c in commits]
    (commits_dir / (repo.split("/")[1] + ".json")).write_text(json.dumps(slim, indent=1) + "\n")
    asc = sorted(slim, key=lambda c: c["date"])
    head = asc[-1]
    upload_idx = [i for i, c in enumerate(asc) if "upload-large-folder" in c["title"]]
    start = (upload_idx[-1] + 1) if upload_idx else 0
    start = min(start, len(asc) - 1)
    release, t_rel = None, None
    for c in asc[start:]:
        t = tree(repo, c["id"])
        if complete(repo, c["id"], t):
            release, t_rel = c, t
            break
    if release is None:
        raise SystemExit(f"{repo}: no commit with a complete shard set found")
    t_head = tree(repo, head["id"])
    n_rel, b_rel, d_rel = shard_fingerprint(t_rel)
    n_head, b_head, d_head = shard_fingerprint(t_head)
    changed = sorted(p for p in set(t_rel) | set(t_head) if t_rel.get(p) != t_head.get(p))
    gen = "none"
    if "generation_config.json" in t_head:
        gen = json.dumps(json.loads(raw(repo, head["id"], "generation_config.json")),
                         sort_keys=True, separators=(",", ":"))
    return {
        "repo": repo,
        "release_rev": release["id"], "release_date": release["date"],
        "head_rev": head["id"], "head_date": head["date"], "n_commits": str(len(asc)),
        "n_shards": str(n_head), "shard_bytes": str(b_head), "shard_manifest_sha256": d_head,
        "weights_same_release_vs_head": str(d_rel == d_head and n_rel == n_head and b_rel == b_head),
        "files_changed_release_to_head": ";".join(changed) or "-",
        "generation_config_at_head": gen,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    tsv = out / "hf_revisions.tsv"
    if a.check:  # never touch runs/: fresh commit lists go to a throwaway temp dir
        with tempfile.TemporaryDirectory() as tmp:
            rows = [analyse(r, pathlib.Path(tmp)) for r in REPOS]
    else:
        rows = [analyse(r, out / "hf_commits") for r in REPOS]
    text = "\t".join(COLS) + "\n" + "".join("\t".join(r[c] for c in COLS) + "\n" for r in rows)
    if a.check:
        old = tsv.read_text()
        if old == text:
            print(f"check OK: {tsv} matches a fresh fetch ({len(rows)} repos)")
            return 0
        print(f"check FAILED: {tsv} differs from a fresh fetch", file=sys.stderr)
        sys.stderr.write(text)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    tsv.write_text(text)
    for r in rows:
        print(r["repo"], r["release_rev"][:12], "->", r["head_rev"][:12],
              "weights_same=", r["weights_same_release_vs_head"], "changed=", r["files_changed_release_to_head"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
