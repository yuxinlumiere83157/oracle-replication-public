#!/usr/bin/env bash
# B-GEN-NEXT: PIT mutant population of one commit of a git-only repository (no EvoSuite tests needed).
# Usage: scripts/bgen/count_mutants.sh <label> <git_repo> <commit> <module_dir ('.' for the root; else built with -pl)> <pkg_prefix> \
#          <package repo dir (.../mutants_killed/<repo>/<repo>)> <out_dir> [extra mvn args...]
# 1) git archive <commit> into a fresh work dir (~/data/oracle-replication/bgen/work/next-git-<label>; must not exist);
# 2) patch the module POM (fix_compile.py --pom-only: EvoSuite runtime, JUnit 4 when missing) and add one trivial
#    JUnit 4 test <pkg_prefix>.BgenDummy_ESTest, so PIT can start without the project's own tests;
# 3) PIT (run_pit.sh; default 1.17.4, DEFAULTS mutators) with targetClasses=<pkg_prefix>.*, targetTests=the dummy;
#    every mutant is NO_COVERAGE, only the population matters;
# 4) compare_pit.py: generated per mutator vs the package -> <out_dir>/<label>/compare.tsv (+ mutations.csv, pit_tail.txt).
set -u
here="$(cd "$(dirname "$0")" && pwd)"; repo="$(cd "$here/../.." && pwd)"
label="$1"; G="$2"; commit="$3"; module="$4"; prefix="$5"; K="$6"; out="$7"; shift 7
B="$HOME/data/oracle-replication/bgen"; L="$B/logs"
W="$B/work/next-git-${label}"
[ -e "$W" ] && { echo "exists: $W (use a new label)"; exit 9; }
mkdir -p "$W" "$out/$label"
git -C "$G" archive --format=tar "$commit" | tar xf - -C "$W" || exit 8
P="$(cd "$W/$module" && pwd)"
"$repo/.venv/bin/python" -I "$here/fix_compile.py" "$P" --pom-only || exit 7
# multi-module repo: mount the repository root (the module's parent POM must be visible) and build only the module
# (a module without a reactor POM at the root, e.g. http-request's lib/, is mounted on its own)
pl=(); M="$P"
if [ "$module" != "." ] && [ -f "$W/pom.xml" ]; then pl=(-pl "$module"); M="$W"; fi
d="$P/src/test/java/$(echo "$prefix" | tr . /)"
mkdir -p "$d"
cat > "$d/BgenDummy_ESTest.java" <<EOF
package ${prefix};

/* B-GEN-NEXT: placeholder test so that PIT starts; it covers nothing, every mutant is NO_COVERAGE. */
public class BgenDummy_ESTest {
  @org.junit.Test
  public void dummy() {
  }
}
EOF
"$here/run_pit.sh" "git-${label}" "$M" "$L/next-git-${label}_pit.log" ${pl[@]+"${pl[@]}"} \
  -DtargetClasses="${prefix}.*" -DtargetTests="${prefix}.BgenDummy_ESTest" "$@"
rc=$?
grep -E ">> Generated [0-9]+ mutations|BGEN_EXIT|BUILD (SUCCESS|FAILURE)|\[ERROR\] Failed|\[ERROR\] .*error:" \
  "$L/next-git-${label}_pit.log" | head -12 > "$out/$label/pit_tail.txt"
echo "commit=$commit module=$module" >> "$out/$label/pit_tail.txt"
if [ -f "$P/target/pit-reports/mutations.csv" ]; then
  cp "$P/target/pit-reports/mutations.csv" "$out/$label/mutations.csv"
  "$repo/.venv/bin/python" -I "$here/compare_pit.py" "$P/target/pit-reports/mutations.csv" "$K" "$label" > "$out/$label/compare.tsv"
  tail -1 "$out/$label/compare.tsv" | cut -f1-4
fi
echo "rc=$rc log=$L/next-git-${label}_pit.log"
exit $rc
