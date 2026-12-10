"""Verify the downloaded Zenodo package against the API metadata (size + md5).

Usage:
  .venv/bin/python -I scripts/verify_package.py <api_record_json> <data_dir>
Prints one markdown table row per file and exits 0 only if every file matches.
"""
import hashlib
import json
import os
import sys


def md5sum(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    api_json, data_dir = sys.argv[1], sys.argv[2]
    rec = json.load(open(api_json))
    ok_all = True
    print("| file | size (bytes, API) | size (bytes, local) | md5 (API) | md5 (local) | match |")
    print("|---|---|---|---|---|---|")
    for f in rec["files"]:
        key, size, md5 = f["key"], f["size"], f["checksum"].split(":", 1)[1]
        path = os.path.join(data_dir, key)
        if os.path.exists(path):
            lsize, lmd5 = os.path.getsize(path), md5sum(path)
        else:
            lsize, lmd5 = 0, "missing"
        ok = lsize == size and lmd5 == md5
        ok_all &= ok
        print(f"| {key} | {size} | {lsize} | {md5} | {lmd5} | {'OK' if ok else 'FAIL'} |")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
