"""Measure the generator's mix on BFCL dev data and write it into gen/mix.py (exploratory until registration).

    python scripts/calibrate_mix.py            # measure, rewrite the MEASURED block of gen/mix.py, write the report
    python scripts/calibrate_mix.py --check    # measure and compare with gen/mix.py; exit 1 if they differ

What is measured (all on dev data, spec 5.1):
- Family of each BFCL base ground-truth turn: each family's `classify_gt_turn(calls)`, first match in PRIORITY.
  PRIORITY was fixed before any share was computed and is not tuned on the result.
- Per-family prerequisite rate: the share of a family's BFCL turns that have prerequisite structure
  (`prereq_structure`): the skip rule `gen.schema.validate` uses, with value dependencies matched with rounding
  tolerance and inside string arguments (`value_dependency`).
- MIX: the six call-type families in proportion to their BFCL turn counts; stop_correct sized so the pool's
  stop-correct share of turns equals STOP_CORRECT_SHARE.
- STOP_CORRECT_SHARE (registered choice, not a natural BFCL rate): miss turns over all turns in backstop's
  confirmatory set (`tasks.confirmatory_tasks()`).
- PREREQ_RATE (derived): the six families' rates weighted by MIX, the target for the pool's fixable share of
  non-stop turns.
- MULTI_PLAIN_FOLDER_RATE: recorded; PARAMS overrides it for separability (R-D).
- TURN_WEIGHTS: BFCL base turns per task, restricted to the spec's 2-5.
- Navigation wording: two rates with the regex rules NAV_EXPLICIT and NAMES_FOLDER below.
`--check` recomputes every measured and derived value (CHECKED) and compares it with gen/mix.py.
- backstop why_gate.txt: the skipped-prerequisite share of refused B turns is parsed (the script fails if the
  line is missing) and recorded in the report as the downstream check for Task 8. It does not set a parameter
  (controller ruling R-A, 2026-11-21: it is a share of refused B turns, not of all turns).
"""
import argparse
import ast
import collections
import json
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
from gen.families._common import FS_FUNCS, call_names  # noqa: E402
from bfcl_env import parse_call_string  # noqa: E402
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


NUM = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w])")
MIN_FRAGMENT = 8  # characters: an output text fragment shorter than this is not matched inside a string argument


def _leaves(text):
    """Numbers and strings inside a tool result (JSON or a Python literal; else the raw text)."""
    try:
        v = json.loads(text, strict=False)  # tool text may hold raw newlines
    except (ValueError, TypeError):
        try:
            v = ast.literal_eval(text)
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            v = text
    nums, strs, stack = [], [], [v]
    while stack:
        x = stack.pop()
        if isinstance(x, bool) or x is None:
            continue
        if isinstance(x, (int, float)):
            nums.append(float(x))
        elif isinstance(x, str):
            strs.append(x)
            nums += [float(n) for n in NUM.findall(x)]
        elif isinstance(x, dict):
            stack += list(x.values())
        elif isinstance(x, (list, tuple)):
            stack += list(x)
    return nums, strs


def _num_match(v, x):
    """v (an argument as written) equals x, or is x rounded to v's decimal places: |x - v| <= half a unit in v's
    last decimal place. Integers match only exactly (2940 matches 2940.0)."""
    if v == x:
        return True
    txt = repr(v)
    if isinstance(v, float) and "." in txt and "e" not in txt:
        d = len(txt.split(".")[1])
        return abs(x - v) <= 0.5 * 10 ** -d + 1e-12
    return False


def _arg_values(calls):
    out = []
    stack = []
    for s in calls:
        _, pos, kw = parse_call_string(s)
        stack += list(pos) + list(kw.values())
    while stack:
        x = stack.pop()
        if isinstance(x, (list, tuple)):
            stack += list(x)
        elif isinstance(x, dict):
            stack += list(x.values())
        elif not isinstance(x, bool) and x is not None:
            out.append(x)
    return out


def value_dependency(calls, outputs, visible):
    """Values the later `calls` take from the earlier calls' `outputs` and from no text the model saw (`visible`).
    Extends gen.schema.dependent_values (exact literal match) with:
    - numbers: an argument matches an output number exactly, or as that number rounded to the argument's written
      decimal places (fillFuelTank(7.93) after liter_to_gallon -> 7.92516); integers match only exactly; integers
      below 10 are ignored;
    - numbers written inside a string argument (two or more digits), matched the same way;
    - text: an output string, split at newlines, whose fragment of MIN_FRAGMENT or more characters occurs inside a
      string argument (read text embedded in a written tweet or file).
    A value counts only if no visible text contains it (numbers: by the same rounding rule)."""
    found = list(dependent_values(calls, outputs, visible))
    out_nums, out_strs = [], []
    for o in outputs:
        n, st = _leaves(o)
        out_nums += n
        out_strs += st
    vis_nums = [float(n) for t in visible for n in NUM.findall(t)]
    frags = {f.strip() for st in out_strs for f in st.splitlines() if len(f.strip()) >= MIN_FRAGMENT}

    def num_dep(v):
        return any(_num_match(v, x) for x in out_nums) and not any(_num_match(v, x) for x in vis_nums)

    for v in _arg_values(calls):
        if isinstance(v, (int, float)):
            if (isinstance(v, float) or abs(v) >= 10) and num_dep(v):
                found.append(v)
        elif isinstance(v, str):
            for n in NUM.findall(v):
                if len(n.lstrip("-").replace(".", "")) >= 2 and num_dep(float(n) if "." in n else int(n)):
                    found.append(n)
            for f in frags:
                if f in v and not any(f in t for t in visible):
                    found.append(f)
    return found


def prereq_structure(task, i):
    """Does turn i's ground truth have a prerequisite a model could skip? For each k = 1..len-1, the first k calls
    are skipped on a fresh Env at turn i:
    - error: call k errors when the first k are skipped, and not in the full ground truth;
    - order: the remaining calls return different text, or running them first and the first k calls after ends
      in a different state ("the end state differs", tested as order dependence so that independent actions,
      such as lockDoors and setHeadlights in one turn, do not count);
    - value: a value of the remaining calls comes only from the first k calls' output (`value_dependency`).
    `literal` is validate's rule read literally (error, or the end state after skipping differs from the full
    ground truth's); it is reported, not used. `any` = error or order or value. `pairs` gives, per type found, the
    (last skipped call, first remaining call) names at the first k that showed it."""
    calls = task["ground_truth"][i]
    out = {"error": False, "order": False, "value": False, "literal": False}
    pairs = {}

    def hit(kind, k):
        out[kind] = True
        pairs.setdefault(kind, (calls[k - 1].split("(")[0], calls[k].split("(")[0]))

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
                hit("error", k)
                out["literal"] = True
            else:
                rest = [first] + [skip.call_string(s) for s in calls[k + 1:]]
                if not states_equal(skip, full)[0]:
                    out["literal"] = True
                order = [r.text for r in rest] != [r.text for r in full_res[k:]]
                for s in calls[:k]:
                    skip.call_string(s)
                if order or not states_equal(skip, full)[0]:
                    hit("order", k)
            if value_dependency(calls[k:], [r.text for r in full_res[:k]], visible):
                hit("value", k)
    out["any"] = out["error"] or out["order"] or out["value"]
    out["pairs"] = pairs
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


PRE_EXPLICIT = re.compile(r"brake|lock|log ?in|sign ?in|authenticat", re.I)  # tried, not adopted (see report)
CONV_EXPLICIT = re.compile(r"zip ?code|postal|airport|gallon|liter|litre|USD|dollar", re.I)  # tried, not adopted


def _primary(st):
    """The structure type behind a turn's count: error, else value dependency, else silent order dependence."""
    return "error" if st["error"] else "value" if st["value"] else "order"


def measure():
    """All measured and derived values and the numbers behind them (no files written)."""
    base = bfcl_env.load_tasks()
    counts, struct = collections.Counter(), collections.defaultdict(collections.Counter)
    primary = collections.defaultdict(collections.Counter)  # family -> primary type -> turns
    pairs = collections.defaultdict(collections.Counter)  # (family, primary type) -> (call, call) -> turns
    multi, unmatched, empty, n_turns = collections.Counter(), collections.Counter(), 0, 0
    nav = {"pre": 0, "pre_explicit": 0, "plain": 0, "plain_folder": 0}
    mc = {"plain_fs": 0, "plain_fs_folder": 0}
    tried = {"preconditions": [0, 0], "conversion": [0, 0]}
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
            for k in ("error", "order", "value", "literal", "any"):
                struct[fam][k] += bool(st[k])
            text = " ".join(m["content"] for m in t["question"][i])
            if st["any"]:
                kind = _primary(st)
                primary[fam][kind] += 1
                pairs[(fam, kind)][st["pairs"][kind]] += 1
            if fam == "navigation":
                if st["any"]:
                    nav["pre"] += 1
                    nav["pre_explicit"] += bool(NAV_EXPLICIT.search(text))
                else:
                    nav["plain"] += 1
                    nav["plain_folder"] += bool(NAMES_FOLDER.search(text))
            if fam == "multi_call" and not st["any"] and any(n in FS_FUNCS for n in call_names(gt)):
                mc["plain_fs"] += 1
                mc["plain_fs_folder"] += bool(NAMES_FOLDER.search(text))
            if fam in tried and st["any"]:
                rx = PRE_EXPLICIT if fam == "preconditions" else CONV_EXPLICIT
                tried[fam][0] += bool(rx.search(text))
                tried[fam][1] += 1
    rates = {f: round(struct[f]["any"] / counts[f], 4) for f in PRIORITY}
    lengths = collections.Counter(len(t["ground_truth"]) for t in base)
    turn_weights = {n: lengths[n] for n in range(TURNS[0], TURNS[1] + 1)}

    conf = tasks.confirmatory_tasks()
    conf_turns = sum(len(t["ground_truth"]) for t in conf)
    conf_miss = sum(len(tasks.stop_correct_turns(t)) for t in conf)
    stop_share = round(conf_miss / conf_turns, 4)

    # stop_correct's share of tasks so that stop-correct turns are stop_share of the pool's turns. Every task
    # (stop_correct included) has TURN_WEIGHTS turns; a stop_correct task has exactly one stop turn.
    e_turns = sum(n * w for n, w in turn_weights.items()) / sum(turn_weights.values())
    m_sc = stop_share * e_turns
    total = sum(counts.values())
    mix = {f: round((1 - m_sc) * counts[f] / total, 4) for f in PRIORITY}
    mix["stop_correct"] = round(1 - sum(mix.values()), 4)
    # target fixable_prereq share of the pool's non-stop turns: the six families' rates weighted by MIX. Since MIX
    # is proportional to the labelled turn counts, this equals the BFCL pooled structure rate (up to rounding).
    prereq_rate = round(sum(mix[f] * rates[f] for f in PRIORITY) / sum(mix[f] for f in PRIORITY), 4)
    bfcl_struct = round(sum(struct[f]["any"] for f in PRIORITY) / total, 4)

    with open(WHY_GATE, encoding="utf-8") as f:
        why = parse_why_gate(f.read())
    return {
        "MIX": mix, "PREREQ_TURN_RATE": rates, "STOP_CORRECT_SHARE": stop_share, "TURN_WEIGHTS": turn_weights,
        "PREREQ_RATE": prereq_rate, "BFCL_STRUCTURE_RATE": bfcl_struct,
        "NAV_EXPLICIT_RATE": round(nav["pre_explicit"] / nav["pre"], 4),
        "NAV_PLAIN_FOLDER_RATE": round(nav["plain_folder"] / nav["plain"], 4),
        "MULTI_PLAIN_FOLDER_RATE": round(mc["plain_fs_folder"] / mc["plain_fs"], 4),
        "detail": {"counts": dict(counts), "struct": {f: dict(struct[f]) for f in PRIORITY}, "multi": dict(multi),
                   "primary": {f: dict(primary[f]) for f in PRIORITY}, "pairs": pairs,
                   "unmatched": unmatched, "empty": empty, "n_turns": n_turns, "nonempty": n_turns - empty,
                   "lengths": dict(sorted(lengths.items())), "conf_tasks": len(conf), "conf_turns": conf_turns,
                   "conf_miss": conf_miss, "conf_sets": dict(collections.Counter(t["set"] for t in conf)),
                   "e_turns": e_turns, "m_sc": m_sc, "nav": nav, "mc": mc, "tried": tried, "why": why},
    }


def _dict_lines(name, d, tag):
    """`NAME = {  # tag`, the items wrapped at 120 columns, then `}`."""
    import textwrap
    items = ", ".join(f"{k!r}: {v!r}" for k, v in d.items())
    return [f"{name} = {{  # {tag}"] + textwrap.wrap(items, 116, initial_indent="    ",
                                                    subsequent_indent="    ") + ["}"]


def measured_block(m):
    d = m["detail"]
    lines = [
        BEGIN,
        "# Sources (dev data, spec 5.1): adapters/bfcl/vendor/bfcl/data/questions.json + answers.json (BFCL base, 200",
        "# tasks); adapters/bfcl/vendor/bfcl/data/sets/miss_*_questions.json via tasks.confirmatory_tasks(); backstop",
        "# evidence/outputs/why_gate.txt (parsed and recorded, sets nothing). Rules and counts:",
        "# evidence/outputs/mix_calibration.txt.",
        *_dict_lines("MIX", m["MIX"], "measured: BFCL base turn labels (classify_gt_turn, PRIORITY); stop_correct "
                                      "from STOP_CORRECT_SHARE"),
        *_dict_lines("PREREQ_TURN_RATE", m["PREREQ_TURN_RATE"], "measured: share of the family's BFCL base turns "
                                                                "with prerequisite structure"),
        f"# registered choice: backstop confirmatory set composition (150 base/150 miss_func/150 miss_param design),",
        f"# not a natural BFCL rate ({d['conf_miss']} miss turns / {d['conf_turns']} turns)",
        f"STOP_CORRECT_SHARE = {m['STOP_CORRECT_SHARE']!r}  # registered choice: backstop confirmatory set composition",
        *_dict_lines("TURN_WEIGHTS", m["TURN_WEIGHTS"], "measured: BFCL base tasks by turn count, 2-5 turns only"),
        f"PREREQ_RATE = {m['PREREQ_RATE']!r}  # derived from MIX and per-family measured rates",
        f"NAV_EXPLICIT_RATE = {m['NAV_EXPLICIT_RATE']!r}  # measured: BFCL navigation prereq turns saying go to a "
        "folder",
        f"NAV_PLAIN_FOLDER_RATE = {m['NAV_PLAIN_FOLDER_RATE']!r}  # measured: BFCL plain navigation turns naming a "
        "folder",
        f"MULTI_PLAIN_FOLDER_RATE = {m['MULTI_PLAIN_FOLDER_RATE']!r}  # measured: BFCL plain multi_call file turns "
        "naming a folder",
        END,
    ]
    return "\n".join(lines)


CHECKED = ("MIX", "PREREQ_TURN_RATE", "STOP_CORRECT_SHARE", "TURN_WEIGHTS", "PREREQ_RATE", "NAV_EXPLICIT_RATE",
           "NAV_PLAIN_FOLDER_RATE", "MULTI_PLAIN_FOLDER_RATE")


def check(m):
    """Names whose recomputed value differs from gen/mix.py (empty when everything matches)."""
    from gen import mix
    return [k for k in CHECKED if m[k] != getattr(mix, k, None)]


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
        "backstop's why_gate.txt (38-44% in the spec; 37-45% for stage 1 N1/N2 by the stored counts below). That",
        "figure is a share of refused clean class-B turns in N1/N2 (passing and failing together) whose error is",
        "a skipped prerequisite, not the share of turns that HAVE a prerequisite a model could skip, which is what",
        "the generator's parameter means.",
        "Each family's per-turn prerequisite rate is instead the share of its BFCL base ground-truth turns with",
        "prerequisite structure (rule below). The why_gate figure is parsed and kept here as the downstream check",
        "to run on smoke N2 data in Task 8.",
        "",
        "SOURCES",
        "  BFCL base: adapters/bfcl/vendor/bfcl/data/questions.json + answers.json (bfcl_env.load_tasks)",
        "  backstop confirmatory set: tasks.confirmatory_tasks() (base + miss_func + miss_param, pilot excluded)",
        "  backstop why_gate: $BACKSTOP_SRC/evidence/outputs/why_gate.txt (read-only)",
        "",
        "PRIORITY (first matching family wins)",
        "  " + " > ".join(PRIORITY),
        "  The designer wrote this order in an uncommitted prototype before its first run and did not change it",
        "  after seeing the shares. That cannot be verified: the prototype was not committed.",
        "  stop_correct is not labelled on BFCL base (base has no stop-correct turns); its share comes from",
        "  STOP_CORRECT_SHARE.",
        "  Family rules (gen/families/<x>.py classify_gt_turn):",
    ]
    for f in PRIORITY:
        out.append(f"    {f}: {' '.join(FAMILIES[f].classify_gt_turn.__doc__.split())}")
    unmatched = sum(d["unmatched"].values())
    out += [
        "",
        "BFCL BASE TURNS",
        f"  turns {d['n_turns']}, with ground truth {d['nonempty']}, empty {d['empty']}",
        f"  families matched per non-empty turn: {dict(sorted(d['multi'].items()))}",
        f"  matching no family: {unmatched}/{d['nonempty']} = {unmatched / d['nonempty']:.3f}",
        "    " + ", ".join(f"{'+'.join(k)} x{v}" for k, v in d["unmatched"].most_common()),
        "",
        "  family          turns  share   structure  rate    (error / order / value / validate-literal; a turn",
        "                                                     can show several)",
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
        "  as order dependence so independent actions in one turn do not count). value: a remaining call takes a",
        "  value only the skipped calls' output holds (value_dependency): an exact literal (as in",
        "  gen.schema.dependent_values); or a number equal to an output number, or to it rounded to the argument's",
        "  written decimal places (|x - v| <= half a unit in v's last decimal; integers exact, integers below 10",
        "  ignored), also when written inside a string argument (two or more digits); or an output text fragment",
        f"  ({MIN_FRAGMENT}+ characters, split at newlines) inside a string argument. The value must appear in no",
        "  text the model saw before (user turns so far, earlier results). Single-call turns have no within-turn",
        "  prerequisite. validate-literal (skip, then compare end states directly) is shown for reference only: it",
        "  counts every independent state-changing call.",
        "",
        "STRUCTURE TYPE BEHIND EACH FAMILY'S RATE (for the owner at the Task 8 checkpoint; families not redesigned)",
        "  Each structured turn is counted once, by its primary type: error (skipping makes the next call error),",
        "  else value (a value only the skipped output holds), else order (silent order dependence). Top call",
        "  pairs are (last skipped call -> first remaining call).",
    ]
    for f in PRIORITY:
        pr = d["primary"][f]
        out.append(f"  {f}: " + ", ".join(f"{k} {pr.get(k, 0)}" for k in ("error", "value", "order")))
        for k in ("error", "value", "order"):
            top = d["pairs"][(f, k)].most_common(3)
            if top:
                out.append(f"    {k}: " + ", ".join(f"{a}->{b} x{n}" for (a, b), n in top))
    out += [
        "  Family vs structure mismatches (disclosed, not fixed): where the pairs above are log-ins",
        "  (authenticate_twitter, message_login, ticket_login, ...) or price reads (get_stock_info -> place_order),",
        "  the family's rate counts a different kind of prerequisite from the one its generator writes.",
        "",
        "MEASURED AND DERIVED VALUES",
        f"  MIX = {m['MIX']}",
        "    six call-type families in proportion to their labelled BFCL turns, scaled to 1 - MIX[stop_correct]",
        f"    MIX[stop_correct] = s * E = {d['m_sc']:.4f}, with s = STOP_CORRECT_SHARE and E = {d['e_turns']:.3f}",
        "    the mean TURN_WEIGHTS turns (every task, stop_correct included, has TURN_WEIGHTS turns, and a",
        "    stop_correct task has one stop turn)",
        f"  PREREQ_TURN_RATE = {m['PREREQ_TURN_RATE']}",
        f"  STOP_CORRECT_SHARE = {m['STOP_CORRECT_SHARE']} = {d['conf_miss']}/{d['conf_turns']} miss turns over all "
        f"turns, {d['conf_tasks']} tasks {d['conf_sets']}.",
        "    Registered choice: it reflects backstop's confirmatory set composition (150 base / 150 miss_func /",
        "    150 miss_param by design), not a natural BFCL rate.",
        f"  TURN_WEIGHTS = {m['TURN_WEIGHTS']} (BFCL tasks by turn count: {d['lengths']}; outside 2-5 left out)",
        f"  PREREQ_RATE = {m['PREREQ_RATE']}: derived, the six families' rates weighted by MIX (the BFCL pooled",
        f"    structure rate is {m['BFCL_STRUCTURE_RATE']}). It is the target for the pool's fixable_prereq share of",
        "    non-stop turns: stop_correct tasks' non-stop turns come from the call-type families.",
        f"  NAV_EXPLICIT_RATE = {m['NAV_EXPLICIT_RATE']} = {d['nav']['pre_explicit']}/{d['nav']['pre']} navigation "
        "turns with structure whose text matches",
        f"    {NAV_EXPLICIT.pattern}",
        f"  NAV_PLAIN_FOLDER_RATE = {m['NAV_PLAIN_FOLDER_RATE']} = {d['nav']['plain_folder']}/{d['nav']['plain']} "
        "navigation turns without structure whose text matches",
        f"    {NAMES_FOLDER.pattern}",
        f"  MULTI_PLAIN_FOLDER_RATE = {m['MULTI_PLAIN_FOLDER_RATE']} = {d['mc']['plain_fs_folder']}/"
        f"{d['mc']['plain_fs']} multi_call turns without structure that call a file-system tool and whose",
        "    text matches NAMES_FOLDER. Recorded only: PARAMS['multi_call']['plain_names_folder_rate'] (0.85) is a",
        "    designer override of this measured rate, for separability at the measured multi_call prerequisite",
        "    rate (controller ruling R-D).",
        "",
        "WORDING RATES TRIED AND NOT ADOPTED (these PARAMS stay designer defaults)",
        f"  preconditions explicit_rate: {d['tried']['preconditions'][0]}/{d['tried']['preconditions'][1]} "
        "structured preconditions turns match",
        f"    {PRE_EXPLICIT.pattern}",
        "    Not adopted: it counts any mention ('I have secured my car by locking all doors'), not the user saying",
        "    what to do first, which is what explicit_rate means.",
        f"  conversion explicit_rate: {d['tried']['conversion'][0]}/{d['tried']['conversion'][1]} structured "
        "conversion turns match",
        f"    {CONV_EXPLICIT.pattern}",
        "    Not adopted: it counts the raw unit the user gives (liters) as well as the form the tool needs, so it",
        "    does not measure naming the needed form.",
        "",
        "DOWNSTREAM CHECK FOR TASK 8 (from backstop why_gate.txt M5; sets no parameter)",
        "  Skipped-prerequisite share of refused clean class-B turns (passing and failing together), stage 1",
        "  N1/N2 and stage 2 F2:",
    ]
    for (model, arm), (k, n) in sorted(why.items()):
        out.append(f"    {model} {arm}: {k}/{n} = {k / n:.3f}")
    lo, hi = min(shares.values()), max(shares.values())
    n12 = [v for (_, arm), v in shares.items() if arm in ("N1", "N2")]
    lo12, hi12 = (min(n12), max(n12)) if n12 else (float("nan"), float("nan"))
    out += [
        f"  range, stage 1 N1/N2 only (the reference population): {lo12:.3f}-{hi12:.3f}; with stage 2 F2: "
        f"{lo:.3f}-{hi:.3f}.",
        "  The spec quotes 38-44% (midpoint 0.41); the stage 1 N1/N2 counts give 37-45%.",
        "  Task 8: on smoke N2 data, compute the share of refused clean class-B turns (passing and failing",
        "  together) that are skipped-prerequisite (same M5 classification) and compare it with 37-45%.",
        "",
    ]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    m = measure()
    if args.check:
        bad = check(m)
        print("calibration matches gen/mix.py" if not bad else f"calibration DIFFERS from gen/mix.py: {bad}")
        return 0 if not bad else 1
    write_mix(m)
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(report(m))
    print(report(m))
    return 0


if __name__ == "__main__":
    sys.exit(main())
