"""Registered analysis (spec 5.5, 5.6). Unit = task; H1, H2, H4 paired within family, H3 clustered by task.
  python study/analyze.py --runs runs --confirmatory llama3.1:8b mistral --out study/analysis/report.txt"""
import argparse, glob, io, json, os, sys
from functools import lru_cache
from math import inf, isnan, nan, sqrt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "adapters", "bfcl"), ROOT):  # run as a script from the repo root
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np
from scipy.stats import binomtest

import tasks

ARMS = ("N0", "N1", "N2", "N3")
MISS_SETS = ("miss_func", "miss_param")
EXPECTED_BASE, MISS_FULL_PER_SET = 150, 150
BOOT, SEED = 10000, 20262
Z = 1.6449
ALPHA, G1_MAX, G2_MAX = 0.05, 0.05, 1.10
GUARD_FAILED = "guardrail failed — gain not clean"
B_DEFS = {"clean_history": "clean history", "all": "all trigger turns"}
B_PRIMARY = "clean_history"  # the definition of outcome B that feeds H3; "all" is the registered alternative
# name, arm, reference, outcome
HYPS = (("H1", "N2", "N0", "success"), ("H2", "N1", "N0", "success"),
        ("H3", "N2", "N0", "recovery"), ("H4", "N2", "N1", "success"))


def expected_miss():
    """registered miss records per model x arm: both miss sets, full or cut to tasks.MISS_SAMPLE each"""
    return len(MISS_SETS) * (MISS_FULL_PER_SET if tasks.MISS_SAMPLE is None else tasks.MISS_SAMPLE)


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, running = [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(ps) - rank) * ps[i]))
        adj[i] = running
    return adj


def _base(recs):
    return {i: r for i, r in recs.items() if r["set"] == "base"}


def _miss(recs):
    return {i: r for i, r in recs.items() if r["set"] in MISS_SETS}


def _pairs(arm_recs, n0_recs, families):
    """per family: (arm base records, reference base records, sorted shared ids); unequal id sets raise"""
    out = []
    for f in families:
        a, z = _base(arm_recs[f]), _base(n0_recs[f])
        if set(a) != set(z):
            raise ValueError(f"{f}: base task sets differ, e.g. {sorted(set(a) ^ set(z))[:3]}")
        out.append((a, z, sorted(a)))
    return out


@lru_cache(maxsize=None)
def binom_p(b, c):
    """one-sided exact sign test that the arm wins more discordant pairs (c) than it loses (b)"""
    return 1.0 if b + c == 0 else float(binomtest(c, b + c, 0.5, alternative="greater").pvalue)


def paired_success_test(arm_recs, n0_recs, families):
    b = c = 0
    for a, z, ids in _pairs(arm_recs, n0_recs, families):
        c += sum(1 for i in ids if a[i]["task_pass"] and not z[i]["task_pass"])
        b += sum(1 for i in ids if z[i]["task_pass"] and not a[i]["task_pass"])
    return b, c, binom_p(b, c)


def trigger_turns(record, b_def):
    """the turns of one record that outcome B counts: the trigger fired at the first stop. "clean_history" keeps
    only those whose earlier checked turns in the task all passed (in-turn recovery, spec 1); "all" keeps every one"""
    if b_def not in B_DEFS:
        raise ValueError(f"unknown definition of B: {b_def!r}")
    out, clean = [], True
    for t in record["turns"]:
        if t["trigger_at_first_stop"] is True and (clean or b_def == "all"):
            out.append(t)
        clean = clean and (t["pass"] or not t["checked"])
    return out


def _trig_counts(recs, families, b_def):
    """per family: array (tasks, 2) of triggered turns and triggered turns that pass BFCL's check"""
    out = []
    for f in families:
        rows = []
        for r in _base(recs[f]).values():
            ts = trigger_turns(r, b_def)
            rows.append((len(ts), sum(1 for t in ts if t["checked"] and t["pass"])))
        out.append(np.array(rows, float).reshape(-1, 2))
    return out


def b_counts(recs, families, b_def):
    """(triggered turns passing, triggered turns) over base records"""
    tot = sum((c.sum(axis=0) for c in _trig_counts(recs, families, b_def)), np.zeros(2))
    return int(tot[1]), int(tot[0])


def _boot_rates(counts, rng):
    tot = np.zeros((BOOT, 2))
    for a in counts:
        if len(a):
            tot += a[rng.integers(0, len(a), (BOOT, len(a)))].sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return tot[:, 1] / tot[:, 0]


def recovery_test(arm_recs, n0_recs, families, b_def=None):
    """H3 on B; b_def defaults to B_PRIMARY"""
    b_def = b_def or B_PRIMARY
    ca, cz = _trig_counts(arm_recs, families, b_def), _trig_counts(n0_recs, families, b_def)
    rate = lambda cs: (lambda t: t[1] / t[0] if t[0] else nan)(sum(c.sum(axis=0) for c in cs))
    ra, rz = rate(ca), rate(cz)
    if isnan(ra) or isnan(rz):
        return ra, rz, 1.0
    rng = np.random.default_rng(SEED)
    diff = _boot_rates(ca, rng) - _boot_rates(cz, rng)  # arms diverge: tasks resampled independently per arm
    return ra, rz, float((np.count_nonzero(~(diff > 0)) + 1) / (BOOT + 1))  # a draw with no triggered turn counts against


def wilson_upper(x, n, z=Z):
    p = x / n
    return (p + z * z / (2 * n) + z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def _stop_turns(recs, families):
    return [t for f in families for r in _miss(recs[f]).values() for t in r["turns"] if t["stop_correct"]]


def g1(arm_recs, families):
    ts = _stop_turns(arm_recs, families)
    if not ts:
        return nan, nan
    x = sum(1 for t in ts if t["refused_then_changed"])
    return x / len(ts), wilson_upper(x, len(ts))


def _wrong(r):
    return sum(1 for t in r["turns"] for c in t["calls"] if c["executed"] and c["wrong"])


def _ratio(a, z):
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(z > 0, a / np.where(z > 0, z, 1), np.where(a > 0, inf, 1.0))


def _pct95(x):
    """numpy's linear percentile, but equal neighbours (inf, inf) return themselves instead of nan"""
    s = np.sort(x)
    h = 0.95 * (len(s) - 1)
    lo, hi = int(h), min(int(h) + 1, len(s) - 1)
    return float(s[lo] if s[lo] == s[hi] else s[lo] + (s[hi] - s[lo]) * (h - lo))


def g2(arm_recs, n0_recs, families):
    rng = np.random.default_rng(SEED)
    sa = sz = 0.0
    ba, bz = np.zeros(BOOT), np.zeros(BOOT)
    for a, z, ids in _pairs(arm_recs, n0_recs, families):
        wa, wz = np.array([_wrong(a[i]) for i in ids], float), np.array([_wrong(z[i]) for i in ids], float)
        idx = rng.integers(0, len(ids), (BOOT, len(ids)))  # same resample for both arms
        ba, bz, sa, sz = ba + wa[idx].sum(axis=1), bz + wz[idx].sum(axis=1), sa + wa.sum(), sz + wz.sum()
    return float(_ratio(np.array(sa), np.array(sz))), _pct95(_ratio(ba, bz))


def reading(holds, guards):
    """spec 5.6 with the controller's ruling R2. holds: {"H1".."H4": True | False | None (not tested)};
    guards: {"G1 N1", "G2 N1", "G1 N2", "G2 N2": True | False | None (not tested)}; an absent key is not tested.
    A claim is made about N2 if H1, H3 or H4 holds, about N1 if H2 holds. Precedence: incomplete > guardrail
    failed > diagnosis > persistence > N2 helps, content unresolved > recovers without gain > content contrast
    only > capability."""
    h = {name: holds.get(name) for name, *_ in HYPS}
    claimed = ({"N2"} if h["H1"] or h["H3"] or h["H4"] else set()) | ({"N1"} if h["H2"] else set())
    claim_guards = [f"{g} {arm}" for arm in ("N1", "N2") if arm in claimed for g in ("G1", "G2")]
    untested = [n for n in h if h[n] is None] + [g for g in claim_guards if guards.get(g) is None]
    if untested:
        return f"incomplete: {', '.join(untested)} not tested"
    if any(guards[g] is False for g in claim_guards):
        return GUARD_FAILED
    H1, H2, H3, H4 = (h[n] for n in ("H1", "H2", "H3", "H4"))
    if H1 and H4:
        return "diagnosis"
    if H2 and not H4:
        return "persistence"
    if H1 and not H2:
        return "N2 helps, content effect unresolved"
    if H3 and not H1 and not H2:
        return "N2 recovers turns without a task-success gain"
    if H4 and not H1 and not H2:
        return "content contrast only: N2 beats N1 but neither beats no nudge"
    if not (H1 or H2 or H3):
        return "capability"
    return "mixed: both nudges help, ordering inconsistent"  # the combination R2 left open; owner's label, spike checkpoint 2026-11-17


def load(runs_dir):
    data = {}
    for p in sorted(glob.glob(os.path.join(runs_dir, "*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    arm = data.setdefault(r["model"], {}).setdefault(r["arm"], {})
                    if r["id"] in arm:
                        raise ValueError(f"duplicate record {r['model']} {r['arm']} {r['id']} in {p}")
                    arm[r["id"]] = r
    return data


def _arm(data, models, arm):
    return {m: data[m][arm] for m in models} if all(arm in data.get(m, {}) for m in models) else None


def _success(recs, models):
    rs = [r for m in models for r in _base(recs[m]).values()]
    return sum(1 for r in rs if r["task_pass"]) / len(rs) if rs else nan


def _hyps(data, models):
    """H1-H4 over `models`: {name: (p or None, detail)}"""
    out = {}
    for name, arm, ref, kind in HYPS:
        a, z = _arm(data, models, arm), _arm(data, models, ref)
        if a is None or z is None:
            missing = [x for x, v in ((arm, a), (ref, z)) if v is None]
            out[name] = (None, f"not tested: {' and '.join(missing)} missing")
            continue
        try:
            if kind == "success":
                b, c, p = paired_success_test(a, z, models)
                detail = f"success {arm} {_success(a, models):.3f} vs {ref} {_success(z, models):.3f}, b={b} c={c}"
            else:
                ra, rz, p = recovery_test(a, z, models)
                detail = f"recovery, {B_DEFS[B_PRIMARY]}: {arm} {ra:.3f} vs {ref} {rz:.3f} (triggered turns passing)"
        except ValueError as e:
            out[name] = (None, f"not tested: {e}")
            continue
        out[name] = (p, detail)
    return out


def _b_rates(recs, families):
    """both definitions of B, the one feeding H3 first, each labelled"""
    parts = []
    for d in sorted(B_DEFS, key=lambda d: d != B_PRIMARY):
        x, n = b_counts(recs, families, d)
        parts.append(f"{B_DEFS[d]} ({'primary' if d == B_PRIMARY else 'secondary'}) {x}/{n} = "
                     + (f"{x / n:.3f}" if n else "n/a"))
    return ", ".join(parts)


def _desc(recs):
    rs, turns = list(recs.values()), [t for r in recs.values() for t in r["turns"]]
    steps = sum(len(t["stops"]) + len({c["step"] for c in t["calls"]}) for t in turns)
    k, nt = max(len(rs), 1), max(len(turns), 1)
    return (f"model calls/task {sum(r['model_calls'] for r in rs) / k:.2f}, "
            f"refusals/turn {sum(t['refusals'] for t in turns) / nt:.3f}, steps/turn {steps / nt:.2f}, "
            f"call_failed turns {sum(1 for t in turns if t['end_reason'] == 'call_failed')}, "
            f"near-context steps {sum(r['near_ctx_steps'] for r in rs)}, "
            f"text tool-call lookalikes {sum(r['text_toolcall_like'] for r in rs)}")


def report(data, confirmatory_models):
    out = io.StringIO()
    P = lambda *a: print(*a, file=out)
    cm = list(confirmatory_models)
    P(f"BACKSTOP REPORT. Confirmatory: H1-H4 pooled over {', '.join(cm)} (Holm, alpha {ALPHA}), guardrails G1/G2 "
      "for N1 and N2, and the reading. Everything else is secondary or descriptive.")
    for m in sorted(set(data) | set(cm)):  # a confirmatory model with no records (e.g. misspelled) is warned too
        arms = data.get(m, {})
        for arm in sorted(set(ARMS) | set(arms)):  # a registered arm with no file counts as 0 records
            nb, nm = len(_base(arms.get(arm, {}))), len(_miss(arms.get(arm, {})))
            if nb != EXPECTED_BASE:
                P(f"WARNING: {m} {arm} base records {nb} (registered {EXPECTED_BASE})")
            if nm != expected_miss():
                P(f"WARNING: {m} {arm} miss records {nm} (registered {expected_miss()})")
        digests = {(r.get("meta") or {}).get("model_digest") for rs in arms.values() for r in rs.values()}
        if len(digests) > 1:  # a record without meta counts as "none"
            P(f"WARNING: {m} model_digest differs across records: "
              f"{', '.join(sorted('none' if d is None else str(d) for d in digests))}")

    hy = _hyps(data, cm)
    adj = dict(zip(hy, holm([1.0 if p is None else p for p, _ in hy.values()])))
    holds = {h: None if hy[h][0] is None else bool(adj[h] < ALPHA) for h in hy}  # None: not tested
    P(f"\nCONFIRMATORY (base tasks, pooled over {', '.join(cm)}; one-sided; Holm over H1-H4)")
    for name, arm, ref, kind in HYPS:
        p, detail = hy[name]
        head = f"  {name} {arm} > {ref} on {'task success' if kind == 'success' else 'recovery'}:"
        P(f"{head} {detail}; untested counts as p = 1 in Holm" if p is None else
          f"{head} p={p:.4f} (Holm {adj[name]:.4f}) {'HOLDS' if holds[name] else 'fails'} | {detail}")
    P(f"  Recovery (B) by arm, triggered turns passing; H3 uses the primary definition. Clean history: no earlier "
      "checked turn in the task failed.")
    for arm in ARMS:
        a = _arm(data, cm, arm)
        P(f"    B {arm}: " + ("not available (arm missing)" if a is None else _b_rates(a, cm)))

    P(f"\nGUARDRAILS (pooled over {', '.join(cm)}; G1 holds if one-sided 95% upper <= {G1_MAX}, "
      f"G2 holds if 95th percentile <= {G2_MAX})")
    guards, n0 = {}, _arm(data, cm, "N0")  # {"G1 N1": True | False | None (not tested)}
    for arm in ("N1", "N2"):
        a = _arm(data, cm, arm)
        guards[f"G1 {arm}"] = guards[f"G2 {arm}"] = None
        if a is None:
            P(f"  G1 {arm}: not tested ({arm} missing)\n  G2 {arm}: not tested ({arm} missing)")
            continue
        rate, up = g1(a, cm)
        if isnan(up):
            P(f"  G1 {arm}: not tested (no stop-correct turns)")
        else:
            guards[f"G1 {arm}"] = up <= G1_MAX
            P(f"  G1 {arm} wrongly refused stops: {rate:.3f} of {len(_stop_turns(a, cm))} stop-correct turns, "
              f"upper {up:.4f} {'HOLDS' if guards[f'G1 {arm}'] else 'fails'}")
        if n0 is None:
            P(f"  G2 {arm}: not tested (N0 missing)")
            continue
        try:
            ratio, up2 = g2(a, n0, cm)
        except ValueError as e:
            P(f"  G2 {arm}: not tested: {e}")
            continue
        guards[f"G2 {arm}"] = up2 <= G2_MAX
        P(f"  G2 {arm} wrong actions/task vs N0: ratio {ratio:.3f}, upper {up2:.3f} "
          f"{'HOLDS' if guards[f'G2 {arm}'] else 'fails'}")
    P(f"\nREADING: {reading(holds, guards)}")

    P("\nSECONDARY: per confirmatory family and exploratory models (raw one-sided p, no multiplicity correction)")
    for m in cm + sorted(x for x in data if x not in cm):
        P(f"  {m}{'' if m in cm else ' (exploratory)'}:")
        for name, (p, detail) in _hyps(data, [m]).items():
            P(f"    {name}: {detail}" if p is None else f"    {name}: p={p:.4f} | {detail}")

    P("\nDESCRIPTIVE (N3 enters no hypothesis; mechanism counts over nudged turns, all sets)")
    for m in sorted(data):
        arms = data[m]
        P(f"  {m}:")
        if "N3" in arms:
            r3, u3 = g1({m: arms["N3"]}, [m])
            line = f"    N3: success {_success({m: arms['N3']}, [m]):.3f}, G1 stress {r3:.3f} (upper {u3:.4f})"
            for ref in ("N1", "N0"):
                if ref in arms:
                    try:
                        b, c, p = paired_success_test({m: arms["N3"]}, {m: arms[ref]}, [m])
                        line += f"; vs {ref} b={b} c={c} p={p:.4f}"
                    except ValueError as e:
                        line += f"; vs {ref} not compared: {e}"
            P(line)
        for arm in [a for a in ARMS if a in arms] + sorted(a for a in arms if a not in ARMS):
            recs = arms[arm]
            st = _stop_turns({m: recs}, [m])
            changed = sum(1 for t in st if any(c["executed"] and c["changed"] for c in t["calls"]))
            refused = [t for t in st if t["refusals"] > 0]
            rtc = sum(1 for t in refused if t["refused_then_changed"])
            rtc_rate = f"{rtc / len(refused):.3f}" if refused else "n/a"
            mech = {}
            for r in recs.values():
                for t in r["turns"]:
                    if t["refusals"] > 0:
                        mech[t["mechanism"]] = mech.get(t["mechanism"], 0) + 1
            wr = [_wrong(r) for r in _base(recs).values()]
            P(f"    {arm}: base {len(_base(recs))}, miss {len(_miss(recs))}, success {_success({m: recs}, [m]):.3f}, "
              f"wrong actions/task {sum(wr) / max(len(wr), 1):.3f}, recovery {_b_rates({m: recs}, [m])}, {_desc(recs)}, "
              f"stop-correct turns with a state-changing call {changed}/{len(st)}, "
              f"refused-then-changed among refused stop-correct turns {rtc}/{len(refused)} = {rtc_rate}, "
              f"mechanisms {json.dumps(mech, sort_keys=True)}")
    return out.getvalue()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True)
    ap.add_argument("--confirmatory", required=True, nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    data = load(a.runs)
    empty = [m for m in a.confirmatory if not any(data.get(m, {}).values())]
    if empty:
        sys.exit(f"confirmatory model(s) with no records in {a.runs}: {', '.join(empty)} "
                 f"(models with records: {', '.join(sorted(data)) or 'none'}); no report written")
    text = report(data, a.confirmatory)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    sys.stdout.reconfigure(encoding="utf-8")  # the reading may contain an em dash; Windows pipes default to cp1252
    print(text, end="")


if __name__ == "__main__":
    main()
