# Licences and attribution

This file states licences and attribution. It is not legal advice.

## Source package

- **Work:** "Dataset Can we find bugs using LLM-generated oracles", Zenodo record 23347378, published 2026-10-13,
  DOI <https://doi.org/10.5281/zenodo.23347378> (all versions: concept DOI 10.5281/zenodo.13867479). Creators as
  listed in the Zenodo metadata: "Anonymous". It accompanies Konstantinou, Degiovanni and Papadakis, "Can we find
  bugs using LLM-generated oracles?", arXiv 2410.21136.
- **Licence:** Creative Commons Attribution 4.0 International, CC BY 4.0
  (<https://creativecommons.org/licenses/by/4.0/>), as given in the Zenodo record metadata
  (`metadata.license.id = cc-by-4.0`).
- **What this package holds of it:** `tests/fixtures/smoke_items.jsonl` contains nine records copied unchanged from
  the package's input CSVs, written as JSON Lines with added fields (item id, scenario, label). Derived files (counts,
  recomputed mutation scores, the ledger) are our computations from the package. These remain under CC BY 4.0 with
  the attribution above. No other file of the package is redistributed here.

## Paper

- arXiv 2410.21136 v2: CC BY 4.0. The licence of v1 is not recorded in this project.
- No copy of the paper is redistributed. This package holds numbers parsed from the paper's tables and short quotes,
  with their locations (`docs/paper_notes.md`, the ledger).

## Layer-2 sources

- Saved copies of public web pages used to identify the model snapshot remain under their publishers' terms and are
  not redistributed. This package holds their URLs and short quotes (`replication/layer2.md`).

## This work

- **Code:** the source code of this work (`oracle_cls/`, `scripts/`, `ops/`, the Python files under `tests/`, the
  `Makefile`) is licensed under the MIT licence, see `LICENSE`.
- **Text, tables and derived data:** licensed CC BY 4.0 (<https://creativecommons.org/licenses/by/4.0/>).
- **Attribution:** Robin Huang, 2026, "Reanalysis and contemporary-model extension of 'Can we find bugs using
  LLM-generated oracles?'", public version 1.
