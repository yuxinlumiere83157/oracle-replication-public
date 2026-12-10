#!/usr/bin/env bash
# B-GEN-NEXT2: release tags of a git clone, so the ledger generator (scripts/b_audit_gen.py) can name the releases
# that fall inside a candidate commit range without reading the clone (clones stay outside the repo).
# Usage: scripts/bgen/git_tags.sh <git_repo> <out_tsv>
# Writes: tag <TAB> commit sha (annotated tags dereferenced) <TAB> committer date (ISO 8601), sorted by tag name.
set -eu
G="$1"; out="$2"
{
  printf 'tag\tsha\tdate\n'
  git -C "$G" for-each-ref refs/tags --format='%(refname:short)' | LC_ALL=C sort | while read -r t; do
    printf '%s\t%s\t%s\n' "$t" "$(git -C "$G" rev-parse "$t^{commit}")" "$(git -C "$G" log -1 --format=%cI "$t^{commit}")"
  done
} > "$out"
echo "tags=$(($(wc -l < "$out") - 1)) out=$out"
