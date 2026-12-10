#!/usr/bin/env bash
# FRESH-PROBE-EXEC, container side (docs/fresh_exec_rules.md). Runs ONLY inside an oracle-fresh-* container started by
# scripts/fresh_exec.py with --network none and a read-only root; this script and FreshRunner.java are mounted read-only.
#   /src     exported project at the fix commit (read-only)
#   /m2      resolved dependency cache (read-only)
#   /pair    job directory: cp.txt, encoding, jvmargs, <job>.tsv, overlay/<job>/<variant>/ (inputs); out/<job>/<variant>/ (outputs)
# Usage: run_pair.sh <job>     (<job>.tsv lines: variant  mode  test_rel  test_class  methods)
#   mode 1: javac the test file, main + test classes on demand via -sourcepath
#   mode 2: javac all of src/main/java first, then the test file on demand
set -u
job="$1"
CP="$(cat /pair/cp.txt)"
ENC="$(cat /pair/encoding)"
read -r -a JVMARGS < /pair/jvmargs
OUT="/pair/out/$job"
mkdir -p "$OUT" /tmp/runner
{ java -version 2>&1; javac -version 2>&1; } > "$OUT/java_version.txt"
javac -d /tmp/runner -cp "$CP" /runner/FreshRunner.java > "$OUT/runner_compile.log" 2>&1
echo $? > "$OUT/runner_compile.rc"
while IFS=$'\t' read -r variant mode test_rel test_class methods; do
  [ -z "$variant" ] && continue
  O="$OUT/$variant"
  V="/tmp/v/$variant"
  P="$V/proj"
  mkdir -p "$O" "$P" "$V/classes" "$V/main"
  cp -R /src/. "$P/"
  if [ -d "/pair/overlay/$job/$variant" ]; then cp -R "/pair/overlay/$job/$variant/." "$P/"; fi
  find "$P/src" -name module-info.java -type f -delete   # class-path build (tmpfs copy only)
  if [ "$mode" = 1 ]; then
    javac -d "$V/classes" -proc:none -nowarn -g -encoding "$ENC" -cp "$CP" \
      -sourcepath "$P/src/main/java:$P/src/test/java" "$P/$test_rel" > "$O/compile.log" 2>&1
    rc=$?
    RCP="$V/classes"
  else
    find "$P/src/main/java" -name '*.java' ! -name module-info.java -type f > "$V/main.list"
    javac -d "$V/main" -proc:none -nowarn -g -encoding "$ENC" -cp "$CP" @"$V/main.list" > "$O/compile.log" 2>&1
    rc=$?
    if [ "$rc" = 0 ]; then
      javac -d "$V/classes" -proc:none -nowarn -g -encoding "$ENC" -cp "$V/main:$CP" \
        -sourcepath "$P/src/test/java" "$P/$test_rel" >> "$O/compile.log" 2>&1
      rc=$?
    fi
    RCP="$V/classes:$V/main"
  fi
  echo "$rc" > "$O/compile.rc"
  if [ "$rc" = 0 ]; then
    ( cd "$P" && timeout -s KILL 180 java -Xmx1g "${JVMARGS[@]}" \
        -cp "$RCP:$P/src/test/resources:$P/src/main/resources:$CP:/tmp/runner" \
        FreshRunner "$O/run.jsonl" "$test_class" "$methods" > "$O/run.log" 2>&1 )
    echo $? > "$O/run.rc"
  fi
done < "/pair/$job.tsv"
