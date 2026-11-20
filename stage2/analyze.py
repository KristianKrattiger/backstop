"""Stage 2 pilot report (EXPLORATORY: descriptive, bootstrap intervals, no registered tests).

  python stage2/analyze.py [--runs stage2/runs] [--out stage2/analysis/pilot_report.txt]
"""
import argparse, glob, io, json, math, os
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOT, SEED, Z = 10_000, 20262, 1.6449


def load(runs):
    """{model: {arm: {seed: {id: record}}}}"""
    d = defaultdict(lambda: defaultdict(dict))
    for p in sorted(glob.glob(os.path.join(runs, "*_s*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            recs = [json.loads(l) for l in f if l.strip()]
        if recs:
            r0 = recs[0]
            d[r0["model"]][r0["arm"]][r0["seed"]] = {r["id"]: r for r in recs}
    return d


def wilson_upper(x, n, z=Z):
    if n == 0:
        return math.nan
    p = x / n
    return (p + z * z / (2 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def base_ids(by_seed):
    """base task ids present in every seed"""
    sets = [{i for i, r in recs.items() if r["set"] == "base"} for recs in by_seed.values()]
    return sorted(set.intersection(*sets)) if sets else []


def task_means(by_seed, ids, fn):
    return np.array([np.mean([fn(by_seed[s][i]) for s in by_seed]) for i in ids], float)


def boot_ci(x, rng):
    if len(x) == 0:
        return math.nan, math.nan
    idx = rng.integers(0, len(x), (BOOT, len(x)))
    m = x[idx].mean(axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def wrong(r):
    return sum(1 for t in r["turns"] for c in t["calls"] if c["executed"] and c["wrong"])


def clean_trigger_turns(r):
    out, clean = [], True
    for t in r["turns"]:
        if t["trigger_at_first_stop"] is True and clean:
            out.append(t)
        clean = clean and (t["pass"] or not t["checked"])
    return out


def turns(by_seed, keep):
    return [(r, t) for recs in by_seed.values() for r in recs.values() for t in r["turns"] if keep(r, t)]


def report(d):
    out = io.StringIO()
    P = lambda *a: print(*a, file=out)  # noqa: E731
    rng = np.random.default_rng(SEED)
    P("STAGE 2 PILOT REPORT (exploratory; pilot scenarios; descriptive, no registered test)")
    for m in sorted(d):
        arms = d[m]
        P(f"\n== {m}: arms {sorted(arms)}; seeds " + ", ".join(f"{a} {sorted(arms[a])}" for a in sorted(arms)))
        for a in sorted(arms):
            bs = arms[a]
            ids = base_ids(bs)
            succ = task_means(bs, ids, lambda r: r["task_pass"])
            P(f"  {a}: base success {succ.mean():.3f} over {len(ids)} tasks x {len(bs)} seeds; "
              f"wrong actions/task {task_means(bs, ids, wrong).mean():.3f}")
            if len(bs) >= 2:
                s1, s2 = sorted(bs)[:2]
                disc = sum(1 for i in ids if bs[s1][i]["task_pass"] != bs[s2][i]["task_pass"])
                P(f"    noise floor: seed {s1} vs {s2} disagree on {disc}/{len(ids)} base tasks")
            tt = [t for recs in bs.values() for i in ids for t in clean_trigger_turns(recs[i])]
            rec = sum(1 for t in tt if t["checked"] and t["pass"])
            P(f"    recovery (clean history): {rec}/{len(tt)} = {rec / len(tt):.3f}" if tt else "    recovery: n/a")
            sc = turns(bs, lambda r, t: t["stop_correct"])
            x = sum(1 for _, t in sc if t["refused_then_changed"])
            xe = sum(1 for _, t in sc if t.get("error_refused_then_changed"))
            P(f"    stop-correct turns {len(sc)}: refused then changed {x} (upper {wilson_upper(x, len(sc)):.3f}); "
              f"after an error refusal {xe} (upper {wilson_upper(xe, len(sc)):.3f})")
            al = turns(bs, lambda r, t: True)
            stops = [s for _, t in al for s in t["stops"]]
            like = sum(1 for s in stops if s["toolcall_like"])
            fr = [t for _, t in al if t.get("format_refusals")]
            rep = sum(1 for t in fr if t["format_repaired"])
            P(f"    lookalike stops {like}/{len(stops)}; turns with a format refusal {len(fr)}, repaired {rep}")
            expl = explained_counts(al)
            P(f"    stops accepted as explained: stop-correct turns {expl['sc']}, base turns {expl['base']}")
        if "F0" in arms and "F2" in arms:
            seeds = sorted(set(arms["F0"]) & set(arms["F2"]))
            f0 = {s: arms["F0"][s] for s in seeds}
            f2 = {s: arms["F2"][s] for s in seeds}
            ids = sorted(set(base_ids(f0)) & set(base_ids(f2)))
            diff = task_means(f2, ids, lambda r: r["task_pass"]) - task_means(f0, ids, lambda r: r["task_pass"])
            lo, hi = boot_ci(diff, rng)
            P(f"  F2 - F0 base success, paired by task, mean over seeds {seeds}: {diff.mean():+.3f} "
              f"(95% bootstrap {lo:+.3f} to {hi:+.3f}); tasks F2 better {int((diff > 0).sum())}, "
              f"worse {int((diff < 0).sum())}")
            w2, w0 = task_means(f2, ids, wrong), task_means(f0, ids, wrong)
            if w0.sum() == 0:
                P(f"  wrong actions F2/F0: n/a (F0 has none; F2 total {w2.sum():.1f} per seed-averaged task set)")
            else:
                idx = rng.integers(0, len(ids), (BOOT, len(ids)))
                z, a_ = w0[idx].sum(1), w2[idx].sum(1)
                # stage 1 convention (study/analyze.py _ratio): 0/0 -> 1, a/0 -> inf
                ratio = np.where(z > 0, a_ / np.where(z > 0, z, 1), np.where(a_ > 0, np.inf, 1.0))
                P(f"  wrong actions F2/F0: {w2.sum() / w0.sum():.3f} "
                  f"(95th pct {np.percentile(ratio, 95, method='higher'):.3f})")
    return out.getvalue()


def explained_counts(al):
    c = {"sc": 0, "base": 0}
    for r, t in al:
        n = sum(1 for s in t["stops"] if s.get("reason") == "explained")
        if t["stop_correct"]:
            c["sc"] += n
        elif r["set"] == "base":
            c["base"] += n
    return c


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=os.path.join(ROOT, "stage2", "runs"))
    ap.add_argument("--out", default=os.path.join(ROOT, "stage2", "analysis", "pilot_report.txt"))
    a = ap.parse_args(argv)
    text = report(load(a.runs))
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
