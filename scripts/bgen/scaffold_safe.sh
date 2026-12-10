#!/usr/bin/env bash
# B-GEN-NEXT: "scaffold-safe" variant of a scaffolded suite (see preload_check.py).
# Usage: scripts/bgen/scaffold_safe.sh <name> <scaffolded project dir (after run_repo.sh)> <pkg_prefix> <new work dir> [extra PIT args...]
# 1) copy the scaffolded project (already green) into <new work dir>/<basename>;
# 2) write AAAA_BgenPreload (loads every main class first, as PIT's mutant insertion does) and run surefire once
#    with it first in the JVM; 3) drop the tests that now fail (drop_failing.py, round label "preload");
# 4) run_repo.sh (green loop + PIT) on what is left.
set -u
here="$(cd "$(dirname "$0")" && pwd)"; repo="$(cd "$here/../.." && pwd)"
name="$1"; src="$2"; prefix="$3"; work="$4"; shift 4
L="$HOME/data/oracle-replication/bgen/logs"
P="$work/$(basename "$src")"
[ -e "$P" ] && { echo "exists: $P (use a new work dir)"; exit 9; }
mkdir -p "$work" && cp -a "$src" "$work/" || exit 8
"$repo/.venv/bin/python" -I "$here/preload_check.py" "$P" "$prefix" || exit 7
BGEN_GOALS="test" "$here/run_pit.sh" "${name}-preload" "$P" "$L/${name}_preload.log" \
  -Dtest='AAAA_BgenPreload,*_ESTest' -Dsurefire.runOrder=alphabetical -DfailIfNoTests=false \
  -Dsurefire.failIfNoSpecifiedTests=false -Dmaven.test.failure.ignore=true
grep -h "BGEN_PRELOAD" "$P"/target/surefire-reports/*AAAA_BgenPreload-output.txt "$L/${name}_preload.log" 2>/dev/null | head -1
"$repo/.venv/bin/python" -I "$here/drop_failing.py" "$P" preload
"$here/run_repo.sh" "$name" "$P" "$prefix" "$@"
