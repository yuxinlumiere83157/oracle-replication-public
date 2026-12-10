# Test fixtures

`smoke_items.jsonl` — 9 records (2 per RQ1 scenario + 1 GitBug-Java original) copied unchanged from the replication
package of Konstantinou, Degiovanni & Papadakis, Zenodo record 23347378 (`input_datasets.zip`), licensed
CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Selection: `make fixture` (first records in the seeded rank
order of `runs/2026-11-13/sample/sample_manifest.tsv.gz` whose rendered PV3 prompt is ≤ 6,000 characters, one per
repository per scenario). Fields: item id `<repo>|<scenario>|<ordinal>`, label derived from the file scenario, and the
original columns (cut, docstring, mut, tp, assertion, package_name, test_class, experiment_case).
Used by `make smoke` so the pipeline runs without the 17 GB package and without network.
