"""B-GEN: per-repository PiTest summary from the replication package (mutants_killed.zip).

For every repository and model file prints: total generated mutants per (side, PV), killed, MS,
plus whether the generated counts are identical across sides/PVs/models (they should be if the
authors mutated a fixed set of target classes), and the mutator set.

Usage: .venv/bin/python -I scripts/bgen_repo_ms.py <extracted mutants_killed/mutants_killed dir> [repo ...]
Output: TSV on stdout (repo, model, side, pv, generated, killed, ms_pct), then a per-repo block
with mutators and the min/max EvoSuite MS across models and PVs.
"""
import csv
import glob
import os
import sys
from collections import defaultdict

FILES = {"GPT-3.5-turbo.csv": "GPT-3.5-Turbo", "gpt4omini_acc5.csv": "GPT-4o-mini",
         "codestral_acc5.csv": "Codestral", "deepseek_chat_acc5.csv": "DeepSeek V3"}


def read(path):
    gen, kil, mut = defaultdict(int), defaultdict(int), {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            m = row["Mutator"].rsplit(".", 1)[-1]
            mut[m] = {}
            for k, v in row.items():
                if k.startswith("Generated_"):
                    gen[k[10:]] += int(float(v or 0))
                    mut[m]["G_" + k[10:]] = int(float(v or 0))
                elif k.startswith("Killed_"):
                    kil[k[7:]] += int(float(v or 0))
    return gen, kil, mut


def main() -> int:
    root = sys.argv[1]
    only = set(sys.argv[2:])
    print("repo\tmodel\tconfig\tgenerated\tkilled\tms_pct")
    blocks = []
    for d in sorted(glob.glob(os.path.join(root, "*", "*"))):
        repo = os.path.basename(d)
        if not os.path.isdir(d) or (only and repo not in only):
            continue
        gens, evo_ms, muts = set(), [], None
        for fn, model in FILES.items():
            p = os.path.join(d, fn)
            if not os.path.exists(p):
                continue
            gen, kil, mut = read(p)
            muts = mut
            for cfg in sorted(gen):
                ms = 100 * kil[cfg] / gen[cfg] if gen[cfg] else float("nan")
                print(f"{repo}\t{model}\t{cfg}\t{gen[cfg]}\t{kil[cfg]}\t{ms:.2f}")
                gens.add(gen[cfg])
                if cfg.startswith("EvoSuite"):
                    evo_ms.append((ms, kil[cfg], model, cfg))
        if muts is None:
            continue
        per_mut = {m: sorted(set(v.values())) for m, v in muts.items()}
        blocks.append(f"# {repo}: distinct total-generated values across files/configs = {sorted(gens)}; "
                      f"EvoSuite MS min {min(evo_ms)[0]:.2f} (killed {min(evo_ms)[1]}) / max {max(evo_ms)[0]:.2f} "
                      f"(killed {max(evo_ms)[1]}, {max(evo_ms)[2]} {max(evo_ms)[3]}); generated per mutator: "
                      + ", ".join(f"{m}={v}" for m, v in sorted(per_mut.items())))
    print("\n".join(blocks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
