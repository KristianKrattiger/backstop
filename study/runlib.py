"""Helpers shared by the smoke runner (`study/smoke.py`) and the run supervisor (`study/run.py`): what a run file may
contain and how a resume repairs it, the arm order of a branched task, the retry-and-stamp step for one run, and the
Ollama check. Moved out of smoke.py (Amendment 1, P1; behaviour unchanged) so the two runners do not each carry a copy.
Exploratory infrastructure; no confirmatory content."""
import json
import os
import random
import time
import urllib.request
from datetime import datetime


class ModelUnavailable(RuntimeError):
    """A run kept failing on model calls (the record would be junk)."""


def _repair(path, say):
    """Trim a truncated last line (a crash mid-write): a final line that does not parse as JSON, or that lacks its
    trailing newline, is removed (its run is redone) and what was removed is logged. Earlier bad lines are an error."""
    if not os.path.exists(path):
        return
    with open(path, "rb") as f:
        data = f.read()
    if not data:
        return
    nl = bytes([10])
    lines = data.split(nl)
    if lines[-1] == b"":
        lines.pop()
    complete = data.endswith(nl)
    try:
        json.loads(lines[-1])
        parses = True
    except ValueError:
        parses = False
    if complete and parses:
        return
    keep = b"".join(x + nl for x in lines[:-1])
    with open(path, "r+b") as f:
        f.truncate(len(keep))
    say(f"resume: removed {len(data) - len(keep)} bytes of a truncated last line from {os.path.basename(path)} "
        f"({'not valid JSON' if not parses else 'no trailing newline'}): {lines[-1][:80]!r}; that run is redone")


def _done(path, seed):
    """Task ids already run with this seed; a record with another seed is an error (arms must share one seed)."""
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        recs = [json.loads(line) for line in f if line.strip()]
    other = {r["seed"] for r in recs if r["seed"] != seed}
    if other:
        raise ValueError(f"{path} holds records with seed {sorted(other)}, not seed {seed}; refusing to resume")
    return {r["id"] for r in recs}


def arm_order(arms, seed, task_id):
    """The order the arms of one task run in under branched execution: reproducible from (seed, task id)."""
    order = list(arms)
    random.Random(f"{seed}:{task_id}").shuffle(order)
    return order


def _check_mode(path, branched):
    """One --out directory holds one mode: records with `cached_calls` are branched, those without are not, and a
    resume must not mix them (the two kinds of record are not comparable arm to arm)."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        recs = [json.loads(line) for line in f if line.strip()]
    have = {"cached_calls" in r for r in recs}
    if branched and False in have:
        raise ValueError(f"{path} holds records without cached_calls (an unbranched run); refusing to resume it with "
                         f"--branched")
    if not branched and True in have:
        raise ValueError(f"{path} holds records with cached_calls (a --branched run); refusing to resume it without "
                         f"--branched")


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _failed_calls(rec):
    return [t["turn"] for t in rec["turns"] if t["end_reason"] == "call_failed"]


def execute_run(run_fn, task, arm, model, seed, chat, say, shared=None, order=None, retries=2, clock=time.monotonic):
    """One (task, arm) run with retries. A run in which a model call failed is redone up to `retries` more times and,
    if it keeps failing, raises ModelUnavailable (nothing is returned, so nothing gets written). On success returns
    (record, extra) where the record carries `elapsed_s`, `attempts`, `finished_at` and, when `shared` (a
    diag.branch.SharedChat) is given, `cached_calls`, `fresh_calls`, `arm_order` and `arm_position` (the cache hits and
    misses of the attempt that was kept); `extra` is the " cached=.. fresh=.." text for the progress line."""
    for attempt in range(retries + 1):
        hits0, misses0 = (shared.hits, shared.misses) if shared is not None else (0, 0)
        t0 = clock()
        rec = run_fn(task, arm, model, seed, chat=shared if shared is not None else chat)
        elapsed = clock() - t0
        failed = _failed_calls(rec)
        if not failed:
            break
        say(f"model call failed in {task['id']} {arm} turns {failed} "
            f"(attempt {attempt + 1}/{retries + 1}): {rec['turns'][failed[0]]['final_text'][:200]}")
    else:
        raise ModelUnavailable(f"{task['id']} {arm}: model calls failed {retries + 1} times; "
                               f"nothing written for it; fix the model and re-run with --resume")
    rec["elapsed_s"] = round(elapsed, 2)
    rec["attempts"] = attempt + 1
    rec["finished_at"] = _now()
    extra = ""
    if shared is not None:
        rec["cached_calls"], rec["fresh_calls"] = shared.hits - hits0, shared.misses - misses0
        rec["arm_order"], rec["arm_position"] = order, order.index(arm)
        extra = f" cached={rec['cached_calls']} fresh={rec['fresh_calls']}"
    return rec, extra


def check_ollama(model, base="http://localhost:11434"):
    """Raise if Ollama is unreachable or the model is not pulled."""
    with urllib.request.urlopen(base + "/api/tags", timeout=10) as r:
        names = {m["name"] for m in json.loads(r.read()).get("models", [])}
    if model not in names and f"{model}:latest" not in names:
        raise RuntimeError(f"model {model!r} is not pulled in Ollama (have: {sorted(names)})")
