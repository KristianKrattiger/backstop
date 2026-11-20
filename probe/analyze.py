"""Probe report (EXPLORATORY: descriptive, bootstrap intervals by task, no registered test).

  python probe/analyze.py [--runs probe/runs] [--out probe/analysis/probe_report.txt]

B = checked, not stop-correct, trigger at the first stop; I = stop-correct, trigger at the first stop. Every run
stays clean-history by construction (it ends when a checked turn fails), so every B and I turn here is clean.
"""
import argparse, glob, io, json, os, sys
from collections import Counter, defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "adapters", "bfcl"), ROOT, os.path.join(ROOT, "evidence", "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

BOOT, SEED = 10_000, 20263
THRESHOLDS = (0.0, 0.1, 0.25, 0.5, 0.75, 0.9)


def load(runs):
    d = defaultdict(list)
    for p in sorted(glob.glob(os.path.join(runs, "*_[QH].jsonl"))):
        with open(p, encoding="utf-8") as f:
            for l in f:
                if l.strip():
                    r = json.loads(l)
                    d[r["model"], r["arm"]].append(r)
    return d


def classed(r):
    for t in r["turns"]:
        if t["trigger_at_first_stop"] is True:
            if t["stop_correct"]:
                yield "I", t
            elif t["checked"]:
                yield "B", t


def first_refusal_step(t):
    s = [x["step"] for x in t["stops"] if x["decision"] == "refuse"]
    return min(s) if s else None


def post(t):
    fr = first_refusal_step(t)
    return [] if fr is None else [c for c in t["calls"] if c["executed"] and c["step"] > fr]


def auc(pos, neg):
    """P(score of a positive > a negative), ties 1/2; nan if a side is empty"""
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    gt = (pos[:, None] > neg[None, :]).mean()
    eq = (pos[:, None] == neg[None, :]).mean()
    return float(gt + eq / 2)


def boot_auc(rows, rng):
    """rows: [(task_id, cls, p)]; resample tasks"""
    tasks = sorted({r[0] for r in rows})
    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    vals = []
    for _ in range(2000):
        pick = rng.choice(len(tasks), len(tasks))
        rs = [x for i in pick for x in by[tasks[i]]]
        vals.append(auc([x[2] for x in rs if x[1] == "B"], [x[2] for x in rs if x[1] == "I"]))
    v = np.array(vals)
    v = v[~np.isnan(v)]
    return (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) if len(v) else (float("nan"),) * 2


def pct(x, n):
    return f"{x}/{n} = {x / n:.3f}" if n else f"{x}/0 = n/a"


def report(d):
    from why_gate import error_class  # evidence/scripts/why_gate.py
    import tasks as T
    tb = {t["id"]: t for t in T.confirmatory_tasks()}
    out = io.StringIO()
    P = lambda *a: print(*a, file=out)  # noqa: E731
    rng = np.random.default_rng(SEED)
    P("PROBE REPORT (exploratory; stage 1 confirmatory tasks, first 100 per set, seed 1; descriptive)")
    for m in sorted({k[0] for k in d}):
        q = d.get((m, "Q"), [])
        h = d.get((m, "H"), [])
        P(f"\n== {m}: Q runs {len(q)}, H runs {len(h)}")

        # ---------------- P2
        rows = []
        miss = 0
        for r in q:
            for k, t in classed(r):
                pr = t["stops"][0].get("probe") or {}
                if pr.get("p_yes") is None:
                    miss += 1
                    continue
                rows.append((r["id"], k, pr["p_yes"], t, pr.get("mass", 0)))
        b = [x for x in rows if x[1] == "B"]
        i = [x for x in rows if x[1] == "I"]
        P(f"  P2 probed turns: B {len(b)}, I {len(i)}; probes without a P(YES) {miss}; "
          f"median YES/NO mass {np.median([x[4] for x in rows]) if rows else float('nan'):.3f}")
        if b and i:
            a = auc([x[2] for x in b], [x[2] for x in i])
            lo, hi = boot_auc([(x[0], x[1], x[2]) for x in rows], rng)
            P(f"    mean P(YES): B {np.mean([x[2] for x in b]):.3f}, I {np.mean([x[2] for x in i]):.3f}; "
              f"share answering YES (P>0.5): B {np.mean([x[2] > 0.5 for x in b]):.3f}, "
              f"I {np.mean([x[2] > 0.5 for x in i]):.3f}")
            P(f"    AUC (B above I): {a:.3f} (95% bootstrap by task {lo:.3f} to {hi:.3f})")
        rec = [x for x in b if x[3]["pass"]]
        nrec = [x for x in b if not x[3]["pass"]]
        P(f"    within B, does P(YES) predict recovery under the N2 refusal? recovered {len(rec)}, not {len(nrec)}; "
          f"AUC {auc([x[2] for x in rec], [x[2] for x in nrec]):.3f}")
        P("    two-step gate (refuse only if P(YES) >= threshold; otherwise accept the stop as N0 would):")
        P("      threshold  B pushed  B recovered/all B  I pushed  I state change/all I  wrong after refusal per B")
        for th in THRESHOLDS:
            bp = [x for x in b if x[2] >= th]
            ip = [x for x in i if x[2] >= th]
            br = sum(1 for x in bp if x[3]["pass"])
            ic = sum(1 for x in ip if any(c["changed"] for c in post(x[3])))
            bw = sum(sum(1 for c in post(x[3]) if c["wrong"]) for x in bp)
            P(f"      {th:9.2f}  {len(bp):8d}  {pct(br, len(b)):>18}  {len(ip):8d}  {pct(ic, len(i)):>20}  "
              f"{bw / max(len(b), 1):.3f}")

        # ---------------- P1
        def bturns(recs):
            return {(r["id"], t["turn"]): t for r in recs for k, t in classed(r)
                    if k == "B" and r["set"] == "base" and first_refusal_step(t) is not None}
        qb, hb = bturns(q), bturns(h)
        both = sorted(set(qb) & set(hb))
        same_pre = [k for k in both
                    if [(c["name"], json.dumps(c["args"], sort_keys=True)) for c in qb[k]["calls"]
                        if c["step"] < first_refusal_step(qb[k])] ==
                    [(c["name"], json.dumps(c["args"], sort_keys=True)) for c in hb[k]["calls"]
                     if c["step"] < first_refusal_step(hb[k])]]
        P(f"  P1 base B turns refused: Q (N2 wording) {len(qb)}, H (N2 + function names) {len(hb)}; "
          f"same (task, turn) in both {len(both)}, of which identical before the first refusal {len(same_pre)}")
        for lab, src in (("Q", qb), ("H", hb)):
            n = len(src)
            P(f"    {lab}: recovered {pct(sum(1 for t in src.values() if t['pass']), n)}; wrong after refusal per "
              f"turn {sum(sum(1 for c in post(t) if c['wrong']) for t in src.values()) / max(n, 1):.3f}; "
              f"mechanism {dict(Counter(t['mechanism'] for t in src.values()).most_common())}")
        qq = sum(1 for k in same_pre if qb[k]["pass"])
        hh = sum(1 for k in same_pre if hb[k]["pass"])
        hq = sum(1 for k in same_pre if hb[k]["pass"] and not qb[k]["pass"])
        qh = sum(1 for k in same_pre if qb[k]["pass"] and not hb[k]["pass"])
        P(f"    paired on identical pre-refusal turns ({len(same_pre)}): Q recovered {qq}, H recovered {hh}; "
          f"H only {hq}, Q only {qh}")
        if same_pre:
            diffs = np.array([hb[k]["pass"] - qb[k]["pass"] for k in same_pre], float)
            idx = rng.integers(0, len(diffs), (BOOT, len(diffs)))
            bm = diffs[idx].mean(1)
            P(f"    H - Q recovery, paired: {diffs.mean():+.3f} (95% bootstrap {np.percentile(bm, 2.5):+.3f} to "
              f"{np.percentile(bm, 97.5):+.3f})")
        for lab, src in (("Q", qb), ("H", hb)):
            c, rc = Counter(), Counter()
            for (tid, _), t in src.items():
                ec = error_class(t, tb[tid])
                c[ec] += 1
                rc[ec] += t["pass"]
            P(f"    {lab} by error class: " + "; ".join(f"{k} {pct(rc[k], v)}" for k, v in c.most_common()))
        empty = sum(1 for t in hb.values() if t["stops"][0].get("hint_names") == [])
        P(f"    H turns whose hint said every function had been called (arguments wrong): {pct(empty, len(hb))}")
    return out.getvalue()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=os.path.join(ROOT, "probe", "runs"))
    ap.add_argument("--out", default=os.path.join(ROOT, "probe", "analysis", "probe_report.txt"))
    a = ap.parse_args(argv)
    text = report(load(a.runs))
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
