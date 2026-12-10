# Paired analysis — local-main-paired-212206 — EXPLORATORY (local anchor, not comparable in settings, no project claim)

**EXPLORATORY (local anchor, not comparable in settings, no project claim)**: hf/Qwen/Qwen2.5-Coder-1.5B-Instruct. The Statement below is the wording the script prints for a gated run, not a project result.

Stages: main; pairs in design: 300; layer 3; B = 10000.
Decode gate H2: **passed** (pending unique answers 0, failed cells 0).

## hf/Qwen/Qwen2.5-Coder-1.5B-Instruct

| measure | Δ (points) | 95% CI cluster (primary) | 95% CI stratified | pairs | repos |
|---|---|---|---|---|---|
| acc_all | 6.5 | [2.7, 11.4] | [3.8, 9.3] | 300 | 24 |
| acc_valid | 6.5 | [2.7, 11.4] | [3.8, 9.3] | 300 | 24 |

Per PV (acc_all): PV1 9.2 [3.7, 15.9]; PV2 7.3 [2.4, 13.4]; PV3 3.0 [-1.4, 7.8]

PV0 no-code control (identical prompts for both members, so this is answer noise): Δ 1.7 [-1.3, 4.9] (300 pairs)

Statement: EXPLORATORY (local anchor, not comparable in settings, no project claim): direction holds for this local anchor (acc(CC+CA) > acc(WC+CA))

Data-source strata (descriptive; does not remove contamination): apache_commons Δ 7.0 [2.0, 14.0] (213 pairs, 17 repos); other_rq1 Δ 5.3 [0.5, 9.7] (87 pairs, 7 repos)

| PV | scenario | n | acc_all | acc_valid | coverage | accept rate |
|---|---|---|---|---|---|---|
| PV0 | CC+CA | 300 | 62.0 | 62.0 | 100.0 | 62.0 |
| PV0 | CC+WA | 300 | 26.3 | 26.3 | 100.0 | 73.7 |
| PV0 | WC+CA | 300 | 60.3 | 60.3 | 100.0 | 60.3 |
| PV0 | WC+WA | 300 | 61.0 | 61.0 | 100.0 | 39.0 |
| PV1 | CC+CA | 300 | 66.0 | 66.0 | 100.0 | 66.0 |
| PV1 | CC+WA | 300 | 26.3 | 26.3 | 100.0 | 73.7 |
| PV1 | WC+CA | 300 | 56.7 | 56.7 | 100.0 | 56.7 |
| PV1 | WC+WA | 300 | 60.3 | 60.3 | 100.0 | 39.7 |
| PV2 | CC+CA | 300 | 65.3 | 65.3 | 100.0 | 65.3 |
| PV2 | CC+WA | 300 | 30.7 | 30.7 | 100.0 | 69.3 |
| PV2 | WC+CA | 300 | 58.0 | 58.0 | 100.0 | 58.0 |
| PV2 | WC+WA | 300 | 58.7 | 58.7 | 100.0 | 41.3 |
| PV3 | CC+CA | 300 | 74.0 | 74.0 | 100.0 | 74.0 |
| PV3 | CC+WA | 300 | 19.3 | 19.3 | 100.0 | 80.7 |
| PV3 | WC+CA | 300 | 71.0 | 71.0 | 100.0 | 71.0 |
| PV3 | WC+WA | 300 | 47.3 | 47.3 | 100.0 | 52.7 |

