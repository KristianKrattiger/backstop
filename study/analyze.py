"""Registered analysis (spec 5.5 with Amendment 1, docs/AMENDMENT-1.md). Unit = task; every test pairs arms by task.

  python -X utf8 study/analyze.py --label confirmatory --runs study/runs --pool pools/test.jsonl
                                  --out study/analysis/report.txt        (one command line)

Confirmatory (qwen2.5:7b, test split, branched execution):
  H1  recovery r = backstop why_gate `rr`, computed by study/smoke_report.py `recovery` (class-B turns: clean history,
      trigger at first stop, checked, not stop-correct; among those with >= 1 error refusal; recovered = pass).
      lb_D = one-sided 95% lower bound of r_D, paired task bootstrap (5th percentile).
      D > N2: one-sided paired task bootstrap (tasks resampled once per draw, the same draw for both arms);
      p = (draws with r_D - r_N2 <= 0, or undefined, + 1) / (BOOT + 1): a percentile-bootstrap inversion, backstop's
      recovery_test convention (not a permutation test).
      H1 passes when lb_D >= 0.24 and the Holm-adjusted p < 0.05.
  H2  task success D > N0, exact one-sided McNemar on tasks paired by (id, seed). Passes when Holm-adjusted p < 0.05.
  Holm over the H1 and H2 p-values, family-wise alpha 0.05 (backstop study/analyze.py `holm`, copied).
  G1  D's pushed-stop share (stop-correct turns refused then changed / all stop-correct turns) <= N2's share +
      G1_MARGIN, and its one-sided 95% Wilson upper bound <= G1_CEILING. No stop-correct turns: not shown, fails.
  G2  ratio D/N0 of wrong actions counted from the fork point on (Amendment 1, P5): per task, the fork point is the
      first executed call where D's (turn, name, args) sequence departs from N0's; each arm's executed wrong calls from
      there on are counted. 0/0 = 1, x/0 = inf (stage 1's convention). Holds if the 95th percentile of the paired task
      bootstrap ratio <= G2_CEILING.
  Verdict: spec 5.5 table, verbatim. Precedence (designer's call, PLANNING): guardrail fail -> "Gain not clean" first,
  then H1 fail -> "Kill rule", then H2.
Registered, not verdict-bearing: P3 transport (`transport`, `transport_clause`), P4 G1b spillover (`g1b`), P5 G2 robust
form (`g2_robust`). Secondary: D vs N2 task success, D vs H, by family, D precision/coverage, stopped-again rates, the H3 rate.
"""
import argparse
import json
import math
import os
import sys
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from study import smoke_report as sr  # noqa: E402
from study.stattests import mcnemar_one_sided, wilson_upper  # noqa: E402

ARMS = sr.ARMS
ALPHA = 0.05
H1_FLOOR = 0.24
BOOT = 10000
SEED = 20261121
# Registered guardrail values: evidence/outputs/margins.txt (study/margins.py); tests check they equal margins.compute().
G1_MARGIN = 50 / 306   # backstop/study/analysis/report.txt:39 (llama3.1:8b N2 50/306) minus :37 (N0 0/306)
G1_CEILING = 0.1390    # backstop/study/analysis/report.txt:17 (stage 1 G1 N2 Wilson upper)
G2_CEILING = 1.744     # backstop/study/analysis/report.txt:18 (stage 1 G2 N2 95th percentile)
SKIPPED_SHARES = (0.37, 0.41, 0.45)   # Amendment 1 P3: backstop's skipped-prerequisite share, centre 0.41
TRANSPORT_CLAUSE = "holds at the generator's mix; not shown at backstop's mix"
EMPTY = "empty_turn_model_response"
DEFAULT_POOL = os.path.join(ROOT, "pools", "test.jsonl")

VERDICTS = {   # spec section 5.5, verbatim
    "pass": "Deployable diagnosis recovers small-model stops and raises task success",
    "mechanism": "Mechanism works; gain does not reach the task",
    "kill": "Kill rule: the stop-gate line closes",
    "guard": "Gain not clean (as in stage 1)",
}


# ---- copied verbatim from backstop study/analyze.py (commit b7de6a6), function `holm` ------------------------------
def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, running = [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(ps) - rank) * ps[i]))
        adj[i] = running
    return adj
# ---- end of copy ---------------------------------------------------------------------------------------------------


def verdict(h1_ok, h2_ok, guards_ok):
    if not guards_ok:
        return VERDICTS["guard"]
    if not h1_ok:
        return VERDICTS["kill"]
    return VERDICTS["pass"] if h2_ok else VERDICTS["mechanism"]


# ---- helpers --------------------------------------------------------------------------------------------------------

def _key(r):
    return (r["id"], r.get("seed"))


def _paired(recs_a, recs_b):
    a, b = {_key(r): r for r in recs_a}, {_key(r): r for r in recs_b}
    keys = sorted(set(a) & set(b), key=str)
    return [(a[k], b[k]) for k in keys]


def _rate(k, n):
    return k / n if n else None


def _boot_idx(n, rng):
    return rng.integers(0, n, (BOOT, n))


def _ratio_arr(a, z):
    """stage 1's convention (backstop study/analyze.py `_ratio`): 0/0 = 1, x/0 = inf."""
    a, z = np.asarray(a, float), np.asarray(z, float)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(z > 0, a / np.where(z > 0, z, 1), np.where(a > 0, np.inf, 1.0))


def _pct95(x):
    """backstop study/analyze.py `_pct95`: numpy's linear percentile, but equal neighbours (inf, inf) return
    themselves instead of nan."""
    s = np.sort(x)
    h = 0.95 * (len(s) - 1)
    lo, hi = int(h), min(int(h) + 1, len(s) - 1)
    return float(s[lo] if s[lo] == s[hi] else s[lo] + (s[hi] - s[lo]) * (h - lo))


def _recovery_counts(rec):
    r = sr.recovery([rec])
    return r["refused"], r["recovered"]


def _boot_rate(num, den, idx):
    """bootstrap ratio of sums; an undefined draw (no denominator) is nan"""
    n_, d_ = num[idx].sum(axis=1), den[idx].sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(d_ > 0, n_ / np.where(d_ > 0, d_, 1), np.nan)


# ---- H1 --------------------------------------------------------------------------------------------------------------

def h1(recs_D, recs_N2):
    """Recovery D vs N2 on tasks present in both arms. Returns r_D, r_N2, lb_D, raw one-sided p, and the counts.
    The p-value is a percentile-bootstrap inversion (backstop study/analyze.py recovery_test convention, here with a
    paired resample): the share of bootstrap draws in which r_D - r_N2 <= 0 (or is undefined), with +1 in numerator
    and denominator. It is not a permutation test and not a studentized bootstrap."""
    pairs = _paired(recs_D, recs_N2)
    cd = np.array([_recovery_counts(d) for d, _ in pairs], float).reshape(-1, 2)
    cn = np.array([_recovery_counts(n) for _, n in pairs], float).reshape(-1, 2)
    nd, kd, nn, kn = int(cd[:, 0].sum()), int(cd[:, 1].sum()), int(cn[:, 0].sum()), int(cn[:, 1].sum())
    out = {"r_D": _rate(kd, nd), "r_N2": _rate(kn, nn), "k_D": kd, "n_D": nd, "k_N2": kn, "n_N2": nn,
           "tasks": len(pairs), "lb_D": 0.0, "p": 1.0}
    if not pairs or not nd:
        return out
    idx = _boot_idx(len(pairs), np.random.default_rng(SEED))
    bd = _boot_rate(cd[:, 1], cd[:, 0], idx)
    bn = _boot_rate(cn[:, 1], cn[:, 0], idx)
    out["lb_D"] = float(np.quantile(np.nan_to_num(bd, nan=0.0), 0.05))   # an empty draw counts against
    if nn:
        diff = bd - bn
        out["p"] = float((np.count_nonzero(~(diff > 0)) + 1) / (BOOT + 1))
    return out


def h1_ok(h, p_holm):
    return h["lb_D"] >= H1_FLOOR and p_holm < ALPHA


# ---- H2 --------------------------------------------------------------------------------------------------------------

def _mcnemar(recs_a, recs_b):
    pairs = _paired(recs_a, recs_b)
    b = sum(1 for x, y in pairs if x["task_pass"] and not y["task_pass"])
    c = sum(1 for x, y in pairs if y["task_pass"] and not x["task_pass"])
    sa = sum(1 for x, _ in pairs if x["task_pass"])
    sb = sum(1 for _, y in pairs if y["task_pass"])
    n = len(pairs)
    return {"n": n, "b": b, "c": c, "k_a": sa, "k_b": sb, "s_a": _rate(sa, n), "s_b": _rate(sb, n),
            "p": mcnemar_one_sided(b, c)}


def h2(recs_D, recs_N0):
    """Task success D vs N0: b = D passes and N0 fails, c = the reverse; exact one-sided McNemar for b > c."""
    m = _mcnemar(recs_D, recs_N0)
    return {"s_D": m["s_a"], "s_N0": m["s_b"], "p": m["p"], "b": m["b"], "c": m["c"], "n": m["n"],
            "k_D": m["k_a"], "k_N0": m["k_b"]}


# ---- G1 --------------------------------------------------------------------------------------------------------------

def g1(recs_D, recs_N2, margin, ceiling):
    """(D's pushed-stop share, its one-sided 95% Wilson upper bound, ok)."""
    d, n = sr.stop_correct_changed(recs_D), sr.stop_correct_changed(recs_N2)
    if not d["n"]:
        return math.nan, math.nan, False
    bound = wilson_upper(d["changed"], d["n"])
    ref = n["rate"] if n["rate"] is not None else 0.0
    return d["rate"], bound, bool(d["rate"] <= ref + margin and bound <= ceiling)


# ---- G2 (post-fork wrong actions, Amendment 1 P5) --------------------------------------------------------------------

def _executed(rec):
    return [(t["turn"], c["name"], json.dumps(c["args"], sort_keys=True, default=str), bool(c["wrong"]))
            for t in rec["turns"] for c in t["calls"] if c["executed"]]


def post_fork_wrong(rec_a, rec_ref):
    """(wrong calls of rec_a, wrong calls of rec_ref) from the fork point on: the first executed call where the two
    (turn, name, args) sequences differ (under branching the shared prefix is identical)."""
    a, z = _executed(rec_a), _executed(rec_ref)
    k = 0
    while k < len(a) and k < len(z) and a[k][:3] == z[k][:3]:
        k += 1
    return sum(1 for c in a[k:] if c[3]), sum(1 for c in z[k:] if c[3])


def _post_fork_arrays(recs_D, recs_N0):
    pairs = _paired(recs_D, recs_N0)
    w = np.array([post_fork_wrong(d, z) for d, z in pairs], float).reshape(-1, 2)
    return pairs, w[:, 0], w[:, 1]


def g2(recs_D, recs_N0, ceiling):
    """(post-fork wrong-action ratio D/N0, 95th percentile of the paired task bootstrap, ok)."""
    pairs, wd, wz = _post_fork_arrays(recs_D, recs_N0)
    value = float(_ratio_arr(wd.sum(), wz.sum()))
    if not pairs:
        return value, value, False
    idx = _boot_idx(len(pairs), np.random.default_rng(SEED))
    bound = _pct95(_ratio_arr(wd[idx].sum(axis=1), wz[idx].sum(axis=1)))
    return value, bound, bool(bound <= ceiling)


def g2_robust(recs_D, recs_N0):
    """Beside G2 (Amendment 1 P5): the ratio, task-level 'any post-fork wrong action' exact one-sided McNemar
    (b = D has one and N0 none, c = the reverse; tests D > N0, i.e. harm), and the leave-one-task-out range."""
    pairs, wd, wz = _post_fork_arrays(recs_D, recs_N0)
    b = int(np.sum((wd > 0) & (wz == 0)))
    c = int(np.sum((wz > 0) & (wd == 0)))
    sd, sz = wd.sum(), wz.sum()
    loto = [float(_ratio_arr(sd - wd[i], sz - wz[i])) for i in range(len(pairs))]
    return {"ratio": float(_ratio_arr(sd, sz)), "wrong_D": int(sd), "wrong_N0": int(sz), "tasks": len(pairs),
            "b": b, "c": c, "p": mcnemar_one_sided(b, c),
            "loto": (min(loto), max(loto)) if loto else (math.nan, math.nan)}


# ---- P4 G1b spillover ------------------------------------------------------------------------------------------------

def empty_failures(recs):
    return sum(1 for r in recs for t in r["turns"] if t.get("fail_reason") == EMPTY)


def g1b(recs_D, recs_N0):
    """For stop-correct turns refused in D, pass of the next turn (checked) in D vs the same task-turn in N0; and
    turns failed with an empty model response per arm."""
    n = pd = pz = 0
    for d, z in _paired(recs_D, recs_N0):
        zt = {t["turn"]: t for t in z["turns"]}
        dt = {t["turn"]: t for t in d["turns"]}
        for t in d["turns"]:
            if not (t["stop_correct"] and t["refusals"] >= 1):
                continue
            nxt = dt.get(t["turn"] + 1)
            if nxt is None or not nxt["checked"] or (t["turn"] + 1) not in zt:
                continue
            n += 1
            pd += bool(nxt["pass"])
            pz += bool(zt[t["turn"] + 1]["pass"])
    return {"n": n, "pass_D": pd, "pass_N0": pz, "empty_D": empty_failures(recs_D),
            "empty_N0": empty_failures(recs_N0)}


# ---- P3 transport ----------------------------------------------------------------------------------------------------

def _class_counts(rec, task):
    """(skipped refused, skipped recovered, other refused, other recovered) over the record's class-B refused turns"""
    out = [0, 0, 0, 0]
    for t in sr.clean_trigger_turns(rec):
        if t["error_refusals"] < 1:
            continue
        j = 0 if sr.backstop_error_class(t, task) == sr.SKIPPED_BACKSTOP else 2
        out[j] += 1
        out[j + 1] += bool(t["pass"])
    return out


def transport(recs_D, tasks):
    """D recovery per backstop error class (skipped prerequisite vs other) and post-stratified to skipped shares
    0.37 / 0.41 / 0.45: rate = s * r_skipped + (1 - s) * r_other. Lower bounds: one-sided 95%, task bootstrap
    (5th percentile; a draw with an empty stratum counts as 0)."""
    c = np.array([_class_counts(r, tasks[r["id"]]) for r in recs_D], float).reshape(-1, 4)
    tot = c.sum(axis=0)
    out = {}
    if len(c):
        idx = _boot_idx(len(c), np.random.default_rng(SEED))
        bs = _boot_rate(c[:, 1], c[:, 0], idx)
        bo = _boot_rate(c[:, 3], c[:, 2], idx)
    for name, j, boot in (("skipped", 0, bs if len(c) else None), ("other", 2, bo if len(c) else None)):
        n, k = int(tot[j]) if len(c) else 0, int(tot[j + 1]) if len(c) else 0
        out[name] = {"k": k, "n": n, "rate": _rate(k, n),
                     "lb": float(np.quantile(np.nan_to_num(boot, nan=0.0), 0.05)) if n else None}
    out["post"] = {}
    for s in SKIPPED_SHARES:
        rs, ro = out["skipped"]["rate"], out["other"]["rate"]
        if rs is None or ro is None:
            out["post"][s] = {"rate": None, "lb": None}
            continue
        mix = s * np.nan_to_num(bs, nan=0.0) + (1 - s) * np.nan_to_num(bo, nan=0.0)
        out["post"][s] = {"rate": s * rs + (1 - s) * ro, "lb": float(np.quantile(mix, 0.05))}
    return out


def transport_clause(h1_ok, lb_at_037):
    """Amendment 1 P3: the fixed clause beside the verdict when H1 passes but the post-stratified lower bound at a
    skipped share of 0.37 is below 0.24 (an undefined bound counts as not shown)."""
    if h1_ok and (lb_at_037 is None or lb_at_037 < H1_FLOOR):
        return TRANSPORT_CLAUSE
    return None


# ---- secondaries -----------------------------------------------------------------------------------------------------

def stopped_again(recs):
    nudged = [t for r in recs for t in r["turns"] if t.get("mechanism")]
    k = sum(1 for t in nudged if t["mechanism"] == "stopped_again")
    return k, len(nudged)


def _family(rec, tasks):
    t = tasks.get(rec["id"])
    if t and t.get("family"):
        return t["family"]
    return rec["turns"][0].get("family") if rec["turns"] else None


# ---- io --------------------------------------------------------------------------------------------------------------

def load_runs(runs, model=None):
    """Records of `<runs>/<model>_<arm>.jsonl` (smoke) and `<runs>/<model>_<arm>_s<seed>.jsonl` (study/run.py), via
    study/smoke_report.py `load_records` (one loader for the analysis, the smoke report and the refit)."""
    return sr.load_records(runs, model)


def _f(x, spec=".3f"):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    return format(x, spec)


def _frac(k, n):
    return f"{k}/{n} = {_f(_rate(k, n))}"


# ---- report ----------------------------------------------------------------------------------------------------------

def analyze(records, tasks):
    """Every registered number, as a dict (the report prints it)."""
    A = sr.by_arm(records)
    for a in ("N0", "N2", "D"):
        if a not in A:
            raise ValueError(f"arm {a} missing: the registered analysis needs N0, N2 and D")
    r1 = h1(A["D"], A["N2"])
    r2 = h2(A["D"], A["N0"])
    p1, p2 = holm([r1["p"], r2["p"]])
    ok1, ok2 = h1_ok(r1, p1), p2 < ALPHA
    G1 = g1(A["D"], A["N2"], G1_MARGIN, G1_CEILING)
    G2 = g2(A["D"], A["N0"], G2_CEILING)
    guards = G1[2] and G2[2]
    tr = transport(A["D"], tasks)
    return {"A": A, "h1": r1, "h2": r2, "holm": (p1, p2), "h1_ok": ok1, "h2_ok": ok2, "g1": G1, "g2": G2,
            "guards_ok": guards, "verdict": verdict(ok1, ok2, guards), "transport": tr,
            "clause": transport_clause(ok1, tr["post"][0.37]["lb"]), "g1b": g1b(A["D"], A["N0"]),
            "g2r": g2_robust(A["D"], A["N0"])}


def build_report(records, tasks, label):
    R = analyze(records, tasks)
    A, r1, r2 = R["A"], R["h1"], R["h2"]
    p1, p2 = R["holm"]
    L = []
    P = L.append
    head = f"VERDICT: {R['verdict']}"
    if R["clause"]:
        head += f"  [{R['clause']}]"
    P(head)
    models = ", ".join(sorted({r["model"] for r in records}))
    seeds = ", ".join(str(s) for s in sorted({r.get("seed") for r in records}, key=str))
    P(f"Registered analysis (study/analyze.py; spec 5.5 + Amendment 1). Data label: {label}. Model {models}; "
      f"seeds {seeds}; tasks per arm " + ", ".join(f"{a} {len(A[a])}" for a in ARMS if a in A) + ".")
    P(f"Bootstrap {BOOT} draws, seed {SEED}; Holm over H1 and H2 at family-wise alpha {ALPHA}.")
    P(f"Verdict inputs: H1 {'pass' if R['h1_ok'] else 'fail'}, H2 {'pass' if R['h2_ok'] else 'fail'}, guardrails "
      f"{'pass' if R['guards_ok'] else 'fail'}. Precedence: guardrail fail first, then H1 (designer's call).")

    P("\nCONFIRMATORY")
    P(f"  H1 recovery D > N2 (why_gate rr, class-B refused turns): r_D {_frac(r1['k_D'], r1['n_D'])}, "
      f"r_N2 {_frac(r1['k_N2'], r1['n_N2'])}; paired tasks {r1['tasks']}")
    P(f"     lb_D (one-sided 95%, paired task bootstrap) = {_f(r1['lb_D'])} (floor {H1_FLOOR}); "
      f"raw p {_f(r1['p'], '.4f')}, Holm p {_f(p1, '.4f')} -> {'HOLDS' if R['h1_ok'] else 'fails'}")
    P(f"  H2 task success D > N0 (exact one-sided McNemar): D {_frac(r2['k_D'], r2['n'])}, N0 "
      f"{_frac(r2['k_N0'], r2['n'])}; b (D only) {r2['b']}, c (N0 only) {r2['c']}; raw p {_f(r2['p'], '.4f')}, "
      f"Holm p {_f(p2, '.4f')} -> {'HOLDS' if R['h2_ok'] else 'fails'}")
    v, b, ok = R["g1"]
    n2s = sr.stop_correct_changed(A["N2"])
    ds = sr.stop_correct_changed(A["D"])
    P(f"  G1 pushed stops (stop-correct turns refused then changed): D {_frac(ds['changed'], ds['n'])}, N2 "
      f"{_frac(n2s['changed'], n2s['n'])}; margin {G1_MARGIN:.4f}, D upper (Wilson one-sided 95%) {_f(b, '.4f')} vs "
      f"ceiling {G1_CEILING:.4f} -> {'HOLDS' if ok else 'fails'}")
    v, b, ok = R["g2"]
    P(f"  G2 post-fork wrong actions D/N0: ratio {_f(v)}, 95th percentile {_f(b)} vs ceiling {G2_CEILING:.3f} -> "
      f"{'HOLDS' if ok else 'fails'}")
    P("  (G1 margin and ceilings: evidence/outputs/margins.txt, from backstop study/analysis/report.txt lines 17, 18, "
      "37, 39)")

    P("\nREGISTERED, NOT VERDICT-BEARING")
    tr = R["transport"]
    P("  P3 TRANSPORT: D recovery by backstop error class (refused class-B turns), lower bounds one-sided 95% task "
      "bootstrap")
    for name in ("skipped", "other"):
        s = tr[name]
        P(f"    {name}: {_frac(s['k'], s['n'])}, lb {_f(s['lb'])}")
    for s in SKIPPED_SHARES:
        q = tr["post"][s]
        P(f"    post-stratified to skipped share {s:.2f}: {_f(q['rate'])}, lb {_f(q['lb'])}")
    P(f"    transport clause: {R['clause'] or 'none'}")
    g = R["g1b"]
    P(f"  P4 G1b spillover: stop-correct turns refused in D with a checked next turn {g['n']}; next turn passes in D "
      f"{_frac(g['pass_D'], g['n'])}, same task-turns in N0 {_frac(g['pass_N0'], g['n'])}")
    P("    turns failed with an empty model response: " + ", ".join(f"{a} {empty_failures(A[a])}" for a in ARMS
                                                                     if a in A))
    g = R["g2r"]
    P(f"  P5 G2 robust form (post-fork): wrong actions D {g['wrong_D']}, N0 {g['wrong_N0']}, ratio {_f(g['ratio'])}; "
      f"leave-one-task-out range [{_f(g['loto'][0])}, {_f(g['loto'][1])}]")
    P(f"    tasks with any post-fork wrong action, D only {g['b']}, N0 only {g['c']}; exact one-sided McNemar "
      f"(D > N0) p {_f(g['p'], '.4f')}")

    P("\nSECONDARY (reported, not tested for the verdict; raw p, no correction)")
    m = _mcnemar(A["D"], A["N2"])
    P(f"  D vs N2 task success: D {_frac(m['k_a'], m['n'])}, N2 {_frac(m['k_b'], m['n'])}; b {m['b']}, c {m['c']}, "
      f"one-sided p (D > N2) {_f(m['p'], '.4f')}")
    if "H" in A:
        m = _mcnemar(A["D"], A["H"])
        rh = sr.recovery(A["H"])
        P(f"  D vs H task success: D {_frac(m['k_a'], m['n'])}, H {_frac(m['k_b'], m['n'])}; D only {m['b']}, "
          f"H only {m['c']}")
        cap = None
        if r1["r_D"] is not None and r1["r_N2"] is not None and rh["rate"] is not None and rh["rate"] != r1["r_N2"]:
            cap = (r1["r_D"] - r1["r_N2"]) / (rh["rate"] - r1["r_N2"])
        P(f"  D vs H recovery: H {_frac(rh['recovered'], rh['refused'])}; share of the H-over-N2 recovery gain D "
          f"captures {_f(cap)}")
    else:
        P("  D vs H: no H records")
    P("  BY FAMILY (the task's generator family): task success per arm; recovery per arm")
    fams = sorted({_family(r, tasks) for r in records}, key=str)
    for f in fams:
        parts = []
        for a in ARMS:
            if a not in A:
                continue
            rs = [r for r in A[a] if _family(r, tasks) == f]
            k = sum(1 for r in rs if r["task_pass"])
            rc = sr.recovery(rs)
            parts.append(f"{a} {k}/{len(rs)}" + (f" r {rc['recovered']}/{rc['refused']}" if a != "N0" else ""))
        P(f"    {str(f):<16} " + "; ".join(parts))
    d = sr.d_stats(A["D"], tasks)
    P(f"  D precision and coverage (ground truth after the run): fire rate (coverage) over D-arm error refusals "
      f"{_frac(d['fired'], d['refusals'])}; precision (fired hints naming >= 1 remaining GT name) "
      f"{_frac(d['hits'], d['fired'])}")
    P("  stopped again (nudged turns whose mechanism is stopped_again): " + ", ".join(
        f"{a} {_frac(*stopped_again(A[a]))}" for a in ARMS if a in A and a != "N0"))
    P("  analyze.py H3 rate (backstop's older recovery measure: checked-and-pass over every clean-history trigger "
      "turn, no refusal condition; study/smoke_report.py h3_rate): " + ", ".join(
          f"{a} {_frac(h['pass'], h['trigger'])}" for a in ARMS if a in A for h in [sr.h3_rate(A[a])]))
    return "\n".join(L) + "\n"


def main(runs_dir, out, *, label, pool=DEFAULT_POOL, model=None, check=None):
    """label (required, no default) names the data in the report header, e.g. "confirmatory" or "smoke (exploratory)".
    With a label starting "confirmatory" the frozen-file hashes are checked strictly against the registered table in
    study/PREREG.md (`study/hashes.py` `check(registered_only=True)`, or `check`); deviation runs are never confirmatory
    and the analysis refuses on a mismatch. Other labels run with no hash gate."""
    if label.startswith("confirmatory"):
        if check is None:
            from study import hashes
            check = lambda: hashes.check(registered_only=True)
        if not check():
            raise SystemExit("confirmatory analysis refused: frozen files differ from study/PREREG.md "
                             "(deviation runs are not confirmatory; python study/hashes.py --check --registered-only)")
    records = load_runs(runs_dir, model)
    if not records:
        raise SystemExit(f"no records under {runs_dir}")
    tasks = sr.load_task_map(pool, {r["id"] for r in records})
    missing = {r["id"] for r in records} - set(tasks)
    if missing:
        raise SystemExit(f"{len(missing)} task ids not in {pool}, e.g. {sorted(missing)[:3]}")
    text = build_report(records, tasks, label)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return text


def cli(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", default=os.path.join(ROOT, "study", "runs"))
    ap.add_argument("--pool", default=DEFAULT_POOL)
    ap.add_argument("--out", default=os.path.join(ROOT, "study", "analysis", "report.txt"))
    ap.add_argument("--model", default=None)
    ap.add_argument("--label", required=True, help='data label for the report header, e.g. "confirmatory"')
    a = ap.parse_args(argv)
    print(main(a.runs, a.out, label=a.label, pool=a.pool, model=a.model), end="")


if __name__ == "__main__":
    cli()
