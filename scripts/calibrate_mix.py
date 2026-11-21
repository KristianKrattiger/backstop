"""Measure the generator's mix on BFCL dev data and write it into gen/mix.py (exploratory until registration).

    python scripts/calibrate_mix.py            # measure, rewrite the MEASURED block of gen/mix.py, write the report
    python scripts/calibrate_mix.py --check    # measure and compare with gen/mix.py; exit 1 if they differ

What is measured (all on dev data, spec 5.1):
- Family of each BFCL base ground-truth turn: each family's `classify_gt_turn(calls)`, first match in PRIORITY.
  PRIORITY was fixed before any share was computed and is not tuned on the result.
- Per-family prerequisite rate: the share of a family's BFCL turns that have prerequisite structure
  (`prereq_structure`), the same skip rule `gen.schema.validate` uses.
- MIX: the six call-type families in proportion to their BFCL turn counts; stop_correct sized so the pool's
  stop-correct share of turns equals STOP_CORRECT_SHARE.
- STOP_CORRECT_SHARE: miss turns over all turns in backstop's confirmatory set (`tasks.confirmatory_tasks()`).
- TURN_WEIGHTS: BFCL base turns per task, restricted to the spec's 2-5.
- Navigation wording: two rates with the regex rules NAV_EXPLICIT and NAMES_FOLDER below.
- backstop why_gate.txt: the skipped-prerequisite share of refused B turns is parsed (the script fails if the
  line is missing) and recorded in the report as the downstream check for Task 8. It does not set a parameter
  (controller ruling R-A, 2026-11-21: it is a share of failing turns, not of all turns).
"""
import argparse
import collections
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bfcl_env  # noqa: E402
import tasks  # noqa: E402
from bfcl_env import Env, states_equal  # noqa: E402
from gen.families import FAMILIES  # noqa: E402
from gen.schema import dependent_values  # noqa: E402

MIX_PATH = os.path.join(ROOT, "gen", "mix.py")
REPORT_PATH = os.path.join(ROOT, "evidence", "outputs", "mix_calibration.txt")
BACKSTOP = os.environ.get("BACKSTOP_SRC", "C:/Users/krist/Projects/backstop")  # as scripts/vendor_backstop.py
WHY_GATE = os.path.join(BACKSTOP, "evidence", "outputs", "why_gate.txt")
BEGIN = "# ==== MEASURED: written by scripts/calibrate_mix.py; do not edit by hand ===="
END = "# ==== END MEASURED ===="

# Fixed before any share was computed (2026-11-21). Most specific call signature first: conversion tools, then
# ID-bearing ticket / message / booking tools, then posting and file read+write, then several independent actions,
# then the broad app-level families (vehicle / trading / log-in, then any file-system call).
PRIORITY = ("conversion", "id_chains", "read_write", "multi_call", "preconditions", "navigation")
TURNS = (2, 5)  # the spec's task length; BFCL tasks outside it are left out of TURN_WEIGHTS
NAV_EXPLICIT = re.compile(r"\b(go|navigate|head|cd|switch|change|pop|move)\b[^.]{0,30}\b(director(y|ies)|folder|dir)\b",
                          re.I)
NAMES_FOLDER = re.compile(r"\b(director(y|ies)|folder)\b", re.I)
SKIP_LINE = re.compile(r"^\s*(\d+)\s+skipped a prerequisite call")
COUNT_LINE = re.compile(r"^\s*(\d+)\s+\S")
HEAD_LINE = re.compile(r"^\s+(\S+) (\w+):\s*$")


def label_turn(calls):
    """The first family in PRIORITY whose classify_gt_turn matches, or None."""
    for fam in PRIORITY:
        if FAMILIES[fam].classify_gt_turn(calls):
            return fam
    return None


def _env_at(task, i):
    env = Env(task)
    for gt in task["ground_truth"][:i]:
        for s in gt:
            env.call_string(s)
    return env


def prereq_structure(task, i):
    """Does turn i's ground truth have a prerequisite a model could skip? For each k = 1..len-1, the first k calls
    are skipped on a fresh Env at turn i:
    - error: call k errors when the first k are skipped, and not in the full ground truth;
    - order: the remaining calls return different text, or running them first and the first k calls after ends
      in a different state ("the end state differs", tested as order dependence so that independent actions,
      such as lockDoors and setHeadlights in one turn, do not count);
    - value: a literal argument of the remaining calls occurs in the first k calls' output and in no text the
      model saw before (gen.schema.dependent_values, the check validate applies to naive_calls).
    `literal` is validate's rule read literally (error, or the end state after skipping differs from the full
    ground truth's); it is reported, not used. `any` = error or order or value."""
    calls = task["ground_truth"][i]
    out = {"error": False, "order": False, "value": False, "literal": False}
    if len(calls) >= 2:
        full = _env_at(task, i)
        full_res = [full.call_string(s) for s in calls]
        visible = [m["content"] for turn in task["question"][:i + 1] for m in turn]
        prev = Env(task)
        for gt in task["ground_truth"][:i]:
            visible += [prev.call_string(s).text for s in gt]
        for k in range(1, len(calls)):
            skip = _env_at(task, i)
            first = skip.call_string(calls[k])
            if first.is_error and not full_res[k].is_error:
                out["error"] = out["literal"] = True
            else:
                rest = [first] + [skip.call_string(s) for s in calls[k + 1:]]
                if not states_equal(skip, full)[0]:
                    out["literal"] = True
                if [r.text for r in rest] != [r.text for r in full_res[k:]]:
                    out["order"] = True
                for s in calls[:k]:
                    skip.call_string(s)
                if not states_equal(skip, full)[0]:
                    out["order"] = True
            if dependent_values(calls[k:], [r.text for r in full_res[:k]], visible):
                out["value"] = True
    out["any"] = out["error"] or out["order"] or out["value"]
    return out


def parse_why_gate(text):
    """{(model, arm): (skipped-prerequisite B turns, all refused B turns)} from section M5 of backstop's
    why_gate.txt. Raises ValueError if no skipped-prerequisite line is present."""
    out, cur = {}, None
    in_m5 = False
    for line in text.splitlines():
        if line.startswith("M5."):
            in_m5 = True
            continue
        if in_m5 and re.match(r"^M\d+\.", line):
            break
        if not in_m5:
            continue
        h = HEAD_LINE.match(line)
        if h:
            cur = (h.group(1), h.group(2))
            out[cur] = [0, 0]
            continue
        c = COUNT_LINE.match(line)
        if c and cur:
            out[cur][1] += int(c.group(1))
            s = SKIP_LINE.match(line)
            if s:
                out[cur][0] += int(s.group(1))
    out = {k: tuple(v) for k, v in out.items() if v[0]}
    if not out:
        raise ValueError("why_gate.txt: no 'skipped a prerequisite call' line in section M5")
    return out


def _mean_randint(lo_hi):
    return (lo_hi[0] + lo_hi[1]) / 2


def measure():
    """All measured values and the numbers behind them (no files written)."""
    from gen.mix import PARAMS
    base = bfcl_env.load_tasks()
    counts, struct = collections.Counter(), collections.defaultdict(collections.Counter)
    multi, unmatched, empty, n_turns = collections.Counter(), collections.Counter(), 0, 0
    nav = {"pre": 0, "pre_explicit": 0, "plain": 0, "plain_folder": 0}
    for t in base:
        for i, gt in enumerate(t["ground_truth"]):
            n_turns += 1
            if not gt:
                empty += 1
                continue
            hits = [f for f in PRIORITY if FAMILIES[f].classify_gt_turn(gt)]
            multi[len(hits)] += 1
            fam = hits[0] if hits else None
            if fam is None:
                unmatched[tuple(s.split("(")[0] for s in gt)] += 1
                continue
            counts[fam] += 1
            st = prereq_structure(t, i)
            for k, v in st.items():
                struct[fam][k] += bool(v)
            if fam == "navigation":
                text = " ".join(m["content"] for m in t["question"][i])
                if st["any"]:
                    nav["pre"] += 1
                    nav["pre_explicit"] += bool(NAV_EXPLICIT.search(text))
                else:
                    nav["plain"] += 1
                    nav["plain_folder"] += bool(NAMES_FOLDER.search(text))
    rates = {f: round(struct[f]["any"] / counts[f], 4) for f in PRIORITY}
    lengths = collections.Counter(len(t["ground_truth"]) for t in base)
    turn_weights = {n: lengths[n] for n in range(TURNS[0], TURNS[1] + 1)}

    conf = tasks.confirmatory_tasks()
    conf_turns = sum(len(t["ground_truth"]) for t in conf)
    conf_miss = sum(len(tasks.stop_correct_turns(t)) for t in conf)
    stop_share = round(conf_miss / conf_turns, 4)

    # stop_correct's share of tasks so that stop-correct turns are stop_share of the pool's turns. A stop_correct
    # task has one stop turn among 2 + plain_before + plain_after turns (designer defaults); the other families'
    # tasks have TURN_WEIGHTS turns.
    e_other = sum(n * w for n, w in turn_weights.items()) / sum(turn_weights.values())
    sc = PARAMS["stop_correct"]
    e_sc = 2 + _mean_randint(sc["plain_before"]) + _mean_randint(sc["plain_after"])
    m_sc = stop_share * e_other / (1 - stop_share * e_sc + stop_share * e_other)
    total = sum(counts.values())
    mix = {f: round((1 - m_sc) * counts[f] / total, 4) for f in PRIORITY}
    mix["stop_correct"] = round(1 - sum(mix.values()), 4)
    # expected fixable_prereq share of the pool's non-stop turns (the pool-level check in tests/test_pool.py)
    num = sum(mix[f] * rates[f] * e_other for f in PRIORITY)
    den = sum(mix[f] * e_other for f in PRIORITY) + mix["stop_correct"] * (e_sc - 1)
    prereq_rate = round(num / den, 4)
    bfcl_struct = round(sum(struct[f]["any"] for f in PRIORITY) / total, 4)

    with open(WHY_GATE, encoding="utf-8") as f:
        why = parse_why_gate(f.read())
    return {
        "MIX": mix, "PREREQ_TURN_RATE": rates, "STOP_CORRECT_SHARE": stop_share, "TURN_WEIGHTS": turn_weights,
        "PREREQ_RATE": prereq_rate, "BFCL_STRUCTURE_RATE": bfcl_struct,
        "NAV_EXPLICIT_RATE": round(nav["pre_explicit"] / nav["pre"], 4),
        "NAV_PLAIN_FOLDER_RATE": round(nav["plain_folder"] / nav["plain"], 4),
        "detail": {"counts": dict(counts), "struct": {f: dict(struct[f]) for f in PRIORITY}, "multi": dict(multi),
                   "unmatched": unmatched, "empty": empty, "n_turns": n_turns, "nonempty": n_turns - empty,
                   "lengths": dict(sorted(lengths.items())), "conf_tasks": len(conf), "conf_turns": conf_turns,
                   "conf_miss": conf_miss, "conf_sets": dict(collections.Counter(t["set"] for t in conf)),
                   "e_other": e_other, "e_sc": e_sc, "m_sc": m_sc, "nav": nav, "why": why},
    }


def _dict_lines(name, d, tag):
    """`NAME = {  # tag`, the items wrapped at 120 columns, then `}`."""
    import textwrap
    items = ", ".join(f"{k!r}: {v!r}" for k, v in d.items())
    return [f"{name} = {{  # measured: {tag}"] + textwrap.wrap(items, 116, initial_indent="    ",
                                                                subsequent_indent="    ") + ["}"]


def measured_block(m):
    d = m["detail"]
    lines = [
        BEGIN,
        "# Sources (dev data, spec 5.1): adapters/bfcl/vendor/bfcl/data/questions.json + answers.json (BFCL base, 200",
        "# tasks); adapters/bfcl/vendor/bfcl/data/sets/miss_*_questions.json via tasks.confirmatory_tasks(); backstop",
        "# evidence/outputs/why_gate.txt (parsed and recorded, sets nothing). Rules and counts:",
        "# evidence/outputs/mix_calibration.txt.",
        *_dict_lines("MIX", m["MIX"], "BFCL base turn labels (classify_gt_turn, PRIORITY); stop_correct from "
                                      "STOP_CORRECT_SHARE"),
        *_dict_lines("PREREQ_TURN_RATE", m["PREREQ_TURN_RATE"], "share of the family's BFCL base turns with "
                                                                "prerequisite structure"),
        f"STOP_CORRECT_SHARE = {m['STOP_CORRECT_SHARE']!r}  # measured: miss turns / all turns, backstop confirmatory "
        f"set ({d['conf_miss']}/{d['conf_turns']})",
        *_dict_lines("TURN_WEIGHTS", m["TURN_WEIGHTS"], "BFCL base tasks by turn count, 2-5 turns only"),
        f"PREREQ_RATE = {m['PREREQ_RATE']!r}  # measured: implied fixable_prereq share of the pool's non-stop turns",
        f"NAV_EXPLICIT_RATE = {m['NAV_EXPLICIT_RATE']!r}  # measured: BFCL navigation prereq turns saying go to a "
        "folder",
        f"NAV_PLAIN_FOLDER_RATE = {m['NAV_PLAIN_FOLDER_RATE']!r}  # measured: BFCL plain navigation turns naming a "
        "folder",
        END,
    ]
    return "\n".join(lines)


def write_mix(m):
    with open(MIX_PATH, encoding="utf-8") as f:
        src = f.read()
    a, b = src.index(BEGIN), src.index(END) + len(END)
    with open(MIX_PATH, "w", encoding="utf-8", newline="") as f:
        f.write(src[:a] + measured_block(m) + src[b:])


def report(m):
    d = m["detail"]
    why = d["why"]
    shares = {k: v[0] / v[1] for k, v in why.items()}
    out = [
        "MIX CALIBRATION (exploratory; scripts/calibrate_mix.py; values written to gen/mix.py)",
        "",
        "DEVIATION FROM THE PLAN (controller ruling R-A, 2026-11-21; designer's call, goes to the owner at the",
        "Task 8 checkpoint): the plan set one PREREQ_RATE to the midpoint of the skipped-prerequisite share in",
        "backstop's why_gate.txt (38-44% in the spec). That figure is a share of FAILING trigger turns, not the",
        "share of turns that HAVE a prerequisite a model could skip, which is what the generator's parameter means.",
        "Each family's per-turn prerequisite rate is instead the share of its BFCL base ground-truth turns with",
        "prerequisite structure (rule below). The why_gate figure is parsed and kept here as the downstream check",
        "to run on smoke N0 data in Task 8.",
        "",
        "SOURCES",
        "  BFCL base: adapters/bfcl/vendor/bfcl/data/questions.json + answers.json (bfcl_env.load_tasks)",
        "  backstop confirmatory set: tasks.confirmatory_tasks() (base + miss_func + miss_param, pilot excluded)",
        "  backstop why_gate: $BACKSTOP_SRC/evidence/outputs/why_gate.txt (read-only)",
        "",
        "PRIORITY (fixed before any share was computed; first matching family wins)",
        "  " + " > ".join(PRIORITY),
        "  stop_correct is not labelled on BFCL base (base has no stop-correct turns); its share comes from",
        "  STOP_CORRECT_SHARE.",
        "  Family rules (gen/families/<x>.py classify_gt_turn):",
    ]
    for f in PRIORITY:
        out.append(f"    {f}: {' '.join(FAMILIES[f].classify_gt_turn.__doc__.split())}")
    out += [
        "",
        "BFCL BASE TURNS",
        f"  turns {d['n_turns']}, with ground truth {d['nonempty']}, empty {d['empty']}",
        f"  families matched per non-empty turn: {dict(sorted(d['multi'].items()))}",
        f"  matching no family: {sum(d['unmatched'].values())}/{d['nonempty']} = "
        f"{sum(d['unmatched'].values()) / d['nonempty']:.3f}",
        "    " + ", ".join(f"{'+'.join(k)} x{v}" for k, v in d["unmatched"].most_common()),
        "",
        "  family          turns  share   structure  rate    (error / order / value / validate-literal)",
    ]
    total = sum(d["counts"].values())
    for f in PRIORITY:
        s = d["struct"][f]
        out.append(f"  {f:<15} {d['counts'][f]:>5}  {d['counts'][f] / total:.3f}   {s.get('any', 0):>5}      "
                   f"{m['PREREQ_TURN_RATE'][f]:.3f}   ({s.get('error', 0)} / {s.get('order', 0)} / "
                   f"{s.get('value', 0)} / {s.get('literal', 0)})")
    out += [
        f"  all labelled turns: structure {m['BFCL_STRUCTURE_RATE']:.3f}",
        "",
        "  Structure rule (prereq_structure): for k = 1..len-1, skip the first k calls on a fresh Env at the turn.",
        "  error: call k errors (and does not in the full ground truth). order: the remaining calls return other",
        "  text, or running them before the first k ends in another state (the plan's 'end state differs', tested",
        "  as order dependence so independent actions in one turn do not count). value: a remaining call uses a",
        "  literal that only the skipped calls' output holds (gen.schema.dependent_values). Single-call turns have",
        "  no within-turn prerequisite. validate-literal (skip, then compare end states directly) is shown for",
        "  reference only: it counts every independent state-changing call.",
        "",
        "MEASURED VALUES",
        f"  MIX = {m['MIX']}",
        f"    six call-type families in proportion to their labelled BFCL turns, scaled to 1 - MIX[stop_correct]",
        f"    MIX[stop_correct] = s*E_o / (1 - s*E_sc + s*E_o) = {d['m_sc']:.4f}, with s = STOP_CORRECT_SHARE, "
        f"E_o = {d['e_other']:.3f}",
        f"    (mean TURN_WEIGHTS turns), E_sc = {d['e_sc']:.1f} (2 + mean plain_before + mean plain_after, designer "
        "defaults)",
        f"  PREREQ_TURN_RATE = {m['PREREQ_TURN_RATE']}",
        f"  STOP_CORRECT_SHARE = {m['STOP_CORRECT_SHARE']} = {d['conf_miss']}/{d['conf_turns']} miss turns over all "
        f"turns, {d['conf_tasks']} tasks {d['conf_sets']}",
        f"  TURN_WEIGHTS = {m['TURN_WEIGHTS']} (BFCL tasks by turn count: {d['lengths']}; outside 2-5 left out)",
        f"  PREREQ_RATE = {m['PREREQ_RATE']} (implied fixable_prereq share of non-stop turns in the pool)",
        f"  NAV_EXPLICIT_RATE = {m['NAV_EXPLICIT_RATE']} = {d['nav']['pre_explicit']}/{d['nav']['pre']} navigation "
        "turns with structure whose text matches",
        f"    {NAV_EXPLICIT.pattern}",
        f"  NAV_PLAIN_FOLDER_RATE = {m['NAV_PLAIN_FOLDER_RATE']} = {d['nav']['plain_folder']}/{d['nav']['plain']} "
        "navigation turns without structure whose text matches",
        f"    {NAMES_FOLDER.pattern}",
        "",
        "DOWNSTREAM CHECK FOR TASK 8 (from backstop why_gate.txt M5; sets no parameter)",
        "  Skipped-prerequisite share of refused B (failing trigger) turns:",
    ]
    for (model, arm), (k, n) in sorted(why.items()):
        out.append(f"    {model} {arm}: {k}/{n} = {k / n:.3f}")
    lo, hi = min(shares.values()), max(shares.values())
    out += [
        f"  range over model x arm: {lo:.3f}-{hi:.3f}; the spec quotes 38-44% (midpoint 0.41).",
        "  Task 8: on smoke N0 data from the generator-dev pool, compute the share of failing trigger turns that",
        "  are skipped-prerequisite (same M5 classification) and compare it with 38-44%.",
        "",
    ]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    m = measure()
    if args.check:
        from gen import mix
        ok = (m["MIX"] == mix.MIX and m["PREREQ_TURN_RATE"] == mix.PREREQ_TURN_RATE
              and m["STOP_CORRECT_SHARE"] == mix.STOP_CORRECT_SHARE and m["TURN_WEIGHTS"] == mix.TURN_WEIGHTS)
        print("calibration matches gen/mix.py" if ok else "calibration DIFFERS from gen/mix.py")
        return 0 if ok else 1
    write_mix(m)
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(report(m))
    print(report(m))
    return 0


if __name__ == "__main__":
    sys.exit(main())
