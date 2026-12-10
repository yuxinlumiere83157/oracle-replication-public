Registered follow-up with an adjusted answer format (cls-x1): Fable 5.2 under template cls-x1 and decode rule x1 with the X-FORMAT settings, on pairs never sent to Fable 5.2 in any X-FORMAT run, most of them answered by Sonnet 5.5 in its X-FORMAT discovery runs, chosen by a fixed hash order; registered in commit 8b1d5cd9c1ae7e464ab7a4963610f0e7c85989db before its first request (DD-137); reported on its own.
The X-FORMAT discovery figures (seven steps, 3 to 7 December 2026) stay exploratory, outside the registered analysis, and are not pooled with this sample.
Under the registered template cls-v2, Sonnet 5.5 and Fable 5.2 remain not measured (D24); this follow-up does not change that record.
Protocol §5.2 registers the ext1000 items for Haiku 5.5 only; the Fable 5.2 rows on them belong to this follow-up alone.
Sonnet 5.5 is not in the registered follow-up: only 47 pairs were never sent to it in an X-FORMAT run, too few for a useful sample (MDE 16.4–16.8 points against the registered 11.3), and no item was reused.
EXPLORATORY.md, the label fields of summary.json and x_gate.json, the gate name 'X-gate (H2 limits, exploratory)', the first line of summary.txt and the run_manifest notes in this folder are written by the unchanged shared X runner and do not describe this run: it is the registered follow-up xconf-fable (DD-137, D31), analysed only by scripts/xconf_analyse.py under the XC gate; this file and REGISTERED_FOLLOWUP.md supersede them.

# xconf-fable: registered analysis (DD-137, D31)

- record: `runs/2026-12-08/xconfirm/xconf-fable/batch_result.json`; mode real; outcome **complete**; 288 pairs; registration commit 8b1d5cd9c1ae7e464ab7a4963610f0e7c85989db
- XC gate (H2 limits (b)-(e)): passed on 1728 rows (failed cells 0; limits parse-fail 5%, truncation 5%, errors 5% per scenario x PV)

| scenario | PV | n | errors | answered | refusals | truncated | unparsed | acc_all (den.) | acc_valid (den.) | coverage (den.) |
|---|---|---|---|---|---|---|---|---|---|---|
| CC+CA | 1 | 288 | 0 | 288 | 0 | 0 | 0 | 99.3 (288) | 99.3 (288) | 100.0 (288) |
| CC+CA | 2 | 288 | 0 | 288 | 0 | 0 | 0 | 99.3 (288) | 99.3 (288) | 100.0 (288) |
| CC+CA | 3 | 288 | 0 | 288 | 0 | 0 | 0 | 99.7 (288) | 99.7 (288) | 100.0 (288) |
| WC+CA | 1 | 288 | 0 | 288 | 0 | 0 | 0 | 85.1 (288) | 85.1 (288) | 100.0 (288) |
| WC+CA | 2 | 288 | 0 | 288 | 0 | 0 | 0 | 87.5 (288) | 87.5 (288) | 100.0 (288) |
| WC+CA | 3 | 288 | 0 | 288 | 0 | 0 | 0 | 84.7 (288) | 84.7 (288) | 100.0 (288) |

| measure | Δ (points) | 95% cluster interval | pairs | repositories |
|---|---|---|---|---|
| acc_all (primary) | 13.7 | [8.4, 19.3] | 288 | 24 |
| acc_valid | 13.7 | [8.4, 19.3] | 288 | 24 |

MDE80 at the achieved size: τ=0 6.7 / τ=5 7.2 points (2000 data sets x 1000 resamples, seed 20261113). Beside, never for the statement: stratified bootstrap acc_all [10.5, 17.0], acc_valid [10.5, 17.0]; per PV PV1 14.2 [9.0, 20.1], PV2 11.8 [6.6, 17.7], PV3 14.9 [9.4, 21.5].

**Statement:** Fable 5.2, registered follow-up with an adjusted answer format (cls-x1): direction holds for this contemporary model (acc(CC+CA) > acc(WC+CA))

Not computed: no pooling with any X-FORMAT discovery run; no difference or test against the discovery estimates; no Sonnet-against-Fable figure; no comparison with the registered Haiku 5.5 or Opus 5.5 rows, the comparator, layer 2, cls-v2 runs or the paper; no per-repository or per-stage statement; no tier ordering.
