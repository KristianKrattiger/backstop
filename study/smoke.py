"""Smoke run of the diagnosis arms on generator-dev (exploratory infrastructure; no confirmatory content).

Runs the first n tasks of pools/generator_dev.jsonl (file order) through arms N0, N2, D, H with one model and one
seed. Arms are interleaved per task (task 1: N0, N2, D, H; task 2: ...), so every arm of a task shares session
conditions (backstop stage 1 found local-model outcomes vary between sessions; same pattern as backstop
`stage2/run.py`). One JSON line per (task, arm) is appended to `<out>/<model>_<arm>.jsonl` (model with ":" -> "-"),
carrying `elapsed_s` (wall-clock seconds of that run), `attempts` (1 unless a model call failed and the run was
retried) and `finished_at`. `<out>/smoke.log` gets one progress line per run. `--resume` skips (task id, arm)
pairs already on disk (a file holding another seed is an error) and first trims a truncated last line (partial JSON
or no trailing newline), logging what it removed. Without `--resume`, existing run files are an error (nothing is
ever overwritten). A run in which a model call failed (Ollama down, timeout) is retried and, if it keeps failing,
is NOT written and the smoke stops (ModelUnavailable), so a resume redoes exactly that run.

With `--branched` (Amendment 1, P1; the default behaviour above is unchanged without it) the arms of one task share a
response cache (`diag/branch.py`, `SharedChat`): an arm that presents the same model input as an earlier arm gets the
same response, so the arms share one trajectory until their gate decisions differ. Per task: `start_task`, `load` the
stored responses of that task (resume), then run the arms in an order shuffled by `random.Random(f"{seed}:{task_id}")`
(the record gets `arm_order` and `arm_position`). Every response is appended to `<out>/responses_<model>.jsonl`
(model with ":" -> "-"); an existing store without `--resume` is an error, like an existing run file. Each record also
carries `cached_calls` and `fresh_calls` (cache hits and misses during the run that was written; a retried run counts
its last attempt), and the log line gets `cached=<hits> fresh=<misses>`. `elapsed_s` is the real time, so it reflects
the saving.

  python study/smoke.py --n 40 --model qwen2.5:7b --out study/smoke [--resume] [--branched]
"""
import argparse
import json
import os
import random
import sys
import time
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from diag.branch import SharedChat  # noqa: E402
from diag.gate import ARMS_D  # noqa: E402
from diag.loop import run_task_d  # noqa: E402

ARMS = ARMS_D
POOL = os.path.join(ROOT, "pools", "generator_dev.jsonl")
SEED = 1


class ModelUnavailable(RuntimeError):
    """A run kept failing on model calls (the record would be junk)."""


def load_tasks(pool_path, n):
    """The first n tasks of the pool, in file order."""
    out = []
    with open(pool_path, encoding="utf-8") as f:
        for line in f:
            if len(out) >= n:
                break
            if line.strip():
                out.append(json.loads(line))
    return out


def run_path(out, model, arm):
    return os.path.join(out, f"{model.replace(':', '-')}_{arm}.jsonl")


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


def store_path(out, model):
    return os.path.join(out, f"responses_{model.replace(':', '-')}.jsonl")


def arm_order(arms, seed, task_id):
    """The order the arms of one task run in under --branched: reproducible from (seed, task id)."""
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


def run_smoke(tasks, arms, model, seed, out, chat=None, resume=False, run_fn=None, log=print, clock=time.monotonic,
              retries=2, branched=False):
    """Returns the number of records written. `run_fn(task, arm, model, seed, chat=...)` defaults to run_task_d.
    `branched`: the arms of a task share one response cache (see the module docstring)."""
    if chat is None:
        from loop import ollama_chat as chat
    run_fn = run_fn or run_task_d
    os.makedirs(out, exist_ok=True)
    paths = {a: run_path(out, model, a) for a in arms}
    if not resume:
        existing = [p for p in paths.values() if os.path.exists(p) and os.path.getsize(p) > 0]
        if branched:
            existing += [p for p in (store_path(out, model),) if os.path.exists(p) and os.path.getsize(p) > 0]
        if existing:
            raise FileExistsError(f"run files exist (use --resume to continue them): {existing}")
    shared = SharedChat(chat, store_path(out, model)) if branched else None
    total = len(tasks) * len(arms)
    written = 0
    with open(os.path.join(out, "smoke.log"), "a", encoding="utf-8") as logf:
        def say(msg):
            line = f"{_now()} {msg}"
            logf.write(line + "\n")
            logf.flush()
            log(line)

        for a in arms:
            _repair(paths[a], say)
            _check_mode(paths[a], branched)
        if branched:
            _repair(shared.store_path, say)  # a fragment left by a crash must not merge with the next appended row
        done = {a: _done(paths[a], seed) for a in arms}
        n_done = sum(len(v) for v in done.values())
        say(f"smoke start: model {model} seed {seed} tasks {len(tasks)} arms {list(arms)} "
            f"already done {n_done}/{total}")
        for task in tasks:
            if branched:
                shared.start_task(task["id"])
                shared.load(shared.store_path, task["id"])
                order = arm_order(arms, seed, task["id"])
            for arm in (order if branched else arms):
                if task["id"] in done[arm]:
                    continue
                for attempt in range(retries + 1):
                    hits0, misses0 = (shared.hits, shared.misses) if branched else (0, 0)
                    t0 = clock()
                    rec = run_fn(task, arm, model, seed, chat=shared if branched else chat)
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
                if branched:
                    rec["cached_calls"], rec["fresh_calls"] = shared.hits - hits0, shared.misses - misses0
                    rec["arm_order"], rec["arm_position"] = order, order.index(arm)
                    extra = f" cached={rec['cached_calls']} fresh={rec['fresh_calls']}"
                with open(paths[arm], "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, default=str) + "\n")
                done[arm].add(task["id"])
                written += 1
                n_done += 1
                say(f"[{model} {arm} s{seed}] {n_done}/{total} {task['id']} pass={rec['task_pass']} "
                    f"calls={rec['model_calls']}{extra} {elapsed:.0f}s")
        say(f"smoke done: wrote {written} records")
    return written


def check_ollama(model, base="http://localhost:11434"):
    """Raise if Ollama is unreachable or the model is not pulled."""
    with urllib.request.urlopen(base + "/api/tags", timeout=10) as r:
        names = {m["name"] for m in json.loads(r.read()).get("models", [])}
    if model not in names and f"{model}:latest" not in names:
        raise RuntimeError(f"model {model!r} is not pulled in Ollama (have: {sorted(names)})")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--out", default=os.path.join(ROOT, "study", "smoke"))
    ap.add_argument("--pool", default=POOL)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--branched", action="store_true", help="arms of a task share one response cache (Amendment 1, P1)")
    a = ap.parse_args(argv)
    check_ollama(a.model)
    tasks = load_tasks(a.pool, a.n)
    run_smoke(tasks, ARMS, a.model, a.seed, a.out, resume=a.resume, branched=a.branched, log=lambda m: print(m, flush=True))


if __name__ == "__main__":
    main()
