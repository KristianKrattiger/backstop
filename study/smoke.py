"""Smoke run of the diagnosis arms on generator-dev (exploratory infrastructure; no confirmatory content).

Runs the first n tasks of pools/generator_dev.jsonl (file order) through arms N0, N2, D, H with one model and one
seed. Arms are interleaved per task (task 1: N0, N2, D, H; task 2: ...), so every arm of a task shares session
conditions (backstop stage 1 found local-model outcomes vary between sessions; same pattern as backstop
`stage2/run.py`). One JSON line per (task, arm) is appended to `<out>/<model>_<arm>.jsonl` (model with ":" -> "-"),
carrying `elapsed_s` (wall-clock seconds of that run) and `finished_at`. `<out>/smoke.log` gets one progress line per
run. `--resume` skips (task id, arm) pairs already on disk; without it, existing run files are an error (nothing is
ever overwritten). A run in which a model call failed (Ollama down, timeout) is retried and, if it keeps failing,
is NOT written and the smoke stops (ModelUnavailable), so a resume redoes exactly that run.

  python study/smoke.py --n 40 --model qwen2.5:7b --out study/smoke [--resume]
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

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


def _done(path):
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        return {json.loads(line)["id"] for line in f if line.strip()}


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _failed_calls(rec):
    return [t["turn"] for t in rec["turns"] if t["end_reason"] == "call_failed"]


def run_smoke(tasks, arms, model, seed, out, chat=None, resume=False, run_fn=None, log=print, clock=time.monotonic,
              retries=2):
    """Returns the number of records written. `run_fn(task, arm, model, seed, chat=...)` defaults to run_task_d."""
    if chat is None:
        from loop import ollama_chat as chat
    run_fn = run_fn or run_task_d
    os.makedirs(out, exist_ok=True)
    paths = {a: run_path(out, model, a) for a in arms}
    if not resume:
        existing = [p for p in paths.values() if os.path.exists(p) and os.path.getsize(p) > 0]
        if existing:
            raise FileExistsError(f"run files exist (use --resume to continue them): {existing}")
    done = {a: _done(paths[a]) for a in arms}
    total = len(tasks) * len(arms)
    n_done = sum(len(v) for v in done.values())
    written = 0
    with open(os.path.join(out, "smoke.log"), "a", encoding="utf-8") as logf:
        def say(msg):
            line = f"{_now()} {msg}"
            logf.write(line + "\n")
            logf.flush()
            log(line)

        say(f"smoke start: model {model} seed {seed} tasks {len(tasks)} arms {list(arms)} "
            f"already done {n_done}/{total}")
        for task in tasks:
            for arm in arms:
                if task["id"] in done[arm]:
                    continue
                for attempt in range(retries + 1):
                    t0 = clock()
                    rec = run_fn(task, arm, model, seed, chat=chat)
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
                rec["finished_at"] = _now()
                with open(paths[arm], "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, default=str) + "\n")
                done[arm].add(task["id"])
                written += 1
                n_done += 1
                say(f"[{model} {arm} s{seed}] {n_done}/{total} {task['id']} pass={rec['task_pass']} "
                    f"calls={rec['model_calls']} {elapsed:.0f}s")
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
    a = ap.parse_args(argv)
    check_ollama(a.model)
    tasks = load_tasks(a.pool, a.n)
    run_smoke(tasks, ARMS, a.model, a.seed, a.out, resume=a.resume, log=lambda m: print(m, flush=True))


if __name__ == "__main__":
    main()
