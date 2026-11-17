"""Tests for tools/runqueue.py. Run: python -m pytest tools -q (kept out of tests/, which is frozen by hash)."""
import json
import os
import sys
import textwrap
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runqueue as rq

FAKE = textwrap.dedent("""
    import json, os, sys, time
    out, total, delay = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
    done = 0
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            done = sum(1 for l in f if l.strip())
    with open(out, "a", encoding="utf-8") as f:
        for i in range(done, total):
            time.sleep(delay)
            line = json.dumps({"id": f"t{i}", "pad": "x" * 2000}) + "\\n"
            for k in range(0, len(line), 500):   # a record arrives in several writes, like a large buffered write
                f.write(line[k:k + 500]); f.flush(); time.sleep(0.01)
""")


@pytest.fixture
def env(tmp_path):
    fake = tmp_path / "fake_run.py"
    fake.write_text(FAKE, encoding="utf-8")
    runs = tmp_path / "runs"
    runs.mkdir()
    unloaded = []
    queue = [("m1", "N0"), ("m1", "N2"), ("m2", "N0")]

    def make(total=6, delay=0.15):
        return rq.Supervisor(
            queue=queue, total=total,
            out_for=lambda m, a: rq.out_path(m, a, runs=str(runs)),
            cmd_for=lambda m, a, out: [sys.executable, str(fake), out, str(total), str(delay)],
            unload=unloaded.append, state=str(tmp_path / "state"), log=str(tmp_path / "run.log"),
            pause_log=str(tmp_path / "pause_log.txt"), poll=0.02)
    return make, runs, unloaded, tmp_path


def ids(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l)["id"] for l in f if l.strip()]


def wait_for(cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_out_path_and_registered_queue():
    assert rq.out_path("llama3.1:8b", "N0", runs="r").replace(os.sep, "/") == "r/llama3.1-8b_N0.jsonl"
    assert rq.QUEUE[:4] == [("llama3.1:8b", a) for a in ("N0", "N2", "N1", "N3")]
    assert rq.QUEUE[4:] == [("qwen2.5:7b", a) for a in ("N0", "N2", "N1", "N3")]
    assert rq.TOTAL == 450


def test_runner_gets_no_console_window_on_windows():
    assert rq.CHILD_FLAGS == (0x08000000 if os.name == "nt" else 0)   # CREATE_NO_WINDOW


def test_ends_clean(tmp_path):
    p = tmp_path / "f.jsonl"
    assert rq.ends_clean(str(p))
    p.write_bytes(b"")
    assert rq.ends_clean(str(p))
    p.write_bytes(b'{"a": 1}\n{"b"')
    assert not rq.ends_clean(str(p))
    p.write_bytes(b'{"a": 1}\n')
    assert rq.ends_clean(str(p))


def test_runs_whole_queue_without_pause(env):
    make, runs, unloaded, _ = env
    make(total=3, delay=0.01).run()
    for m, a in [("m1", "N0"), ("m1", "N2"), ("m2", "N0")]:
        assert ids(rq.out_path(m, a, runs=str(runs))) == ["t0", "t1", "t2"]
    assert unloaded == []


@pytest.mark.parametrize("mode", ["boundary", "now"])
def test_pause_stops_at_a_record_boundary_frees_gpu_and_resumes_without_gaps(env, mode):
    make, runs, unloaded, tmp = env
    sv = make(total=6, delay=0.15)
    out = rq.out_path("m1", "N0", runs=str(runs))
    t = threading.Thread(target=sv.run, daemon=True)
    t.start()
    assert wait_for(lambda: rq.count(out) >= 2)
    with open(sv.flag, "w") as f:
        f.write(mode)
    assert wait_for(lambda: sv.read_status().get("state") == "paused")
    n = rq.count(out)
    assert rq.ends_clean(out)                 # never stopped mid-record
    assert unloaded == ["m1"]                 # GPU freed
    time.sleep(0.6)                           # nothing is written while paused
    assert rq.count(out) == n and rq.ends_clean(out)
    log = (tmp / "pause_log.txt").read_text(encoding="utf-8")
    assert f"paused m1 N0 at {n}/6 ({mode}" in log
    os.remove(sv.flag)
    t.join(timeout=30)
    assert not t.is_alive()
    assert ids(out) == [f"t{i}" for i in range(6)]   # resumed by count: no gap, no duplicate
    assert "resumed m1 N0" in (tmp / "pause_log.txt").read_text(encoding="utf-8")
    assert sv.read_status()["state"] == "done"


def test_pause_between_runs_unloads_and_waits(env):
    make, runs, unloaded, tmp = env
    sv = make(total=2, delay=0.01)
    with open(sv.flag, "w") as f:
        f.write("boundary")
    t = threading.Thread(target=sv.run, daemon=True)
    t.start()
    assert wait_for(lambda: sv.read_status().get("state") == "paused")
    assert rq.count(rq.out_path("m1", "N0", runs=str(runs))) == 0
    assert unloaded == ["m1"]
    os.remove(sv.flag)
    t.join(timeout=30)
    assert sv.read_status()["state"] == "done"


def test_cancelled_pause_before_boundary_does_not_stop(env):
    make, runs, unloaded, _ = env
    sv = make(total=4, delay=0.4)
    out = rq.out_path("m1", "N0", runs=str(runs))
    t = threading.Thread(target=sv.run, daemon=True)
    t.start()
    assert wait_for(lambda: rq.count(out) >= 1 and rq.ends_clean(out))
    with open(sv.flag, "w") as f:
        f.write("boundary")
    assert wait_for(lambda: sv.read_status().get("state") == "pausing")
    os.remove(sv.flag)
    t.join(timeout=30)
    assert unloaded == [] and sv.read_status()["state"] == "done"
    assert ids(out) == [f"t{i}" for i in range(4)]


def test_refuses_to_resume_a_file_that_ends_mid_record(env):
    make, runs, _, _ = env
    out = rq.out_path("m1", "N0", runs=str(runs))
    with open(out, "w", encoding="utf-8") as f:
        f.write('{"id": "t0"}\n{"id": "t')
    with pytest.raises(SystemExit):
        make(total=3, delay=0.01).run()
    with open(out, encoding="utf-8") as f:
        assert f.read() == '{"id": "t0"}\n{"id": "t'   # untouched


def test_failed_runner_stops_the_queue(env):
    make, runs, _, tmp = env
    sv = make(total=2)
    sv.cmd_for = lambda m, a, out: [sys.executable, "-c", "import sys; sys.exit(3)"]
    with pytest.raises(SystemExit):
        sv.run()
    assert sv.read_status()["state"] == "failed"
