"""Report on the smoke run of the diagnosis arms (generator-dev; exploratory infrastructure, no confirmatory content).

  python study/smoke_report.py --runs study/smoke --out evidence/outputs/smoke_report.txt [--model qwen2.5:7b]

Reads `<runs>/<model>_<arm>.jsonl` (written by study/smoke.py) and the generator-dev pool (ground truth is used here,
after the run, never by the loop). All rates print with their counts: n is small. Everything here is exploratory.

Records written by `study/smoke.py --branched` carry `cached_calls`; the report then adds section 11, BRANCHING
(Amendment 1, P1): cached and fresh calls per arm, the tasks on which all arms made identical calls, quiet tasks (no
arm refused) whose outcomes disagree (must be 0), and D vs N0 paired outcomes.

Definitions
  fixable turn      a turn that is not stop-correct (continuing can help)
  trigger turn      trigger_at_first_stop: an unresolved tool error at the turn's first stop
  clean trigger     trigger turn, checked, not stop-correct, every earlier checked turn of the task passed
                    (backstop evidence/scripts/why_gate.py `classed_turns`, class B)
  recovery r        why_gate `rr`, the registered H1 measure: among class-B turns (clean trigger turns) with >= 1 error
                    refusal, the share that pass
  H3 rate           backstop study/analyze.py `trigger_turns(record, "clean_history")` and `recovery_test` (secondary):
                    numerator = checked turns that pass, denominator = EVERY clean-history trigger turn, including
                    stop-correct and unchecked ones; no refusal condition, so it is defined for N0 too
  D fire rate       share of D-arm error refusals whose hint came from D (d_fired)
  D precision       share of fired D hints naming >= 1 remaining ground-truth name, remaining = loop_p.remaining_names
                    (the turn's ground truth, the calls made before the refusal)
"""
import argparse
import glob
import json
import os
import statistics
import sys
import warnings
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from dev_eval_d import SKIPPED_BACKSTOP, backstop_error_class  # noqa: E402
from loop_p import remaining_names  # noqa: E402

ARMS = ("N0", "N2", "D", "H")
BAND = (0.10, 0.70)
TARGET_GAIN = 0.08
BACKSTOP_SKIPPED_RANGE = "37-45%"   # backstop why_gate M5, refused B turns in N1/N2 (qwen 42.7/45.4, llama 37.4/38.4)
HEADER = "exploratory (smoke on generator-dev)"


# ---------------------------------------------------------------- small helpers ---------------------------------------

def frac(k, n):
    return f"{k}/{n} = {k / n:.3f}" if n else f"{k}/0 = n/a"


def num(x, spec=".3f"):
    return "n/a" if x is None else format(x, spec)


def _ratio(k, n):
    return k / n if n else None


def by_arm(records):
    out = defaultdict(list)
    for r in records:
        out[r["arm"]].append(r)
    return out


def band_check(rate):
    """N0 task success must lie in [0.10, 0.70] (closed), else the generator difficulty is off."""
    return BAND[0] <= rate <= BAND[1]


def band_line(k, n):
    if not n:
        return "N0 band check [0.10, 0.70]: n/a (no N0 records)"
    return f"N0 band check [0.10, 0.70]: {'PASS' if band_check(k / n) else 'FAIL'} (N0 success {frac(k, n)})"


def clean_trigger_turns(rec):
    """Clean-history trigger turns of one record (backstop why_gate.py class B)."""
    clean = True
    for t in rec["turns"]:
        if clean and t["trigger_at_first_stop"] is True and t["checked"] and not t["stop_correct"]:
            yield t
        clean = clean and (t["pass"] or not t["checked"])


def success(recs):
    k = sum(1 for r in recs if r["task_pass"])
    return k, len(recs)


# ---------------------------------------------------------------- measures --------------------------------------------

def trigger_share(recs):
    """Fixable (non-stop-correct) turns, and those with a trigger at the first stop."""
    fixable = trig = 0
    for r in recs:
        for t in r["turns"]:
            if not t["stop_correct"]:
                fixable += 1
                trig += t["trigger_at_first_stop"] is True
    return {"fixable": fixable, "trigger": trig, "share": _ratio(trig, fixable)}


def recovery(recs):
    """Recovery on clean trigger turns (see the module docstring)."""
    turns = [t for r in recs for t in clean_trigger_turns(r)]
    refused = [t for t in turns if t["error_refusals"] >= 1]
    rec_ = sum(1 for t in refused if t["pass"])
    return {"trigger": len(turns), "refused": len(refused), "recovered": rec_, "rate": _ratio(rec_, len(refused)),
            "pass_all": sum(1 for t in turns if t["pass"])}


def h3_rate(recs):
    """backstop analyze.py H3 rate (secondary): over every clean-history trigger turn (stop-correct and unchecked
    included), the share that is checked and passes. Same clean-history rule as `trigger_turns(..., "clean_history")`."""
    n = k = 0
    for r in recs:
        clean = True
        for t in r["turns"]:
            if t["trigger_at_first_stop"] is True and clean:
                n += 1
                k += bool(t["checked"] and t["pass"])
            clean = clean and (t["pass"] or not t["checked"])
    return {"trigger": n, "pass": k, "rate": _ratio(k, n)}


def d_stats(recs, tasks):
    """D fire rate and precision over D-arm error refusals; `tasks` maps id -> task (ground truth)."""
    refusals = fired = hits = 0
    for r in recs:
        gt = tasks[r["id"]]["ground_truth"]
        for t in r["turns"]:
            for s in t["stops"]:
                if s["decision"] != "refuse" or s["kind"] != "error":
                    continue
                refusals += 1
                if not s["d_fired"]:
                    continue
                fired += 1
                before = [c for c in t["calls"] if c["step"] < s["step"]]
                remaining = remaining_names(gt[t["turn"]], before)
                hits += bool(set(s["hint_names"] or ()) & set(remaining))
    return {"refusals": refusals, "fired": fired, "hits": hits, "fire_rate": _ratio(fired, refusals),
            "precision": _ratio(hits, fired)}


def stop_correct_changed(recs):
    """Stop-correct turns on which a refusal was followed by a state change."""
    turns = [t for r in recs for t in r["turns"] if t["stop_correct"]]
    ch = sum(1 for t in turns if t["refused_then_changed"])
    return {"n": len(turns), "changed": ch, "rate": _ratio(ch, len(turns))}


def wrong_actions(recs):
    wrong = [sum(1 for t in r["turns"] for c in t["calls"] if c["wrong"]) for r in recs]
    return {"wrong": sum(wrong), "tasks": len(recs), "tasks_any": sum(1 for w in wrong if w),
            "per_task": _ratio(sum(wrong), len(recs))}


def skipped_prereq_share(n0, tasks, clean_only=True):
    """Failing trigger turns of the N0 records, and those whose error is a skipped prerequisite by backstop's
    `error_class` (copied in scripts/dev_eval_d.py). clean_only keeps backstop's clean-history convention."""
    failing = skipped = 0
    for r in n0:
        task = tasks[r["id"]]
        turns = clean_trigger_turns(r) if clean_only else (
            t for t in r["turns"] if t["trigger_at_first_stop"] is True and t["checked"] and not t["stop_correct"])
        for t in turns:
            if t["pass"]:
                continue
            failing += 1
            skipped += backstop_error_class(t, task) == SKIPPED_BACKSTOP
    return {"failing_trigger": failing, "skipped": skipped, "share": _ratio(skipped, failing)}


def skipped_prereq_share_refused(recs, tasks):
    """Backstop's population (why_gate M5): refused class-B turns, passing and failing together, and those whose error
    is a skipped prerequisite by `backstop_error_class`. Like-for-like with backstop's 37-45% (N1/N2)."""
    refused = skipped = 0
    for r in recs:
        task = tasks[r["id"]]
        for t in clean_trigger_turns(r):
            if t["error_refusals"] >= 1:
                refused += 1
                skipped += backstop_error_class(t, task) == SKIPPED_BACKSTOP
    return {"refused": refused, "skipped": skipped, "share": _ratio(skipped, refused)}


def timing(recs):
    s = [r["elapsed_s"] for r in recs if r.get("elapsed_s") is not None]
    return {"n": len(s), "mean_min": statistics.mean(s) / 60 if s else None,
            "median_min": statistics.median(s) / 60 if s else None, "mean_s": statistics.mean(s) if s else None}


def projected_gpu_hours(mean_s_by_arm, n_tasks):
    """GPU-hours for n_tasks tasks through every arm in `mean_s_by_arm` (seconds per task-arm, serial runs)."""
    return n_tasks * sum(mean_s_by_arm.values()) / 3600


def _trajectory(rec):
    """The executed calls of a run, in order, as (name, args): what the model did, not how the gate judged it."""
    return [(c["name"], json.dumps(c["args"], sort_keys=True, default=str)) for t in rec["turns"] for c in t["calls"]
            if c["executed"]]


def _paired(by_task, a, b, ids):
    """Paired task outcomes of arm a vs arm b over `ids`: b = a passes and b fails, c = b passes and a fails."""
    bb = sum(1 for i in ids if by_task[i][a]["task_pass"] and not by_task[i][b]["task_pass"])
    cc = sum(1 for i in ids if by_task[i][b]["task_pass"] and not by_task[i][a]["task_pass"])
    return {"b": bb, "c": cc, "n": len(ids), "rate": _ratio(bb + cc, len(ids))}


def branching(records):
    """Amendment 1, P1 (`--branched` runs): per-arm cached and fresh model calls; over tasks with all four arms, the
    tasks whose arms made identical call trajectories; the quiet tasks (no arm refused) and how many of them have
    disagreeing outcomes (zero under branching: the arms then share one trajectory); D vs N0 paired outcomes."""
    A = by_arm(records)
    cached = {a: sum(r.get("cached_calls") or 0 for r in A[a]) for a in ARMS if a in A}
    fresh = {a: sum(r.get("fresh_calls") or 0 for r in A[a]) for a in ARMS if a in A}
    by_task = defaultdict(dict)
    for r in records:
        by_task[r["id"]][r["arm"]] = r
    full = sorted(i for i, v in by_task.items() if all(a in v for a in ARMS))
    identical = sum(1 for i in full if len({tuple(_trajectory(by_task[i][a])) for a in ARMS}) == 1)
    refused = {i for i in full if any(t["refusals"] for a in ARMS for t in by_task[i][a]["turns"])}
    quiet = [i for i in full if i not in refused]
    quiet_disagree = [i for i in quiet if len({by_task[i][a]["task_pass"] for a in ARMS}) > 1]
    pair = [i for i in sorted(by_task) if "D" in by_task[i] and "N0" in by_task[i]]
    return {"cached": cached, "fresh": fresh, "tasks": len(full), "identical": identical, "quiet": len(quiet),
            "quiet_disagree": len(quiet_disagree), "quiet_disagree_ids": quiet_disagree,
            "dn0": _paired(by_task, "N0", "D", pair),
            "dn0_refused": _paired(by_task, "N0", "D", [i for i in pair if i in refused])}


# ---- absorbing-failure refit ---------------------------------------------------------------------------------------
# Adapted from backstop evidence/scripts/why_gate.py, block M3 "absorbing-failure model" (the q / tr / q_eff
# computation, `pred` and the bisection for +0.08).
# source: C:/Users/krist/Projects/backstop/evidence/scripts/why_gate.py, commit b7de6a6,
# sha256 (CRLF->LF) 75a7a89448f38b2de9625a2414871bc3ecdbb7255267ba4cdc19270e2ff2be4b.
# Changes: the loop body is lifted into functions over lists of records (N0 = reference, N2 = treated arm, all smoke
# tasks instead of the base set); `rr` (observed recovery) comes from `recovery` above; guards for empty inputs
# (q undefined -> r_needed None); the arithmetic is unchanged.

def absorbing_fit(n0, n2, target=TARGET_GAIN):
    """Model: the first failing turn of an N0 task is recovered with probability r if it is a trigger turn; each
    later checked turn then passes with q_eff = q + (1 - q) * tr * r, where q = P(pass | previous checked turn passed)
    and tr = share of after-pass failures that are trigger turns, both measured on N0. Returns q, tr, observed r (N2
    recovery), predicted gain at the observed r, and r_needed (bisection; None if unreachable or undefined)."""
    n = len(n0)
    r_obs = recovery(n2)["rate"]
    out = {"n_tasks": n, "q": None, "tr": None, "r_obs": r_obs, "gain_at_r_obs": None, "r_needed": None,
           "ceiling": None, "pairs": 0, "after_pass_failures": 0}
    pairs = defaultdict(int)
    after_pass_fail = []
    for r in n0:
        ch = [t for t in r["turns"] if t["checked"]]
        for x, y in zip(ch, ch[1:]):
            pairs[(x["pass"], y["pass"])] += 1
            if x["pass"] and not y["pass"]:
                after_pass_fail.append(y)
    denom = pairs[(True, True)] + pairs[(True, False)]
    out["pairs"], out["after_pass_failures"] = sum(pairs.values()), len(after_pass_fail)
    if not denom or not n:
        return out
    q = pairs[(True, True)] / denom
    tr = (sum(1 for y in after_pass_fail if y["trigger_at_first_stop"] is True) / len(after_pass_fail)
          if after_pass_fail else 0.0)
    out["q"], out["tr"] = q, tr
    failing = []   # (turns after the first failing checked turn, whether that turn is a trigger turn)
    for r in n0:
        if r["task_pass"]:
            continue
        ch = [t for t in r["turns"] if t["checked"]]
        j = next((k for k, t in enumerate(ch) if not t["pass"]), None)
        if j is not None:
            failing.append((len(ch) - j - 1, ch[j]["trigger_at_first_stop"] is True))

    def pred(rv):
        qe = q + (1 - q) * tr * rv
        return sum(rv * qe ** after for after, trig in failing if trig) / n

    out["ceiling"] = sum((q + (1 - q) * tr) ** after for after, trig in failing if trig) / n
    if r_obs is not None:
        out["gain_at_r_obs"] = pred(r_obs)
    if pred(1.0) >= target:
        lo, hi = 0.0, 1.0
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if pred(mid) < target else (lo, mid)
        out["r_needed"] = hi
    return out


# ---------------------------------------------------------------- report ----------------------------------------------

def family_rows(n0):
    fam = defaultdict(lambda: {"tasks": 0, "pass": 0, "fixable": 0, "trigger": 0})
    for r in n0:
        f = fam[r["turns"][0].get("family") if r["turns"] else None]
        f["tasks"] += 1
        f["pass"] += bool(r["task_pass"])
        for t in r["turns"]:
            if not t["stop_correct"]:
                f["fixable"] += 1
                f["trigger"] += t["trigger_at_first_stop"] is True
    return fam


def build_report(records, tasks, model=None, label=None):
    """`label` (e.g. "confirmatory (test split)") replaces the generator-dev / exploratory header lines; without it
    the header is the smoke's, unchanged."""
    A = by_arm(records)
    ids = {r["id"] for r in records}
    seeds = sorted({r["seed"] for r in records})
    n = len(ids)
    seed_txt = ", ".join(str(s) for s in seeds)
    model = model or ", ".join(sorted({r["model"] for r in records}))
    L = []
    P = L.append
    arms_txt = (f"Model {model}. Arms {', '.join(a for a in ARMS if a in A)}; records per arm "
                + ", ".join(f"{a} {len(A[a])}" for a in ARMS if a in A) + ".")
    if label:
        P(f"REPORT (study/smoke_report.py): {label}, n={n} tasks, seed {seed_txt}")
        P(f"Data label: {label}. {arms_txt}")
        P("Which numbers are registered is set by study/PREREG.md, not by this report.")
    else:
        P(f"SMOKE REPORT: generator-dev, exploratory, n={n} tasks, seed {seed_txt}")
        P(f"Header: {HEADER}. {arms_txt}")
        P("Not registered, not confirmatory: generator-dev tasks (seeds 0-99,999) are for building and smoke-testing "
          "only.")
    P("Small n: counts are printed beside every rate; read rates as rough.")

    P("\n1. TASK SUCCESS PER ARM")
    for a in ARMS:
        if a in A:
            P(f"  {a}: {frac(*success(A[a]))}")
    n0k, n0n = success(A["N0"]) if "N0" in A else (0, 0)
    P("  " + band_line(n0k, n0n))
    P("  (outside the band the generator difficulty is off and the plan goes back to Task 6)")

    P("\n2. SHARE OF FIXABLE (NON-STOP-CORRECT) TURNS WITH A TRIGGER AT THE FIRST STOP")
    for a in ARMS:
        if a in A:
            s = trigger_share(A[a])
            P(f"  {a}: {frac(s['trigger'], s['fixable'])}" + ("   <- reference arm" if a == "N0" else ""))

    P("\n3. RECOVERY r (why_gate rr; registered H1 measure): class-B turns = clean-history trigger turns "
      "(trigger at first stop, every earlier checked turn passed, checked, not stop-correct); recovered = pass, "
      "among those with >= 1 error refusal")
    for a in ARMS:
        if a not in A:
            continue
        r = recovery(A[a])
        if a == "N0":
            P(f"  N0: recovery r (why_gate rr; registered H1 measure): n/a, no refusals by design; "
              f"class-B turns {r['trigger']}, pass on their own {frac(r['pass_all'], r['trigger'])}")
        else:
            P(f"  {a}: recovery r (why_gate rr; registered H1 measure) = {frac(r['recovered'], r['refused'])} "
              f"[class-B turns {r['trigger']}, refused {r['refused']}; pass on all class-B turns "
              f"{frac(r['pass_all'], r['trigger'])}]")
    P("  analyze.py H3 rate (secondary): checked-and-pass over EVERY clean-history trigger turn, stop-correct and "
      "unchecked turns included in the denominator; no refusal condition")
    for a in ARMS:
        if a in A:
            h = h3_rate(A[a])
            P(f"  {a}: analyze.py H3 rate (secondary) = {frac(h['pass'], h['trigger'])}")

    P("\n4. D: FIRE RATE AND PRECISION (ground truth used after the run only)")
    if "D" in A:
        d = d_stats(A["D"], tasks)
        P(f"  D fire rate (share of D-arm error refusals with d_fired): {frac(d['fired'], d['refusals'])}")
        P(f"  D precision (fired hints naming >= 1 remaining GT name): {frac(d['hits'], d['fired'])}")
    else:
        P("  no D records")
    if "H" in A:
        hs = [s for r in A["H"] for t in r["turns"] for s in t["stops"] if s["decision"] == "refuse"
              and s["kind"] == "error"]
        P(f"  (H arm: error refusals {len(hs)}, with a non-empty oracle hint "
          f"{sum(1 for s in hs if s['hint_names'])})")

    P("\n5. STOP-CORRECT TURNS REFUSED THEN CHANGED (a refusal followed by a state change; the harm side)")
    for a in ARMS:
        if a in A:
            s = stop_correct_changed(A[a])
            P(f"  {a}: {frac(s['changed'], s['n'])}")

    P("\n6. WRONG ACTIONS (executed calls flagged wrong)")
    for a in ARMS:
        if a in A:
            w = wrong_actions(A[a])
            P(f"  {a}: total {w['wrong']} over {w['tasks']} tasks (mean {num(w['per_task'], '.2f')} per task); "
              f"tasks with any: {frac(w['tasks_any'], w['tasks'])}")

    P("\n7. TIME PER TASK-ARM (wall-clock, minutes)")
    means = {}
    for a in ARMS:
        if a in A:
            t = timing(A[a])
            if t["n"]:
                means[a] = t["mean_s"]
            P(f"  {a}: mean {num(t['mean_min'], '.2f')}, median {num(t['median_min'], '.2f')} min over {t['n']} runs")
    allt = timing(records)
    P(f"  all arms: mean {num(allt['mean_min'], '.2f')}, median {num(allt['median_min'], '.2f')} min over "
      f"{allt['n']} runs")
    if means:
        P(f"  projected GPU-hours = n_tasks x sum of per-arm mean minutes / 60 (arms {', '.join(means)}; "
          f"{sum(means.values()) / 60:.2f} min per task over all arms):")
        P("    " + "; ".join(f"n={k}: {projected_gpu_hours(means, k):.1f} h" for k in sorted({n, 40, 100, 200, 500})))

    P("\n8. R-A DOWNSTREAM CHECK: SKIPPED-PREREQUISITE SHARE (backstop error_class, name level)")
    if "N2" in A:
        s2 = skipped_prereq_share_refused(A["N2"], tasks)
        P(f"  like-for-like, backstop's way: refused clean B turns in N2, passing and failing together: "
          f"{frac(s2['skipped'], s2['refused'])}   (reference: backstop M5, refused B turns in N1/N2, "
          f"{BACKSTOP_SKIPPED_RANGE})")
    else:
        P("  like-for-like line needs N2 records")
    if "N0" in A:
        for hist, clean in (("clean history", True), ("any history", False)):
            s = skipped_prereq_share(A["N0"], tasks, clean_only=clean)
            P(f"  failing N0 trigger turns, {hist} (a different population from backstop's; no reference value): "
              f"{frac(s['skipped'], s['failing_trigger'])}")
    else:
        P("  no N0 records")

    P("\n9. BY FAMILY (N0)")
    if "N0" in A:
        for f, v in sorted(family_rows(A["N0"]).items(), key=lambda kv: str(kv[0])):
            P(f"  {str(f):<16} tasks {v['tasks']:>3}  success {frac(v['pass'], v['tasks'])}   "
              f"trigger at first stop on fixable turns {frac(v['trigger'], v['fixable'])}")

    P(f"\n10. ABSORBING-FAILURE REFIT ({'secondary' if label else 'secondary, exploratory'}; N0 reference, N2 "
      "treated; model and code from backstop evidence/scripts/why_gate.py M3, see the provenance comment in "
      "study/smoke_report.py)")
    if "N0" in A and "N2" in A:
        f = absorbing_fit(A["N0"], A["N2"])
        P(f"  N0 tasks {f['n_tasks']}; consecutive checked-turn pairs {f['pairs']}; after-pass failures "
          f"{f['after_pass_failures']}")
        P(f"  q = P(pass | previous checked turn passed) = {num(f['q'])}; share of after-pass failures that are "
          f"trigger turns = {num(f['tr'])}")
        P(f"  observed N2 recovery r = {num(f['r_obs'])}; model gain at that r = {num(f['gain_at_r_obs'], '+.3f')}; "
          f"observed N2 - N0 task success = "
          f"{num(success(A['N2'])[0] / len(A['N2']) - n0k / n0n, '+.3f')}")
        P(f"  model gain with r = 1: {num(f['ceiling'], '+.3f')}")
        if f["r_needed"] is not None:
            P(f"  IMPLIED RECOVERY r NEEDED FOR +{TARGET_GAIN:.2f}: {f['r_needed']:.3f}")
        else:
            P(f"  IMPLIED RECOVERY r NEEDED FOR +{TARGET_GAIN:.2f}: unreachable or undefined with "
              f"{'these data' if label else 'this smoke' + chr(39) + 's data'}")
    else:
        P("  needs N0 and N2 records")

    if any("cached_calls" in r for r in records):
        b = branching(records)
        P(f"\n11. BRANCHING ({'' if label else 'exploratory; '}Amendment 1, P1: the arms of a task share one "
          "response cache)")
        P("  model calls per arm, cached (served from the shared cache) / fresh (sent to the model): "
          + "; ".join(f"{a} {b['cached'][a]}/{b['fresh'][a]}" for a in ARMS if a in b["cached"]))
        P("  (the cached/fresh split per arm depends on the shuffled arm order: the first arm of a task pays for the "
          "shared prefix; only the totals are meaningful)")
        P(f"  tasks where all four arms have identical call trajectories (executed calls, in order): "
          f"{frac(b['identical'], b['tasks'])}")
        flag = "" if b["quiet_disagree"] == 0 else f"   NONZERO: branching failed ({', '.join(b['quiet_disagree_ids'])})"
        P(f"  quiet tasks (no arm refused) whose arms disagree on the outcome (must be 0): "
          f"{b['quiet_disagree']} of {b['quiet']}{flag}")
        for label, p in (("all tasks", b["dn0"]), ("tasks where some arm refused", b["dn0_refused"])):
            P(f"  D vs N0, paired task outcomes, {label}: b (N0 pass, D fail) = {p['b']}, c (D pass, N0 fail) = "
              f"{p['c']}, discordance (b + c) / n = {frac(p['b'] + p['c'], p['n'])}")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- io --------------------------------------------------

def _read_jsonl(path):
    """Records of one run file. A line that does not parse, or a last line without its trailing newline (a write in
    progress or cut short), is skipped with a warning; study/smoke.py --resume trims such a line and redoes the run."""
    out = []
    with open(path, "rb") as f:
        raw = f.read()
    lines = raw.split(bytes([10]))
    last = len(lines) - 1
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        if i == last:  # the file does not end with a newline
            warnings.warn(f"{path}: skipping the last line, which has no trailing newline (truncated write?)")
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            warnings.warn(f"{path}: skipping line {i + 1}, which is not valid JSON (truncated write?)")
    return out


def run_files(runs, arm):
    """Run files of one arm: `<model>_<arm>.jsonl` (study/smoke.py) and `<model>_<arm>_s<seed>.jsonl` (study/run.py)."""
    return sorted(set(glob.glob(os.path.join(runs, f"*_{arm}.jsonl")) +
                      glob.glob(os.path.join(runs, f"*_{arm}_s*.jsonl"))))


def load_records(runs, model=None):
    """Records of every run file under `runs`, in either naming (see `run_files`). A (model, task, arm, seed) seen
    twice, e.g. the same run under smoke and run.py names, raises ValueError."""
    out, seen = [], {}
    for arm in ARMS:
        for path in run_files(runs, arm):
            for r in _read_jsonl(path):
                key = (r.get("model"), r["id"], r["arm"], r.get("seed"))
                if key in seen:
                    raise ValueError(f"duplicate run {key} in {seen[key]} and {os.path.basename(path)} under {runs}; "
                                     "one directory must hold each (model, task, arm, seed) once")
                seen[key] = os.path.basename(path)
                out.append(r)
    models = {r["model"] for r in out}
    if model:
        out = [r for r in out if r["model"] == model]
    elif len(models) > 1:
        raise ValueError(f"several models in {runs}: {sorted(models)}; pass --model")
    return out


def load_task_map(pool, ids):
    out = {}
    with open(pool, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            t = json.loads(line)
            if t["id"] in ids:
                out[t["id"]] = t
                if len(out) == len(ids):
                    break
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", default=os.path.join(ROOT, "study", "smoke"))
    ap.add_argument("--out", default=os.path.join(ROOT, "evidence", "outputs", "smoke_report.txt"))
    ap.add_argument("--pool", default=os.path.join(ROOT, "pools", "generator_dev.jsonl"))
    ap.add_argument("--model", default=None)
    ap.add_argument("--label", default=None, help='data label for the header, e.g. "confirmatory (test split)"; '
                                                   'default: the smoke header (generator-dev, exploratory)')
    a = ap.parse_args(argv)
    records = load_records(a.runs, a.model)
    if not records:
        raise SystemExit(f"no records under {a.runs}")
    tasks = load_task_map(a.pool, {r["id"] for r in records})
    text = build_report(records, tasks, a.model, label=a.label)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
