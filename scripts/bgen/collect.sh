#!/usr/bin/env bash
# B-GEN: copy small evidence for one run into the repo (no sources, no generated tests).
# Usage: scripts/bgen/collect.sh <run_label> <project_dir> <package repo dir> <out_dir>
# Writes <out_dir>/<run_label>/: compare.tsv (compare_pit.py), mutations.csv (PIT), dropped/failing/imports TSVs,
# rows.tsv (which CSV rows became tests), pit_tail.txt (PIT summary + timing lines from the logs).
set -u
here="$(cd "$(dirname "$0")" && pwd)"; repo="$(cd "$here/../.." && pwd)"
label="$1"; P="$2"; K="$3"; out="$4/$1"
L="$HOME/data/oracle-replication/bgen/logs"
mkdir -p "$out"
"$repo/.venv/bin/python" -I "$here/compare_pit.py" "$P/target/pit-reports/mutations.csv" "$K" "$label" > "$out/compare.tsv"
echo "compare_exit=$?"
cp "$P/target/pit-reports/mutations.csv" "$out/mutations.csv"
for f in bgen_dropped.tsv bgen_failing.tsv bgen_imports.tsv bgen_rows.tsv; do
  [ -f "$P/$f" ] && cp "$P/$f" "$out/${f#bgen_}"
done
{
  for lg in "$L/${label}"_test*.log "$L/${label}_pit.log"; do
    [ -f "$lg" ] || continue
    echo "== $(basename "$lg")"
    grep -E "Tests run: [0-9]+, Failures: [0-9]+, Errors: [0-9]+, Skipped: [0-9]+ *$|>> Generated [0-9]+ mutations|>> Ran [0-9]+ tests|Line Coverage|BGEN_EXIT|BUILD (SUCCESS|FAILURE)|Total  :|- Timings|scan classpath|coverage and dependency|build mutation tests|run mutation analysis" "$lg" | tail -20
  done
} > "$out/pit_tail.txt"
tail -1 "$out/compare.tsv"
