# oracle-replication

Artifact reanalysis and contemporary-model extension of Konstantinou, Degiovanni and Papadakis, "Can we find bugs
using LLM-generated oracles?" (arXiv 2410.21136 v2, CC BY 4.0). The authors' replication package is Zenodo record
23347378 (DOI 10.5281/zenodo.23347378, CC BY 4.0).

Start with `REPORT.md`. It is the short technical report: methods, the exact models and settings, registered
results, exploratory results in their own section, and limitations.

## What was done

- **Layer 1.** Recomputation of the paper's tables from the authors' package, with a 145-row ledger of checks
  (`replication/discrepancy_ledger.csv`).
- **Layer 2.** A rerun of one original model, GPT-4o-mini, with a snapshot identified by inference.
- **Layer 3.** A paired design on contemporary models (Claude Haiku 5.5, Claude Opus 5.5, `deepseek-flash`; Claude
  Sonnet 5.5 and Claude Fable 5.2 as described in the report), registered in `protocol.md` before the runs.

## Registered and exploratory results

Every result carries one of three labels. `REPORT.md` section 2 defines them.

| Label | Where in the report | Main files |
|---|---|---|
| Registered | sections 4.1 to 4.5 | `results/ladder.csv`, `results/ladder_registration.csv`, `replication/`, `reports/layer2_run_2026-11-18.md`, `reports/p10_expand_reading_20261207.md`, `reports/p10_noncl_reading_20261207.md`, `reports/x_confirm_reading_20261208.md`, `docs/fresh_probe.md` |
| Registered, descriptive (no statement) | section 4.6 | `runs/2026-12-03/u1-analysis/`, `reports/p10_expand_reading_20261207.md` |
| Exploratory | section 5 | `reports/x_format_reading_20261207.md`, `runs/2026-12-07/exploratory-analysis-172417/`, `runs/2026-12-03/u1-analysis-strict/` |

`protocol.md` and `docs/deviations.md` (amendments D1 to D31) are the registration record. In this public copy,
pointers to the project's internal working records and notes on the working process were removed from the documents
and code comments. No rule, figure, date, amendment number or line of code was changed.

## Layout

| Path | Content |
|---|---|
| `REPORT.md` | the technical report |
| `protocol.md`, `docs/` | protocol, amendments, data manifest, feasibility notes, fresh-probe rules |
| `replication/` | layer-1 ledger, layer-2 source record and analysis rules, contamination strata |
| `results/` | result tables and the registration test output |
| `reports/` | the readings behind the report's result sections |
| `runs/` | analysis-level outputs (tables and JSON summaries) |
| `oracle_cls/`, `scripts/`, `ops/`, `prompts/`, `Makefile` | the code and prompt templates, as used |
| `tests/` | the tests that run on this tree |
| `LICENSE`, `LICENSES.md` | MIT licence for the code; licences of the other material and attribution |

## What is not here

- The authors' package (17.9 GB unpacked). Download it from Zenodo; `docs/data_manifest.md` lists the files and
  checksums this work used. The paper itself is on arXiv.
- The sampled item files, the raw requests and model responses, and the per-run manifests. The decode table
  `oracle_cls/decode_map_d2.tsv` is the one file with model output text (the normalised answers that needed an
  audit decision).
- The project's literature review files (notes on and records of third-party papers).
- The project's internal working records. Several documents are bilingual (English and Chinese). Absolute paths of
  the author's machine are replaced by `<workspace>`.

## Working labels that remain

The code and the recorded results keep some labels from the project's working log: decision numbers (`DD-nnn`), step
names in capitals (such as `P10-expand`, `FRESH-PROBE`, `X-FORMAT`), "owner" for the author, and a few paths of
records that are not in this package (`lit/`, `package/v0.1/`). They are names only. They stay because the recorded
results cite hashes of the files that contain them: `oracle_cls/decode.py`, `oracle_cls/decode_map_d2.tsv`,
`oracle_cls/task.py`, `oracle_cls/xfmt.py`, `oracle_cls/aggregate.py`, `oracle_cls/stats.py`,
`replication/discrepancy_ledger.csv`, and everything under `results/`, `runs/`, `prompts/` and `tests/fixtures/` are
byte-identical to the files that produced the results. In the decode table, "owner step not done" marks a row that
two models audited and the author has not yet audited himself; `ops/budget_check.py` is a budget gate shared with
another project and still names that project's workspace key.

## Running the code

The code was run with Python 3 and the pinned packages in `requirements-lock.txt` (Inspect AI for the model runs).
The `Makefile` expects a virtual environment at `.venv`.

```
python3 -m venv .venv
.venv/bin/pip install -r requirements-lock.txt
.venv/bin/python -m pytest tests -q
```

- `make smoke` runs the classification pipeline on nine fixture records with a mock model. It needs no API key and
  no downloaded data. On first use the tokenizer library fetches one small encoding file (`o200k_base`), so that
  first run needs network access.
- `make audit` and `make sanity` rebuild the layer-1 ledger and summary. They need the authors' package unpacked
  under `~/data/oracle-replication/` (see `docs/data_manifest.md`).
- Targets that send requests to a model provider (`make batch-*`) need your own API key and a budget configuration,
  and they cost money. Nothing in this package calls a paid API by default.
- Some `Makefile` targets and scripts read files that are not in this package (for example the `lit-*` and
  `package-*` targets) and will stop with a missing-file error.

The tests in `tests/` are the part of the project's test suite that runs on this tree. The rest of the suite checks
the internal records and raw run folders listed above and is not included.

## Licence and citation

Code is under the MIT licence (`LICENSE`). Text, tables and derived data are under CC BY 4.0 (`LICENSES.md`). Please cite
the original paper and its package together with this work.

Parts of the code and text were prepared with AI assistance.
