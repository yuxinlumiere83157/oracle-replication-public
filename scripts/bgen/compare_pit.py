"""B-GEN: compare our PIT mutations.csv with the package's per-mutator counts (mutants_killed.zip).

Ours: per mutator, generated = all rows, killed_strict = status KILLED, detected = KILLED + TIMED_OUT +
MEMORY_ERROR + RUN_ERROR; PIT's console "Killed" additionally counts NON_VIABLE (printed as console_killed). Package: per mutator, generated (must be
constant) and the min/max EvoSuite-side killed over the 4 model files x 3 PVs (the EvoSuite side of each
model is a different subset of tests: those kept in that model's Acc@5 run, unpublished).

Usage: python -I compare_pit.py <mutations.csv> <package repo dir (…/mutants_killed/<repo>/<repo>)> [label]
Prints a TSV table and a one-line summary (exit 0).
"""
import collections
import csv
import glob
import os
import sys

DETECTED = {"KILLED", "TIMED_OUT", "MEMORY_ERROR", "RUN_ERROR"}
FILES = ["GPT-3.5-turbo.csv", "gpt4omini_acc5.csv", "codestral_acc5.csv", "deepseek_chat_acc5.csv"]


def main() -> int:
    ours_csv, pkg_dir = sys.argv[1], sys.argv[2]
    label = sys.argv[3] if len(sys.argv) > 3 else os.path.basename(pkg_dir)
    gen, strict, det, status = (collections.Counter() for _ in range(4))
    with open(ours_csv, newline="") as f:
        for row in csv.reader(f):
            m, st = row[2].rsplit(".", 1)[-1], row[5]
            gen[m] += 1
            status[st] += 1
            strict[m] += st == "KILLED"
            det[m] += st in DETECTED
    pg = {}
    pk = collections.defaultdict(list)  # mutator -> list of EvoSuite killed per (model, pv)
    tot = collections.defaultdict(lambda: [0, 0])  # (file, pv) -> [gen, killed]
    for fn in FILES:
        p = os.path.join(pkg_dir, fn)
        if not os.path.exists(p):
            continue
        with open(p, newline="") as f:
            for row in csv.DictReader(f):
                m = row["Mutator"].rsplit(".", 1)[-1]
                for k, v in row.items():
                    if k.startswith("Generated_EvoSuite"):
                        pg.setdefault(m, set()).add(int(float(v)))
                        tot[(fn, k[10:])][0] += int(float(v))
                    if k.startswith("Killed_EvoSuite"):
                        pk[m].append(int(float(v)))
                        tot[(fn, k[7:])][1] += int(float(v))
    print(f"[{label}]\nmutator\tours_generated\tpkg_generated\tours_killed_strict\tours_detected\tpkg_evo_killed_min\tpkg_evo_killed_max")
    for m in sorted(set(gen) | set(pg)):
        print(f"{m}\t{gen.get(m, 0)}\t{','.join(map(str, sorted(pg.get(m, []))))}\t{strict.get(m, 0)}\t{det.get(m, 0)}\t"
              f"{min(pk[m]) if pk[m] else ''}\t{max(pk[m]) if pk[m] else ''}")
    G, S, D = sum(gen.values()), sum(strict.values()), sum(det.values())
    ms = sorted((100 * k / g, k, g, fn, cfg) for (fn, cfg), (g, k) in tot.items() if g)
    exact_gen = all(gen.get(m, 0) in pg.get(m, {-1}) for m in set(gen) | set(pg))
    print(f"SUMMARY\t{label}\tgenerated={G}\tper_mutator_generated_match={exact_gen}\tkilled_strict={S} "
          f"({100*S/G:.2f}%)\tdetected={D} ({100*D/G:.2f}%)\tconsole_killed={D + status['NON_VIABLE']} "
          f"({100*(D + status['NON_VIABLE'])/G:.2f}%)\tstatus={dict(status)}\t"
          f"pkg_evosuite_MS_min={ms[0][0]:.2f} ({ms[0][1]}/{ms[0][2]} {ms[0][3]} {ms[0][4]})\t"
          f"pkg_evosuite_MS_max={ms[-1][0]:.2f} ({ms[-1][1]}/{ms[-1][2]} {ms[-1][3]} {ms[-1][4]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
