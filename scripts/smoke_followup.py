"""Smoke follow-up (post-hoc, exploratory; generator-dev, not registered).

Questions raised at the Task 8 checkpoint, answered from the committed smoke run files (study/smoke, commit 338493f):
  A. run-to-run noise: task outcome discordance between arms on tasks where no arm ever refused (treatment identical)
  B. paired task outcomes per arm pair (McNemar b/c) and H2 power by simulation (exact one-sided McNemar)
  C. H1 power by simulation (Wilson lower bound >= 0.24 and D > N2, one-sided Fisher)
  D. recovery split by backstop error class (skipped prerequisite vs other), and D recovery reweighted to backstop's mix
  E. Wilson interval on the generator's skipped-prerequisite share against backstop's 37-45%
  F. wrong actions: per-task concentration, before vs after the first refusal, leave-one-task-out ratio D/N0
Every simulation uses a fixed RNG seed. Usage:
  python -X utf8 scripts/smoke_followup.py --runs study/smoke --pool pools/generator_dev.jsonl --out evidence/outputs/smoke_followup.txt
"""
import argparse
import math
import os
import random
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "study"))
sys.path.insert(0, HERE)
import smoke_report as sr  # noqa: E402

ALPHA_HOLM_FIRST = 0.025   # Holm with two primaries: the stricter of the two tests runs at 0.05/2
H1_FLOOR = 0.24
SIMS = 4000


def wilson(k, n, z=1.959964):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def binom_sf(k, n, p=0.5):
    """P(X >= k), X ~ Bin(n, p)."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def mcnemar_one_sided(b, c):
    """Exact one-sided McNemar p for b > c (b = treatment pass & reference fail)."""
    n = b + c
    return 1.0 if n == 0 else binom_sf(b, n)


def fisher_one_sided(k1, n1, k2, n2):
    """P(X >= k1) under the hypergeometric with margins fixed; tests rate1 > rate2."""
    K, N = k1 + k2, n1 + n2
    tot = math.comb(N, n1)
    return sum(math.comb(K, x) * math.comb(N - K, n1 - x) for x in range(k1, min(K, n1) + 1)) / tot


def any_refusal(rec):
    return any(t["refusals"] for t in rec["turns"])


def pairs(by, a, b):
    ka = {r["id"]: r for r in by[a]}
    kb = {r["id"]: r for r in by[b]}
    ids = sorted(set(ka) & set(kb))
    b10 = sum(1 for i in ids if ka[i]["task_pass"] and not kb[i]["task_pass"])
    b01 = sum(1 for i in ids if kb[i]["task_pass"] and not ka[i]["task_pass"])
    return len(ids), b10, b01


def h2_power(n, p10, p01, rng):
    hits = 0
    for _ in range(SIMS):
        b = c = 0
        for _ in range(n):
            u = rng.random()
            if u < p10:
                b += 1
            elif u < p10 + p01:
                c += 1
        hits += mcnemar_one_sided(b, c) < ALPHA_HOLM_FIRST
    return hits / SIMS


def h1_power(n_tasks, b_per_task, r_d, r_n2, rng):
    hits = 0
    for _ in range(SIMS):
        nd = sum(1 for _ in range(n_tasks) if rng.random() < b_per_task)
        nn = sum(1 for _ in range(n_tasks) if rng.random() < b_per_task)
        kd = sum(1 for _ in range(nd) if rng.random() < r_d)
        kn = sum(1 for _ in range(nn) if rng.random() < r_n2)
        ok = nd > 0 and wilson(kd, nd)[0] >= H1_FLOOR and fisher_one_sided(kd, nd, kn, nn) < ALPHA_HOLM_FIRST
        hits += ok
    return hits / SIMS


def recovery_by_class(recs, tasks):
    out = defaultdict(lambda: [0, 0])
    for r in recs:
        task = tasks[r["id"]]
        for t in sr.clean_trigger_turns(r):
            if t["error_refusals"] >= 1:
                cls = "skipped" if sr.backstop_error_class(t, task) == sr.SKIPPED_BACKSTOP else "other"
                out[cls][0] += bool(t["pass"])
                out[cls][1] += 1
    return out


def wrong_split(rec):
    """Wrong calls before vs at/after the first refusal in the task."""
    before = after = 0
    seen = False
    for t in rec["turns"]:
        first_ref = min((s["step"] for s in t["stops"] if s["decision"] == "refuse"), default=None)
        for c in t["calls"]:
            if not c["wrong"]:
                continue
            if seen or (first_ref is not None and c["step"] > first_ref):
                after += 1
            else:
                before += 1
        seen = seen or first_ref is not None
    return before, after


def f3(x):
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.3f}"


def build(by, tasks):
    L = []
    w = L.append
    rng = random.Random(20261121)
    n_tasks = len(by["N0"])
    w("SMOKE FOLLOW-UP: post-hoc, exploratory; generator-dev smoke (qwen2.5:7b, n=40, seed 1). Not registered.")
    w(f"Simulations: {SIMS} draws each, RNG seed 20261121, alpha {ALPHA_HOLM_FIRST} (Holm first step, two primaries).")
    w("")

    # A
    w("A. RUN-TO-RUN NOISE: tasks where no arm refused anything (N2, D, H all zero refusals), so every arm saw the")
    w("   same treatment; any difference in task outcome is decoding noise (temperature 0.2, one seed)")
    ids = [r["id"] for r in by["N0"]]
    rid = {a: {r["id"]: r for r in by[a]} for a in sr.ARMS}
    quiet = [i for i in ids if not any(any_refusal(rid[a][i]) for a in ("N2", "D", "H"))]
    disc = sum(1 for i in quiet if len({rid[a][i]["task_pass"] for a in sr.ARMS}) > 1)
    pair_disc = sum(1 for i in quiet for a, b in (("N0", "N2"), ("N0", "D"), ("N0", "H"), ("N2", "D"), ("N2", "H"),
                                                  ("D", "H")) if rid[a][i]["task_pass"] != rid[b][i]["task_pass"])
    w(f"  quiet tasks {len(quiet)}/{n_tasks}; with any outcome disagreement across the 4 arms {disc}/{len(quiet)}")
    w(f"  pairwise disagreement rate on quiet tasks: {pair_disc}/{6 * len(quiet)} = "
      f"{f3(pair_disc / (6 * len(quiet)) if quiet else float('nan'))}")
    w("")

    # B
    w("B. PAIRED TASK OUTCOMES (b = first arm passes, second fails; c = reverse; exact one-sided McNemar p)")
    for a, b in (("D", "N0"), ("N2", "N0"), ("D", "N2"), ("H", "N0")):
        n, b10, b01 = pairs(by, a, b)
        w(f"  {a} vs {b}: n {n}, b {b10}, c {b01}, discordant {b10 + b01}/{n} = {f3((b10 + b01) / n)}, "
          f"net {b10 - b01:+d}, p {f3(mcnemar_one_sided(b10, b01))}")
    n, b10, b01 = pairs(by, "D", "N0")
    disc_rate = (b10 + b01) / n
    w(f"  H2 power (D > N0, exact McNemar, one-sided {ALPHA_HOLM_FIRST}); discordance held at the smoke's D-N0 rate "
      f"{f3(disc_rate)}; true gain g sets p10 = (disc+g)/2, p01 = (disc-g)/2")
    for g in (0.03, 0.05, 0.08, 0.10):
        row = []
        for nt in (200, 300, 500, 800):
            row.append(f"n={nt}: {h2_power(nt, (disc_rate + g) / 2, (disc_rate - g) / 2, rng):.2f}")
        w(f"    gain {g:+.2f}: " + ", ".join(row))
    w("")

    # C
    rec = {a: sr.recovery(by[a]) for a in sr.ARMS}
    bpt = rec["D"]["refused"] / n_tasks
    w(f"C. H1 POWER (Wilson lower bound >= {H1_FLOOR} AND one-sided Fisher D > N2 < {ALPHA_HOLM_FIRST})")
    w(f"  refused class-B turns per task in D: {rec['D']['refused']}/{n_tasks} = {f3(bpt)}")
    for rd, rn in ((0.50, 0.15), (0.40, 0.15), (0.35, 0.20), (0.30, 0.15)):
        row = [f"n={nt}: {h1_power(nt, bpt, rd, rn, rng):.2f}" for nt in (100, 200, 300, 500)]
        w(f"    r_D {rd:.2f}, r_N2 {rn:.2f}: " + ", ".join(row))
    w("")

    # D/E
    w("D. RECOVERY BY BACKSTOP ERROR CLASS (refused class-B turns; skipped prerequisite vs every other class)")
    split = {a: recovery_by_class(by[a], tasks) for a in ("N2", "D", "H")}
    for a in ("N2", "D", "H"):
        s, o = split[a]["skipped"], split[a]["other"]
        w(f"  {a}: skipped prerequisite {s[0]}/{s[1]} = {f3(s[0] / s[1] if s[1] else float('nan'))}; "
          f"other {o[0]}/{o[1]} = {f3(o[0] / o[1] if o[1] else float('nan'))}")
    s, o = split["D"]["skipped"], split["D"]["other"]
    if s[1] and o[1]:
        for share in (0.37, 0.41, 0.45):
            w(f"  D recovery reweighted to a skipped-prerequisite share of {share:.2f}: "
              f"{f3(share * s[0] / s[1] + (1 - share) * o[0] / o[1])}")
    w("")
    nn = split["N2"]["skipped"][1] + split["N2"]["other"][1]
    lo, hi = wilson(split["N2"]["skipped"][1], nn)
    w(f"E. SKIPPED-PREREQUISITE SHARE among refused class-B turns in N2: {split['N2']['skipped'][1]}/{nn} = "
      f"{f3(split['N2']['skipped'][1] / nn if nn else float('nan'))}, Wilson 95% [{f3(lo)}, {f3(hi)}] "
      f"(backstop M5: 0.37-0.45)")
    pooled_s = sum(split[a]["skipped"][1] for a in ("N2", "D", "H"))
    pooled_n = sum(split[a]["skipped"][1] + split[a]["other"][1] for a in ("N2", "D", "H"))
    lo, hi = wilson(pooled_s, pooled_n)
    w(f"  pooled over N2, D, H (same tasks, so not independent; descriptive only): {pooled_s}/{pooled_n} = "
      f"{f3(pooled_s / pooled_n)}, Wilson 95% [{f3(lo)}, {f3(hi)}]")
    w("")

    # F
    w("F. WRONG ACTIONS")
    for a in sr.ARMS:
        per = sorted(((sum(1 for t in r["turns"] for c in t["calls"] if c["wrong"]), r["id"]) for r in by[a]),
                     reverse=True)
        bef = aft = 0
        for r in by[a]:
            x, y = wrong_split(r)
            bef += x
            aft += y
        tot = sum(p[0] for p in per)
        top3 = sum(p[0] for p in per[:3])
        w(f"  {a}: total {tot}; top 3 tasks {top3} ({', '.join(f'{i}:{c}' for c, i in per[:3])}); "
          f"before first refusal {bef}, at/after {aft}")
    wr = {a: {r["id"]: sum(1 for t in r["turns"] for c in t["calls"] if c["wrong"]) for r in by[a]} for a in sr.ARMS}
    for a in ("N2", "D"):
        ratios = []
        for drop in ids:
            num = sum(v for i, v in wr[a].items() if i != drop)
            den = sum(v for i, v in wr["N0"].items() if i != drop)
            ratios.append(num / den if den else float("nan"))
        full = sum(wr[a].values()) / sum(wr["N0"].values())
        w(f"  ratio {a}/N0: {f3(full)}; leave-one-task-out range [{f3(min(ratios))}, {f3(max(ratios))}]")
        boots = []
        brng = random.Random(7)
        for _ in range(SIMS):
            smp = [brng.choice(ids) for _ in ids]
            den = sum(wr["N0"][i] for i in smp)
            if den:
                boots.append(sum(wr[a][i] for i in smp) / den)
        boots.sort()
        w(f"    paired task bootstrap 95% [{f3(boots[int(0.025 * len(boots))])}, {f3(boots[int(0.975 * len(boots))])}]")
    w("")

    # G
    fam = Counter(t["family"] for t in tasks.values())
    w(f"G. FAMILY MIX of the 40 smoke tasks: {dict(sorted(fam.items()))}")
    w("")

    # H
    w("H. PRE-TREATMENT DIVERGENCE: executed calls (turn, name, args) before the first refusal anywhere in the task,")
    w("   cut to the shortest arm's prefix; arms grouped by identical prefix. No arm has been treated differently yet,")
    w("   so any split is decoding nondeterminism (arm order is fixed N0, N2, D, H per task)")
    pat = Counter()
    for i in ids:
        pre = {a: pretreatment(rid[a][i]) for a in sr.ARMS}
        m = min(len(p) for p in pre.values())
        groups = defaultdict(list)
        for a in sr.ARMS:
            groups[str(pre[a][:m])].append(a)
        pat[" | ".join(sorted(("+".join(v) for v in groups.values()), key=len, reverse=True))] += 1
    split_tasks = n_tasks - pat.get("+".join(sr.ARMS), 0)
    w(f"  tasks whose pre-treatment prefix differs between arms: {split_tasks}/{n_tasks}")
    for k_, v in pat.most_common():
        w(f"    {v:3d}  {k_}")
    w("")

    # I
    nq = [i for i in ids if i not in quiet]
    w(f"I. DISCORDANCE WITH N0, quiet tasks ({len(quiet)}) vs tasks where some arm refused ({len(nq)})")
    for a in ("N2", "D", "H"):
        b_ = sum(1 for i in nq if rid[a][i]["task_pass"] and not rid["N0"][i]["task_pass"])
        c_ = sum(1 for i in nq if rid["N0"][i]["task_pass"] and not rid[a][i]["task_pass"])
        q_ = sum(1 for i in quiet if rid[a][i]["task_pass"] != rid["N0"][i]["task_pass"])
        w(f"  {a}: refused-somewhere tasks b {b_}, c {c_}; quiet tasks discordant {q_}/{len(quiet)}")
    w("  turns failed with an empty model response (fail_reason empty_turn_model_response): " + ", ".join(
        f"{a} {sum(1 for r in by[a] for t in r['turns'] if t['fail_reason'] == 'empty_turn_model_response')}"
        for a in sr.ARMS))
    w("")

    # J
    w("J. BRANCHED DESIGN (proposal): run one shared trajectory and fork arms only where their gate decisions differ")
    w("   cost estimate from the smoke: quiet tasks cost one N0 run; on other tasks each of N2, D, H adds its elapsed")
    w("   time scaled by its share of calls after its first refusal (upper bound: forks after N2/D agree are counted")
    w("   separately)")
    cur = sum(rid[a][i]["elapsed_s"] for a in sr.ARMS for i in ids)
    new = 0.0
    for i in ids:
        new += rid["N0"][i]["elapsed_s"]
        if i in quiet:
            continue
        for a in ("N2", "D", "H"):
            r = rid[a][i]
            tot = max(1, sum(len(t["calls"]) for t in r["turns"]))
            new += r["elapsed_s"] * max(0, tot - len(pretreatment(r))) / tot
    per_task = new / 60 / n_tasks
    w(f"  current design {cur / 3600:.2f} GPU h for {n_tasks} tasks; branched estimate {new / 3600:.2f} h "
      f"(ratio {new / cur:.2f}); {per_task:.2f} min per task over all arms")
    w("  projected GPU h, branched: " + "; ".join(f"n={k_}: {k_ * per_task / 60:.1f} h" for k_ in (500, 1000, 1500, 2000)))
    w(f"  H2 power, exact one-sided McNemar at {ALPHA_HOLM_FIRST}, by D-N0 discordance rate (branching zeroes quiet-task")
    w("  and pre-treatment discordance; the post-branch rate is not measured here, so a range is shown)")
    for disc in (0.10, 0.15, 0.20):
        for g in (0.03, 0.05):
            row = [f"n={nt}: {h2_power(nt, (disc + g) / 2, (disc - g) / 2, rng):.2f}" for nt in (500, 1000, 1500, 2000)]
            w(f"    disc {disc:.2f}, gain {g:+.2f}: " + ", ".join(row))
    return "\n".join(L) + "\n"


def pretreatment(rec):
    """Executed calls before the first refusal anywhere in the task, as (turn, name, args) tuples."""
    out = []
    for t in rec["turns"]:
        first_ref = min((s["step"] for s in t["stops"] if s["decision"] == "refuse"), default=None)
        for c in t["calls"]:
            if first_ref is not None and c["step"] > first_ref:
                return out
            out.append((t["turn"], c["name"], str(c["args"])))
        if first_ref is not None:
            return out
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="study/smoke")
    ap.add_argument("--pool", default="pools/generator_dev.jsonl")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    recs = sr.load_records(a.runs)
    by = sr.by_arm(recs)
    tasks = sr.load_task_map(a.pool, {r["id"] for r in recs})
    text = build(by, tasks)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
