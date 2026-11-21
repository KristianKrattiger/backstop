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
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from diag.branch import SharedChat  # noqa: E402
from diag.gate import ARMS_D  # noqa: E402
from diag.loop import run_task_d  # noqa: E402
from study.runlib import (ModelUnavailable, _check_mode, _done, _repair, arm_order, check_ollama,  # noqa: E402,F401
                          execute_run, _now)

ARMS = ARMS_D
POOL = os.path.join(ROOT, "pools", "generator_dev.jsonl")
SEED = 1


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


def store_path(out, model):
    return os.path.join(out, f"responses_{model.replace(':', '-')}.jsonl")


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
                rec, extra = execute_run(run_fn, task, arm, model, seed, chat, say, shared=shared,
                                         order=order if branched else None, retries=retries, clock=clock)
                with open(paths[arm], "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, default=str) + "\n")
                done[arm].add(task["id"])
                written += 1
                n_done += 1
                say(f"[{model} {arm} s{seed}] {n_done}/{total} {task['id']} pass={rec['task_pass']} "
                    f"calls={rec['model_calls']}{extra} {rec['elapsed_s']:.0f}s")
        say(f"smoke done: wrote {written} records")
    return written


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
