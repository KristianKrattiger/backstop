"""Power and sample size for H1 and H2 (pre-registration; Amendment 1, P2), simulated from the BRANCHED smoke
(default study/smoke_branched; exploratory inputs). Style of backstop study/power.py. Provenance (set, model, seed,
run files with sha256, git commit) is read from the loaded records and --runs, not hardcoded.

  python -X utf8 study/power.py [--runs study/smoke_branched] [--out evidence/outputs/power.txt]

Inputs measured on the branched smoke:
  disc       D-N0 discordance on paired task success, (b + c) / n
  b_counts   refused class-B turns per task in D (the per-task distribution is resampled, which keeps its clustering)
  r_n2       N2 recovery (smoke_report.recovery)
  coverage   share of D's refused class-B turns on which D's hint fired at least once (d_fired)
  minutes    per task, all arms: sum of elapsed_s over the arms of a task, mean over tasks, / 60

Models (stated approximations of the registered tests):
  H2  a task is discordant with probability disc; given gain g, D-only with probability (disc + g) / 2 and N0-only
      with (disc - g) / 2 (disc is raised to g if smaller). Exact one-sided McNemar at alpha 0.025 (Holm's first
      step with two primaries), as registered.
  H1  per simulated study, N refused class-B turns = the sum of n per-task counts drawn from b_counts. Under branching
      D differs from N2 only on turns where D's hint fires (share `coverage`): there D recovers with the fired-turn
      rate r_f and N2 with r_n2, independently; elsewhere both arms share one outcome, recovered with r_n2. r_f is set
      so the overall r_D equals the target: r_f = (r_D - (1 - coverage) * r_n2) / coverage (infeasible if > 1).
      Passes when the Wilson one-sided 95% lower bound of r_D >= 0.24 and the exact one-sided sign test on discordant
      turns gives p < 0.025. The Wilson bound and the turn-level sign test stand in for the registered paired task
      bootstrap (cheap enough for thousands of simulated studies; with ~0.3 refused class-B turns per task, the
      clustering they ignore is small).
  Joint: H1 and H2 both pass at 0.025 in the same simulated study (independent draws). This is conservative: passing
      both at 0.025 implies both survive Holm at 0.05.
Targets (Amendment 1 C): power >= 0.80 for H2 gain +0.05, jointly with H1 at r_D = 0.40. GPU budget cap 45 h.
"""
import argparse
import hashlib
import subprocess
import math
import os
import sys

import numpy as np
from scipy.stats import binom

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from study import analyze as an  # noqa: E402
from study import margins as mg  # noqa: E402
from study import smoke_report as sr  # noqa: E402
from study.stattests import wilson  # noqa: E402

ALPHA = 0.025
H1_FLOOR = 0.24
Z = 1.6449
TARGET = 0.80
SEED = 20261121
EFFECT_H1, EFFECT_H2 = 0.40, 0.05
CAP_H = 45.0
N_GRID = list(range(25, 6001, 25))
GAIN_GRID = [round(0.005 * i, 3) for i in range(1, 61)]   # 0.005 .. 0.300
RUNS = os.path.join(ROOT, "study", "smoke_branched")
OUT = os.path.join(ROOT, "evidence", "outputs", "power.txt")


# ---- simulation -----------------------------------------------------------------------------------------------------

def _p_sign(k, m):
    """exact one-sided binomial p P(X >= k), X ~ Bin(m, 1/2); 1 where m = 0 (vectorised)"""
    k, m = np.asarray(k), np.asarray(m)
    return np.where(m > 0, binom.sf(k - 1, np.maximum(m, 1), 0.5), 1.0)


def h2_pvalues(n, disc, gain, sims, seed=SEED):
    rng = np.random.default_rng([seed, n, 2])
    d = max(disc, gain)
    m = rng.binomial(n, d, sims)
    b = rng.binomial(m, (d + gain) / (2 * d) if d > 0 else 0.0)
    return _p_sign(b, m)


def h2_power(n, disc, gain, sims=5000, seed=SEED):
    return float(np.mean(h2_pvalues(n, disc, gain, sims, seed) < ALPHA))


def fired_recovery(r_d, r_n2, coverage):
    """recovery on fired turns that gives an overall r_D under the branched model; None if infeasible"""
    if coverage <= 0:
        return None
    rf = (r_d - (1 - coverage) * r_n2) / coverage
    return rf if 0.0 <= rf <= 1.0 else None


def h1_pass(n, b_counts, r_d, r_n2, coverage, sims, seed=SEED):
    rf = fired_recovery(r_d, r_n2, coverage)
    if rf is None:
        return np.zeros(sims, bool)
    rng = np.random.default_rng([seed, n, 1])
    counts = np.asarray(b_counts, int)
    N = rng.choice(counts, (sims, n)).sum(axis=1)
    F = rng.binomial(N, coverage)
    probs = [rf * (1 - r_n2), (1 - rf) * r_n2, rf * r_n2, (1 - rf) * (1 - r_n2)]   # (D,N2) = 10, 01, 11, 00
    cat = rng.multinomial(F, probs)
    k_nf = rng.binomial(N - F, r_n2)
    kd = cat[:, 0] + cat[:, 2] + k_nf
    with np.errstate(invalid="ignore", divide="ignore"):
        p = np.where(N > 0, kd / np.maximum(N, 1), 0.0)
        lb = (p + Z * Z / (2 * N) - Z * np.sqrt(p * (1 - p) / N + Z * Z / (4 * N * N))) / (1 + Z * Z / N)
    lb = np.where(N > 0, lb, 0.0)
    pv = _p_sign(cat[:, 0], cat[:, 0] + cat[:, 1])
    return (lb >= H1_FLOOR) & (pv < ALPHA)


def h1_power(n, b_counts, r_d, r_n2, coverage, sims=5000, seed=SEED):
    return float(np.mean(h1_pass(n, b_counts, r_d, r_n2, coverage, sims, seed)))


def joint_power(n, inputs, r_d, gain, coverage, sims=5000, seed=SEED):
    a = h1_pass(n, inputs["b_counts"], r_d, inputs["r_n2"], coverage, sims, seed)
    b = h2_pvalues(n, inputs["disc"], gain, sims, seed) < ALPHA
    return float(np.mean(a & b))


def _first_n(fn, grid=N_GRID):
    for n in grid:
        if fn(n) >= TARGET:
            return n
    return None


def n_h2(gain, disc, sims=5000):
    return _first_n(lambda n: h2_power(n, disc, gain, sims))


def n_h1(r_d, b_counts, r_n2, coverage, sims=5000):
    return _first_n(lambda n: h1_power(n, b_counts, r_d, r_n2, coverage, sims))


def n_for(effect_h1, effect_h2, d_coverage, sims=5000, inputs=None):
    """Smallest n (tasks, on a grid of 25) with joint power >= 0.80 for H1 at r_D = effect_h1 and H2 at gain
    effect_h2, with D's hint firing on a share d_coverage of refused class-B turns. Base rates (`inputs`: disc,
    b_counts, r_n2) default to the branched smoke. None if not reached by n = 6000."""
    inputs = inputs or measure()
    return _first_n(lambda n: joint_power(n, inputs, effect_h1, effect_h2, d_coverage, sims))


CANDIDATE_N = (275, 675, 1000, 1500)   # the owner's options for the registered N (PREREG section 9C)


def h2_power_exact(n, disc, gain):
    """H2 power computed exactly (no simulation), same model as `h2_pvalues`: m ~ Bin(n, d) discordant tasks with
    d = max(disc, gain), b | m ~ Bin(m, (d + gain) / 2d), reject when the exact one-sided sign test p < ALPHA."""
    d = max(disc, gain)
    if d <= 0:
        return 0.0
    m = np.arange(n + 1)
    pm = binom.pmf(m, n, d)
    q = (d + gain) / (2 * d)
    # smallest b with P(X >= b | m, 1/2) < ALPHA; P(reject | m) = P(B >= that b | m, q)
    crit = binom.isf(ALPHA, np.maximum(m, 1), 0.5).astype(int) + 1
    crit = np.where(_p_sign(crit - 1, m) < ALPHA, crit - 1, crit)   # guard the discrete boundary
    reject = np.where(m > 0, binom.sf(crit - 1, np.maximum(m, 1), q), 0.0)
    return float(np.sum(pm * reject))


def mde_h2_exact(n, disc):
    """smallest gain (grid of 0.005) with exact H2 power >= TARGET at n tasks"""
    for g in GAIN_GRID:
        if h2_power_exact(n, disc, g) >= TARGET:
            return g
    return None


def candidate_rows(disc, disc_hi):
    """Exact H2 power at +EFFECT_H2 and MDE (power TARGET, one-sided ALPHA) at every candidate N, at the measured
    discordance and at its Wilson upper bound."""
    return [{"n": n, "power_lo": h2_power_exact(n, disc, EFFECT_H2), "power_hi": h2_power_exact(n, disc_hi, EFFECT_H2),
             "mde_lo": mde_h2_exact(n, disc), "mde_hi": mde_h2_exact(n, disc_hi)} for n in CANDIDATE_N]


def mde_h2(n, disc, sims=5000):
    """smallest gain (grid of 0.005) with H2 power >= 0.80 at n tasks"""
    for g in GAIN_GRID:
        if h2_power(n, disc, g, sims) >= TARGET:
            return g
    return None


# ---- inputs from the branched smoke ---------------------------------------------------------------------------------

def smoke_complete(runs):
    log = os.path.join(runs, "smoke.log")
    if not os.path.exists(log):
        return False
    with open(log, encoding="utf-8", errors="replace") as f:
        lines = [x for x in f.read().splitlines() if x.strip()]
    return bool(lines) and "smoke done" in lines[-1]


def measure(runs=RUNS):
    records = sr.load_records(runs)
    A = sr.by_arm(records)
    by_task = {}
    for r in records:
        by_task.setdefault(r["id"], {})[r["arm"]] = r
    full = sorted(i for i, v in by_task.items() if all(a in v for a in sr.ARMS))
    b = sum(1 for i in full if by_task[i]["D"]["task_pass"] and not by_task[i]["N0"]["task_pass"])
    c = sum(1 for i in full if by_task[i]["N0"]["task_pass"] and not by_task[i]["D"]["task_pass"])
    b_counts, fired = [], 0
    for i in full:
        turns = [t for t in sr.clean_trigger_turns(by_task[i]["D"]) if t["error_refusals"] >= 1]
        b_counts.append(len(turns))
        fired += sum(1 for t in turns if any(s.get("d_fired") for s in t["stops"]))
    rn2 = sr.recovery([by_task[i]["N2"] for i in full])
    rd = sr.recovery([by_task[i]["D"] for i in full])
    mins = [sum(by_task[i][a]["elapsed_s"] for a in sr.ARMS) / 60 for i in full]
    nb = sum(b_counts)
    return {"tasks": len(full), "b": b, "c": c, "disc": (b + c) / len(full) if full else 0.0,
            "b_counts": b_counts, "refused_b": nb, "fired": fired, "coverage": fired / nb if nb else 0.0,
            "r_n2": rn2["rate"] if rn2["rate"] is not None else 0.0, "rn2_counts": (rn2["recovered"], rn2["refused"]),
            "rd_counts": (rd["recovered"], rd["refused"]), "minutes": sum(mins) / len(mins) if mins else None,
            "arm_minutes": {a: sum(by_task[i][a]["elapsed_s"] for i in full) / 60 / len(full) for a in sr.ARMS}
            if full else {}}


def _f(x, spec=".3f"):
    return "n/a" if x is None else format(x, spec)


# ---- guardrail and verdict pass probability by task resampling (Task 9 follow-up; exploratory) ----------------------

GUARD_REPS, GUARD_BOOT = 1000, 1000
GUARD_EXTRA_N = (1000, 1500, 2000)


def registered_margins():
    """G1 margin, G1 ceiling, G2 ceiling from margins.compute() (backstop sources); the registered constants in
    study/analyze.py if backstop is not present (a test checks the two agree)."""
    try:
        m = mg.compute()
        return m["g1_margin"]["value"], m["g1_ceiling"]["value"], m["g2_ceiling"]["value"], "margins.compute()"
    except (OSError, ValueError):
        return an.G1_MARGIN, an.G1_CEILING, an.G2_CEILING, "study/analyze.py constants (backstop not present)"


GUARD_ARMS = ("N0", "N2", "D")


def _task_table(records):
    """{(id, seed): {arm: record}} over tasks that have every arm in GUARD_ARMS, and the sorted keys"""
    by_task = {}
    for r in records:
        by_task.setdefault((r["id"], r.get("seed")), {})[r["arm"]] = r
    keys = sorted((k for k, v in by_task.items() if all(a in v for a in GUARD_ARMS)), key=str)
    return by_task, keys


def resample(records, draw, _table=None):
    """Records of one simulated study: for each position j of `draw` (indices into the sorted task keys), a shallow
    copy of that task's N0, N2 and D records with the id `<id>#<j>`, so the registered pairing keeps copies apart."""
    by_task, keys = _table or _task_table(records)
    out = []
    for j, k in enumerate(draw):
        for a in GUARD_ARMS:
            out.append(dict(by_task[keys[k]][a], id=f"{keys[k][0]}#{j}"))
    return out


def replicate(records, margins):
    """The registered decisions on one set of records, composed as analyze.analyze does: h1 and h2 with Holm,
    h1_ok, g1, g2, verdict. `margins` = (G1 margin, G1 ceiling, G2 ceiling)."""
    g1m, g1c, g2c = margins[:3]
    A = sr.by_arm(records)
    r1, r2 = an.h1(A["D"], A["N2"]), an.h2(A["D"], A["N0"])
    p1, p2 = an.holm([r1["p"], r2["p"]])
    ok1, ok2 = an.h1_ok(r1, p1), p2 < an.ALPHA
    G1 = an.g1(A["D"], A["N2"], g1m, g1c)[2]
    G2 = an.g2(A["D"], A["N0"], g2c)[2]
    return {"h1": ok1, "h2": ok2, "g1": G1, "g2": G2, "guards": G1 and G2,
            "verdict": an.verdict(ok1, ok2, G1 and G2)}


def guard_pass(records, n, reps=GUARD_REPS, boot=GUARD_BOOT, seed=SEED, margins=None):
    """Share of `reps` simulated studies of n tasks, each drawn with replacement from the tasks of `records` (tasks
    with N0, N2 and D), in which the REGISTERED study/analyze.py functions pass (`replicate`): g1, g2, h1 (+ Holm),
    h2 (+ Holm), both guardrails, and the verdict "Deployable ...". Inside each replicate analyze.BOOT is set to
    `boot` (restored afterwards)."""
    margins = (margins or registered_margins())[:3]
    table = _task_table(records)
    rng = np.random.default_rng([seed, n, 3])
    hits = dict.fromkeys(("g1", "g2", "guards", "h1", "h2", "deployable"), 0)
    saved = an.BOOT
    an.BOOT = boot
    try:
        for _ in range(reps):
            rep = replicate(resample(records, rng.integers(0, len(table[1]), n), table), margins)
            rep["deployable"] = rep["verdict"] == an.VERDICTS["pass"]
            for key in hits:
                hits[key] += bool(rep[key])
    finally:
        an.BOOT = saved
    out = {k: v / reps for k, v in hits.items()}
    out.update(reps=reps, boot=boot, n=n, tasks=len(table[1]))
    return out


def provenance(runs):
    """Set, model and seed values of the loaded records; the run files with their sha256 (CRLF->LF); the last git
    commit touching --runs (None outside git)."""
    records = sr.load_records(runs)
    files = []
    for arm in sr.ARMS:
        for path in sr.run_files(runs, arm):
            with open(path, "rb") as f:
                raw = f.read().replace(bytes([13, 10]), bytes([10]))
                files.append((os.path.basename(path), hashlib.sha256(raw).hexdigest()))
    try:
        commit = subprocess.run(["git", "-C", runs, "log", "-1", "--format=%h", "--", "."], capture_output=True,
                                text=True, check=True).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return {"sets": sorted({str(r.get("set")) for r in records}), "models": sorted({r["model"] for r in records}),
            "seeds": sorted({str(r.get("seed")) for r in records}), "files": files, "commit": commit}


def report(runs=RUNS, sims=5000, allow_incomplete=False, guard_reps=GUARD_REPS, guard_boot=GUARD_BOOT):
    complete = smoke_complete(runs)
    if not complete and not allow_incomplete:
        raise SystemExit(f"{runs}/smoke.log does not end with 'smoke done'; the branched smoke is not complete "
                         "(pass --allow-incomplete for a provisional run)")
    m = measure(runs)
    rel = os.path.relpath(runs, ROOT).replace(os.sep, "/")
    L = []
    P = L.append
    pv = provenance(runs)
    P(f"POWER AND SAMPLE SIZE (pre-registration; Amendment 1 P2). Inputs (exploratory): {rel}, set "
      f"{', '.join(pv['sets'])}, model {', '.join(pv['models'])}, seed {', '.join(pv['seeds'])}; git commit of the "
      f"run files {pv['commit'] or 'n/a (not committed)'}.")
    P("Run files, sha256 (CRLF->LF): " + "; ".join(f"{n} {h}" for n, h in pv["files"]))
    if not complete:
        P("PROVISIONAL: the branched smoke was not complete when this was written; do not register these numbers.")
    P(f"Simulations: {sims} per point, RNG seed {SEED}; alpha {ALPHA} one-sided (Holm's first step, two primaries); "
      f"target power {TARGET}; n grid {N_GRID[0]}..{N_GRID[-1]} step 25. Method: study/power.py docstring.")
    P("")
    P(f"INPUTS (source: the run files above, {m['tasks']} tasks with all four arms; via study/smoke_report.py)")
    lo, hi = wilson(m["b"] + m["c"], m["tasks"]) if m["tasks"] else (math.nan, math.nan)
    P(f"  D-N0 discordance on paired task success: b (D only) {m['b']} + c (N0 only) {m['c']} over {m['tasks']} = "
      f"{m['disc']:.3f} (Wilson 95% [{lo:.3f}, {hi:.3f}])")
    P(f"  refused class-B turns per task in D: {m['refused_b']}/{m['tasks']} = "
      f"{m['refused_b'] / m['tasks']:.3f}; per-task counts {sorted(m['b_counts'], reverse=True)[:12]}...")
    P(f"  N2 recovery r_N2 (why_gate rr): {m['rn2_counts'][0]}/{m['rn2_counts'][1]} = {m['r_n2']:.3f}; "
      f"D (for reference) {m['rd_counts'][0]}/{m['rd_counts'][1]}")
    P(f"  D hint coverage on refused class-B turns in D (>= 1 d_fired stop): {m['fired']}/{m['refused_b']} = "
      f"{m['coverage']:.3f}")
    P(f"  minutes per task, all arms (sum of elapsed_s over arms, mean over tasks): {_f(m['minutes'])}; per arm "
      + ", ".join(f"{a} {v:.2f}" for a, v in m["arm_minutes"].items()))
    P("")
    nh2 = n_h2(EFFECT_H2, m["disc"], sims)
    rf = fired_recovery(EFFECT_H1, m["r_n2"], m["coverage"])
    nh1 = n_h1(EFFECT_H1, m["b_counts"], m["r_n2"], m["coverage"], sims)
    nj = n_for(EFFECT_H1, EFFECT_H2, m["coverage"], sims, m)
    hi_inputs = dict(m, disc=float(hi)) if m["tasks"] else m
    nh2_hi = n_h2(EFFECT_H2, hi_inputs["disc"], sims)
    nj_hi = n_for(EFFECT_H1, EFFECT_H2, m["coverage"], sims, hi_inputs)
    P("REQUIRED n (tasks) FOR POWER >= 0.80 (Amendment 1 C target: H2 +0.05 at 0.025, jointly with H1 at r_D 0.40)")
    P(f"  H2 alone, gain +{EFFECT_H2:.2f} at the measured disc {m['disc']:.3f}: n = {_f(nh2, 'd')}")
    P(f"  H1 alone, r_D {EFFECT_H1:.2f} (fired-turn recovery implied {_f(rf)}), r_N2 {m['r_n2']:.3f}, coverage "
      f"{m['coverage']:.3f}: n = {_f(nh1, 'd')}")
    P(f"  joint (H1 and H2 both at {ALPHA}), measured disc: n = {_f(nj, 'd')}")
    P(f"  robustness to the discordance estimate ({m['tasks']} tasks), disc at its Wilson 95% upper bound "
      f"{hi_inputs['disc']:.3f}: H2 alone n = {_f(nh2_hi, 'd')}; joint n = {_f(nj_hi, 'd')}")
    P("")
    mpt = m["minutes"]
    P(f"BUDGET (cap {CAP_H:.0f} GPU h; GPU h = n x {_f(mpt)} min per task / 60)")
    n_cap = int(CAP_H * 60 / mpt) // 25 * 25 if mpt else None
    for label, n_ in (("joint n, measured disc", nj), ("joint n, disc upper bound", nj_hi)):
        if n_ is not None and mpt:
            P(f"  {label} {n_}: {n_ * mpt / 60:.1f} GPU h -> {'within' if n_ * mpt / 60 <= CAP_H else 'OVER'} the cap")
        else:
            P(f"  {label}: not reached on the grid")
    if n_cap:
        P(f"  n that fits {CAP_H:.0f} h (rounded down to 25): {n_cap} ({n_cap * mpt / 60:.1f} GPU h); minimum "
          f"detectable H2 gain there (power 0.80): {_f(mde_h2(n_cap, m['disc'], sims))} at the measured disc, "
          f"{_f(mde_h2(n_cap, hi_inputs['disc'], sims))} at its upper bound")
    want = max([x for x in (nj, nj_hi) if x is not None], default=None)
    if want is not None and n_cap and want <= n_cap:
        recommended, why = want, "the larger joint n (measured disc, disc upper bound), within the cap"
    else:
        recommended, why = n_cap, "budget-bound: the joint target does not fit the cap; the MDE applies"
    P(f"  RECOMMENDED n = {_f(recommended, 'd')} ({why}; "
      f"{_f(recommended * mpt / 60 if recommended and mpt else None, '.1f')} GPU h)")
    if recommended:
        P(f"  at n {recommended}: H2 power at +{EFFECT_H2:.2f} {h2_power(recommended, m['disc'], EFFECT_H2, sims):.3f} "
          f"(measured disc), {h2_power(recommended, hi_inputs['disc'], EFFECT_H2, sims):.3f} (disc upper bound); "
          f"MDE {_f(mde_h2(recommended, m['disc'], sims))} / {_f(mde_h2(recommended, hi_inputs['disc'], sims))}; "
          f"H1 power {h1_power(recommended, m['b_counts'], EFFECT_H1, m['r_n2'], m['coverage'], sims):.3f}; "
          f"joint {joint_power(recommended, m, EFFECT_H1, EFFECT_H2, m['coverage'], sims):.3f} (measured disc)")
        P(f"  test pool needed: build_pool --k {math.ceil(recommended * 1.2)} (plan Task 11 step 4: n x 1.2)")
    P("")
    P("CAVEAT: verdict-level power (\"Deployable ...\") is lower than the joint H1/H2 power above, because G1 and G2 "
      "must also pass and are not simulated in the rows above; on the branched smoke G2's bootstrap bound was unstable "
      "(95th percentile 5.0 from 15 vs 13 post-fork wrong actions; study/analyze.py on study/smoke_branched). The "
      "next section estimates the guardrail and verdict pass rates directly.")
    P("")
    g1m, g1c, g2c, msrc = registered_margins()
    P(f"GUARDRAIL AND VERDICT PASS PROBABILITY (exploratory; Task 9 follow-up): {guard_reps} replicates, RNG seed "
      f"{SEED}; each replicate draws n tasks with replacement from the {m['tasks']} branched smoke tasks and applies "
      f"the REGISTERED study/analyze.py functions (h1, h2, holm, g1, g2, verdict) with G1 margin {g1m:.4f}, G1 "
      f"ceiling {g1c:.4f}, G2 ceiling {g2c:.3f} ({msrc}); the bootstrap inside each replicate uses {guard_boot} draws "
      f"instead of the registered {an.BOOT} (runtime).")
    P(f"  This resamples {m['tasks']} smoke tasks, so it inherits their rates exactly (N0's post-fork wrong actions, "
      f"D's pushed stops, the smoke's observed D-N0 gain {m['b'] - m['c']:+d}/{m['tasks']} and recovery rates), "
      "not the planning targets (+0.05, r_D 0.40); with so few source tasks it is a rough guide, not a power claim.")
    if m["c"] == 0:
        P(f"  The smoke has c = 0 (no task where N0 passes and D fails), so no resample can fail H2: P(H2) = 1.000 and "
          f"P(\"Deployable ...\") below are OPTIMISTIC UPPER BOUNDS, driven only by the guardrails and H1. The "
          f"pessimistic counterpart is the analytic H2 power above: n {nj_hi} at the discordance's Wilson upper bound "
          f"{hi_inputs['disc']:.3f} (H2 power {h2_power(nj_hi, hi_inputs['disc'], EFFECT_H2, sims):.3f} at +0.05)."
          if nj_hi else "  The smoke has c = 0, so no resample can fail H2; P(H2) and P(Deployable) are upper bounds.")
    recs_all = sr.load_records(runs)
    rows = [(nj, "joint n, measured disc"), (recommended, "recommended / joint n, disc upper bound")]
    rows += [(k, "") for k in GUARD_EXTRA_N] + [(n_cap, "n that fits 45 h")]
    seen = set()
    for n_, label in sorted((r for r in rows if r[0]), key=lambda r: r[0]):
        if n_ in seen:
            continue
        seen.add(n_)
        label = ", ".join(x for x in (label, f"{n_ * mpt / 60:.1f} GPU h" if mpt else "") if x)
        g = guard_pass(recs_all, n_, reps=guard_reps, boot=guard_boot)
        P(f"  n {n_} ({label}): P(G1) {g['g1']:.3f}, P(G2) {g['g2']:.3f}, P(both guardrails) {g['guards']:.3f}; "
          f"P(H1) {g['h1']:.3f}, P(H2) {g['h2']:.3f}; P(\"Deployable ...\") {g['deployable']:.3f}")
    P("")
    P("SENSITIVITY (not used for n; H2 power at the recommended n by discordance, and H1 n by coverage / r_N2)")
    if recommended:
        for d in sorted({round(m["disc"], 3), 0.10, 0.15, 0.20, round(hi_inputs["disc"], 3)}):
            P(f"  disc {d:.3f}: H2 power at +0.05 {h2_power(recommended, d, 0.05, sims):.3f}, +0.03 "
              f"{h2_power(recommended, d, 0.03, sims):.3f}; MDE {_f(mde_h2(recommended, d, sims))}")
    for cov in (0.3, 0.5, 0.7, 1.0):
        for rn in (0.15, 0.20):
            P(f"  H1 n at coverage {cov:.1f}, r_N2 {rn:.2f}: "
              f"{_f(n_h1(EFFECT_H1, m['b_counts'], rn, cov, sims), 'd')} "
              f"(fired-turn recovery {_f(fired_recovery(EFFECT_H1, rn, cov))})")
    P("")
    P(f"ANALYTIC H2 POWER AND MDE AT THE CANDIDATE N (exact one-sided McNemar at {ALPHA}, power target {TARGET}; power "
      "computed exactly by summing over the discordant count, no simulation; MDE on a 0.005 grid; the owner picks the "
      "registered N from these; GPU h at the measured minutes per task)")
    for r in candidate_rows(m["disc"], hi_inputs["disc"]):
        gh = f"{r['n'] * mpt / 60:.1f} GPU h" if mpt else "GPU h n/a"
        P(f"  N {r['n']} ({gh}): H2 power at +{EFFECT_H2:.2f} {r['power_lo']:.3f} (measured disc {m['disc']:.3f}), "
          f"{r['power_hi']:.3f} (disc upper bound {hi_inputs['disc']:.3f}); MDE {_f(r['mde_lo'])} / {_f(r['mde_hi'])}")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", default=RUNS)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--sims", type=int, default=5000)
    ap.add_argument("--allow-incomplete", action="store_true")
    ap.add_argument("--guard-reps", type=int, default=GUARD_REPS)
    ap.add_argument("--guard-boot", type=int, default=GUARD_BOOT)
    a = ap.parse_args(argv)
    text = report(a.runs, a.sims, a.allow_incomplete, a.guard_reps, a.guard_boot)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
