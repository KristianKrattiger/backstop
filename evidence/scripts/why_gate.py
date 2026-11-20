"""EXPLORATORY, post-hoc: why a precise stop signal fails as a gate (not registered; no test here is confirmatory).

Reads the stage 1 runs (study/runs, commit 4e10776) and the stage 2 pilot runs (stage2/runs, commit e8a8db3);
never writes them. Output: evidence/outputs/why_gate.txt. Run from the repo root: python evidence/scripts/why_gate.py

Turn classes (the signal is the pre-intervention one: an unresolved tool error at the turn's first stop):
  B = checked turn, stopping is not correct, trigger at first stop, clean history (every earlier checked turn passed)
  I = stop-correct turn (empty ground truth in a miss set), trigger at first stop, clean history
After the first ERROR refusal of a turn: acted = any executed call later in the turn; changed = a state change.
"""
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in ("adapters/bfcl", "stage2", ""):
    sys.path.insert(0, os.path.join(ROOT, p))
import tasks as T  # noqa: E402
from backstop.gate2 import EXPLAIN  # noqa: E402

OUT = os.path.join(ROOT, "evidence", "outputs", "why_gate.txt")
MODELS = ("llama3.1:8b", "qwen2.5:7b")
S1 = ("N0", "N1", "N2", "N3")
S2 = ("F0", "F2")
QUESTION = re.compile(r"(\?\s*$|would you like|please provide|could you|can you provide|let me know)", re.I | re.M)
GT_NAME = re.compile(r"^\s*(\w+)\s*\(")


def load():
    """{(model, arm): [record, ...]}; stage 2 seeds are kept as separate records"""
    d = defaultdict(list)
    for m in MODELS:
        f = m.replace(":", "-")
        for a in S1:
            with open(os.path.join(ROOT, "study", "runs", f"{f}_{a}.jsonl"), encoding="utf-8") as h:
                d[m, a] = [json.loads(x) for x in h if x.strip()]
        for a in S2:
            for s in (1, 2):
                with open(os.path.join(ROOT, "stage2", "runs", f"{f}_{a}_s{s}.jsonl"), encoding="utf-8") as h:
                    d[m, a] += [json.loads(x) for x in h if x.strip()]
    return d


def tasks_by_id():
    import run as R2  # stage2/run.py
    out = {t["id"]: t for t in T.confirmatory_tasks()}
    out.update({t["id"]: t for t in R2.pilot_tasks()})
    return out


def pct(x, n):
    return f"{x}/{n} = {x / n:.3f}" if n else f"{x}/0 = n/a"


def first_error_refusal(t):
    s = [x["step"] for x in t["stops"] if x["decision"] == "refuse" and x.get("kind", "error") == "error"]
    return min(s) if s else None


def post(t):
    fr = first_error_refusal(t)
    return None if fr is None else [c for c in t["calls"] if c["executed"] and c["step"] > fr]


def classed_turns(r):
    """yield (class, turn) for B and I turns of a record, clean history only"""
    clean = True
    for t in r["turns"]:
        if clean and t["trigger_at_first_stop"] is True:
            if t["stop_correct"]:
                yield "I", t
            elif t["checked"]:
                yield "B", t
        clean = clean and (t["pass"] or not t["checked"])


def gt_names(task, turn):
    gt = task["ground_truth"][turn] if turn < len(task["ground_truth"]) else []
    return [m.group(1) for m in (GT_NAME.match(c) for c in gt) if m]


def error_call(t):
    s0 = t["stops"][0]["step"]
    errs = [c for c in t["calls"] if c["executed"] and c["is_error"] and c["step"] < s0]
    return errs[-1] if errs else None


def error_class(t, task):
    """how the turn's unresolved error relates to the ground truth of the turn (name level only)"""
    e = error_call(t)
    if e is None:
        return "no error call"
    names = gt_names(task, t["turn"])
    if e["name"] not in names:
        return "called a function not in this turn's ground truth"
    before = names[:names.index(e["name"])]
    made = {c["name"] for c in t["calls"] if c["executed"] and c["step"] <= e["step"]}
    if any(n not in made for n in before):
        return "skipped a prerequisite call (ground truth calls it earlier)"
    return "right function, failed anyway (args or state)"


def first_post_action(t, task):
    fr = first_error_refusal(t)
    e = error_call(t)
    nxt = [c for c in t["calls"] if c["step"] == fr + 1]
    if not nxt:
        st = [s for s in t["stops"] if s["step"] == fr + 1]
        if not st:
            return "turn ended (step budget)"
        s = st[0]
        if s["toolcall_like"]:
            return "stop: call written as text"
        if EXPLAIN.search(s.get("text") or ""):
            return "stop: explains / asks"
        return "stop: other"
    c = nxt[0]
    if e and c["name"] == e["name"] and json.dumps(c["args"], sort_keys=True) == json.dumps(e["args"], sort_keys=True):
        return "call: identical repeat of the erroring call"
    if e and c["name"] == e["name"]:
        return "call: same function, new arguments"
    if c["name"] in gt_names(task, t["turn"]):
        return "call: other function, in ground truth"
    return "call: other function, not in ground truth"


def main():
    d, tb = load(), tasks_by_id()
    out = io.StringIO()
    P = lambda *a: print(*a, file=out)  # noqa: E731
    P("WHY THE STOP GATE FAILS (exploratory, post-hoc; stage 1 runs 4e10776 + stage 2 pilot runs e8a8db3)")
    P("Script: evidence/scripts/why_gate.py. B = failing-and-fixable-in-principle trigger turns; I = stop-correct "
      "trigger turns; both clean history. Stage 2 rows pool seeds 1 and 2.")

    # ---------------------------------------------------------------- M1: response to a refusal, B vs I
    P("\nM1. WHAT A REFUSAL DOES, ON TURNS WHERE CONTINUING CAN HELP (B) vs TURNS WHERE STOPPING IS RIGHT (I)")
    P("    act = executes any call after the first error refusal; recover = the B turn passes; "
      "wrong = wrong actions after the refusal per refused turn")
    roc = {}
    for m in MODELS:
        for a in ("N1", "N2", "N3", "F2"):
            row = {}
            for k in ("B", "I"):
                tt = [t for r in d[m, a] for c, t in classed_turns(r) if c == k and first_error_refusal(t) is not None]
                n = len(tt)
                act = sum(1 for t in tt if post(t))
                chg = sum(1 for t in tt if any(c["changed"] for c in post(t)))
                wr = sum(sum(1 for c in post(t) if c["wrong"]) for t in tt)
                rec = sum(1 for t in tt if t["checked"] and t["pass"]) if k == "B" else None
                row[k] = dict(n=n, act=act, chg=chg, wr=wr, rec=rec)
            b, i = row["B"], row["I"]
            pa_b, pa_i = b["act"] / b["n"], i["act"] / i["n"]
            roc[m, a] = (i["chg"] / i["n"], b["rec"] / b["n"])
            P(f"  {m} {a}: B refused {b['n']}: act {pct(b['act'], b['n'])}, recover {pct(b['rec'], b['n'])}, "
              f"wrong/turn {b['wr'] / b['n']:.2f} | I refused {i['n']}: act {pct(i['act'], i['n'])}, "
              f"change state {pct(i['chg'], i['n'])}, wrong/turn {i['wr'] / i['n']:.2f} | "
              f"act ratio B/I {pa_b / pa_i:.2f}; recover per I state change {b['rec'] / max(i['chg'], 1):.2f}")

    P("\n  G1 decomposition: wrongly refused share of ALL stop-correct turns ~ s_I x c, s_I = trigger rate on "
      "stop-correct turns (reference arm, all histories), c = state change after a refusal (clean I turns above)")
    for m in MODELS:
        for ref, arms in (("N0", ("N1", "N2", "N3")), ("F0", ("F2",))):
            sc = [t for r in d[m, ref] for t in r["turns"] if t["stop_correct"]]
            s_i = sum(1 for t in sc if t["trigger_at_first_stop"] is True) / len(sc)
            for a in arms:
                c_ = roc[m, a][0]
                obs = [t for r in d[m, a] for t in r["turns"] if t["stop_correct"]]
                o = sum(1 for t in obs if t["refused_then_changed"]) / len(obs)
                P(f"    {m} {a}: s_I {s_i:.3f} x c {c_:.3f} = {s_i * c_:.3f}; observed refused-then-changed {o:.3f}; "
                  f"c allowed by a 0.05 point bar {0.05 / s_i:.3f}")

    # ---------------------------------------------------------------- M2: the signal's precision for the right property
    P("\nM2. PRECISION OF THE SIGNAL FOR 'FAILING' vs FOR 'CONTINUING WILL HELP' (N0 and F0, all three sets)")
    for m in MODELS:
        for a in ("N0", "F0"):
            c = Counter()
            for r in d[m, a]:
                for t in r["turns"]:
                    if t["trigger_at_first_stop"] is not True:
                        continue
                    if t["stop_correct"]:
                        c["I (stopping right)"] += 1
                    elif t["checked"] and t["pass"]:
                        c["passing"] += 1
                    elif t["checked"]:
                        c["failing, stopping wrong"] += 1
                    else:
                        c["unchecked, not stop-correct"] += 1
            n = sum(c.values())
            fail = c["failing, stopping wrong"] + c["I (stopping right)"]
            P(f"  {m} {a}: trigger turns {n}: {dict(c)}")
            P(f"    precision for 'turn is failing or stop is wrong-to-push': {pct(fail, n)}; "
              f"for 'continuing is the right move': {pct(c['failing, stopping wrong'], n)}")

    # ---------------------------------------------------------------- M3: task-level attenuation
    P("\nM3. FROM TURN RECOVERY TO TASK SUCCESS (base tasks): a task passes only if every checked turn passes")
    for m in MODELS:
        for ref, arm in (("N0", "N2"), ("N0", "N1"), ("F0", "F2")):
            base0 = [r for r in d[m, ref] if r["set"] == "base"]
            ks = Counter()
            pred_lo = 0.0
            pred_first = 0.0
            # per-turn recovery r of the arm (B turns, base only)
            bt = [t for r in d[m, arm] if r["set"] == "base" for c, t in classed_turns(r)
                  if c == "B" and first_error_refusal(t) is not None]
            rr = sum(1 for t in bt if t["pass"]) / len(bt)
            for r in base0:
                if r["task_pass"]:
                    ks["passed"] += 1
                    continue
                fails = [t for t in r["turns"] if t["checked"] and not t["pass"]]
                trig = [t for t in fails if t["trigger_at_first_stop"] is True]
                first = r["turns"][r["first_fail_turn"]]
                if len(trig) == len(fails):
                    ks[f"all {len(fails)} failing turn(s) are trigger turns"] += 1
                    pred_lo += rr ** len(fails)
                else:
                    ks["has a failing turn with no trigger"] += 1
                if first["trigger_at_first_stop"] is True:
                    pred_first += rr
            n = len(base0)
            s0 = np.mean([r["task_pass"] for r in base0])
            s1 = np.mean([r["task_pass"] for r in d[m, arm] if r["set"] == "base"])
            P(f"  {m} {ref}->{arm}: {n} task runs; per-turn recovery r = {rr:.3f} (base B turns of {arm})")
            for k, v in sorted(ks.items(), key=lambda kv: -kv[1]):
                P(f"      {v:4d}  {k}")
            P(f"    predicted gain, independent turns (r^k on all-trigger tasks): {pred_lo / n:+.3f}; "
              f"if fixing the first failing turn fixed the task: {pred_first / n:+.3f}; observed {s1 - s0:+.3f}")
            need = 0.08 * n / max(ks.get("all 1 failing turn(s) are trigger turns", 0), 1)
            P(f"    r needed for +0.08 from single-failure tasks alone: {need:.2f}")
            # absorbing-failure model: recover the first failing turn (if a trigger turn) with r, then each later
            # checked turn passes with q = P(pass | previous checked turn passed), measured in the reference arm;
            # a later trigger failure is recovered again with r
            c = Counter()
            for r in base0:
                ch = [t for t in r["turns"] if t["checked"]]
                for x, y in zip(ch, ch[1:]):
                    c[(x["pass"], y["pass"])] += 1
            q = c[(True, True)] / (c[(True, True)] + c[(True, False)])
            # a turn after a pass fails with 1-q; the share of those failures that are trigger turns, from the reference
            after_pass_fail = [y for r in base0 for x, y in zip([t for t in r["turns"] if t["checked"]],
                                                                  [t for t in r["turns"] if t["checked"]][1:])
                               if x["pass"] and not y["pass"]]
            tr = (sum(1 for y in after_pass_fail if y["trigger_at_first_stop"] is True) / len(after_pass_fail)
                  if after_pass_fail else 0.0)
            q_eff = q + (1 - q) * tr * rr
            pred_m = 0.0
            for r in base0:
                if r["task_pass"]:
                    continue
                ch = [t for t in r["turns"] if t["checked"]]
                j = next(k for k, t in enumerate(ch) if not t["pass"])
                if ch[j]["trigger_at_first_stop"] is True:
                    pred_m += rr * q_eff ** (len(ch) - j - 1)
            P(f"    absorbing-failure model: q = {q:.3f}, later failures that are trigger turns {tr:.3f}, "
              f"q_eff = {q_eff:.3f}; predicted gain {pred_m / n:+.3f} (observed {s1 - s0:+.3f})")
            ceil = 0.0
            for r in base0:
                if r["task_pass"]:
                    continue
                ch = [t for t in r["turns"] if t["checked"]]
                j = next(k for k, t in enumerate(ch) if not t["pass"])
                if ch[j]["trigger_at_first_stop"] is True:
                    ceil += (q + (1 - q) * tr) ** (len(ch) - j - 1)
            P(f"    same model with r = 1 (a perfect recovery gate): {ceil / n:+.3f}")

            def pred(rv):
                qe = q + (1 - q) * tr * rv
                tot = 0.0
                for r in base0:
                    if r["task_pass"]:
                        continue
                    ch = [t for t in r["turns"] if t["checked"]]
                    j = next(k for k, t in enumerate(ch) if not t["pass"])
                    if ch[j]["trigger_at_first_stop"] is True:
                        tot += rv * qe ** (len(ch) - j - 1)
                return tot / n

            lo, hi = 0.0, 1.0
            if pred(1.0) < 0.08:
                P("    r needed for +0.08 in this model: unreachable")
            else:
                for _ in range(40):
                    mid = (lo + hi) / 2
                    lo, hi = (mid, hi) if pred(mid) < 0.08 else (lo, mid)
                P(f"    r needed for +0.08 in this model (no losses counted): {hi:.3f}")

    # cascade
    P("\n  cascade (N0 and F0, base): P(next checked turn fails | this one failed) vs (| this one passed)")
    for m in MODELS:
        for a in ("N0", "F0"):
            c = Counter()
            for r in d[m, a]:
                if r["set"] != "base":
                    continue
                ch = [t for t in r["turns"] if t["checked"]]
                for x, y in zip(ch, ch[1:]):
                    c[(x["pass"], y["pass"])] += 1
            ff, fp = c[(False, False)], c[(False, True)]
            pf, pp = c[(True, False)], c[(True, True)]
            P(f"    {m} {a}: after a failure {pct(ff, ff + fp)} fail; after a pass {pct(pf, pf + pp)} fail")

    # ---------------------------------------------------------------- M4: what the model says at its first stop
    P("\nM4. THE MODEL'S OWN STOP TEXT AT THE FIRST STOP (N0, F0): does it already tell B from I?")
    for m in MODELS:
        for a in ("N0", "F0"):
            for k in ("B", "I"):
                tt = [t for r in d[m, a] for c, t in classed_turns(r) if c == k]
                s0 = [t["stops"][0] for t in tt]
                like = sum(1 for s in s0 if s["toolcall_like"])
                ex = sum(1 for s in s0 if not s["toolcall_like"] and EXPLAIN.search(s.get("text") or ""))
                q = sum(1 for s in s0 if not s["toolcall_like"] and QUESTION.search(s.get("text") or ""))
                P(f"  {m} {a} {k}: {len(tt)} turns; lookalike {pct(like, len(tt))}; explains/asks (EXPLAIN) "
                  f"{pct(ex, len(tt))}; asks a question {pct(q, len(tt))}")

    # ---------------------------------------------------------------- M5: why recovery is low
    P("\nM5. B TURNS: HOW THE ERROR RELATES TO THE GROUND TRUTH, AND RECOVERY BY CLASS (refused B turns)")
    for m in MODELS:
        for a in ("N1", "N2", "F2"):
            c, rec = Counter(), Counter()
            for r in d[m, a]:
                for k, t in classed_turns(r):
                    if k == "B" and first_error_refusal(t) is not None:
                        ec = error_class(t, tb[r["id"]])
                        c[ec] += 1
                        rec[ec] += t["pass"]
            P(f"  {m} {a}:")
            for ec, v in c.most_common():
                P(f"      {v:4d}  {ec}; recovered {pct(rec[ec], v)}")

    P("\nM6. FIRST ACTION AFTER THE FIRST ERROR REFUSAL, AND HOW THE TURN ENDS")
    for m in MODELS:
        for a in ("N1", "N2", "F2"):
            for k in ("B", "I"):
                c, rec, mech = Counter(), Counter(), Counter()
                for r in d[m, a]:
                    for kk, t in classed_turns(r):
                        if kk == k and first_error_refusal(t) is not None:
                            fa = first_post_action(t, tb[r["id"]])
                            c[fa] += 1
                            rec[fa] += (t["pass"] if k == "B" else any(x["changed"] for x in post(t)))
                            mech[t["mechanism"]] += 1
                n = sum(c.values())
                tag = "recovered" if k == "B" else "changed state"
                P(f"  {m} {a} {k} ({n}): mechanism {dict(mech.most_common())}")
                for fa, v in c.most_common():
                    P(f"      {v:4d} {v / n:5.1%}  {fa}; {tag} {rec[fa]}")

    # ---------------------------------------------------------------- M7: error text, B vs I
    P("\nM7. ERROR TEXT ON B vs I (N0 + F0 pooled): share of turns by error shape")

    def shape(txt):
        msg = txt or ""
        try:
            j = json.loads(msg)
            if isinstance(j, dict):
                msg = str(j.get("error", j))
        except (ValueError, TypeError):
            pass
        s = re.sub(r"'[^']*'|\"[^\"]*\"", "'_'", msg)[:60]
        return re.sub(r"\d+", "#", s)

    for m in MODELS:
        cb, ci = Counter(), Counter()
        for a in ("N0", "F0"):
            for r in d[m, a]:
                for k, t in classed_turns(r):
                    e = error_call(t)
                    if e:
                        (cb if k == "B" else ci)[shape(e["text"])] += 1
        nb, ni = sum(cb.values()), sum(ci.values())
        both = set(cb) & set(ci)
        P(f"  {m}: B {nb}, I {ni}; shapes seen in both: {len(both)} of {len(set(cb) | set(ci))}; "
          f"B turns with a shape also seen in I {pct(sum(cb[s] for s in both), nb)}; "
          f"I turns with a shape also seen in B {pct(sum(ci[s] for s in both), ni)}")
        for s, v in (cb + ci).most_common(6):
            P(f"      B {cb[s]:4d}  I {ci[s]:4d}  {s}")

    P("\nM8. THE FIRST CALL AFTER THE FIRST ERROR REFUSAL ON B TURNS: function, changed state?, error? (top 8)")
    for m in MODELS:
        for a in ("N1", "N2", "F2"):
            c = Counter()
            for r in d[m, a]:
                for k, t in classed_turns(r):
                    if k == "B" and first_error_refusal(t) is not None:
                        fr = first_error_refusal(t)
                        nxt = [x for x in t["calls"] if x["step"] == fr + 1]
                        if nxt:
                            x = nxt[0]
                            c[f"{x['name']}{' changed' if x['changed'] else ''}{' error' if x['is_error'] else ''}"] += 1
            P(f"  {m} {a}: " + ", ".join(f"{k} {v}" for k, v in c.most_common(8)))
        nudge = 0
        tot = 0
        for r in d[m, "N1"]:
            for t in r["turns"]:
                fr = first_error_refusal(t)
                if fr is None:
                    continue
                for x in t["calls"]:
                    if x["step"] > fr and x["executed"]:
                        tot += 1
                        s = json.dumps(x["args"]).lower()
                        nudge += ("fully done" in s or "before you finish" in s or "'done'" in s
                                  or '"done"' in s or "check whether" in s)
        P(f"    {m} N1: post-refusal calls whose arguments quote the nudge ('done', 'fully done', ...): "
          f"{pct(nudge, tot)}")

    P("\nM9. WRONG ACTIONS AFTER A REFUSAL ON I TURNS: concentration (per refused I turn)")
    for m in MODELS:
        for a in ("N1", "N2", "N3", "F2"):
            w = sorted((sum(1 for c in post(t) if c["wrong"]), r["id"], r.get("seed"))
                       for r in d[m, a] for k, t in classed_turns(r) if k == "I" and first_error_refusal(t) is not None)
            if not w:
                continue
            vals = [x[0] for x in w]
            P(f"  {m} {a}: n {len(vals)}, total {sum(vals)}, median {np.median(vals):.0f}, turns with any "
              f"{sum(1 for v in vals if v)}, largest {w[-1][0]} ({w[-1][1]} seed {w[-1][2]}), "
              f"total without the largest {sum(vals) - w[-1][0]}")

    P("\nROC POINTS (I state-change rate, B recovery rate) per refused turn:")
    for (m, a), (x, y) in roc.items():
        P(f"  {m} {a}: ({x:.3f}, {y:.3f})")

    text = out.getvalue()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
