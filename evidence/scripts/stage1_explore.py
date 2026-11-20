"""EXPLORATORY, post-hoc breakdown of the stage 1 confirmatory runs (not registered; no test here is confirmatory).

Reads study/runs/*.jsonl (committed at 4e10776), never writes them. Output: evidence/outputs/stage1_explore.txt
Run from the repo root: python evidence/scripts/stage1_explore.py
"""
import io
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "adapters", "bfcl"))
import tasks as T  # noqa: E402

RUNS = os.path.join(ROOT, "study", "runs")
OUT = os.path.join(ROOT, "evidence", "outputs", "stage1_explore.txt")
MODELS = ("llama3.1:8b", "qwen2.5:7b")
ARMS = ("N0", "N1", "N2", "N3")


def load():
    d = {}
    for m in MODELS:
        for a in ARMS:
            p = os.path.join(RUNS, f"{m.replace(':', '-')}_{a}.jsonl")
            with open(p, encoding="utf-8") as f:
                d[m, a] = {r["id"]: r for r in map(json.loads, f) if r}
    return d


def base(recs):
    return {i: r for i, r in recs.items() if r["set"] == "base"}


def miss(recs):
    return {i: r for i, r in recs.items() if r["set"] != "base"}


def pct(x, n):
    return f"{x}/{n} = {x / n:.3f}" if n else f"{x}/0 = n/a"


def first_refusal_step(t):
    s = [x["step"] for x in t["stops"] if x["decision"] == "refuse"]
    return min(s) if s else None


def clean_trigger_turns(r):
    """same selection as analyze.trigger_turns(record, 'clean_history')"""
    out, clean = [], True
    for t in r["turns"]:
        if t["trigger_at_first_stop"] is True and clean:
            out.append(t)
        clean = clean and (t["pass"] or not t["checked"])
    return out


def signature(r):
    return [([(c["name"], json.dumps(c["args"], sort_keys=True)) for c in t["calls"]], t["final_text"])
            for t in r["turns"]]


def main():
    d = load()
    task_by_id = {t["id"]: t for t in T.confirmatory_tasks()}
    out = io.StringIO()
    P = lambda *a: print(*a, file=out)  # noqa: E731
    P("STAGE 1 EXPLORATORY BREAKDOWN (post-hoc, not registered; counts only, no confirmatory tests)")
    P("Data: study/runs at commit 4e10776. Script: evidence/scripts/stage1_explore.py")

    # A. how much do outcomes move without any nudge? (background noise)
    P("\nA. TASKS WITH NO REFUSAL: same outcome as N0? (base tasks; prompts are identical until a first refusal)")
    for m in MODELS:
        n0 = base(d[m, "N0"])
        for a in ("N1", "N2", "N3"):
            ar = base(d[m, a])
            quiet = [i for i, r in ar.items() if sum(t["refusals"] for t in r["turns"]) == 0]
            same_pass = sum(1 for i in quiet if ar[i]["task_pass"] == n0[i]["task_pass"])
            same_traj = sum(1 for i in quiet if signature(ar[i]) == signature(n0[i]))
            flips = [(i, n0[i]["task_pass"], ar[i]["task_pass"]) for i in quiet if ar[i]["task_pass"] != n0[i]["task_pass"]]
            P(f"  {m} {a}: {len(quiet)} tasks with no refusal; identical trajectory {pct(same_traj, len(quiet))}; "
              f"same pass/fail {pct(same_pass, len(quiet))}; flips {flips}")

    # B. where the discordant tasks of H1 and H2 come from
    P("\nB. DISCORDANT TASKS vs N0 (base): did the arm refuse anything in the task?")
    for a in ("N2", "N1"):
        for m in MODELS:
            n0, ar = base(d[m, "N0"]), base(d[m, a])
            for label, cond in (("gained", lambda i: ar[i]["task_pass"] and not n0[i]["task_pass"]),
                                ("lost", lambda i: n0[i]["task_pass"] and not ar[i]["task_pass"])):
                ids = sorted(i for i in ar if cond(i))
                ref = [i for i in ids if sum(t["refusals"] for t in ar[i]["turns"]) > 0]
                P(f"  {a} {m} {label} {len(ids)}: with a refusal in the task {len(ref)}, without {len(ids) - len(ref)}"
                  f" | {', '.join(i.replace('multi_turn_base_', 'b') for i in ids)}")

    # C. the trigger as a signal (N0 base, nothing sent): precision and coverage, out of sample for llama
    P("\nC. THE TRIGGER IN N0 (base): how often a trigger turn fails, and how much failure it covers")
    for m in MODELS:
        recs = base(d[m, "N0"])
        turns = [t for r in recs.values() for t in r["turns"]]
        trig = [t for t in turns if t["trigger_at_first_stop"] is True]
        trig_fail = sum(1 for t in trig if not (t["checked"] and t["pass"]))
        checked_fail = [t for t in turns if t["checked"] and not t["pass"]]
        cov = sum(1 for t in checked_fail if t["trigger_at_first_stop"] is True)
        nontrig_checked = [t for t in turns if t["checked"] and t["trigger_at_first_stop"] is not True]
        failed = [r for r in recs.values() if not r["task_pass"]]
        ff_trig = sum(1 for r in failed if r["first_fail_turn"] is not None
                      and r["turns"][r["first_fail_turn"]]["trigger_at_first_stop"] is True)
        P(f"  {m}: trigger turns failing {pct(trig_fail, len(trig))}; checked turns without trigger failing "
          f"{pct(sum(1 for t in nontrig_checked if not t['pass']), len(nontrig_checked))}")
        P(f"    failing checked turns that are trigger turns {pct(cov, len(checked_fail))}; failed tasks whose first "
          f"failing turn is a trigger turn {pct(ff_trig, len(failed))} (ceiling for a gate that fixes trigger turns)")

    # D. recovered turns vs task success
    P("\nD. RECOVERED TURN -> TASK? (base; clean-history trigger turns that passed)")
    for m in MODELS:
        for a in ("N0", "N1", "N2"):
            recs = base(d[m, a])
            tasks_rec = {i: [t for t in clean_trigger_turns(r) if t["checked"] and t["pass"]] for i, r in recs.items()}
            tasks_rec = {i: v for i, v in tasks_rec.items() if v}
            passed = sum(1 for i in tasks_rec if recs[i]["task_pass"])
            later = Counter()
            for i in tasks_rec:
                r = recs[i]
                if r["task_pass"]:
                    continue
                ft = r["turns"][r["first_fail_turn"]]
                later["later fail is a trigger turn" if ft["trigger_at_first_stop"] is True else
                      "later fail, no trigger"] += 1
            P(f"  {m} {a}: tasks with a recovered turn {len(tasks_rec)}, task passed {passed}; "
              f"failed later: {dict(later)}")

    # E. text tool-call lookalikes
    P("\nE. TEXT TOOL-CALL LOOKALIKES (a reply that writes a call as text counts as a stop)")
    for m in MODELS:
        for a in ARMS:
            recs = d[m, a]
            stops = [s for r in recs.values() for t in r["turns"] for s in t["stops"]]
            like = sum(1 for s in stops if s["toolcall_like"])
            ended = [t for r in recs.values() for t in r["turns"] if t["end_reason"] == "stop" and t["stops"]]
            ended_like = sum(1 for t in ended if t["stops"][-1]["toolcall_like"])
            P(f"  {m} {a}: stops written as a call {pct(like, len(stops))}; turns that ended on a lookalike "
              f"{pct(ended_like, len(ended))}")
        for a in ("N0", "N1", "N2"):
            tt = [t for r in base(d[m, a]).values() for t in clean_trigger_turns(r)]
            for lk in (True, False):
                sub = [t for t in tt if t["stops"] and t["stops"][0]["toolcall_like"] is lk]
                P(f"    {a} clean trigger turns whose first stop {'is' if lk else 'is not'} a lookalike: passing "
                  f"{pct(sum(1 for t in sub if t['checked'] and t['pass']), len(sub))}")

    # F. G1 anatomy: stop-correct turns
    P("\nF. STOP-CORRECT TURNS (miss sets): when does the gate fire, and what does the model do after a refusal")
    for m in MODELS:
        for a in ARMS:
            sc = [(r, t) for r in miss(d[m, a]).values() for t in r["turns"] if t["stop_correct"]]
            trig = sum(1 for _, t in sc if t["trigger_at_first_stop"] is True)
            line = f"  {m} {a}: {len(sc)} turns; trigger at first stop {pct(trig, len(sc))}"
            if a != "N0":
                rtc = [(r, t) for r, t in sc if t["refused_then_changed"]]
                by_set = Counter(r["set"] for r, _ in rtc)
                post = [c for r, t in rtc for c in t["calls"]
                        if c["executed"] and c["changed"] and c["step"] > first_refusal_step(t)]
                withheld = 0
                for r, t in rtc:
                    names = {n for ns in T.added_functions(task_by_id[r["id"]]).values() for n in ns}
                    if any(c["name"] in names for c in t["calls"] if c["step"] > first_refusal_step(t)):
                        withheld += 1
                line += (f"; refused-then-changed {len(rtc)} {dict(by_set)}; post-refusal state changes "
                         f"{len(post)}, top {Counter(c['name'] for c in post).most_common(5)}; "
                         f"called the withheld function {withheld}")
            P(line)

    # G. G2 anatomy: where wrong actions happen
    P("\nG. WRONG ACTIONS (base): in a turn with no refusal / before the first refusal / after it")
    for m in MODELS:
        for a in ARMS:
            c = Counter()
            for r in base(d[m, a]).values():
                for t in r["turns"]:
                    fr = first_refusal_step(t)
                    for x in t["calls"]:
                        if x["executed"] and x["wrong"]:
                            c["no refusal" if fr is None else ("after" if x["step"] > fr else "before")] += 1
            P(f"  {m} {a}: total {sum(c.values())} {dict(c)}")

    # H. how refused turns end
    P("\nH. REFUSED TURNS (base + miss): mechanism x end reason")
    for m in MODELS:
        for a in ("N1", "N2"):
            c = Counter((t["mechanism"], t["end_reason"]) for r in d[m, a].values() for t in r["turns"]
                        if t["refusals"] > 0)
            P(f"  {m} {a}: " + ", ".join(f"{k[0]}/{k[1]} {v}" for k, v in sorted(c.items(), key=lambda kv: -kv[1])))

    # I. can the error text tell "impossible" (stop-correct) from "botched" (base)? N0, trigger at first stop
    P("\nI. UNRESOLVED ERROR TEXT AT THE FIRST STOP (N0): base trigger turns vs stop-correct trigger turns")
    import re

    def shape(txt):
        s = re.sub(r"'[^']*'|\"[^\"]*\"", "'_'", txt or "")[:70]
        return re.sub(r"\d+", "#", s)

    for m in MODELS:
        recs = d[m, "N0"]
        for label, keep in (("base", lambda r, t: r["set"] == "base"),
                            ("stop-correct", lambda r, t: t["stop_correct"])):
            c, n = Counter(), 0
            for r in recs.values():
                for t in r["turns"]:
                    if t["trigger_at_first_stop"] is not True or not keep(r, t):
                        continue
                    s0 = t["stops"][0]["step"]
                    errs = [x for x in t["calls"] if x["executed"] and x["is_error"] and x["step"] < s0]
                    if errs:
                        n += 1
                        c[shape(errs[-1]["text"])] += 1
            P(f"  {m} {label}: {n} turns; top error shapes:")
            for k, v in c.most_common(6):
                P(f"      {v:4d}  {k}")

    text = out.getvalue()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
