# Data manifest — replication package

Status: **Verified** (md5 and size of every file re-checked against the Zenodo API metadata with `scripts/verify_package.py`; output in `runs/2026-11-13/verify_package.txt`).

## Record and version
| Field | Value | Source |
|---|---|---|
| Record cited by the paper | 13867480 (DOI 10.5281/zenodo.13867480), published 2024-10-11, title "Dataset \| Do LLMs find the actual or the expected test oracle?" | `runs/2026-11-13/zenodo_api/record_13867480.json` |
| Concept record (all versions) | 13867479 | same, field `conceptrecid` |
| Versions in the concept | 2 (13867480, 23347378) | `runs/2026-11-13/zenodo_api/versions_13867480.json` (`hits.total` = 2) |
| **Latest version (used)** | **23347378** (DOI 10.5281/zenodo.23347378), published 2026-10-13, title "Dataset Can we find bugs using LLM-generated oracles", `relations.version[0].is_last = true` | `https://zenodo.org/api/records/13867480/versions/latest` → `runs/2026-11-13/zenodo_api/record_23347378_latest.json` |
| Version label | none (the `metadata.version` field is empty in both records); the record id `23347378` is used as the version directory name | API JSON |
| Creators | "Anonymous" (Zenodo metadata) | API JSON |
| License | CC BY 4.0 (`cc-by-4.0`) for both versions | API JSON |
| Local directory | `~/data/oracle-replication/23347378/` (outside the repo; zips kept as downloaded, never modified) | — |
| Extracted copy (for inspection) | `~/data/oracle-replication/23347378-extracted/<zip name>/` | — |
| Download date | 2026-11-13 (UTC timestamps in `runs/2026-11-13/download_log.txt`) | download log |
| Download command | `scripts/download_zenodo.sh 23347378 ~/data/oracle-replication/23347378 runs/2026-11-13/zenodo_api/record_23347378_latest.json runs/2026-11-13/download_log.txt` | — |

## Files (record 23347378)
| File | Size (bytes) | md5 (API = local) | Verified | Content |
|---|---|---|---|---|
| gitbug_classes.zip | 2,173,522 | e824055bb8bdb9056dd341e9976067c6 | OK | 693 entries; GitBug-Java classes |
| input_mbert.zip | 8,825,005 | d4b9f23a62e06924466d2389e9609646 | OK | 56 entries; μBERT input CSVs |
| input_datasets.zip | 1,977,611,960 | a69849299a875ca760535e44ae5549b1 | OK | 173 entries, 17,913,726,218 bytes uncompressed; 102 CSVs |
| README.md | 1,416 | 588f2b5c21ee11d02f5396ed247b0df8 | OK | authors' README |
| mutants_killed.zip | 187,367 | 5e76b47228b80f6de5d078f6fb6f06aa | OK | 343 entries; PiTest results (RQ4) |

All five: curl exit 0 on attempt 1, md5 match, size match (`runs/2026-11-13/download_log.txt`, script exit 0); independent re-check with `.venv/bin/python -I scripts/verify_package.py runs/2026-11-13/zenodo_api/record_23347378_latest.json ~/data/oracle-replication/23347378` → exit 0 (`runs/2026-11-13/verify_package.txt`).

Difference between versions: record 23347378 contains the same four files as 13867480 with identical md5 (gitbug_classes.zip, input_mbert.zip, input_datasets.zip, README.md) **plus `mutants_killed.zip`**, which is new in the 2026 version.

## Paper copies (reference only, outside repo)
`~/data/oracle-replication/paper/2410.21136v1.{html,pdf}` and `2410.21136v2.{html,pdf}`, fetched 2026-11-13 from arxiv.org (curl exit 0 for all four).
