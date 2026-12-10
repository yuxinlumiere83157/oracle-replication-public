#!/usr/bin/env bash
# Download every file of a Zenodo record and verify md5 against the API metadata.
# Usage: scripts/download_zenodo.sh <record_id> <dest_dir> <api_json> <log_file>
# Retries each file up to 3 times (curl -C - resumes partial downloads).
# Writes one line per file to <log_file>: key size expected_md5 actual_md5 curl_exit status
set -u
REC="$1"; DEST="$2"; API_JSON="$3"; LOG="$4"
PY=<workspace>/oracle-replication/.venv/bin/python
mkdir -p "$DEST"
echo "# start $(date -u +%Y-%m-%dT%H:%M:%SZ) record=$REC dest=$DEST" >> "$LOG"
"$PY" -I -c '
import json,sys
d=json.load(open(sys.argv[1]))
for f in d["files"]:
    print(f["key"], f["size"], f["checksum"].split(":",1)[1], f["links"]["self"])
' "$API_JSON" | while read -r KEY SIZE MD5 URL; do
  status=FAIL; rc=-1; got=none
  for attempt in 1 2 3; do
    curl -sS -L --fail --retry 2 -C - -o "$DEST/$KEY" "$URL"; rc=$?
    # rc 33 = server does not support range on an already-complete file; check md5 anyway
    if [ -f "$DEST/$KEY" ]; then got=$(md5 -q "$DEST/$KEY"); fi
    echo "  attempt=$attempt key=$KEY curl_exit=$rc md5=$got" >> "$LOG"
    if [ "$got" = "$MD5" ]; then status=OK; break; fi
    if [ "$attempt" -lt 3 ] && [ "$rc" -eq 0 ]; then mv "$DEST/$KEY" "$DEST/$KEY.corrupt.$attempt"; fi  # complete but corrupt: keep aside, restart
    sleep 5
  done
  actual_size=$(stat -f %z "$DEST/$KEY" 2>/dev/null || echo 0)
  echo "$KEY $SIZE $actual_size $MD5 $got $rc $status" >> "$LOG"
done
echo "# end $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$LOG"
