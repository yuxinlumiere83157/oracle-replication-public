"""B-GEN-NEXT: one table over PIT releases run on the same suite (bgen/pit_versions.sh).

For every <pitver_dir>/<label>-pit<version>/mutations.csv: generated per mutator vs the package (equal for every
mutator, ignoring package cells that are exact doublings), detected (KILLED + TIMED_OUT + MEMORY_ERROR + RUN_ERROR),
and how many mutators have a detected count inside the package's per-mutator EvoSuite range (min-max over the
EvoSuite cells whose Generated equals ours; only for versions whose population matches).

Usage: python -I scripts/bgen/compare_pit_versions.py <pitver_dir> <package repo dir (.../mutants_killed/<r>/<r>)>
Prints a TSV (versions in release order) to stdout.
"""
import collections
import csv
import glob
import os
import re
import sys

DETECTED = {"KILLED", "TIMED_OUT", "MEMORY_ERROR", "RUN_ERROR"}
FILES = ["GPT-3.5-turbo.csv", "gpt4omini_acc5.csv", "codestral_acc5.csv", "deepseek_chat_acc5.csv"]


def short(m: str) -> str:
    return m.rsplit(".", 1)[-1].removesuffix("Mutator")


def package(pkg_dir: str):
    """Per-mutator Generated of the non-doubled cells (must be one value) and EvoSuite killed min/max per mutator."""
    cells = collections.defaultdict(lambda: {"gen": collections.Counter(), "killed": collections.Counter()})
    for fn in FILES:
        with open(os.path.join(pkg_dir, fn), newline="") as f:
            for row in csv.DictReader(f):
                m = short(row["Mutator"])
                for col, v in row.items():
                    kind, _, rest = col.partition("_")
                    if kind in ("Generated", "Killed"):
                        cells[(fn, rest)]["gen" if kind == "Generated" else "killed"][m] += int(float(v or 0))
    totals = collections.Counter(sum(c["gen"].values()) for c in cells.values())
    base_total = min(totals)  # doubled cells have exactly twice the total
    base = next(c["gen"] for c in cells.values() if sum(c["gen"].values()) == base_total)
    evo = [c for (fn, rest), c in cells.items() if rest.startswith("EvoSuite") and c["gen"] == base]
    rng = {m: (min(c["killed"][m] for c in evo), max(c["killed"][m] for c in evo)) for m in base}
    tot = (min(sum(c["killed"].values()) for c in evo), max(sum(c["killed"].values()) for c in evo))
    return base, rng, tot


def vkey(v: str):
    return tuple(int(x) for x in v.split("."))


def main() -> int:
    pdir, pkg_dir = sys.argv[1], sys.argv[2]
    base, rng, tot = package(pkg_dir)
    runs = []
    for d in glob.glob(os.path.join(pdir, "*-pit*")):
        m = re.search(r"-pit(\d+(?:\.\d+)+)$", d)
        if m and os.path.exists(os.path.join(d, "mutations.csv")):
            runs.append((vkey(m.group(1)), m.group(1), d))
    print("version\tgenerated\tper_mutator_equal_to_package\tpopulation_diff\tdetected\tkilled_strict\t"
          f"mutators_in_package_range (of {len(base)})\tdetected_vs_package_range\tstatus")
    for _, v, d in sorted(runs):
        gen, det, strict, st = (collections.Counter() for _ in range(4))
        with open(os.path.join(d, "mutations.csv"), newline="") as f:
            for row in csv.reader(f):
                m = short(row[2])
                gen[m] += 1
                st[row[5]] += 1
                det[m] += row[5] in DETECTED
                strict[m] += row[5] == "KILLED"
        equal = gen == base
        diff = "; ".join(f"{m} {gen.get(m, 0)} vs {base.get(m, 0)}" for m in sorted(set(gen) | set(base))
                         if gen.get(m, 0) != base.get(m, 0))
        D = sum(det.values())
        inr = sum(rng[m][0] <= det[m] <= rng[m][1] for m in base) if equal else ""
        pos = ("below" if D < tot[0] else "above" if D > tot[1] else "inside") if equal else ""
        print(f"{v}\t{sum(gen.values())}\t{equal}\t{diff or '-'}\t{D}\t{sum(strict.values())}\t{inr}\t"
              f"{pos} ({tot[0]}-{tot[1]})\t{dict(sorted(st.items()))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
