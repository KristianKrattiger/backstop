"""Pausable run supervisor for the confirmatory run (Amendment 1, P1: branched execution only).

For each model, tasks run one at a time; for each (task, seed) all arms of that task run back to back, in an order
shuffled by `random.Random(f"{seed}:{task_id}")`, sharing one response cache (`diag/branch.py`, `SharedChat`; one
cache per (model, seed), cleared by `start_task` and refilled by `load` from the response store before the task's
arms, so a task resumed mid-way replays what it already paid for). A pause therefore leaves the arms uneven by at
most one task. Output, all under `study/runs/` (created exclusively, resumed by task id, never edited):

  <model>_<arm>_s<seed>.jsonl          one record per (task, arm), as `study/smoke.py --branched` writes it
                                       (`arm_order`, `arm_position`, `cached_calls`, `fresh_calls`, `elapsed_s`,
                                       `attempts`, `finished_at`); model ":" -> "-"
  responses_<model>_s<seed>.jsonl      the response store of that (model, seed)
  PAUSE                                the pause flag (exists = pause requested)
  pause.log                            pause, resume and pause-request times
  RUNNER.lock                          OS-locked (msvcrt byte 0 / flock) by the runner for its whole life: the one
                                       source of truth for "a runner is already running"; the OS frees it when the
                                       runner exits or dies; the file stays (pid and start time in it are for display)
  status.json                          state, pid and the run's arguments (reporting; what `status` and `resume` use)
  run.log                              the runner's progress lines and notes (a foreground `run` appends them
                                       itself; a `launch`ed run's stdout is redirected here, so it does not)

Without `--resume`, existing run files or response stores are an error and nothing is overwritten. `--resume`
first trims a truncated last line of every run file and response store (a crash mid-write), logging what it removed,
then skips (task, arm, seed) already on disk (another seed in a file, or a mix of branched and unbranched records, is an
error). A run in which a model call failed is retried and, if it keeps failing, is NOT written and the supervisor
stops (ModelUnavailable), so a resume redoes exactly that run.

  python study/run.py run    --pool <file> --models m1,m2 --seeds 1[,2] [--arms N0,N2,D,H] [--limit N] [--resume]
  python study/run.py launch (same options)   detached from the terminal; stdout goes to study/runs/run.log
  python study/run.py pause [--wait SECONDS]  creates the flag; the runner stops before its next task and frees the GPU
  python study/run.py resume                  removes the flag; relaunches with --resume if the runner is gone
  python study/run.py status                  done/total per (model, arm, seed), and whether paused

`pause`, `resume` and `status` take the same options as `run` and otherwise use the arguments saved in status.json.
`run`, `launch` and `resume` first call `guard_confirmatory`, before any write: they refuse (exit) unless
study/PREREG.md exists and `study/hashes.py --check` passes, so no run starts on code or data that differ from the registered hashes.
Pattern copied from backstop `stage2/run.py` (see SOURCES.md): interleaving, `_done`, the pause flag, status.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from diag.branch import SharedChat  # noqa: E402
from diag.gate import ARMS_D  # noqa: E402
from diag.loop import run_task_d  # noqa: E402
from study.runlib import (ModelUnavailable, _check_mode, _done, _now, _repair, arm_order,  # noqa: E402,F401
                          check_ollama, execute_run)
from study.smoke import load_tasks  # noqa: E402

RUNS = os.path.join(ROOT, "study", "runs")
PREREG = os.path.join(ROOT, "study", "PREREG.md")
OLLAMA = "http://localhost:11434"


# ---- paths ------------------------------------------------------------------------------------------------------------

def _slug(model):
    return model.replace(":", "-")


def out_path(model, arm, seed, runs=RUNS):
    return os.path.join(runs, f"{_slug(model)}_{arm}_s{seed}.jsonl")


def response_path(model, seed, runs=RUNS):
    return os.path.join(runs, f"responses_{_slug(model)}_s{seed}.jsonl")


def flag_path(runs=RUNS):
    return os.path.join(runs, "PAUSE")


def pause_log_path(runs=RUNS):
    return os.path.join(runs, "pause.log")


def lock_path(runs=RUNS):
    return os.path.join(runs, "RUNNER.lock")


def state_path(runs=RUNS):
    return os.path.join(runs, "status.json")


def run_log_path(runs=RUNS):
    return os.path.join(runs, "run.log")


# ---- hash gate ------------------------------------------------------------------------------------------------------------

def guard_confirmatory(check=None, prereg=None):
    """Refuse (SystemExit) unless the PREREG exists and every frozen file matches either the registered hash table
    in study/PREREG.md or the latest deviation table in study/DEVIATIONS.md (backstop study/run.py `guard_confirmatory`,
    adapted). Returns the matched table label ("registered" or "deviation N")."""
    prereg = prereg or PREREG
    if not os.path.exists(prereg):
        sys.exit(f"run refused: study not registered ({os.path.relpath(prereg, ROOT)} missing)")
    if check is None:
        from study import hashes
        matched = hashes.match_table()
        if not matched:
            sys.exit("run refused: frozen files differ from study/PREREG.md and study/DEVIATIONS.md "
                     "(python study/hashes.py --check)")
        return matched
    res = check()
    if not res:
        sys.exit("run refused: frozen files differ from study/PREREG.md and study/DEVIATIONS.md "
                 "(python study/hashes.py --check)")
    return res if isinstance(res, str) else "registered"


# ---- the interleaved run --------------------------------------------------------------------------------------------------

def _nonempty(path):
    return os.path.exists(path) and os.path.getsize(path) > 0


def run_interleaved(models, arms, seeds, tasks, runs=RUNS, chat=None, run_fn=None, resume=False, log=print, flag=None,
                    wait_paused=None, clock=time.monotonic, retries=2):
    """Returns the number of records written. `flag` is the pause flag file (default `<runs>/PAUSE`); while it exists,
    `wait_paused(model)` is called before the next (task, seed), never between the arms of one (default: unload the
    model, log, and wait for the flag to go)."""
    bad = [a for a in arms if a not in ARMS_D]
    if bad:
        raise ValueError(f"unknown arm(s) {bad}; the arms are {list(ARMS_D)}")
    ids = [t["id"] for t in tasks]
    if len(set(ids)) != len(ids):
        raise ValueError(f"duplicate task ids in the pool: {sorted({i for i in ids if ids.count(i) > 1})[:5]}")
    if chat is None:
        from loop import ollama_chat as chat
    run_fn = run_fn or run_task_d
    flag = flag or flag_path(runs)
    wait_paused = wait_paused or (lambda model: wait_paused_default(model, runs))
    os.makedirs(runs, exist_ok=True)
    files = [out_path(m, a, s, runs) for m in models for a in arms for s in seeds]
    stores = [response_path(m, s, runs) for m in models for s in seeds]
    if not resume:
        existing = [p for p in files + stores if _nonempty(p)]
        if existing:
            raise FileExistsError(f"run files exist (use --resume to continue them): {existing}")

    def say(msg):
        log(f"{_now()} {msg}")

    done = {}
    for m in models:  # repair and read everything first, so a bad file stops the run before it starts
        for s in seeds:
            _repair(response_path(m, s, runs), say)  # a fragment must not merge with the next appended row
            for a in arms:
                p = out_path(m, a, s, runs)
                _repair(p, say)
                _check_mode(p, True)
                done[m, a, s] = _done(p, s)
    written = 0
    for m in models:
        shared = {s: SharedChat(chat, response_path(m, s, runs)) for s in seeds}
        total = len(tasks) * len(arms) * len(seeds)
        n_done = sum(len(done[m, a, s]) for a in arms for s in seeds)
        say(f"run start: model {m} seeds {list(seeds)} tasks {len(tasks)} arms {list(arms)} already done "
            f"{n_done}/{total}")
        for task in tasks:
            for s in seeds:
                order = arm_order(arms, s, task["id"])
                todo = [a for a in order if task["id"] not in done[m, a, s]]
                if not todo:
                    continue
                if os.path.exists(flag):
                    wait_paused(m)
                sc = shared[s]
                sc.start_task(task["id"])
                sc.load(sc.store_path, task["id"])
                for arm in todo:
                    rec, extra = execute_run(run_fn, task, arm, m, s, chat, say, shared=sc, order=order,
                                             retries=retries, clock=clock)
                    with open(out_path(m, arm, s, runs), "a", encoding="utf-8") as f:
                        f.write(json.dumps(rec, default=str) + "\n")
                    done[m, arm, s].add(task["id"])
                    written += 1
                    n_done += 1
                    say(f"[{m} {arm} s{s}] {n_done}/{total} {task['id']} pass={rec['task_pass']} "
                        f"calls={rec['model_calls']}{extra} {rec['elapsed_s']:.0f}s")
        say(f"run done: model {m}, wrote {written} records so far")
    return written


# ---- state, pause log, pause wait -----------------------------------------------------------------------------------------

def load_state(runs=RUNS):
    try:
        with open(state_path(runs), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(runs, kw, drop=()):
    """Merge `kw` into status.json (atomically), remove the keys in `drop`, and stamp `updated`."""
    os.makedirs(runs, exist_ok=True)
    cur = load_state(runs)
    cur.update(kw, updated=_now())
    for k in drop:
        cur.pop(k, None)
    tmp = state_path(runs) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=1)
    os.replace(tmp, state_path(runs))


_RUN_LOG = None  # set by cmd_run (in the runner process only) to the file its lines are appended to


def _say(line):
    """Print a line and, in the runner, append it to run.log (so a foreground run keeps its log too)."""
    print(line, flush=True)
    if _RUN_LOG:
        with open(_RUN_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def _note(runs, msg):
    os.makedirs(runs, exist_ok=True)
    with open(pause_log_path(runs), "a", encoding="utf-8") as f:
        f.write(f"{_now()} {msg}\n")
    _say(f"[run] {_now()} {msg}")


def _unload(model, base=OLLAMA):
    """Ask Ollama to drop the model from memory now (keep_alive 0), freeing the GPU while paused."""
    body = json.dumps({"model": model, "keep_alive": 0}).encode()
    req = urllib.request.Request(base + "/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        r.read()


def wait_paused_default(model, runs=RUNS, unload=_unload, sleep=time.sleep):
    try:
        unload(model)
        freed = "model unloaded"
    except Exception as e:  # a failed unload must not stop the pause
        freed = f"unload failed: {type(e).__name__}: {e}"
    _note(runs, f"paused before the next task ({freed})")
    save_state(runs, dict(state="paused", pid=os.getpid()))
    while os.path.exists(flag_path(runs)):
        sleep(0.5)
    _note(runs, "resumed")
    save_state(runs, dict(state="running", pid=os.getpid()))


# RUNNER.lock: an OS lock held by the runner process for its whole life, so "a runner is alive" is a question the OS
# answers, never one inferred from a pid or a file's age. Windows: msvcrt.locking on byte 0 of the file; POSIX: flock on
# the whole file. Both are per open handle (a second open of the file in the same process also conflicts), both are
# released by the OS when the holder exits or is killed, and neither needs a stale-lock path: the file is never deleted to
# reclaim it (deleting it, even while holding the lock, would let a process that opened the old file and one that
# creates a new file both "hold" a lock on POSIX). Byte 0 is a pad byte (on Windows a locked byte can not be read by other
# handles); the content after it, {pid, started}, is written after the lock is taken and is for display only.
LOCK_TRIES = 5  # non-blocking attempts, LOCK_WAIT apart, so a `status` probe that holds the lock for an instant does not
LOCK_WAIT = 0.1  # make a starting runner refuse


def _os_lock(fd):
    """Take the OS lock on `fd` without waiting; OSError if any other open handle holds it."""
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _os_unlock(fd):
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


def read_lock(runs=RUNS):
    """The lock file's display content, {pid, started}, or {} if it is missing, partial, unreadable or not ours to read
    (any OSError, including PermissionError on Windows). Never used to decide whether a runner is alive."""
    try:
        with open(lock_path(runs), "rb") as f:
            f.seek(1)  # past the pad byte (the locked byte on Windows)
            info = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return info if isinstance(info, dict) else {}


def lock_state(runs=RUNS):
    """("held" | "free" | "unknown", display content): whether a runner holds RUNNER.lock, found by trying the OS lock
    without waiting and releasing it at once (a missing file is free; a file that can not be opened is unknown)."""
    try:
        fd = os.open(lock_path(runs), os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        return "free", {}
    except OSError:
        return "unknown", read_lock(runs)
    try:
        try:
            _os_lock(fd)
        except OSError:
            kind = "held"
        else:
            kind = "free"
            try:
                _os_unlock(fd)
            except OSError:
                pass  # closing the handle below releases it too
    finally:
        os.close(fd)
    return kind, read_lock(runs)


def _holder(info):
    return f"pid {info.get('pid', '?')} since {info.get('started', '?')}"


def _write_lock_info(fd, pid=None, started=None):
    """Replace the display content (the caller holds the lock)."""
    body = json.dumps({"pid": pid or os.getpid(), "started": started or _now()})
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, b"\n" + body.encode("utf-8"))


def acquire_lock(runs=RUNS, tries=None, wait=None, sleep=time.sleep):
    """Take RUNNER.lock (created if missing, never deleted) and return its handle; hold it until `release_lock`. If
    another handle holds it (a runner is alive), refuse with RuntimeError naming the holder. There is no stale case:
    the OS frees the lock of a dead process, so a lock that can not be taken always has a live holder."""
    tries = tries or LOCK_TRIES
    wait = LOCK_WAIT if wait is None else wait
    os.makedirs(runs, exist_ok=True)
    fd = os.open(lock_path(runs), os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644)
    locked = False
    try:
        for i in range(tries):
            try:
                _os_lock(fd)
                locked = True
                break
            except OSError:
                if i + 1 < tries:
                    sleep(wait)
        if not locked:
            raise RuntimeError(f"a runner is already running ({_holder(read_lock(runs))}); inspect it with "
                               f"`python study/run.py status` and its log {run_log_path(runs)}; `pause` it first, "
                               f"or wait for it")
        _write_lock_info(fd)
    except BaseException:
        if locked:
            try:
                _os_unlock(fd)
            except OSError:
                pass
        os.close(fd)
        raise
    return fd


def release_lock(fd):
    """Release the lock taken by `acquire_lock` (unlock, close). The file stays; a second call is harmless."""
    try:
        _os_unlock(fd)
    except OSError:
        pass
    try:
        os.close(fd)
    except OSError:
        pass


def _get_json(path, base=OLLAMA):
    with urllib.request.urlopen(base + path, timeout=10) as r:
        return json.loads(r.read())


def ollama_provenance(models, fetch=None):
    """The Ollama server version (GET /api/version) and, per model, its digest (from /api/tags): what the run's
    responses came from. `fetch(path)` returns the parsed JSON of a GET (default: the local server; tests fake it)."""
    fetch = fetch or _get_json
    version = fetch("/api/version")["version"]
    have = {m["name"]: m.get("digest") for m in fetch("/api/tags").get("models", [])}
    digests = {}
    for m in models:
        name = m if m in have else f"{m}:latest"
        if name not in have:
            raise RuntimeError(f"model {m!r} is not pulled in Ollama (have: {sorted(have)})")
        digests[m] = have[name]
    return {"ollama_version": version, "models": digests}


def pid_alive(pid):
    if not pid:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
    finally:
        k.CloseHandle(h)


# ---- commands -------------------------------------------------------------------------------------------------------------

_KEYS = ("pool", "models", "arms", "seeds", "limit")


def _resolve(a, runs):
    """The run's arguments: those given, else those saved in status.json."""
    st = load_state(runs)
    got = {k: getattr(a, k, None) if getattr(a, k, None) is not None else st.get(k) for k in _KEYS}
    if got["arms"] is None:
        got["arms"] = list(ARMS_D)
    return got


def _namespace(**kw):
    return type("Args", (), kw)


_LIVE = ("launched", "running", "paused")  # states in which the recorded pid may be a runner


def cmd_run(a, runs=RUNS, chat=None, provenance=None):
    global _RUN_LOG
    code_table = guard_confirmatory() or "registered"
    stdout_is_log = getattr(a, "stdout_is_log", False)
    st = load_state(runs)
    # A foreground run does not start while a `launch` is between its record and its spawn. The child `launch` spawns
    # (--stdout-is-log) skips this: its parent's "launched" record names a pid (Popen's, or the launcher's) that is not
    # necessarily the child's own, and the lock below is what keeps two runners apart.
    if not stdout_is_log and st.get("state") == "launched" and pid_alive(st.get("pid")):
        raise RuntimeError(f"a runner is already running (a launch by pid {st.get('pid')} is starting it)")
    _RUN_LOG = None if stdout_is_log else run_log_path(runs)
    try:
        lock = acquire_lock(runs)  # before anything is read, checked or written; held until the runner exits
    except BaseException:
        _RUN_LOG = None
        raise
    try:
        st = load_state(runs)
        tasks = load_tasks(a.pool, a.limit or sys.maxsize)
        for m in a.models:
            check_ollama(m)
        save_state(runs, dict(state="running", pid=os.getpid(), pool=a.pool, models=a.models, arms=a.arms,
                              seeds=a.seeds, limit=a.limit, n_tasks=len(tasks), code_table=code_table), drop=("error",))
        _note(runs, f"run started: models {a.models} arms {a.arms} seeds {a.seeds} tasks {len(tasks)} "
                    f"code_table={code_table}{' (resume)' if a.resume else ''}")
        try:
            prov = (provenance or ollama_provenance)(a.models)
            save_state(runs, dict(ollama=prov, python=sys.version))
            _say(f"{_now()} ollama {prov['ollama_version']}; model digests: "
                 + ", ".join(f"{m}={d}" for m, d in prov["models"].items()) + f"; python {sys.version}")
            if st.get("ollama") and st["ollama"] != prov:
                _say(f"{_now()} WARNING: ollama server or model digests CHANGED since the previous session: "
                     f"was {json.dumps(st['ollama'], sort_keys=True)}, now {json.dumps(prov, sort_keys=True)}")
            run_interleaved(a.models, a.arms, a.seeds, tasks, runs=runs, chat=chat, resume=a.resume, log=_say)
        except BaseException as e:
            save_state(runs, dict(state="stopped", error=f"{type(e).__name__}: {e}"[:300]))
            _note(runs, f"run stopped: {type(e).__name__}: {e}"[:300])
            raise
        save_state(runs, dict(state="done"))
        _note(runs, "run complete")
    finally:
        release_lock(lock)
        _RUN_LOG = None


def cmd_launch(a, runs=RUNS, alive=pid_alive):
    code_table = guard_confirmatory() or "registered"
    os.makedirs(runs, exist_ok=True)
    kind, info = lock_state(runs)
    if kind == "held":
        raise RuntimeError(f"a runner is already running ({_holder(info)}, per {lock_path(runs)}); "
                           f"`python study/run.py status` to inspect it")
    st = load_state(runs)
    if st.get("state") in _LIVE and alive(st.get("pid")):  # a launch whose child has not taken the lock yet
        raise RuntimeError(f"a runner is already running (pid {st.get('pid')})")
    args = [sys.executable, "-X", "utf8", "-u", os.path.abspath(__file__), "run", "--pool", a.pool,
            "--models", ",".join(a.models), "--arms", ",".join(a.arms), "--seeds", ",".join(map(str, a.seeds)),
            "--stdout-is-log"]  # the child's stdout is run.log below, so it must not write that file itself
    if a.limit:
        args += ["--limit", str(a.limit)]
    if a.resume:
        args.append("--resume")
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x00000200 | 0x00000008  # CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS
    else:
        kw["start_new_session"] = True
    # Record "launched" with a token BEFORE spawning (naming this launcher's own pid, which is alive during the spawn, so
    # a concurrent launch or foreground run is refused), so the child can only ever write over it, never the reverse;
    # after Popen the pid is replaced by Popen's only if that same record is still there (the child's own pid may
    # differ from Popen's: a venv python.exe on Windows is a trampoline).
    token = uuid.uuid4().hex
    save_state(runs, dict(state="launched", launch_token=token, pid=os.getpid(), pool=a.pool, models=a.models, arms=a.arms,
                          seeds=a.seeds, limit=a.limit, code_table=code_table), drop=("error",))
    try:
        p = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL,
                             stdout=open(run_log_path(runs), "a", encoding="utf-8"), stderr=subprocess.STDOUT,
                             close_fds=True, **kw)
    except BaseException as e:
        save_state(runs, dict(state="stopped", error=f"launch failed: {type(e).__name__}: {e}"[:300]))
        raise
    cur = load_state(runs)
    if cur.get("state") == "launched" and cur.get("launch_token") == token:
        save_state(runs, dict(pid=p.pid))
    print(f"run launched, pid {p.pid}. `python study/run.py status` to watch; log {run_log_path(runs)}")


def cmd_pause(a, runs=RUNS, alive=pid_alive):
    os.makedirs(runs, exist_ok=True)
    open(flag_path(runs), "w").close()
    _note(runs, "pause requested")
    print("the runner stops before its next task (the arms of the current task finish first) and frees the GPU.")
    t_end = time.time() + (getattr(a, "wait", 0) or 0)
    while time.time() < t_end:
        st = load_state(runs)
        if st.get("state") in ("paused", "done", "stopped") or not alive(st.get("pid")):
            break
        time.sleep(0.5)
    cmd_status(a, runs=runs, alive=alive)


def cmd_resume(a, runs=RUNS, launcher=None, alive=pid_alive):
    guard_confirmatory()  # before the flag is removed or anything is logged
    launcher = launcher or cmd_launch
    was = os.path.exists(flag_path(runs))
    if was:
        os.remove(flag_path(runs))
        _note(runs, "resume requested")
    else:
        print("not paused.")
    st = load_state(runs)
    if (alive(st.get("pid")) or lock_state(runs)[0] == "held") and st.get("state") != "done":
        return  # the live runner sees the flag go and continues
    if st.get("state") == "done":
        print("the run is complete; nothing to resume.")
        return
    got = _resolve(a, runs)
    if not (got["pool"] and got["models"] and got["seeds"]):
        raise SystemExit("the runner is not running and no saved arguments were found: use `run`/`launch` with "
                         "--pool, --models and --seeds (and --resume)")
    _note(runs, "runner not running: relaunching with --resume")
    launcher(_namespace(**got, resume=True), runs)


def _count(path):
    """Records on disk: complete lines, not counting a truncated last one (no trailing newline, or not valid JSON),
    which a resume would trim and redo."""
    if not os.path.exists(path):
        return 0
    with open(path, "rb") as f:
        data = f.read()
    lines = data.split(bytes([10]))
    last = lines.pop()  # b"" after a trailing newline, else a fragment (not counted)
    lines = [x for x in lines if x.strip()]
    if last == b"" and lines:
        try:
            json.loads(lines[-1])
        except ValueError:
            lines.pop()
    return len(lines)


def cmd_status(a, runs=RUNS, alive=pid_alive):
    st = load_state(runs)
    got = _resolve(a, runs)
    kind, info = lock_state(runs)
    pid_ok = kind == "held" or alive(st.get("pid"))
    state = st.get("state", "not started")
    print(f"state: {state}" + (" (runner NOT running)" if state in ("running", "paused", "launched") and not pid_ok else "")
          + (" | PAUSED (flag set)" if os.path.exists(flag_path(runs)) else " | not paused"))
    if kind == "held":
        print(f"lock: held by {_holder(info)}")
    elif kind == "free":
        print("lock: free" + (f" (last holder {_holder(info)})" if info else ""))
    else:
        print(f"lock: unknown ({lock_path(runs)} could not be opened)")
    total = "?"
    if got["pool"] and os.path.exists(got["pool"]):
        total = len(load_tasks(got["pool"], got["limit"] or sys.maxsize))
    for m in got["models"] or []:
        for s in got["seeds"] or []:
            for arm in got["arms"]:
                print(f"  {m} {arm} s{s} {_count(out_path(m, arm, s, runs))}/{total}")


# ---- command line ---------------------------------------------------------------------------------------------------------

def _csv(s):
    return [x for x in s.split(",") if x]


def _arms(s):
    arms = _csv(s)
    bad = [x for x in arms if x not in ARMS_D]
    if bad:
        raise argparse.ArgumentTypeError(f"unknown arm(s) {bad}; the arms are {','.join(ARMS_D)}")
    return arms


def _seeds(s):
    try:
        return [int(x) for x in _csv(s)]
    except ValueError:
        raise argparse.ArgumentTypeError(f"seeds must be comma-separated integers: {s!r}")


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, required):
        p.add_argument("--pool", required=required, default=None, help="pool file (jsonl, one task per line)")
        p.add_argument("--models", type=_csv, required=required, default=None, help="comma-separated Ollama models")
        p.add_argument("--arms", type=_arms, default=None, help=f"comma-separated, default {','.join(ARMS_D)}")
        p.add_argument("--seeds", type=_seeds, required=required, default=None, help="comma-separated integers")
        p.add_argument("--limit", type=int, default=None, help="only the first N tasks of the pool")

    for name, fn in (("run", cmd_run), ("launch", cmd_launch)):
        p = sub.add_parser(name)
        common(p, True)
        p.add_argument("--resume", action="store_true", help="continue existing run files (else they are an error)")
        if name == "run":
            p.add_argument("--stdout-is-log", action="store_true", help=argparse.SUPPRESS)  # set by `launch`
        p.set_defaults(fn=fn)
    p = sub.add_parser("pause")
    common(p, False)
    p.add_argument("--wait", type=float, default=600, help="seconds to wait for the runner to pause")
    p.set_defaults(fn=cmd_pause)
    for name, fn in (("resume", cmd_resume), ("status", cmd_status)):
        p = sub.add_parser(name)
        common(p, False)
        p.set_defaults(fn=fn)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    if a.cmd in ("run", "launch") and a.arms is None:
        a.arms = list(ARMS_D)
    a.fn(a)


if __name__ == "__main__":
    main()
