"""Coverage and precision of diagnosis rule D on backstop's dev run files. Exploratory, dev data.

Reads (never writes) backstop stage 1 N2, stage 2 F2 and probe H run files. At the FIRST error refusal of each turn
(a refused stop whose feedback is the TARGETED refusal, "The call ..."), it rebuilds diagnose's inputs:
  - failed call: the last unresolved error call before the refusal step (backstop_core.core.unresolved_error);
  - schemas: tool_schemas(task) minus the functions still withheld at that turn (missed_function), as the loop does;
  - conversation: system prompt, the task's user messages up to that turn, and the earlier calls and results as
    assistant/tool messages. Run files do not store the full message list (no assistant text between calls, no
    refusal feedback), so this conversation is an approximation. diagnose does not read it today.
Ground truth (used here only, never passed to diagnose): remaining_names(gt_turn, calls before the refusal).

  coverage  = share of error refusals where D fires
  precision = share of fired hints naming at least one remaining ground-truth name
  skipped-prerequisite subset: remaining names non-empty and the first remaining name differs from the failed call

Identical (set, task, turn, calls-prefix) cases across files are deduplicated; n is reported before and after.

  python scripts/dev_eval_d.py [out_path]
"""
import collections
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

import tasks  # noqa: E402
from backstop_core.core import CallView, unresolved_error  # noqa: E402
from bfcl_env import tool_schemas  # noqa: E402
from diag.diagnose import diagnose, error_class  # noqa: E402
from loop import SYSTEM  # noqa: E402
from loop_p import remaining_names  # noqa: E402

BACKSTOP = os.environ.get("BACKSTOP_SRC", "C:/Users/krist/Projects/backstop")
SOURCES = (("stage1 N2", "study/runs/*_N2.jsonl"), ("stage2 F2", "stage2/runs/*_F2_s*.jsonl"),
           ("probe H", "probe/runs/*_H.jsonl"))
REFUSAL_PREFIX = "The call "
OUT = os.path.join(ROOT, "evidence", "outputs", "dev_eval_d.txt")

# In-sample tuning, in order (2026-11-21). Numbers: overall coverage/precision | skipped-prerequisite coverage/precision.
TUNING_LOG = """v1  classes + auth + precondition matching + locate (cd/ls/find) for path-like not found
      0.289/0.468 | 0.472/0.772
v2  locate skipped when the failed call is itself a locator, or a navigation function already succeeded in the
    current request                                   0.268/0.496 | 0.458/0.779
v3  locate only when the missing name appears in a user message (refusals excluded)
      0.197/0.576 | 0.371/0.842
    (variant also requiring the name absent from earlier tool results: 0.185/0.579 | 0.353/0.839; not kept)
v4  provider for non-path not found whose subject is not a parameter name: getter matching the failed call's
    parameter descriptions                            0.246/0.579 | 0.460/0.855
v5  provider also skipped when the subject appears in a parameter description (final)
      0.240/0.593 | 0.460/0.855
Stopped at v5: skipped-prerequisite precision did not improve from v4 to v5 (v5 kept: it raised overall precision
and changed nothing on the subset)."""


def load_tasks():
    return {(name, t["id"]): t for name in tasks.SET_NAMES for t in tasks.load_set(name)}


def visible_schemas(task, ti):
    schemas, _ = tool_schemas(task)
    added = tasks.added_functions(task)
    hidden = {n for k, names in added.items() if k > ti for n in names}
    return [s for s in schemas if s["function"]["name"] not in hidden]


def conversation(task, turns, ti, before):
    msgs = [{"role": "system", "content": SYSTEM}]
    for t in turns:
        if t["turn"] > ti:
            break
        for m in task["question"][t["turn"]]:
            msgs.append({"role": m["role"], "content": m["content"]})
        for c in (before if t["turn"] == ti else t["calls"]):
            if not c["executed"]:
                continue
            msgs.append({"role": "assistant", "content": "",
                         "tool_calls": [{"function": {"name": c["name"], "arguments": c["args"]}}]})
            msgs.append({"role": "tool", "content": c["text"], "tool_name": c["name"]})
        if t["turn"] < ti and t.get("final_text"):
            msgs.append({"role": "assistant", "content": t["final_text"]})
    return msgs


def cases(task_by_key):
    """Yield one dict per first error refusal of a turn, across all run files."""
    for source, pattern in SOURCES:
        for path in sorted(glob.glob(os.path.join(BACKSTOP, pattern))):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    r = json.loads(line)
                    task = task_by_key[(r["set"], r["id"])]
                    for t in r["turns"]:
                        stop = next((s for s in t["stops"] if s["decision"] == "refuse"
                                     and (s.get("feedback") or "").startswith(REFUSAL_PREFIX)), None)
                        if stop is None:
                            continue
                        before = [c for c in t["calls"] if c["step"] < stop["step"]]
                        views = [CallView(c["name"], c["executed"], c["is_error"], c["text"] or "") for c in before]
                        err = unresolved_error(views)
                        if err is None:
                            continue
                        remaining = remaining_names(task["ground_truth"][t["turn"]], before)
                        key = (r["set"], r["id"], t["turn"],
                               json.dumps([(c["name"], c["args"], c["is_error"]) for c in before], sort_keys=True))
                        yield {"key": key, "source": source, "model": r["model"], "task": task, "turn": t["turn"],
                               "turns": r["turns"], "before": before, "err": err, "remaining": remaining,
                               "stored_hint": stop.get("hint_names")}


def evaluate(case):
    task, ti, err = case["task"], case["turn"], case["err"]
    h = diagnose(error_text=err.text[:300], failed_call=err, schemas=visible_schemas(task, ti),
                 conversation=conversation(task, case["turns"], ti, case["before"]))
    rem = case["remaining"]
    return {**case, "hint": h, "fired": h is not None, "hit": h is not None and bool(set(h.names) & set(rem)),
            "skipped": bool(rem) and rem[0] != err.name, "cls": error_class(err.text[:300])}


def row(label, rs):
    n = len(rs)
    fired = [r for r in rs if r["fired"]]
    hits = sum(r["hit"] for r in fired)
    cov = f"{len(fired) / n:.3f}" if n else "  -  "
    prec = f"{hits / len(fired):.3f}" if fired else "  -  "
    return f"  {label:<34} n={n:>5}  fired={len(fired):>4}  coverage={cov}  hits={hits:>4}  precision={prec}"


def block(title, rs, key):
    lines = [title]
    groups = collections.defaultdict(list)
    for r in rs:
        groups[key(r)].append(r)
    for k in sorted(groups):
        lines.append(row(str(k), groups[k]))
    return lines


def report(all_rs):
    seen, rs = set(), []
    for r in all_rs:
        if r["key"] not in seen:
            seen.add(r["key"])
            rs.append(r)
    skipped = [r for r in rs if r["skipped"]]
    out = ["D (diag/diagnose.py) on backstop dev run files -- dev data, in-sample, exploratory",
           "Sources (read-only): " + ", ".join(f"{s} ({p})" for s, p in SOURCES),
           "Unit: first error refusal of a turn. Conversation passed to diagnose is reconstructed from run files",
           "(user messages + calls/results; no assistant text or refusal feedback), so it is approximate.",
           f"Cases before dedupe: {len(all_rs)}; after dedupe on (set, task, turn, calls-prefix): {len(rs)}",
           "",
           "Overall",
           row("all error refusals", rs),
           row("skipped-prerequisite subset", skipped),
           ""]
    out += block("By model", rs, lambda r: r["model"]) + [""]
    out += block("By model, skipped-prerequisite subset", skipped, lambda r: r["model"]) + [""]
    out += block("By source", rs, lambda r: r["source"]) + [""]
    out += block("By source, skipped-prerequisite subset", skipped, lambda r: r["source"]) + [""]
    out += block("By error class", rs, lambda r: r["cls"]) + [""]
    out += block("By error class, skipped-prerequisite subset", skipped, lambda r: r["cls"]) + [""]
    pats = collections.Counter()
    pat_hits = collections.Counter()
    for r in rs:
        if r["fired"]:
            p = (r["err"].name, r["hint"].names)
            pats[p] += 1
            pat_hits[p] += r["hit"]
    out.append("Most frequent fired hints (failed call -> hint names: hits/fired)")
    for (name, names), n in pats.most_common(30):
        out.append(f"  {name} -> {', '.join(names)}: {pat_hits[(name, names)]}/{n}")
    out.append("")
    misses = collections.Counter((r["err"].name, r["remaining"][0], r["cls"]) for r in skipped if not r["hit"])
    out.append("Most frequent unhelped skipped-prerequisite cases (failed call -> first remaining GT name, class)")
    for (name, first, cls), n in misses.most_common(20):
        out.append(f"  {name} -> {first} [{cls}]: {n}")
    out.append("")
    h_rs = [r for r in all_rs if r["source"] == "probe H" and r["stored_hint"] is not None]
    agree = sum(list(r["stored_hint"]) == r["remaining"] for r in h_rs)
    out.append(f"Check: recomputed remaining names equal the probe H stored hint_names in {agree}/{len(h_rs)} cases")
    out += ["", "Tuning log (in-sample; overall coverage/precision | skipped-prerequisite coverage/precision)", TUNING_LOG]
    return "\n".join(out) + "\n"


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else OUT
    text = report([evaluate(c) for c in cases(load_tasks())])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
