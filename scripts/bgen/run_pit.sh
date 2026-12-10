#!/usr/bin/env bash
# B-GEN: build a Maven project and run PIT inside a throwaway JDK 8 container.
# Usage: scripts/bgen/run_pit.sh <name> <project_dir> <log_file> [extra mvn args...]
#   <name>        suffix for the container name (oracle-bgen-<name>)
#   <project_dir> disposable copy of the project (mounted read-write at /w)
#   <log_file>    full Maven log (outside the repo); timing appended at the end
# Env: BGEN_M2 (Maven cache dir, default ~/data/oracle-replication/bgen/m2),
#      PIT_VERSION (default 1.17.4 = newest pitest-maven compiled for Java 8, class major 52),
#      BGEN_IMAGE (default maven:3.9-eclipse-temurin-8), BGEN_GOALS (default "test-compile <pit>").
# No ports are published; the container is removed on exit (--rm).
set -u
name="$1"; proj="$2"; log="$3"; shift 3
m2="${BGEN_M2:-$HOME/data/oracle-replication/bgen/m2}"
pit="${PIT_VERSION:-1.17.4}"
img="${BGEN_IMAGE:-maven:3.9-eclipse-temurin-8}"
goals="${BGEN_GOALS:-test-compile org.pitest:pitest-maven:${pit}:mutationCoverage}"
start=$(date +%s)
# shellcheck disable=SC2086
docker run --rm --name "oracle-bgen-${name}" --network bridge \
  -v "${proj}:/w" -v "${m2}:/root/.m2" -w /w "${img}" \
  mvn -B -Drat.skip=true -Danimal.sniffer.skip=true -Djacoco.skip=true \
      -Dmaven.javadoc.skip=true -Dcheckstyle.skip=true -Dspotbugs.skip=true -Djapicmp.skip=true \
      ${goals} -DtimestampedReports=false -DoutputFormats=XML,CSV \
      "$@" > "${log}" 2>&1
rc=$?
end=$(date +%s)
echo "BGEN_EXIT=${rc} BGEN_SECONDS=$((end-start)) PIT=${pit} IMAGE=${img}" >> "${log}"
echo "exit=${rc} seconds=$((end-start)) log=${log}"
exit ${rc}
