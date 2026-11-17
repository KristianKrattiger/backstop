"""Power of H1's pooled paired test (spec 5.6), simulated from qwen 7b no-check per-task outcomes.
  python study/power.py --base <latch>/study3/runs/qwen2.5-7b_A0.jsonl --out study/analysis/power.txt"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:  # run as a script from the repo root
    sys.path.insert(0, ROOT)

import numpy as np

from study.analyze import binom_p

EFFECT, TARGET = 0.08, 0.80
SEARCH = [round(0.04 + 0.01 * i, 2) for i in range(17)]  # 0.04 .. 0.20


def simulate(base_records, effect=0.08, n_tasks=150, n_families=2, alpha=0.0125, sims=5000, seed=20262):
    """share of simulated studies where the pooled paired test (paired_success_test's binom_p) gives p < alpha.
    N0 outcomes per family are resampled from the base per-task outcomes; under the arm a failing task passes with
    probability effect / (1 - base rate), so mean success rises by `effect` and no passing task fails."""
    outcomes = np.array([bool(r["task_pass"]) for r in base_records])
    p_flip = effect / (1 - outcomes.mean())
    rng = np.random.default_rng(seed)
    n0 = rng.choice(outcomes, (sims, n_families * n_tasks))
    arm = n0 | (rng.random(n0.shape) < p_flip)
    c, b = (arm & ~n0).sum(axis=1), (n0 & ~arm).sum(axis=1)
    return float(np.mean([binom_p(int(x), int(y)) < alpha for x, y in zip(b, c)]))


def power_report(base_records):
    rate = np.mean([bool(r["task_pass"]) for r in base_records])
    lines = [f"Power simulation for H1 (pooled paired test, alpha 0.0125 = Holm's strictest step of four), "
             f"2 families x 150 tasks, 5000 sims, seed 20262.",
             f"N0 outcomes resampled from {len(base_records)} qwen2.5:7b A0 tasks, base rate {rate:.3f}.",
             "Assumption: the arm only turns failing tasks into passes (no arm-induced failures), so discordant pairs "
             "come from the effect alone.",
             f"power at effect {EFFECT:.2f}: {simulate(base_records, effect=EFFECT):.3f}"]
    found = None
    for e in SEARCH:
        pw = simulate(base_records, effect=e)
        if pw >= TARGET:
            found = (e, pw)
            break
    if found is None:
        lines.append(f"80% power: not reached for effects {SEARCH[0]:.2f}-{SEARCH[-1]:.2f}")
    else:
        note = " (the smallest effect searched)" if found[0] == SEARCH[0] else ""
        lines.append(f"80% power: reached at effect {found[0]:.2f}{note}, power {found[1]:.3f}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    with open(a.base, encoding="utf-8") as f:
        text = power_report([json.loads(l) for l in f if l.strip()])
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
