#!/usr/bin/env bash
# B-GEN: fresh disposable copy of a source release + rebuilt EvoSuite tests that compile.
# Usage: scripts/bgen/prepare_repo.sh <tarball> <src_dirname> <inputs_csv> <project_pkg_prefix> [--all-rows]
# Creates $BGEN_WORK (default ~/data/oracle-replication/bgen/work/evo2)/<src_dirname> (must not exist yet), compiles main classes,
# generates tests under src/test/java, resolves imports / drops non-compiling methods (fix_compile.py).
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
tarball="$1"; dir="$2"; csvf="$3"; prefix="$4"; shift 4
B="$HOME/data/oracle-replication/bgen"
W="${BGEN_WORK:-$B/work/evo2}"; P="$W/$dir"
[ -e "$P" ] && { echo "exists: $P (use a new work dir)"; exit 9; }
mkdir -p "$W" "$B/logs"
tar xzf "$tarball" -C "$W"
docker run --rm --name "oracle-bgen-compile-${dir}" -v "$P:/w" -v "$B/m2:/root/.m2" -w /w maven:3.9-eclipse-temurin-8 \
  mvn -B -q -Drat.skip=true -Danimal.sniffer.skip=true -Djacoco.skip=true -Dmaven.test.skip=true compile \
  > "$B/logs/${dir}_main_compile.log" 2>&1
"$repo/.venv/bin/python" -I "$here/make_evosuite_tests.py" "$csvf" "$P/src/test/java" "$P/target/classes" "$@"
mv "$P/src/test/bgen_rows.tsv" "$P/bgen_rows.tsv"
gen_root="src/test/java/$(echo "$prefix" | tr . /)"
"$repo/.venv/bin/python" -I "$here/fix_compile.py" "$P" "$gen_root" "$B/logs" "$prefix"
