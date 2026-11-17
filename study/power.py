"""Power of H1's pooled paired test (spec 5.6), simulated from qwen 7b no-check per-task outcomes, with background
discordance estimated from Study 3 arm pairs that have no expected success difference.
  python study/power.py --base <latch>/study3/runs/qwen2.5-7b_A0.jsonl --pair <A0 file> <A1 file> [--pair A B ...]
      --out study/analysis/power.txt"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:  # run as a script from the repo root
    sys.path.insert(0, ROOT)

import numpy as np

from study.analyze import binom_p

EFFECT, TARGET = 0.08, 0.80
SEARCH = [round(0.04 + 0.01 * i, 2) for i in range(17)]  # 0.04 .. 0.20


def simulate(base_records, effect=0.08, n_tasks=150, n_families=2, alpha=0.0125, sims=5000, seed=20262, disc=0.0):
    """share of simulated studies where the pooled paired test (paired_success_test's binom_p) gives p < alpha.
    N0 outcomes per family are resampled from the base per-task outcomes. Under the arm a passing task fails with
    probability disc / base rate and a failing task passes with probability (disc + effect) / (1 - base rate):
    mean success rises by `effect`, with about disc * n background discordant pairs per side."""
    outcomes = np.array([bool(r["task_pass"]) for r in base_records])
    rate = outcomes.mean()
    p_fail, p_pass = disc / rate, (disc + effect) / (1 - rate)
    if not (0 <= p_fail <= 1 and 0 <= p_pass <= 1):
        raise ValueError(f"flip probabilities outside [0, 1]: fail {p_fail:.3f}, pass {p_pass:.3f}")
    rng = np.random.default_rng(seed)
    n0 = rng.choice(outcomes, (sims, n_families * n_tasks))
    u = rng.random(n0.shape)
    arm = np.where(n0, u >= p_fail, u < p_pass)
    c, b = (arm & ~n0).sum(axis=1), (n0 & ~arm).sum(axis=1)
    return float(np.mean([binom_p(int(x), int(y)) < alpha for x, y in zip(b, c)]))


def estimate_disc(pairs):
    """per (A records, B records) pair, paired by task id: (b, c, n, d_i) with b = A passes and B fails, c = the
    reverse, d_i = (b + c) / (2n); and d = mean of the d_i. Unequal id sets raise."""
    rows = []
    for ra, rb in pairs:
        a, b_ = {r["id"]: bool(r["task_pass"]) for r in ra}, {r["id"]: bool(r["task_pass"]) for r in rb}
        if set(a) != set(b_):
            raise ValueError(f"unpaired task sets, e.g. {sorted(set(a) ^ set(b_))[:3]}")
        b = sum(1 for i in a if a[i] and not b_[i])
        c = sum(1 for i in a if b_[i] and not a[i])
        rows.append((b, c, len(a), (b + c) / (2 * len(a))))
    return rows, sum(r[3] for r in rows) / len(rows)


def power_report(base_records, base_name, pair_records, pair_names):
    rate = np.mean([bool(r["task_pass"]) for r in base_records])
    rows, d = estimate_disc(pair_records)
    lines = [f"Power simulation for H1 (pooled paired test, alpha 0.0125 = Holm's strictest step of four), "
             f"2 families x 150 tasks, 5000 sims, seed 20262."]
    lines += [f"background pair {na} vs {nb}: b={b} c={c} n={n} d={di:.4f}" for (na, nb), (b, c, n, di) in zip(pair_names, rows)]
    lines += [f"d used {d:.4f} (mean of the {len(rows)} pairs' (b + c) / (2n))",
              f"N0 outcomes resampled from {len(base_records)} tasks of {base_name}, base rate {rate:.3f}.",
              "Assumptions: tasks independent; both families share the base outcome distribution; under the arm a "
              "passing task fails with probability d / base rate and a failing task passes with probability "
              "(d + effect) / (1 - base rate), so mean success rises by the effect and about d * n tasks per side "
              "disagree at effect 0.",
              f"power at effect {EFFECT:.2f}: {simulate(base_records, effect=EFFECT, disc=d):.3f}"]
    found = None
    for e in SEARCH:
        pw = simulate(base_records, effect=e, disc=d)
        if pw >= TARGET:
            found = (e, pw)
            break
    if found is None:
        lines.append(f"80% power: not reached for effects {SEARCH[0]:.2f}-{SEARCH[-1]:.2f}")
    else:
        note = " (the smallest effect searched)" if found[0] == SEARCH[0] else ""
        lines.append(f"80% power: reached at effect {found[0]:.2f}{note}, power {found[1]:.3f}")
    return "\n".join(lines) + "\n"


def _read(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--pair", required=True, nargs=2, action="append", metavar=("A", "B"),
                    help="two run files of arms with no expected success difference; repeatable")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    names = [tuple(os.path.basename(p) for p in pair) for pair in a.pair]
    text = power_report(_read(a.base), os.path.basename(a.base), [(_read(x), _read(y)) for x, y in a.pair], names)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
