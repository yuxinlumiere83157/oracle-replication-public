#!/usr/bin/env bash
# B-GEN: green-suite loop + PIT for a project prepared by prepare_repo.sh.
# Usage: scripts/bgen/run_repo.sh <name> <project_dir> <pkg_prefix> [extra PIT args...]
# 1) surefire on *_ESTest only; drop failing methods (drop_failing.py), repeat up to 3 rounds until green;
# 2) PIT (run_pit.sh) with targetTests=<pkg_prefix>.*_ESTest, default mutators, all main classes.
set -u
here="$(cd "$(dirname "$0")" && pwd)"; repo="$(cd "$here/../.." && pwd)"
name="$1"; P="$2"; prefix="$3"; shift 3
B="$HOME/data/oracle-replication/bgen"; L="$B/logs"
t0=$(date +%s)
for r in 1 2 3 4; do
  BGEN_GOALS="test" "$here/run_pit.sh" "${name}-test${r}" "$P" "$L/${name}_test${r}.log" \
    -Dtest='*_ESTest' -DfailIfNoTests=false -Dsurefire.failIfNoSpecifiedTests=false -Dmaven.test.failure.ignore=true
  "$repo/.venv/bin/python" -I "$here/drop_failing.py" "$P" "round${r}" && break
done
t1=$(date +%s)
echo "green_loop_seconds=$((t1-t0))"
BGEN_GOALS="test-compile org.pitest:pitest-maven:${PIT_VERSION:-1.17.4}:mutationCoverage" "$here/run_pit.sh" "${name}-pit" "$P" "$L/${name}_pit.log" \
  -DtargetTests="${prefix}.*_ESTest" "$@"
rc=$?
grep -E ">> Generated [0-9]+ mutations|>> Ran [0-9]+ tests|Line Coverage" "$L/${name}_pit.log"
exit $rc
