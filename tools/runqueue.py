"""Pausable supervisor for the registered confirmatory queue (operational tooling, not a frozen file).

It never edits run records or frozen files. It starts the frozen `study/run.py`, which resumes by task id, and to
pause it stops that process only at a task boundary (after a record's closing newline is on disk), then unloads
the model from the GPU. A task that had just started when the runner was stopped was never written, so on resume
it runs again from the start, exactly as after a machine interruption (PREREG section 8).

  python tools/runqueue.py start            run the queue (detached: see `launch`)
  python tools/runqueue.py launch           start the supervisor detached from this terminal (Windows)
  python tools/runqueue.py pause            stop at the next task boundary and free the GPU
  python tools/runqueue.py pause --now      stop as soon as no record is mid-write (the current task reruns)
  python tools/runqueue.py resume           continue where it stopped
  python tools/runqueue.py status
Every pause and resume is appended to study/runs/pause_log.txt.
"""
import argparse, ctypes, json, os, subprocess, sys, time, urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, "study", "runs")
STATE = os.path.join(ROOT, "tools", ".state")
LOG = os.path.join(RUNS, "confirmatory_run.log")
PAUSE_LOG = os.path.join(RUNS, "pause_log.txt")
MODELS = ("llama3.1:8b", "qwen2.5:7b")  # PREREG section 8: llama first, then qwen
ARMS = ("N0", "N2", "N1", "N3")
QUEUE = [(m, a) for m in MODELS for a in ARMS]
TOTAL = 450  # PREREG section 2: 150 base + 150 + 150 per model x arm
POLL = 0.25
OLLAMA = "http://localhost:11434"
# The detached supervisor has no console, so a console child would get its own visible window; closing that window
# kills the runner with 0xC000013A (happened once, 2026-11-17 12:51). CREATE_NO_WINDOW gives it a hidden console.
CHILD_FLAGS = 0x08000000 if os.name == "nt" else 0


def out_path(model, arm, runs=RUNS):
    return os.path.join(runs, f"{model.replace(':', '-')}_{arm}.jsonl")


def ends_clean(path):
    """True if the file is absent, empty, or its last byte is a newline (no record mid-write)."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return True
    with open(path, "rb") as f:
        f.seek(-1, os.SEEK_END)
        return f.read(1) == b"\n"


def count(path):
    if not os.path.exists(path):
        return 0
    with open(path, "rb") as f:
        return sum(1 for line in f if line.strip())


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def pid_alive(pid):
    if not pid:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


def unload(model):
    """Ask Ollama to drop the given model, and any other study model still loaded, from memory now (keep_alive 0)."""
    with urllib.request.urlopen(OLLAMA + "/api/ps", timeout=30) as r:
        loaded = {m.get("name") for m in json.loads(r.read()).get("models", [])}
    for name in sorted(({model} | loaded) & (set(MODELS) | {model})):
        body = json.dumps({"model": name, "keep_alive": 0}).encode()
        req = urllib.request.Request(OLLAMA + "/api/generate", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()


def run_cmd(model, arm, out):
    return [sys.executable, "-X", "utf8", "-u", os.path.join(ROOT, "study", "run.py"),
            "--model", model, "--arm", arm, "--set", "confirmatory", "--out", out]


class Supervisor:
    def __init__(self, queue=QUEUE, total=TOTAL, out_for=out_path, cmd_for=run_cmd, unload=unload,
                 state=STATE, log=LOG, pause_log=PAUSE_LOG, poll=POLL):
        self.queue, self.total, self.out_for, self.cmd_for, self.unload = queue, total, out_for, cmd_for, unload
        self.state, self.log, self.pause_log, self.poll = state, log, pause_log, poll
        os.makedirs(state, exist_ok=True)
        self.flag = os.path.join(state, "PAUSE")
        self.status_file = os.path.join(state, "status.json")

    # ---- shared state
    def status(self, **kw):
        cur = self.read_status()
        cur.update(kw, updated=now(), supervisor_pid=os.getpid())
        tmp = self.status_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cur, f, indent=1)
        os.replace(tmp, self.status_file)

    def read_status(self):
        try:
            with open(self.status_file, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def flag_mode(self):
        try:
            with open(self.flag, encoding="utf-8") as f:
                return f.read().strip() or "boundary"
        except OSError:
            return None

    def note(self, msg):
        line = f"{now()} {msg}"
        with open(self.pause_log, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        with open(self.log, "a", encoding="utf-8") as f:
            f.write(f"[runqueue] {line}\n")

    def free(self, model):
        try:
            self.unload(model)
            return "model unloaded"
        except Exception as e:  # GPU freeing is best effort; the pause itself has happened
            return f"unload failed: {type(e).__name__}: {e}"

    # ---- the loop
    def run(self):
        for model, arm in self.queue:
            out = self.out_for(model, arm)
            result = None
            while count(out) < self.total:
                self.wait_while_paused(model, arm, out, announce=result != "paused")
                if not ends_clean(out):
                    self.status(state="failed", model=model, arm=arm, error=f"{out} ends mid-record")
                    raise SystemExit(f"{out} does not end with a newline; refusing to resume (never edit run files)")
                result = self.run_once(model, arm, out)
                if result == "failed":
                    raise SystemExit(f"run.py failed for {model} {arm}; see {self.log}")
        self.status(state="done", child_pid=None)
        self.note("queue complete")

    def wait_while_paused(self, model, arm, out, announce=True):
        if self.flag_mode() is None:
            return
        if announce:  # a pause that stopped a running runner was already logged and the GPU already freed
            self.note(f"paused before {model} {arm} at {count(out)}/{self.total} ({self.free(model)})")
        self.status(state="paused", model=model, arm=arm, child_pid=None, done=count(out), total=self.total)
        while self.flag_mode() is not None:
            time.sleep(self.poll)
        self.note(f"resumed {model} {arm} at {count(out)}/{self.total}")

    def run_once(self, model, arm, out):
        with open(self.log, "a", encoding="utf-8") as lf:
            proc = subprocess.Popen(self.cmd_for(model, arm, out), stdout=lf, stderr=subprocess.STDOUT, cwd=ROOT,
                                    stdin=subprocess.DEVNULL, creationflags=CHILD_FLAGS)
        self.status(state="running", model=model, arm=arm, child_pid=proc.pid, done=count(out), total=self.total,
                    error=None)
        seen_at = None  # record count when a boundary pause was first seen
        while proc.poll() is None:
            mode = self.flag_mode()
            if mode is not None:
                n = count(out)
                if seen_at is None:
                    seen_at = n
                    self.status(state="pausing", done=n)
                at_boundary = ends_clean(out) and (mode == "now" or n > seen_at)
                if at_boundary:
                    proc.terminate()
                    proc.wait()
                    if not ends_clean(out):  # cannot happen after a clean check, but never leave it unnoticed
                        self.note(f"WARNING {out} ends mid-record after stop")
                    self.note(f"paused {model} {arm} at {count(out)}/{self.total} ({mode}; {self.free(model)}); "
                              f"the task in progress was not written and reruns on resume")
                    self.status(state="paused", child_pid=None, done=count(out))
                    return "paused"
            else:
                seen_at = None  # pause cancelled before a boundary
            time.sleep(self.poll)
        if proc.returncode != 0:
            self.status(state="failed", child_pid=None,
                        error=f"run.py exit {proc.returncode} (0x{proc.returncode & 0xFFFFFFFF:08X})")
            return "failed"
        return "finished"


def cmd_start(args):
    sv = Supervisor()
    st = sv.read_status()
    for key in ("supervisor_pid", "child_pid"):
        if st.get(key) and st.get(key) != os.getpid() and pid_alive(st[key]) and st.get("state") not in ("done",):
            sys.exit(f"refusing to start: {key} {st[key]} from an earlier start is still running")
    sv.note("supervisor started")
    sv.run()


def cmd_launch(args):
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    p = subprocess.Popen([sys.executable, "-X", "utf8", os.path.abspath(__file__), "start"], cwd=ROOT,
                         creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=open(os.path.join(STATE, "supervisor.err"), "a"), close_fds=True)
    print(f"supervisor launched, pid {p.pid}. `python tools/runqueue.py status` to watch.")


def cmd_pause(args):
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, "PAUSE"), "w", encoding="utf-8") as f:
        f.write("now" if args.now else "boundary")
    print("pause requested" + (" (now)" if args.now else " (at the next task boundary)") + ". Waiting...")
    sv = Supervisor()
    for _ in range(int(args.wait / POLL)):
        st = sv.read_status()
        if st.get("state") in ("paused", "done", "failed") or not pid_alive(st.get("supervisor_pid")):
            break
        time.sleep(POLL)
    cmd_status(args)


def cmd_resume(args):
    try:
        os.remove(os.path.join(STATE, "PAUSE"))
        print("resume requested; the supervisor restarts the runner within a second.")
    except FileNotFoundError:
        print("not paused.")


def cmd_status(args):
    sv = Supervisor()
    st = sv.read_status()
    alive = pid_alive(st.get("supervisor_pid"))
    flag = sv.flag_mode()
    print(f"state: {st.get('state', 'unknown')}{'' if alive or st.get('state') == 'done' else ' (supervisor NOT running)'}"
          f"{f' | pause flag: {flag}' if flag else ''}")
    if st.get("model"):
        out = out_path(st["model"], st["arm"])
        print(f"run: {st['model']} {st['arm']}  {count(out)}/{TOTAL}")
    print("queue: " + "  ".join(f"{m} {a} {count(out_path(m, a))}" for m, a in QUEUE))
    if st.get("error") and st.get("state") == "failed":  # a stale error from before a relaunch is not shown
        print(f"error: {st['error']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start").set_defaults(fn=cmd_start)
    sub.add_parser("launch").set_defaults(fn=cmd_launch)
    p = sub.add_parser("pause")
    p.add_argument("--now", action="store_true")
    p.add_argument("--wait", type=float, default=600, help="seconds to wait for the pause to land (default 600)")
    p.set_defaults(fn=cmd_pause)
    sub.add_parser("resume").set_defaults(fn=cmd_resume)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    a = ap.parse_args(argv)
    os.makedirs(STATE, exist_ok=True)
    a.fn(a)


if __name__ == "__main__":
    main()
