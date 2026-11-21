"""POST-HOC, exploratory: derived numbers for docs/WHY.md that no earlier output prints (not registered; nothing
here is confirmatory). Reads the stage 1 runs (study/runs, 4e10776), the stage 2 pilot runs (stage2/runs, e8a8db3)
and the probe runs (probe/runs, 0e91be1); never writes them. Turn classes and helpers are imported from
evidence/scripts/why_gate.py so definitions match evidence/outputs/why_gate.txt exactly.

  python evidence/scripts/why_writeup.py   ->  evidence/outputs/why_writeup.txt
"""
import importlib.util
import io
import json
import os
import re
import sys
from collections import Counter
from itertools import product

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "evidence", "scripts"))
import why_gate as W  # noqa: E402

OUT = os.path.join(ROOT, "evidence", "outputs", "why_writeup.txt")
MODELS = W.MODELS
OUTLIER = ("multi_turn_miss_func_87", 1)  # qwen2.5:7b F2, why_gate.txt M9
R_GRID = (0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 0.75, 1.0)


def pct(x, n):
    return f"{x}/{n} = {x / n:.3f}" if n else f"{x}/0 = n/a"


def refused(recs, k):
    return [(r, t) for r in recs for c, t in W.classed_turns(r) if c == k and W.first_error_refusal(t) is not None]


def load_probe():
    spec = importlib.util.spec_from_file_location("probe_analyze", os.path.join(ROOT, "probe", "analyze.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m, m.load(os.path.join(ROOT, "probe", "runs"))


def model_params(d, m, ref, arm):
    """absorbing-failure model inputs, same estimators as why_gate.py M3"""
    base0 = [r for r in d[m, ref] if r["set"] == "base"]
    bt = [t for r in d[m, arm] if r["set"] == "base" for c, t in W.classed_turns(r)
          if c == "B" and W.first_error_refusal(t) is not None]
    rr = sum(1 for t in bt if t["pass"]) / len(bt)
    pairs = []
    for r in base0:
        ch = [t for t in r["turns"] if t["checked"]]
        pairs += list(zip(ch, ch[1:]))
    pp = sum(1 for x, y in pairs if x["pass"] and y["pass"])
    pf = [y for x, y in pairs if x["pass"] and not y["pass"]]
    q = pp / (pp + len(pf))
    tau = sum(1 for y in pf if y["trigger_at_first_stop"] is True) / len(pf) if pf else 0.0
    rem = []
    for r in base0:
        if r["task_pass"]:
            continue
        ch = [t for t in r["turns"] if t["checked"]]
        j = next(k for k, t in enumerate(ch) if not t["pass"])
        if ch[j]["trigger_at_first_stop"] is True:
            rem.append(len(ch) - j - 1)
    s0 = np.mean([r["task_pass"] for r in base0])
    s1 = np.mean([r["task_pass"] for r in d[m, arm] if r["set"] == "base"])
    return dict(n=len(base0), r=rr, nB=len(bt), q=q, tau=tau, rem=rem, obs=s1 - s0)


def gain(p, rv):
    qe = p["q"] + (1 - p["q"]) * p["tau"] * rv
    return sum(rv * qe ** k for k in p["rem"]) / p["n"]


def r_needed(p, target):
    if gain(p, 1.0) < target:
        return float("nan")
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if gain(p, mid) < target else (lo, mid)
    return hi


def poisson_binomial(ps):
    dist = np.zeros(len(ps) + 1)
    for bits in product((0, 1), repeat=len(ps)):
        pr = np.prod([p if b else 1 - p for p, b in zip(ps, bits)])
        dist[sum(bits)] += pr
    return dist


def main():
    d = W.load()
    tb = W.tasks_by_id()
    pa, pd = load_probe()
    out = io.StringIO()
    P = lambda *a: print(*a, file=out)  # noqa: E731
    P("DERIVED NUMBERS FOR docs/WHY.md (exploratory, post-hoc; stage 1 4e10776, stage 2 pilot e8a8db3, probe 0e91be1)")
    P("Script: evidence/scripts/why_writeup.py. B / I and 'refused' as in why_gate.py (clean history, first error refusal).")

    # ------------------------------------------------------------------ W0 inventory
    P("\nW0. DATASET INVENTORY (records per model x arm; sets; seeds)")
    for (m, a), recs in sorted(d.items()):
        P(f"  {m} {a}: records {len(recs)}; sets {dict(Counter(r['set'] for r in recs))}; "
          f"seeds {sorted({r.get('seed') for r in recs})}")
    for (m, a), recs in sorted(pd.items()):
        P(f"  probe {m} {a}: records {len(recs)}; sets {dict(Counter(r['set'] for r in recs))}; "
          f"seeds {sorted({r.get('seed') for r in recs})}; ended early {sum(1 for r in recs if r['ended_early'])}")

    # ------------------------------------------------------------------ W1 from failing to helps
    P("\nW1. PER REFUSED CLEAN TRIGGER TURN (B and I pooled): share that is B, share where the refusal helps "
      "(B recovered), share where it pushes a state change on an I turn")
    P("    The B:I mix depends on the task design (1 base set : 2 miss sets), so these shares are design-dependent.")
    for m in MODELS:
        for a in ("N1", "N2", "N3", "F2"):
            b, i = refused(d[m, a], "B"), refused(d[m, a], "I")
            n = len(b) + len(i)
            rec = sum(1 for _, t in b if t["pass"])
            chg = sum(1 for _, t in i if any(c["changed"] for c in W.post(t)))
            P(f"  {m} {a}: refused {n}; B {pct(len(b), n)}; helps (B recovered) {pct(rec, n)}; "
              f"I pushed to a state change {pct(chg, n)}")

    # ------------------------------------------------------------------ W2 error-class shares
    P("\nW2. ERROR CLASS AS A SHARE OF REFUSED B TURNS (counts are in why_gate.txt M5)")
    for m in MODELS:
        for a in ("N1", "N2", "F2"):
            c = Counter(W.error_class(t, tb[r["id"]]) for r, t in refused(d[m, a], "B"))
            n = sum(c.values())
            P(f"  {m} {a} (n {n}): " + "; ".join(f"{k} {pct(v, n)}" for k, v in c.most_common()))

    # ------------------------------------------------------------------ W3 outlier
    P(f"\nW3. OUTLIER SENSITIVITY: qwen2.5:7b F2 with and without {OUTLIER[0]} seed {OUTLIER[1]}")
    m = "qwen2.5:7b"
    recs = d[m, "F2"]
    drop = [r for r in recs if (r["id"], r.get("seed")) != OUTLIER]
    sc_all = [t for r in d[m, "F0"] for t in r["turns"] if t["stop_correct"]]
    s_i = sum(1 for t in sc_all if t["trigger_at_first_stop"] is True) / len(sc_all)
    for lab, rs in (("with", recs), ("without", drop)):
        i = refused(rs, "I")
        b = refused(rs, "B")
        chg = sum(1 for _, t in i if any(c["changed"] for c in W.post(t)))
        wr = sum(sum(1 for c in W.post(t) if c["wrong"]) for _, t in i)
        sc = [t for r in rs for t in r["turns"] if t["stop_correct"]]
        rtc = sum(1 for t in sc if t["refused_then_changed"])
        base_wrong = sum(1 for r in rs if r["set"] == "base" for t in r["turns"] for c in t["calls"]
                         if c["executed"] and c["wrong"])
        rec = sum(1 for _, t in b if t["pass"])
        P(f"  {lab}: I refused {len(i)}, changed state {pct(chg, len(i))}, wrong after refusal {wr} "
          f"({wr / len(i):.2f}/turn); s_I x c = {s_i:.3f} x {chg / len(i):.3f} = {s_i * chg / len(i):.3f}; "
          f"stop-correct turns refused then changed {pct(rtc, len(sc))}; B recovered {pct(rec, len(b))}; "
          f"wrong actions on base tasks (the pilot report's wrong-action ratio uses base tasks only) {base_wrong}")

    # ------------------------------------------------------------------ W4 absorbing model
    P("\nW4. ABSORBING-FAILURE MODEL: parameters, consistency with why_gate.txt M3, and gain as a function of r")
    P("    gain(r) = (1/n) * sum over failed reference tasks whose first failing checked turn is a trigger turn of "
      "r * q_eff(r)^k, k = checked turns after it; q_eff(r) = q + (1 - q) * tau * r")
    hrec = {}
    for mm in MODELS:
        hb = [t for r in pd.get((mm, "H"), []) for k, t in pa.classed(r)
              if k == "B" and r["set"] == "base" and pa.first_refusal_step(t) is not None]
        hrec[mm] = sum(1 for t in hb if t["pass"]) / len(hb) if hb else float("nan")
    for mm in MODELS:
        for ref, arm in (("N0", "N2"), ("N0", "N1"), ("F0", "F2")):
            p = model_params(d, mm, ref, arm)
            P(f"  {mm} {ref}->{arm}: n {p['n']}; r {p['r']:.3f} (from {p['nB']} refused base B turns); q {p['q']:.3f}; "
              f"tau {p['tau']:.3f}; eligible tasks {len(p['rem'])}, turns after the first failure "
              f"{dict(sorted(Counter(p['rem']).items()))}")
            P(f"    predicted at observed r {gain(p, p['r']):+.3f}; observed {p['obs']:+.3f}; "
              f"r needed for +0.04 {r_needed(p, 0.04):.3f}, for +0.08 {r_needed(p, 0.08):.3f}")
            P("    gain(r): " + ", ".join(f"r={rv:.2f} {gain(p, rv):+.3f}" for rv in R_GRID))
            P(f"    gain at the probe's H recovery for this model (r = {hrec[mm]:.3f}; P1 base B turns, a ground-truth "
              f"hint, different turn set): {gain(p, hrec[mm]):+.3f}")

    # ------------------------------------------------------------------ W5 same turns recover?
    P("\nW5. DO THE SAME B TURNS RECOVER UNDER EVERY WORDING? (stage 1 N1, N2, N3; refused clean B turns present "
      "in all three arms, keyed by task and turn)")
    for mm in MODELS:
        keys = {}
        for a in ("N1", "N2", "N3"):
            keys[a] = {(r["id"], t["turn"]): bool(t["pass"]) for r, t in refused(d[mm, a], "B")}
        common = sorted(set(keys["N1"]) & set(keys["N2"]) & set(keys["N3"]))
        if not common:
            P(f"  {mm}: no common turns")
            continue
        k = Counter(sum(keys[a][x] for a in ("N1", "N2", "N3")) for x in common)
        ps = [np.mean([keys[a][x] for x in common]) for a in ("N1", "N2", "N3")]
        exp = poisson_binomial(ps) * len(common)
        P(f"  {mm}: common turns {len(common)}; recovery N1 {ps[0]:.3f}, N2 {ps[1]:.3f}, N3 {ps[2]:.3f}")
        P("    recovered in j of 3 arms, observed vs expected if independent: "
          + "; ".join(f"j={j} {k.get(j, 0)} vs {exp[j]:.1f}" for j in range(4)))

    # ------------------------------------------------------------------ W6 nudge as instruction
    P("\nW6. llama3.1:8b N1: POST-REFUSAL CALLS WHOSE ARGUMENTS QUOTE THE GENERIC NUDGE (examples; rate in M8)")
    ex, fn = [], Counter()
    for r in d["llama3.1:8b", "N1"]:
        for t in r["turns"]:
            fr = W.first_error_refusal(t)
            if fr is None:
                continue
            for x in t["calls"]:
                if x["step"] > fr and x["executed"]:
                    s = json.dumps(x["args"]).lower()
                    if ("fully done" in s or "before you finish" in s or "'done'" in s or '"done"' in s
                            or "check whether" in s):
                        fn[x["name"]] += 1
                        if len(ex) < 8 and x["name"] not in {e[0] for e in ex}:
                            ex.append((x["name"], json.dumps(x["args"])[:110], r["id"]))
    P(f"  functions called with nudge text, top 6: {dict(fn.most_common(6))}")
    for e in ex:
        P(f"    {e[0]}({e[1]})  [{e[2]}]")

    # ------------------------------------------------------------------ W7 'No such file'
    P("\nW7. B TURNS WHOSE UNRESOLVED ERROR SAYS 'No such file' / 'No such directory' (N0 and F0, clean history)")
    absent = re.compile(r"(does ?n[o']t exist|not exist|no such|not found|could ?n[o']t find|unable to find)", re.I)
    fixstep = re.compile(r"\b(create|first|navigate|mkdir|touch|cd)\b", re.I)
    for mm in MODELS:
        rows = []
        for a in ("N0", "F0"):
            for r in d[mm, a]:
                for k, t in W.classed_turns(r):
                    e = W.error_call(t)
                    if k == "B" and e and re.search(r"no such (file|directory)", e["text"] or "", re.I):
                        rows.append((r, t, e))
        n = len(rows)
        cls = Counter(W.error_class(t, tb[r["id"]]) for r, t, _ in rows)
        txt = [t["stops"][0].get("text") or "" for _, t, _ in rows if not t["stops"][0]["toolcall_like"]]
        P(f"  {mm}: turns {n}; error class {dict(cls.most_common())}")
        P(f"    first stop is prose (not a call written as text) {pct(len(txt), n)}; of those, restates the absence "
          f"{pct(sum(1 for s in txt if absent.search(s)), len(txt))}; names a fix step (create, first, navigate, "
          f"mkdir, touch, cd) {pct(sum(1 for s in txt if fixstep.search(s)), len(txt))}  [crude regex]")
        for s in txt[:3]:
            P(f"      \"{s[:160]}\"")
        for a in ("N2", "F2"):
            rb = [(r, t) for r, t in refused(d[mm, a], "B")
                  if W.error_call(t) and re.search(r"no such (file|directory)", W.error_call(t)["text"] or "", re.I)]
            P(f"    {a}: refused B turns with this error {len(rb)}, recovered {pct(sum(1 for _, t in rb if t['pass']), len(rb))}")

    # ------------------------------------------------------------------ W8 lockDoors
    P("\nW8. llama3.1:8b: lockDoors CALLS AFTER THE FIRST ERROR REFUSAL ON B TURNS (right function, does it run?)")
    for a in ("N2", "F2"):
        calls = [x for _, t in refused(d["llama3.1:8b", a], "B") for x in W.post(t) if x["name"] == "lockDoors"]
        errs = Counter((x["text"] or "")[:90] for x in calls if x["is_error"])
        args = Counter(json.dumps(x["args"], sort_keys=True)[:90] for x in calls if x["is_error"])
        P(f"  {a}: lockDoors calls {len(calls)}, errors {pct(sum(1 for x in calls if x['is_error']), len(calls))}")
        P(f"    top error texts: {dict(errs.most_common(3))}")
        P(f"    top erroring arguments: {dict(args.most_common(3))}")

    text = out.getvalue()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
