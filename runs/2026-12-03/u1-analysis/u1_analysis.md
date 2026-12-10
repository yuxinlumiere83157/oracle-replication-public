# U1: protocol §3.4 paid-tier unpaired run, Haiku 5.5, cls-v2 (DD-126, D28)

Every figure: descriptive (§3.4), no statement. Gate: (a) passed; decoder 1627c8e5; sub-runs final 31 of 31

| cell | outcomes | non-error | answered |
|---|---|---|---|
| CC+CA PV1 | {"answered": 20921, "truncated": 98, "unparsed": 106} | 21125 | 20921 |
| CC+CA PV2 | {"answered": 21010, "truncated": 71, "unparsed": 44} | 21125 | 21010 |
| CC+CA PV3 | {"answered": 20973, "truncated": 132, "unparsed": 20} | 21125 | 20973 |
| WC+CA PV1 | {"answered": 21785, "truncated": 88, "unparsed": 109} | 21982 | 21785 |
| WC+CA PV2 | {"answered": 21886, "truncated": 47, "unparsed": 49} | 21982 | 21886 |
| WC+CA PV3 | {"answered": 21915, "truncated": 46, "unparsed": 21} | 21982 | 21915 |

Cells (descriptive (§3.4), no statement; points, unweighted mean over repositories)

| cell | acc_all | 95% CI | acc_valid | repositories | complete |
|---|---|---|---|---|---|
| CC+CA PV1 | 54.89 | [49.25, 60.81] | 55.43 | 24 | True |
| WC+CA PV1 | 42.27 | [35.62, 48.93] | 42.67 | 24 | True |
| CC+CA PV2 | 57.84 | [52.56, 63.08] | 58.15 | 24 | True |
| WC+CA PV2 | 45.26 | [38.62, 51.65] | 45.48 | 24 | True |
| CC+CA PV3 | 74.23 | [70.08, 78.35] | 74.69 | 24 | True |
| WC+CA PV3 | 54.68 | [49.07, 60.14] | 54.84 | 24 | True |

Δ CC+CA − WC+CA (descriptive (§3.4), no statement; points)

| | Δ acc_all | 95% CI | Δ acc_valid | 95% CI (valid) |
|---|---|---|---|---|
| PV1 | 12.62 | [8.25, 17.04] | 12.76 | [8.34, 17.21] |
| PV2 | 12.58 | [8.20, 16.84] | 12.67 | [8.27, 16.95] |
| PV3 | 19.55 | [13.25, 26.27] | 19.85 | [13.61, 26.54] |
| primary (§3.3 (i)) | 14.92 | [10.60, 19.06] | 15.09 | [10.74, 19.26] |

Comparator (D28): paired Δ 13.92 points (1000 pairs)
Difference U1 − comparator (exploratory: comparator pooled by driver code of 2026-12-02 (DD-126, later selection code); no interval): 1.00
