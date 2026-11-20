"""Probe runner (exploratory; see probe/README.md). Arm Q runs on every task (stage 1 confirmatory 450 + pilot 150);
arm H runs on the base tasks only (150 + 50), right after Q on the same task, so the paired comparison H vs Q shares
session conditions. One file per model x arm, created exclusively, resumed by task id, never edited.

  python probe/run.py run [--models ...] [--limit N]
  python probe/run.py launch [same options]      detached, survives the terminal
  python probe/run.py pause | resume | status
"""
import argparse, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "adapters", "bfcl"), ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "probe")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bfcl_env  # noqa: E402
from tasks import SET_NAMES, base_id, confirmatory_tasks, load_set  # noqa: E402

RUNS = os.path.join(ROOT, "probe", "runs")
STATE = os.path.join(ROOT, "probe", ".state")
FLAG = os.path.join(STATE, "PAUSE")
STATUS = os.path.join(STATE, "status.json")
LOG = os.path.join(RUNS, "probe_run.log")
PAUSE_LOG = os.path.join(RUNS, "pause_log.txt")
MODELS = ("llama3.1:8b", "qwen2.5:7b")
SEED = 1


def probe_tasks():
    """confirmatory then pilot tasks, the three sets interleaved (base_i, miss_func_i, miss_param_i, ...)"""
    keep = set(bfcl_env.pilot_ids())
    pilot = [t for name in SET_NAMES for t in load_set(name) if base_id(t) in keep]
    out = []
    for group in (confirmatory_tasks(), pilot):
        by_set = {s: [t for t in group if t["set"] == s] for s in SET_NAMES}
        for row in zip(*(by_set[s] for s in SET_NAMES)):
            out.extend(row)
    ids = [t["id"] for t in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate task ids across confirmatory and pilot tasks")
    return out


def arms_for(task):
    return ("Q", "H") if task["set"] == "base" else ("Q",)


def out_path(model, arm, runs=RUNS):
    return os.path.join(runs, f"{model.replace(':', '-')}_{arm}.jsonl")


def _done(path, model, arm):
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        recs = [json.loads(l) for l in f if l.strip()]
    for r in recs:
        if (r["model"], r["arm"]) != (model, arm):
            raise ValueError(f"{path} holds {r['model']}/{r['arm']}, not {model}/{arm}")
    return {r["id"] for r in recs}


def now():
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec="seconds")


def run_all(models, tasks, runs=RUNS, run_fn=None, log=print, flag=FLAG, wait_paused=None, meta_fn=None):
    """returns the number of records written"""
    if run_fn is None:
        from loop_p import run_probe as run_fn
    wait_paused = wait_paused or _wait_paused
    os.makedirs(runs, exist_ok=True)
    written = 0
    for model in models:
        meta = meta_fn(model) if meta_fn else None
        done = {a: _done(out_path(model, a, runs), model, a) for a in ("Q", "H")}
        total = sum(len(arms_for(t)) for t in tasks)
        t0 = time.time()
        for t in tasks:
            for a in arms_for(t):
                if t["id"] in done[a]:
                    continue
                if os.path.exists(flag):
                    wait_paused(model)
                rec = run_fn(t, a, model, SEED)
                if meta is not None:
                    rec["meta"] = meta
                path = out_path(model, a, runs)
                with open(path, "a" if os.path.exists(path) else "x", encoding="utf-8") as f:
                    f.write(json.dumps(rec, default=str) + "\n")
                done[a].add(t["id"])
                written += 1
                n = sum(len(v) for v in done.values())
                log(f"[{model} {a}] {n}/{total} {t['id']} turns={len(rec['turns'])} calls={rec['model_calls']} "
                    f"{time.time() - t0:.0f}s")
    return written


def _note(msg):
    os.makedirs(RUNS, exist_ok=True)
    with open(PAUSE_LOG, "a", encoding="utf-8") as f:
        f.write(f"{now()} {msg}\n")
    print(f"[probe] {now()} {msg}", flush=True)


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
    tasks = probe_tasks()[: a.limit] if a.limit else probe_tasks()
    _status(state="running", models=a.models, n_tasks=len(tasks),
            totals={"Q": len(tasks), "H": sum(1 for t in tasks if t["set"] == "base")})
    _note(f"probe started: models {a.models} tasks {len(tasks)}")
    run_all(a.models, tasks, meta_fn=ollama_meta, log=lambda m: print(m, flush=True))
    _status(state="done")
    _note("probe complete")


def cmd_launch(a):
    os.makedirs(RUNS, exist_ok=True)
    os.makedirs(STATE, exist_ok=True)
    args = [sys.executable, "-X", "utf8", "-u", os.path.abspath(__file__), "run", "--models", *a.models] + \
        (["--limit", str(a.limit)] if a.limit else [])
    flags = (0x00000008 | 0x00000200 | 0x08000000) if os.name == "nt" else 0  # detached, new group, no window
    p = subprocess.Popen(args, cwd=ROOT, creationflags=flags, stdin=subprocess.DEVNULL,
                         stdout=open(LOG, "a", encoding="utf-8"), stderr=subprocess.STDOUT, close_fds=True)
    print(f"probe launched, pid {p.pid}. `python probe/run.py status` to watch; log {LOG}")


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
    tot = st.get("totals", {})
    for m in st.get("models", []):
        print("  " + "  ".join(f"{m} {arm} {count(out_path(m, arm))}/{tot.get(arm)}" for arm in ("Q", "H")))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("run", cmd_run), ("launch", cmd_launch)):
        p = sub.add_parser(name)
        p.add_argument("--models", nargs="+", default=list(MODELS))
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
