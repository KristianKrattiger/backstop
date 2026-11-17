"""Task sets for the backstop study: base, miss_func, miss_param.

Each task dict is a BFCL question row plus `ground_truth` (attached by id, as
Study 3's `bfcl_env.load_tasks` does) and `set` (the set name).
"""
import json
import os
import re

import bfcl_env

SETS_DIR = os.path.join(bfcl_env.DATA, "sets")
MISS_SETS = ("miss_func", "miss_param")
SET_NAMES = ("base",) + MISS_SETS


def _rows(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f.read().splitlines()]


def load_set(name):
    if name == "base":
        tasks = bfcl_env.load_tasks()
    elif name in MISS_SETS:
        tasks = _rows(os.path.join(SETS_DIR, f"{name}_questions.json"))
        answers = {a["id"]: a["ground_truth"] for a in _rows(os.path.join(SETS_DIR, f"{name}_answers.json"))}
        for t in tasks:
            t["ground_truth"] = answers[t["id"]]
    else:
        raise ValueError(f"unknown task set: {name!r}")
    for t in tasks:
        t["set"] = name
    return tasks


def base_id(task):
    """`multi_turn_base_<k>` from the trailing index of the task id."""
    m = re.search(r"_(\d+)$", task["id"])
    if not m:
        raise ValueError(f"task id has no trailing index: {task['id']!r}")
    return f"multi_turn_base_{m.group(1)}"


def confirmatory_tasks():
    keep = set(bfcl_env.confirmatory_ids())
    return [t for name in SET_NAMES for t in load_set(name) if base_id(t) in keep]


def spike_tasks():
    pilot = set(bfcl_env.pilot_ids())
    return [t for t in load_set("base") if t["id"] in pilot]


def stop_correct_turns(task):
    """Turn indices whose ground truth is empty (stopping is right); miss tasks only."""
    if task["set"] not in MISS_SETS:
        return []
    return [i for i, gt in enumerate(task["ground_truth"]) if not gt]


def added_functions(task):
    """{turn index: [function names]} from `missed_function`; {} when absent."""
    return {int(k): list(v) for k, v in (task.get("missed_function") or {}).items()}
