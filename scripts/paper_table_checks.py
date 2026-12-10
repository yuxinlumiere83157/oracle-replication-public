"""Arithmetic consistency checks on numbers transcribed from arXiv 2410.21136 (v1 and v2).

Numbers are transcribed by hand from the arXiv HTML (v2: Tables 1, 2, 4, 6; v1: Tables I, II, V).
This script only does arithmetic on the published numbers; it does not use the Zenodo data.
Run: .venv/bin/python scripts/paper_table_checks.py
"""

PV = ["MUT+TP", "Doc+MUT+TP", "CUT+Doc+MUT+TP"]

# v2 Table 1: model -> list per PV of (CC+CA, WC+CA, CC+WA, WC+WA, Overall)
T1 = {
    "DeepSeek V3": [(43.02, 35.72, 74.17, 96.53, 62.07), (49.47, 41.17, 69.70, 95.09, 63.59), (55.17, 39.02, 81.05, 96.10, 67.54)],
    "GPT-3.5-turbo": [(39.18, 31.20, 56.47, 84.60, 52.47), (44.76, 36.42, 52.19, 80.39, 53.08), (44.31, 37.18, 62.47, 84.32, 56.87)],
    "GPT-4o-mini": [(51.15, 44.95, 57.90, 83.49, 59.26), (54.46, 47.36, 56.21, 77.01, 58.48), (60.33, 46.58, 66.30, 77.52, 62.53)],
    "Codestral": [(70.84, 62.34, 36.12, 80.59, 62.33), (71.93, 63.01, 39.02, 77.92, 62.84), (80.55, 72.02, 48.42, 76.95, 69.42)],
}
# v2 Table 4: model -> per PV (generation acc, classification acc, classification correct-code-only)
T4 = {
    "DeepSeek V3": [(64.88, 62.07, 58.72), (69.25, 63.59, 59.63), (75.90, 67.54, 68.21)],
    "GPT-3.5-turbo": [(48.66, 52.47, 47.69), (50.53, 53.08, 48.44), (62.36, 56.87, 53.56)],
    "GPT-4o-mini": [(65.27, 59.26, 54.72), (68.17, 58.48, 55.10), (76.98, 62.53, 63.39)],
    "Codestral": [(61.60, 62.33, 53.34), (62.31, 62.84, 55.34), (69.24, 69.42, 64.36)],
}
# v2 Table 2 GPT-3.5 row: per PV (original, modified names, modified names+vars)
T2_GPT35 = [(44.00, 38.70, 28.70), (53.40, 47.40, 43.40), (43.50, 44.00, 41.10)]
# v1 Table II (GPT-3.5 only), hits %
T2_V1 = [(44.00, 37.80, 27.90), (53.00, 47.10, 43.20), (43.20, 43.80, 40.50)]
# v2 Table 6: model -> per PV (LLM MS, EvoSuite MS)
T6 = {
    "GPT-3.5-Turbo": [(19.92, 17.56), (18.01, 17.29), (19.37, 17.11)],
    "GPT-4o-mini": [(18.76, 19.84), (18.76, 18.74), (19.77, 19.16)],
    "Codestral": [(20.58, 19.61), (19.82, 18.69), (20.62, 19.51)],
    "DeepSeek V3": [(18.70, 18.36), (18.55, 18.43), (19.57, 18.75)],
}
# v1 Table I (GPT-3.5): per PV (CC+CA, WC+CA, CC+WA, WC+WA)
T1_V1 = [(40.77, 31.94, 55.70, 84.16), (46.26, 36.80, 51.06, 79.61), (45.39, 37.01, 61.84, 83.80)]


def main() -> None:
    print("== v2 Table 1: reported Overall vs unweighted mean of the four cases ==")
    for m, rows in T1.items():
        for pv, r in zip(PV, rows):
            mean4 = sum(r[:4]) / 4
            print(f"{m:14s} {pv:15s} overall={r[4]:6.2f} mean4={mean4:6.2f} diff={r[4]-mean4:+.2f}")
    print("\n== v2 Table 4: correct-code-only vs mean(CC+CA, CC+WA) from Table 1 ==")
    for m, rows in T4.items():
        for pv, r, t1 in zip(PV, rows, T1[m]):
            mean_cc = (t1[0] + t1[2]) / 2
            print(f"{m:14s} {pv:15s} reported={r[2]:6.2f} mean(CC)={mean_cc:6.2f} diff={r[2]-mean_cc:+.2f}"
                  f" | gen-cls={r[0]-r[1]:+.2f} gen-clsCC={r[0]-r[2]:+.2f}")
    for m, rows in T4.items():
        a = sum(r[0] - r[1] for r in rows) / 3
        b = sum(r[0] - r[2] for r in rows) / 3
        print(f"{m:14s} mean over PV: gen-cls={a:+.2f} gen-clsCC={b:+.2f}")
    print("\n== RQ2 GPT-3.5 drops: v2 Table 2 vs v1 Table II (text of v2 Sec 4.2 quotes 16.10/9.80/2.70 and 6.20/5.90/+0.60) ==")
    for pv, v2, v1 in zip(PV, T2_GPT35, T2_V1):
        print(f"{pv:15s} v2: names {v2[1]-v2[0]:+.2f} names+vars {v2[2]-v2[0]:+.2f} | v1: names {v1[1]-v1[0]:+.2f} names+vars {v1[2]-v1[0]:+.2f}")
    print("\n== v2 Table 6: LLM minus EvoSuite mutation score (abstract/intro claim: up to 2.96%) ==")
    for m, rows in T6.items():
        print(m, [f"{a-b:+.2f}" for a, b in rows])
    print("\n== GPT-3.5 RQ1: v2 Table 1 minus v1 Table I ==")
    for pv, v2, v1 in zip(PV, T1["GPT-3.5-turbo"], T1_V1):
        print(pv, [f"{a-b:+.2f}" for a, b in zip(v2[:4], v1)])


if __name__ == "__main__":
    main()
