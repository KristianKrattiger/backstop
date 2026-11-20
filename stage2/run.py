"""Stage 2 pilot runner (exploratory). Interleaved: for each model, every arm and seed of a task runs back to back,
so arms share session conditions (stage 1 found qwen outcomes vary between sessions). One file per model x arm x seed,
created exclusively, resumed by task id, never edited. Pauses only between task runs.

  python stage2/run.py run [--models ...] [--arms F0 F2] [--seeds 1 2] [--limit N]
  python stage2/run.py launch [same options]      detached, survives the terminal
  python stage2/run.py pause | resume | status
"""
import argparse, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "adapters", "bfcl"), ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "stage2")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bfcl_env  # noqa: E402
from backstop.gate2 import ARMS2  # noqa: E402
from tasks import SET_NAMES, base_id, load_set  # noqa: E402

RUNS = os.path.join(ROOT, "stage2", "runs")
STATE = os.path.join(ROOT, "stage2", ".state")
FLAG = os.path.join(STATE, "PAUSE")
STATUS = os.path.join(STATE, "status.json")
LOG = os.path.join(RUNS, "pilot_run.log")
PAUSE_LOG = os.path.join(RUNS, "pause_log.txt")
MODELS = ("llama3.1:8b", "qwen2.5:7b")
SEEDS = (1, 2)


def pilot_tasks():
    """the 50 pilot (stage 1 spike) scenarios: base, then miss_func and miss_param versions; never confirmatory"""
    keep = set(bfcl_env.pilot_ids())
    return [t for name in SET_NAMES for t in load_set(name) if base_id(t) in keep]


def out_path(model, arm, seed, runs=RUNS):
    return os.path.join(runs, f"{model.replace(':', '-')}_{arm}_s{seed}.jsonl")


def _done(path, model, arm, seed):
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        recs = [json.loads(l) for l in f if l.strip()]
    for r in recs:
        if (r["model"], r["arm"], r["seed"]) != (model, arm, seed):
            raise ValueError(f"{path} holds {r['model']}/{r['arm']}/seed {r['seed']}, not {model}/{arm}/seed {seed}")
    return {r["id"] for r in recs}


def now():
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec="seconds")


def run_interleaved(models, arms, seeds, tasks, runs=RUNS, run_fn=None, log=print, flag=FLAG,
                    wait_paused=None, meta_fn=None):
    """returns the number of records written. `wait_paused(model)` is called before each task run while the flag
    file exists (default: unload the model, log, and wait)."""
    if run_fn is None:
        from loop2 import run_task2 as run_fn
    wait_paused = wait_paused or _wait_paused
    os.makedirs(runs, exist_ok=True)
    written = 0
    for model in models:
        meta = meta_fn(model) if meta_fn else None
        done = {(a, s): _done(out_path(model, a, s, runs), model, a, s) for a in arms for s in seeds}
        total = len(tasks) * len(arms) * len(seeds)
        t0 = time.time()
        for t in tasks:
            for a in arms:
                for s in seeds:
                    if t["id"] in done[a, s]:
                        continue
                    if os.path.exists(flag):
                        wait_paused(model)
                    rec = run_fn(t, a, model, s)
                    if meta is not None:
                        rec["meta"] = meta
                    path = out_path(model, a, s, runs)
                    with open(path, "a" if os.path.exists(path) else "x", encoding="utf-8") as f:
                        f.write(json.dumps(rec, default=str) + "\n")
                    done[a, s].add(t["id"])
                    written += 1
                    n = sum(len(v) for v in done.values())
                    log(f"[{model} {a} s{s}] {n}/{total} {t['id']} pass={rec['task_pass']} "
                        f"calls={rec['model_calls']} {time.time() - t0:.0f}s")
    return written


def _note(msg):
    os.makedirs(RUNS, exist_ok=True)
    with open(PAUSE_LOG, "a", encoding="utf-8") as f:
        f.write(f"{now()} {msg}\n")
    print(f"[stage2] {now()} {msg}", flush=True)


def _status(**kw):
    os.makedirs(STATE, exist_ok=True)
    cur = {}
    try:
        with open(STATUS, encoding="utf-8") as f:
            cur = json.load(f)
    except (OSError, ValueError):
        pass
    cur.update(kw, updated=now(), pid=os.getpid())
    with open(STATUS + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=1)
    os.replace(STATUS + ".tmp", STATUS)


def _wait_paused(model):
    from runqueue import unload
    try:
        unload(model)
        freed = "model unloaded"
    except Exception as e:
        freed = f"unload failed: {type(e).__name__}: {e}"
    _note(f"paused before the next task run ({freed})")
    _status(state="paused")
    while os.path.exists(FLAG):
        time.sleep(0.5)
    _note("resumed")
    _status(state="running")


def cmd_run(a):
    from study.run import ollama_meta
    tasks = pilot_tasks()[: a.limit] if a.limit else pilot_tasks()
    _status(state="running", models=a.models, arms=a.arms, seeds=a.seeds, n_tasks=len(tasks))
    _note(f"pilot started: models {a.models} arms {a.arms} seeds {a.seeds} tasks {len(tasks)}")
    run_interleaved(a.models, a.arms, a.seeds, tasks, meta_fn=ollama_meta, log=lambda m: print(m, flush=True))
    _status(state="done")
    _note("pilot complete")


def cmd_launch(a):
    os.makedirs(RUNS, exist_ok=True)
    os.makedirs(STATE, exist_ok=True)
    args = [sys.executable, "-X", "utf8", "-u", os.path.abspath(__file__), "run", "--models", *a.models,
            "--arms", *a.arms, "--seeds", *map(str, a.seeds)] + (["--limit", str(a.limit)] if a.limit else [])
    flags = (0x00000008 | 0x00000200 | 0x08000000) if os.name == "nt" else 0  # detached, new group, no window
    p = subprocess.Popen(args, cwd=ROOT, creationflags=flags, stdin=subprocess.DEVNULL,
                         stdout=open(LOG, "a", encoding="utf-8"), stderr=subprocess.STDOUT, close_fds=True)
    print(f"stage 2 pilot launched, pid {p.pid}. `python stage2/run.py status` to watch; log {LOG}")


def cmd_pause(a):
    os.makedirs(STATE, exist_ok=True)
    open(FLAG, "w").close()
    print("pause requested: the runner stops before its next task run and frees the GPU. Waiting...")
    for _ in range(int(a.wait / 0.5)):
        try:
            with open(STATUS, encoding="utf-8") as f:
                if json.load(f).get("state") in ("paused", "done"):
                    break
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    cmd_status(a)


def cmd_resume(a):
    try:
        os.remove(FLAG)
        print("resume requested.")
    except FileNotFoundError:
        print("not paused.")


def cmd_status(a):
    from runqueue import count, pid_alive
    try:
        with open(STATUS, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    alive = pid_alive(st.get("pid"))
    print(f"state: {st.get('state', 'not started')}"
          f"{'' if alive or st.get('state') in ('done', None) else ' (runner NOT running)'}"
          f"{' | pause flag set' if os.path.exists(FLAG) else ''}")
    n = st.get("n_tasks")
    for m in st.get("models", []):
        print("  " + "  ".join(f"{m} {arm} s{s} {count(out_path(m, arm, s))}/{n}"
                               for arm in st.get("arms", []) for s in st.get("seeds", [])))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("run", cmd_run), ("launch", cmd_launch)):
        p = sub.add_parser(name)
        p.add_argument("--models", nargs="+", default=list(MODELS))
        p.add_argument("--arms", nargs="+", default=list(ARMS2), choices=ARMS2)
        p.add_argument("--seeds", nargs="+", type=int, default=list(SEEDS))
        p.add_argument("--limit", type=int, default=None)
        p.set_defaults(fn=fn)
    p = sub.add_parser("pause")
    p.add_argument("--wait", type=float, default=600)
    p.set_defaults(fn=cmd_pause)
    sub.add_parser("resume").set_defaults(fn=cmd_resume)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
