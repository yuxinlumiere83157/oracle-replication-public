#!/usr/bin/env bash
# B-GEN-NEXT: run several PIT releases on one prepared, green project and keep each mutations.csv.
# Usage: scripts/bgen/pit_versions.sh <label> <project_dir> <pkg_prefix> <out_dir> <package repo dir> <version>... [-- extra PIT args...]
# For each version: run_pit.sh with PIT_VERSION=<version>, targetClasses=<pkg_prefix>.* (older releases default
# to ${groupId}*, which would mutate nothing in e.g. commons-dbutils), targetTests=<pkg_prefix>.*_ESTest; then copy
# target/pit-reports/mutations.csv, compare.tsv (compare_pit.py against
# <package repo dir> = .../mutants_killed/<repo>/<repo>) and a log tail to <out_dir>/<label>-pit<version>/;
# the suite's rows/dropped/failing TSVs (same for every version) go to <out_dir>/<label>-suite-*.tsv.
# The project must already be green (run_repo.sh or a previous run); this script does not drop tests.
set -u
here="$(cd "$(dirname "$0")" && pwd)"; repo="$(cd "$here/../.." && pwd)"
label="$1"; P="$2"; prefix="$3"; out="$4"; K="$5"; shift 5
L="$HOME/data/oracle-replication/bgen/logs"
versions=()
while [ $# -gt 0 ] && [ "$1" != "--" ]; do versions+=("$1"); shift; done
[ "${1:-}" = "--" ] && shift
for v in "${versions[@]}"; do
  run="${label}-pit${v}"
  touch "$P/bgen_pitver_marker"  # only copy a mutations.csv written by this run
  PIT_VERSION="$v" "$here/run_pit.sh" "$run" "$P" "$L/${run}_pit.log" \
    -DtargetClasses="${prefix}.*" -DtargetTests="${prefix}.*_ESTest" "$@"
  rc=$?
  mkdir -p "$out/$run"
  if [ "$P/target/pit-reports/mutations.csv" -nt "$P/bgen_pitver_marker" ]; then
    cp "$P/target/pit-reports/mutations.csv" "$out/$run/mutations.csv"
    for f in bgen_dropped.tsv bgen_failing.tsv bgen_rows.tsv; do [ -f "$P/$f" ] && cp "$P/$f" "$out/${label}-suite-${f#bgen_}"; done
    "$repo/.venv/bin/python" -I "$here/compare_pit.py" "$out/$run/mutations.csv" "$K" "$run" > "$out/$run/compare.tsv"
  fi
  grep -E ">> Generated [0-9]+ mutations|>> Ran [0-9]+ tests|Line Coverage|BGEN_EXIT|BUILD (SUCCESS|FAILURE)|Total  :|\[ERROR\] Failed" \
    "$L/${run}_pit.log" | tail -12 > "$out/$run/pit_tail.txt"
  echo "version=$v rc=$rc csv=$([ -f "$out/$run/mutations.csv" ] && wc -l < "$out/$run/mutations.csv" || echo none)"
done
