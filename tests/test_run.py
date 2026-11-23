"""study/run.py: the pausable run supervisor (exploratory infrastructure; fake chats, nothing reaches the network or
Ollama)."""
import json
import os
import random
import subprocess

import pytest

import tasks
from diag.branch import prompt_key
from diag.gate import ARMS_D
from diag.loop import run_task_d
from study import run, runlib, smoke
from study.smoke import load_tasks

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POOL = os.path.join(ROOT, "pools", "generator_dev.jsonl")
MODEL = "qwen2.5:7b"
CD = {"function": {"name": "cd", "arguments": {"folder": "document"}}}


def det_chat(model, messages, tools, seed):
    h = int(prompt_key(model, messages, tools, seed), 16)
    names = [t["function"]["name"] for t in tools]
    if h % 4 == 0 or not names:
        return {"message": {"content": f"stop-{h % 1000}"}, "prompt_eval_count": h % 50}
    call = {"function": {"name": names[(h >> 8) % len(names)], "arguments": {}}}
    return {"message": {"content": "", "tool_calls": [call]}, "prompt_eval_count": h % 50}


class QuietNoisy:
    """Stochastic: one correct call (cd), then a stop whose text is a fresh random draw each call."""

    def __init__(self, seed=0):
        self.rng = random.Random(seed)

    def __call__(self, model, messages, tools, seed):
        if not any(m["role"] == "tool" for m in messages):
            return {"message": {"content": "", "tool_calls": [CD]}, "prompt_eval_count": 3}
        return {"message": {"content": f"done {self.rng.random():.9f}"}, "prompt_eval_count": 3}


def failing_chat(model, messages, tools, seed):
    raise ConnectionError("connection refused")


def go(runs, ts, models=(MODEL,), arms=ARMS_D, seeds=(1,), **kw):
    kw.setdefault("chat", det_chat)
    kw.setdefault("log", lambda m: None)
    return run.run_interleaved(list(models), list(arms), list(seeds), ts, runs=str(runs), **kw)


def read(runs, model, arm, seed):
    with open(run.out_path(model, arm, seed, str(runs)), encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def all_keys(runs, models=(MODEL,), arms=ARMS_D, seeds=(1,)):
    out = []
    for m in models:
        for a in arms:
            for s in seeds:
                p = run.out_path(m, a, s, str(runs))
                if os.path.exists(p):
                    out += [(m, r["id"], r["arm"], r["seed"]) for r in read(runs, m, a, s)]
    return out


REAL_GUARD = run.guard_confirmatory


REAL_PROVENANCE = run.ollama_provenance
FAKE_PROV = {"ollama_version": "0.0.0-test", "models": {}}


@pytest.fixture(autouse=True)
def _frozen_ok(monkeypatch):
    """The supervisor tests run on fake chats; the hash gate is tested on its own below (section "hash gate"), and
    the Ollama provenance is faked (nothing here reaches the network)."""
    monkeypatch.setattr(run, "guard_confirmatory", lambda: None)
    monkeypatch.setattr(run, "ollama_provenance", lambda models, fetch=None: dict(FAKE_PROV, models={m: "d-" + m for m in models}))


def spy(calls, fail_after=None):
    def fn(task, arm, model, seed, chat):
        if fail_after is not None and len(calls) >= fail_after:
            raise KeyboardInterrupt
        calls.append((model, task["id"], arm, seed))
        return run_task_d(task, arm, model, seed, chat=chat)
    return fn


# ---- paths ------------------------------------------------------------------------------------------------------------

def test_paths():
    assert run.out_path("qwen2.5:7b", "N0", 3, "R") == os.path.join("R", "qwen2.5-7b_N0_s3.jsonl")
    assert run.response_path("qwen2.5:7b", 3, "R") == os.path.join("R", "responses_qwen2.5-7b_s3.jsonl")
    assert run.RUNS == os.path.join(ROOT, "study", "runs")
    assert run.flag_path(run.RUNS) == os.path.join(run.RUNS, "PAUSE")
    assert run.pause_log_path(run.RUNS) == os.path.join(run.RUNS, "pause.log")


# ---- the helpers are shared with smoke.py, not copied -------------------------------------------------------------------

def test_helpers_are_shared_with_smoke():
    for name in ("_repair", "_done", "_check_mode", "ModelUnavailable", "check_ollama"):
        assert getattr(run, name, None) is getattr(smoke, name) is getattr(runlib, name)


# ---- resume: no duplicates, no skips ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("stop_after", [7, 4, 9])
def test_resume_neither_duplicates_nor_skips(tmp_path, stop_after):
    """7 writes stops mid-task (3 of 4 arms of a task done); 4 and 9 stop on and just past a task boundary."""
    ts, calls = load_tasks(POOL, 3), []
    with pytest.raises(KeyboardInterrupt):
        go(tmp_path, ts, seeds=(1, 2), run_fn=spy(calls, fail_after=stop_after))
    assert len(all_keys(tmp_path, seeds=(1, 2))) == stop_after
    calls2 = []
    go(tmp_path, ts, seeds=(1, 2), resume=True, run_fn=spy(calls2))
    keys = all_keys(tmp_path, seeds=(1, 2))
    want = {(MODEL, t["id"], a, s) for t in ts for a in ARMS_D for s in (1, 2)}
    assert len(keys) == len(set(keys)) == len(want) == 24 and set(keys) == want
    assert len(calls2) == 24 - stop_after and not set(calls) & set(calls2)


def test_resume_mid_task_reloads_the_store_and_matches_an_uninterrupted_run(tmp_path):
    ts, calls = load_tasks(POOL, 2), []
    cut, whole = tmp_path / "cut", tmp_path / "whole"
    with pytest.raises(KeyboardInterrupt):  # stops after 3 of the 4 arms of task 1
        go(cut, ts, run_fn=spy(calls, fail_after=3))
    assert len(all_keys(cut)) == 3
    go(cut, ts, resume=True)
    go(whole, ts)
    got = {(r["id"], r["arm"]): r for a in ARMS_D for r in read(cut, MODEL, a, 1)}
    ref = {(r["id"], r["arm"]): r for a in ARMS_D for r in read(whole, MODEL, a, 1)}
    assert set(got) == set(ref) and len(got) == 8
    for k in got:
        assert got[k]["turns"] == ref[k]["turns"] and got[k]["arm_order"] == ref[k]["arm_order"]

    def keys(d):
        with open(run.response_path(MODEL, 1, str(d)), encoding="utf-8") as f:
            return [json.loads(x)["key"] for x in f]

    assert sorted(keys(cut)) == sorted(keys(whole)) and len(set(keys(cut))) == len(keys(cut))  # nothing paid twice


def test_resume_trims_truncated_run_file_and_response_store(tmp_path):
    ts = load_tasks(POOL, 2)
    go(tmp_path, ts)
    path = run.out_path(MODEL, "N0", 1, str(tmp_path))
    store = run.response_path(MODEL, 1, str(tmp_path))
    with open(path, "rb") as f:
        good = f.read().splitlines(keepends=True)
    with open(path, "wb") as f:
        f.write(good[0] + b'{"id": "x", "arm": "N0", "tur')
    with open(store, "ab") as f:
        f.write(b'{"key": "abc", "task_id"')
    msgs = []
    go(tmp_path, ts, resume=True, log=msgs.append)
    assert [r["id"] for r in read(tmp_path, MODEL, "N0", 1)] == [t["id"] for t in ts]
    assert sum("removed" in m and "N0" in m for m in msgs) == 1 and any("responses_" in m for m in msgs)
    with open(store, "rb") as f:
        assert all(json.loads(x) for x in f.read().splitlines())


def test_existing_run_files_without_resume_are_an_error(tmp_path):
    ts = load_tasks(POOL, 1)
    go(tmp_path, ts)
    before = all_keys(tmp_path)
    with pytest.raises(FileExistsError):
        go(tmp_path, ts)
    assert all_keys(tmp_path) == before


def test_existing_store_without_resume_is_an_error(tmp_path):
    with open(run.response_path(MODEL, 1, str(tmp_path)), "w", encoding="utf-8") as f:
        f.write("{}\n")
    with pytest.raises(FileExistsError):
        go(tmp_path, load_tasks(POOL, 1))


def test_resume_refuses_another_seed_and_unbranched_records(tmp_path):
    ts = load_tasks(POOL, 1)
    go(tmp_path, ts)
    path = run.out_path(MODEL, "N0", 1, str(tmp_path))
    rec = read(tmp_path, MODEL, "N0", 1)[0]
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(rec, id="other", seed=9)) + "\n")
    with pytest.raises(ValueError, match="seed"):
        go(tmp_path, ts, resume=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps({k: v for k, v in rec.items() if k != "cached_calls"}) + "\n")
    with pytest.raises(ValueError, match="cached_calls"):
        go(tmp_path, ts, resume=True)


def test_duplicate_task_ids_and_unknown_arm_are_errors(tmp_path):
    t = load_tasks(POOL, 1)
    with pytest.raises(ValueError, match="duplicate"):
        go(tmp_path, t + t)
    with pytest.raises(ValueError, match="arm"):
        go(tmp_path, t, arms=("N0", "Z"))


# ---- records and order ------------------------------------------------------------------------------------------------------

def test_records_carry_branched_fields_and_arm_order_is_reproducible(tmp_path):
    ts = load_tasks(POOL, 6)
    go(tmp_path, ts, seeds=(1, 2))
    for s in (1, 2):
        for a in ARMS_D:
            for rec in read(tmp_path, MODEL, a, s):
                assert rec["seed"] == s and rec["arm"] == a
                assert rec["arm_order"][rec["arm_position"]] == a and sorted(rec["arm_order"]) == sorted(ARMS_D)
                expect = list(ARMS_D)
                random.Random(f"{s}:{rec['id']}").shuffle(expect)
                assert rec["arm_order"] == expect
                assert rec["cached_calls"] + rec["fresh_calls"] == rec["model_calls"]
                assert rec["attempts"] == 1 and rec["elapsed_s"] >= 0 and rec["finished_at"]
    assert len({tuple(r["arm_order"]) for r in read(tmp_path, MODEL, "N0", 1)}) > 1  # not always the same order


def test_tasks_run_one_at_a_time_arms_of_a_task_back_to_back(tmp_path):
    ts, calls = load_tasks(POOL, 3), []
    go(tmp_path, ts, seeds=(1, 2), run_fn=spy(calls))
    assert len(calls) == 24
    for i in range(0, 24, 4):  # each block of four runs is one (task, seed) with all four arms
        block = calls[i:i + 4]
        assert len({(c[1], c[3]) for c in block}) == 1 and sorted(c[2] for c in block) == sorted(ARMS_D)
    assert [calls[i][1] for i in range(0, 24, 4)] == [t["id"] for t in ts for _ in (1, 2)]


def test_arms_of_one_task_share_the_cache(tmp_path):
    """A stochastic model, a quiet task: every arm gets the same trajectory, because later arms hit the cache."""
    t = dict(tasks.load_set("base")[0], family="fam-x")
    go(tmp_path, [t], chat=QuietNoisy(), run_fn=run_task_d)
    recs = [read(tmp_path, MODEL, a, 1)[0] for a in ARMS_D]
    strip = [[{k: v for k, v in turn.items() if k != "stops"} for turn in r["turns"]] for r in recs]
    assert all(x == strip[0] for x in strip) and all(r["task_pass"] == recs[0]["task_pass"] for r in recs)
    by_pos = sorted(recs, key=lambda r: r["arm_position"])
    assert by_pos[0]["fresh_calls"] > 0 and all(r["fresh_calls"] == 0 and r["cached_calls"] > 0 for r in by_pos[1:])
    # with independent draws (no sharing) the stop text would differ between arms
    plain = [run_task_d(t, a, MODEL, 1, chat=QuietNoisy(i)) for i, a in enumerate(ARMS_D)]
    assert any(p["turns"] != plain[0]["turns"] for p in plain[1:])


def test_models_run_one_after_another_each_with_its_own_store(tmp_path):
    ts, calls = load_tasks(POOL, 2), []
    go(tmp_path, ts, models=("qwen2.5:7b", "qwen2.5:3b"), run_fn=spy(calls))
    assert [c[0] for c in calls] == ["qwen2.5:7b"] * 8 + ["qwen2.5:3b"] * 8
    for m in ("qwen2.5-7b", "qwen2.5-3b"):
        assert os.path.getsize(os.path.join(tmp_path, f"responses_{m}_s1.jsonl")) > 0


# ---- failures ---------------------------------------------------------------------------------------------------------------

def test_failed_model_call_is_retried_then_stops_without_writing(tmp_path):
    with pytest.raises(runlib.ModelUnavailable):
        go(tmp_path, load_tasks(POOL, 1), chat=failing_chat, retries=1)
    assert all_keys(tmp_path) == []


def test_retried_run_records_attempts(tmp_path):
    n = {"calls": 0}

    def flaky(model, messages, tools, seed):
        n["calls"] += 1
        if n["calls"] == 1:
            raise ConnectionError("blip")
        return det_chat(model, messages, tools, seed)

    go(tmp_path, load_tasks(POOL, 1), chat=flaky)
    assert [read(tmp_path, MODEL, a, 1)[0]["attempts"] for a in ARMS_D].count(2) == 1


# ---- pause ----------------------------------------------------------------------------------------------------------------

def test_pause_takes_effect_between_tasks_never_between_arms(tmp_path):
    ts, calls, waits = load_tasks(POOL, 3), [], []
    flag = str(tmp_path / "PAUSE")

    def fn(task, arm, model, seed, chat):
        if len(calls) == 1:  # the flag appears in the middle of task 1's arms
            open(flag, "w").close()
        calls.append((task["id"], arm))
        return run_task_d(task, arm, model, seed, chat=chat)

    def wait_paused(model):
        waits.append(len(all_keys(tmp_path)))
        os.remove(flag)  # the "resume"

    go(tmp_path, ts, run_fn=fn, flag=flag, wait_paused=wait_paused)
    assert waits == [4]  # all four arms of task 1 had finished; task 2 had not started
    assert len(all_keys(tmp_path)) == 12


def test_pause_flag_set_before_start_waits_before_the_first_task(tmp_path):
    flag, waits = str(tmp_path / "PAUSE"), []
    open(flag, "w").close()

    def wait_paused(model):
        waits.append(len(all_keys(tmp_path)))
        os.remove(flag)

    go(tmp_path, load_tasks(POOL, 1), flag=flag, wait_paused=wait_paused)
    assert waits == [0]


def test_arms_stay_even_to_within_one_task_whenever_it_pauses(tmp_path):
    ts, flag = load_tasks(POOL, 4), str(tmp_path / "PAUSE")
    seen = []
    n = {"i": 0}

    def fn(task, arm, model, seed, chat):
        n["i"] += 1
        if n["i"] % 5 == 0:
            open(flag, "w").close()
        return run_task_d(task, arm, model, seed, chat=chat)

    def wait_paused(model):
        seen.append({a: len(read(tmp_path, MODEL, a, 1)) for a in ARMS_D})
        os.remove(flag)

    go(tmp_path, ts, run_fn=fn, flag=flag, wait_paused=wait_paused)
    assert seen and all(max(c.values()) == min(c.values()) for c in seen)


def test_default_wait_paused_logs_and_waits_for_the_flag_to_go(tmp_path):
    runs = str(tmp_path)
    flag = run.flag_path(runs)
    open(flag, "w").close()
    unloaded, sleeps = [], []

    def sleep(s):
        sleeps.append(s)
        os.remove(flag)

    run.wait_paused_default(MODEL, runs, unload=unloaded.append, sleep=sleep)
    assert unloaded == [MODEL] and sleeps
    text = open(run.pause_log_path(runs), encoding="utf-8").read()
    assert "paused" in text and "resumed" in text


def test_default_wait_paused_survives_a_failing_unload(tmp_path):
    runs = str(tmp_path)
    open(run.flag_path(runs), "w").close()

    def boom(model):
        raise OSError("ollama down")

    run.wait_paused_default(MODEL, runs, unload=boom, sleep=lambda s: os.remove(run.flag_path(runs)))
    assert "unload failed" in open(run.pause_log_path(runs), encoding="utf-8").read()


# ---- commands: pause / resume / status ----------------------------------------------------------------------------------------

def args(**kw):
    ns = dict(pool=POOL, models=[MODEL], arms=list(ARMS_D), seeds=[1], limit=None, resume=False, wait=0,
              stdout_is_log=False)
    ns.update(kw)
    return type("A", (), ns)


def test_cmd_pause_creates_flag_and_resume_removes_it(tmp_path):
    runs = str(tmp_path)
    run.cmd_pause(args(), runs=runs, alive=lambda pid: False)
    assert os.path.exists(run.flag_path(runs))
    assert "pause requested" in open(run.pause_log_path(runs), encoding="utf-8").read()
    launched = []
    run.save_state(runs, dict(pid=1))
    run.cmd_resume(args(), runs=runs, launcher=lambda a, r: launched.append(1), alive=lambda pid: True)
    assert not os.path.exists(run.flag_path(runs)) and launched == []  # the live runner just continues
    assert "resume" in open(run.pause_log_path(runs), encoding="utf-8").read()


def test_cmd_resume_relaunches_with_resume_when_the_runner_is_gone(tmp_path):
    runs = str(tmp_path)
    run.save_state(runs, dict(pool=POOL, models=[MODEL], arms=list(ARMS_D), seeds=[1], limit=None, pid=0))
    open(run.flag_path(runs), "w").close()
    launched = []
    run.cmd_resume(args(pool=None, models=None, arms=None, seeds=None), runs=runs,
                   launcher=lambda a, r: launched.append(a), alive=lambda pid: False)
    (a,) = launched
    assert a.resume is True and a.models == [MODEL] and a.seeds == [1] and a.pool == POOL
    assert not os.path.exists(run.flag_path(runs))


def test_status_counts_done_over_total_and_paused(tmp_path, capsys):
    runs, ts = str(tmp_path), load_tasks(POOL, 3)
    calls = []
    with pytest.raises(KeyboardInterrupt):
        go(tmp_path, ts, run_fn=spy(calls, fail_after=6))
    run.cmd_status(args(limit=3), runs=runs, alive=lambda pid: False)
    out = capsys.readouterr().out
    assert "not paused" in out
    lines = {l.split()[1]: l for l in out.splitlines() if l.strip().startswith(MODEL)}
    done = {a: len(read(tmp_path, MODEL, a, 1)) for a in ARMS_D}
    assert sum(done.values()) == 6
    for a in ARMS_D:
        assert f"{done[a]}/3" in lines[a] and "s1" in lines[a]
    open(run.flag_path(runs), "w").close()
    run.cmd_status(args(limit=3), runs=runs, alive=lambda pid: False)
    assert "PAUSED" in capsys.readouterr().out


def test_status_with_nothing_run_yet_is_zero_over_total(tmp_path, capsys):
    run.cmd_status(args(limit=2), runs=str(tmp_path), alive=lambda pid: False)
    assert capsys.readouterr().out.count("0/2") == 4


def test_status_falls_back_to_saved_state(tmp_path, capsys):
    runs = str(tmp_path)
    run.save_state(runs, dict(pool=POOL, models=[MODEL], arms=["N0"], seeds=[1], limit=2, pid=0))
    run.cmd_status(args(pool=None, models=None, arms=None, seeds=None, limit=None), runs=runs, alive=lambda p: False)
    assert "0/2" in capsys.readouterr().out


def test_cmd_run_writes_state_and_checks_ollama(tmp_path, monkeypatch):
    runs, checked = str(tmp_path), []
    monkeypatch.setattr(run, "check_ollama", checked.append)
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert checked == [MODEL]
    st = run.load_state(runs)
    assert st["state"] == "done" and st["pid"] == os.getpid() and st["models"] == [MODEL]
    assert len(all_keys(tmp_path)) == 4


def test_cmd_run_refuses_existing_files_without_resume_but_continues_with_it(tmp_path, monkeypatch):
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    with pytest.raises(FileExistsError):
        run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    run.cmd_run(args(limit=2, resume=True), runs=runs, chat=det_chat)
    assert len(all_keys(tmp_path)) == 8


# ---- launch ---------------------------------------------------------------------------------------------------------------------

def test_launch_starts_run_detached_with_stdout_to_run_log(tmp_path, monkeypatch):
    seen = {}

    class P:
        pid = 4242

    def popen(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return P()

    monkeypatch.setattr(subprocess, "Popen", popen)
    run.cmd_launch(args(limit=5, resume=True), runs=str(tmp_path))
    cmd = seen["cmd"]
    assert os.path.basename(cmd[cmd.index("-u") + 1]) == "run.py" and cmd[cmd.index("-u") + 2] == "run"
    assert "--resume" in cmd and cmd[cmd.index("--pool") + 1] == POOL
    assert cmd[cmd.index("--models") + 1] == MODEL and cmd[cmd.index("--arms") + 1] == "N0,N2,D,H"
    assert cmd[cmd.index("--seeds") + 1] == "1" and cmd[cmd.index("--limit") + 1] == "5"
    if os.name == "nt":
        assert seen["kw"]["creationflags"] & 0x00000200 and seen["kw"]["creationflags"] & 0x00000008
    assert seen["kw"]["stdout"].name == os.path.join(str(tmp_path), "run.log")
    assert run.load_state(str(tmp_path))["pid"] == 4242


# ---- argument parsing -----------------------------------------------------------------------------------------------------------

def test_parser_takes_comma_separated_lists():
    a = run.build_parser().parse_args(["run", "--pool", "p.jsonl", "--models", "a:1,b:2", "--arms", "N0,H",
                                       "--seeds", "1,2", "--limit", "9"])
    assert (a.models, a.arms, a.seeds, a.limit, a.pool, a.resume) == (["a:1", "b:2"], ["N0", "H"], [1, 2], 9,
                                                                     "p.jsonl", False)
    with pytest.raises(SystemExit):
        run.build_parser().parse_args(["run", "--pool", "p", "--models", "a", "--arms", "N0,ZZ", "--seeds", "1"])
    for cmd in ("pause", "status", "resume"):
        run.build_parser().parse_args([cmd])


def test_sources_row_for_the_supervisor():
    import re
    import vendor_backstop
    row = {r["file"]: r for r in vendor_backstop.read_sources(ROOT)}["study/run.py"]
    assert row["status"] == "derived" and row["source"] == "stage2/run.py"
    assert re.fullmatch(r"[0-9a-f]{64}", row["source_sha256"]) and "study/run.py" not in vendor_backstop.check(ROOT)
    assert "- `study/run.py`: " in open(os.path.join(ROOT, "SOURCES.md"), encoding="utf-8").read()


# ---- fix round ------------------------------------------------------------------------------------------------------------

def test_a_launched_runner_that_has_not_started_yet_blocks_a_second_launch_and_run(tmp_path, monkeypatch):
    runs = str(tmp_path)
    run.save_state(runs, dict(state="launched", pid=777))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("a second runner was started"))
    with pytest.raises(RuntimeError, match="already running"):
        run.cmd_launch(args(), runs=runs, alive=lambda pid: pid == 777)
    monkeypatch.setattr(run, "pid_alive", lambda pid: pid == 777)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    with pytest.raises(RuntimeError, match="already running"):
        run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert all_keys(tmp_path) == []
    # a stale "launched" whose process is gone does not block
    monkeypatch.setattr(run, "pid_alive", lambda pid: False)
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert len(all_keys(tmp_path)) == 4


def test_the_launched_child_is_not_blocked_by_its_own_launched_state(tmp_path, monkeypatch):
    runs = str(tmp_path)
    run.save_state(runs, dict(state="launched", pid=os.getpid()))
    monkeypatch.setattr(run, "pid_alive", lambda pid: True)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1, stdout_is_log=True), runs=runs, chat=det_chat)
    assert run.load_state(runs)["state"] == "done"


def test_launch_does_not_overwrite_a_state_the_child_already_wrote(tmp_path, monkeypatch):
    runs = str(tmp_path)

    class P:
        pid = 4242

    def popen(cmd, **kw):  # the child was quick: it has written "running" before Popen returned
        run.save_state(runs, dict(state="running", pid=4242))
        return P()

    monkeypatch.setattr(subprocess, "Popen", popen)
    run.cmd_launch(args(), runs=runs)
    assert run.load_state(runs)["state"] == "running"


def lines_in(path):
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


def test_foreground_run_writes_its_progress_lines_to_run_log_once(tmp_path, monkeypatch, capsys):
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=2), runs=runs, chat=det_chat)
    log = lines_in(run.run_log_path(runs))
    progress = [x for x in log if " s1] " in x]
    assert len(progress) == 8 and len(set(progress)) == 8  # one line per run, none twice
    assert any("run complete" in x for x in log)
    out = capsys.readouterr().out
    assert sum(" s1] " in x for x in out.splitlines()) == 8  # still on the terminal
    run.cmd_run(args(limit=3, resume=True), runs=runs, chat=det_chat)  # a second session appends
    log2 = lines_in(run.run_log_path(runs))
    assert log2[:len(log)] == log and len([x for x in log2 if " s1] " in x]) == 12


def test_launched_child_leaves_run_log_to_its_redirected_stdout(tmp_path, monkeypatch, capsys):
    """Under `launch` the child's stdout already is run.log, so the child must not also write it itself."""
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1, stdout_is_log=True), runs=runs, chat=det_chat)
    assert not os.path.exists(run.run_log_path(runs))
    assert sum(" s1] " in x for x in capsys.readouterr().out.splitlines()) == 4


def test_launch_tells_the_child_that_stdout_is_the_log(tmp_path, monkeypatch):
    seen = {}

    class P:
        pid = 1

    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: seen.update(cmd=cmd) or P())
    run.cmd_launch(args(), runs=str(tmp_path))
    assert "--stdout-is-log" in seen["cmd"]
    assert run.build_parser().parse_args(["run", "--pool", "p", "--models", "a", "--seeds", "1",
                                          "--stdout-is-log"]).stdout_is_log is True


def test_pause_notes_of_the_running_runner_reach_run_log_but_the_log_flag_does_not_leak(tmp_path, monkeypatch):
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    n = len(lines_in(run.run_log_path(runs)))
    run.cmd_pause(args(), runs=runs, alive=lambda pid: False)  # another process: must not touch run.log
    assert len(lines_in(run.run_log_path(runs))) == n


def test_status_does_not_count_a_truncated_last_line(tmp_path, capsys):
    runs, ts = str(tmp_path), load_tasks(POOL, 3)
    go(tmp_path, ts)
    path = run.out_path(MODEL, "N0", 1, runs)
    with open(path, "rb") as f:
        good = f.read().splitlines(keepends=True)
    assert len(good) == 3
    nl = bytes([10])

    def n0_line():
        run.cmd_status(args(limit=3), runs=runs, alive=lambda pid: False)
        return [x for x in capsys.readouterr().out.splitlines() if x.split()[:2] == [MODEL, "N0"]][0]

    for tail in (b'{"id": "x", "arm": "N0", "tur',   # unparsable
                 good[2].rstrip(nl)):                # parses, but has no trailing newline
        with open(path, "wb") as f:
            f.write(good[0] + good[1] + tail)
        assert "2/3" in n0_line()
    with open(path, "wb") as f:  # a complete file counts all of it
        f.write(b"".join(good))
    assert "3/3" in n0_line()


def test_cmd_run_clears_a_stale_error(tmp_path, monkeypatch):
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.save_state(runs, dict(state="stopped", error="ModelUnavailable: x", pid=0))
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    st = run.load_state(runs)
    assert st["state"] == "done" and "error" not in st
    # a run that fails records its error, and the next run clears it again
    with pytest.raises(FileExistsError):
        run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert "FileExistsError" in run.load_state(runs)["error"]
    run.cmd_run(args(limit=2, resume=True), runs=runs, chat=det_chat)
    assert "error" not in run.load_state(runs)


# ---- hash gate (study/hashes.py --check before any run) ---------------------------------------------------------------

def test_guard_refuses_without_prereg(tmp_path):
    with pytest.raises(SystemExit) as e:
        REAL_GUARD(check=lambda: True, prereg=str(tmp_path / "PREREG.md"))
    assert "not registered" in str(e.value)


def test_guard_refuses_when_hashes_differ(tmp_path):
    p = tmp_path / "PREREG.md"
    p.write_text("registered", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        REAL_GUARD(check=lambda: False, prereg=str(p))
    assert "differ" in str(e.value)


def test_guard_passes_when_hashes_match(tmp_path):
    p = tmp_path / "PREREG.md"
    p.write_text("registered", encoding="utf-8")
    assert REAL_GUARD(check=lambda: True, prereg=str(p)) == "registered"
    assert REAL_GUARD(check=lambda: "deviation 1", prereg=str(p)) == "deviation 1"


def test_guard_uses_hashes_match_table_by_default(tmp_path, monkeypatch):
    from study import hashes
    p = tmp_path / "PREREG.md"
    p.write_text("registered", encoding="utf-8")
    monkeypatch.setattr(run, "PREREG", str(p))
    monkeypatch.setattr(hashes, "match_table", lambda: None)
    with pytest.raises(SystemExit):
        REAL_GUARD()
    monkeypatch.setattr(hashes, "match_table", lambda: "registered")
    assert REAL_GUARD() == "registered"
    monkeypatch.setattr(hashes, "match_table", lambda: "deviation 1")
    assert REAL_GUARD() == "deviation 1"


def test_guard_default_prereg_is_study_prereg():
    assert run.PREREG == os.path.join(ROOT, "study", "PREREG.md")


def _refuse():
    raise SystemExit("frozen files differ from PREREG; confirmatory run refused")


def test_cmd_run_refuses_on_mismatch_before_ollama_or_any_file(tmp_path, monkeypatch):
    runs, checked = str(tmp_path / "runs"), []
    monkeypatch.setattr(run, "guard_confirmatory", _refuse)
    monkeypatch.setattr(run, "check_ollama", checked.append)
    with pytest.raises(SystemExit):
        run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert checked == [] and not os.path.exists(runs)


def test_cmd_launch_refuses_on_mismatch_before_spawning(tmp_path, monkeypatch):
    spawned = []
    monkeypatch.setattr(run, "guard_confirmatory", _refuse)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: spawned.append(a))
    with pytest.raises(SystemExit):
        run.cmd_launch(args(), runs=str(tmp_path / "runs"))
    assert spawned == [] and not os.path.exists(tmp_path / "runs")


def test_cmd_run_calls_the_guard(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(run, "guard_confirmatory", lambda: calls.append(1))
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1), runs=str(tmp_path), chat=det_chat)
    assert calls == [1]


# ---- fix round 2 ------------------------------------------------------------------------------------------------------------

def test_child_spawned_by_launch_is_not_blocked_by_a_trampoline_pid(tmp_path, monkeypatch):
    """A venv's python.exe is a trampoline: the pid Popen returns (recorded as state "launched") is alive but is not the
    child's own os.getpid(). A launcher-spawned child (--stdout-is-log) must run anyway; a foreground run still refuses."""
    runs = str(tmp_path)
    run.save_state(runs, dict(state="launched", pid=os.getpid() + 100000))
    monkeypatch.setattr(run, "pid_alive", lambda pid: pid == os.getpid() + 100000)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    with pytest.raises(RuntimeError, match="already running"):
        run.cmd_run(args(limit=1), runs=runs, chat=det_chat)  # foreground: still sees "launched"
    run.cmd_run(args(limit=1, stdout_is_log=True), runs=runs, chat=det_chat)
    st = run.load_state(runs)
    assert st["state"] == "done" and len(all_keys(tmp_path)) == 4


def test_launch_never_overwrites_what_the_child_wrote_even_with_a_different_pid(tmp_path, monkeypatch):
    runs = str(tmp_path)

    class P:
        pid = 4242  # the trampoline

    def popen(cmd, **kw):  # the real child (pid 9999) records itself before the parent's Popen call returns
        run.save_state(runs, dict(state="running", pid=9999))
        return P()

    monkeypatch.setattr(subprocess, "Popen", popen)
    run.cmd_launch(args(), runs=runs)
    st = run.load_state(runs)
    assert st["state"] == "running" and st["pid"] == 9999


def test_launch_records_launched_with_a_token_and_blocks_a_second_launch(tmp_path, monkeypatch):
    runs = str(tmp_path)

    class P:
        pid = 4242

    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: P())
    run.cmd_launch(args(), runs=runs)
    st = run.load_state(runs)
    assert st["state"] == "launched" and st["pid"] == 4242 and st["launch_token"]
    with pytest.raises(RuntimeError, match="already running"):
        run.cmd_launch(args(), runs=runs, alive=lambda pid: pid == 4242)
    tokens = {st["launch_token"]}
    run.cmd_launch(args(), runs=runs, alive=lambda pid: False)  # the first one is gone: a new launch is allowed
    assert run.load_state(runs)["launch_token"] not in tokens


def test_a_failed_spawn_does_not_leave_launched_behind(tmp_path, monkeypatch):
    runs = str(tmp_path)

    def popen(cmd, **kw):
        raise OSError("cannot spawn")

    monkeypatch.setattr(subprocess, "Popen", popen)
    with pytest.raises(OSError):
        run.cmd_launch(args(), runs=runs)
    assert run.load_state(runs)["state"] != "launched"


# ---- provenance --------------------------------------------------------------------------------------------------------------

def fake_fetch(version="0.12.3", digests=None):
    digests = digests if digests is not None else {"qwen2.5:7b": "abc123", "qwen2.5:3b": "def456"}
    seen = []

    def fetch(path):
        seen.append(path)
        if path == "/api/version":
            return {"version": version}
        if path == "/api/tags":
            return {"models": [{"name": n, "digest": d} for n, d in digests.items()]}
        raise AssertionError(path)

    fetch.seen = seen
    return fetch


def test_ollama_provenance_reads_version_and_each_models_digest():
    f = fake_fetch()
    got = REAL_PROVENANCE(["qwen2.5:7b", "qwen2.5:3b"], fetch=f)
    assert got == {"ollama_version": "0.12.3", "models": {"qwen2.5:7b": "abc123", "qwen2.5:3b": "def456"}}
    assert sorted(f.seen) == ["/api/tags", "/api/version"]


def test_ollama_provenance_matches_the_latest_tag_and_errors_on_a_missing_model():
    got = REAL_PROVENANCE(["llama3"], fetch=fake_fetch(digests={"llama3:latest": "zzz"}))
    assert got["models"] == {"llama3": "zzz"}
    with pytest.raises(RuntimeError, match="not pulled"):
        REAL_PROVENANCE(["nope"], fetch=fake_fetch())


def test_cmd_run_records_provenance_in_status_and_run_log(tmp_path, monkeypatch):
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    monkeypatch.setattr(run, "ollama_provenance", lambda models, fetch=None: REAL_PROVENANCE(models, fetch=fake_fetch()))
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    st = run.load_state(runs)
    assert st["ollama"] == {"ollama_version": "0.12.3", "models": {MODEL: "abc123"}}
    log = chr(10).join(lines_in(run.run_log_path(runs)))
    assert "ollama 0.12.3" in log and f"{MODEL}=abc123" in log


def test_cmd_run_takes_an_injected_provenance_function(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1), runs=str(tmp_path), chat=det_chat,
                provenance=lambda models: {"ollama_version": "9.9", "models": {m: "x" for m in models}})
    assert run.load_state(str(tmp_path))["ollama"]["ollama_version"] == "9.9"


def test_a_resume_warns_when_the_server_or_digest_changed(tmp_path, monkeypatch, capsys):
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    prov = lambda v, d: (lambda models: {"ollama_version": v, "models": {m: d for m in models}})  # noqa: E731
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat, provenance=prov("1.0", "aaa"))
    capsys.readouterr()
    run.cmd_run(args(limit=2, resume=True), runs=runs, chat=det_chat, provenance=prov("1.0", "aaa"))
    assert "CHANGED" not in capsys.readouterr().out
    run.cmd_run(args(limit=3, resume=True), runs=runs, chat=det_chat, provenance=prov("1.1", "bbb"))
    out = capsys.readouterr().out
    assert "CHANGED" in out and "1.0" in out and "1.1" in out and "aaa" in out and "bbb" in out
    assert "CHANGED" in chr(10).join(lines_in(run.run_log_path(runs)))




# ---- the runner lock (fix round 4: an OS lock held for the runner's life) -----------------------------------------------------
# RUNNER.lock is never deleted to reclaim it: the OS lock on it (msvcrt byte 0 / flock) is the only liveness signal, and
# the OS drops it when the holder dies. Its content (pid, start time) is for display only.

import contextlib
import sys
import time


@contextlib.contextmanager
def held(runs, pid=555, started="2026-02-03T04:05:06+00:00"):
    """This process holds the lock (as a runner would) and its displayed content names `pid`."""
    fd = run.acquire_lock(runs)
    try:
        run._write_lock_info(fd, pid=pid, started=started)
        yield fd
    finally:
        run.release_lock(fd)


HOLDER = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
from study import run
fd = run.acquire_lock(sys.argv[2])
print(os.getpid(), flush=True)
sys.stdin.readline()  # hold the lock until told (a line) or killed
run.release_lock(fd)
print("released", flush=True)
"""


@pytest.fixture
def holder(tmp_path):
    """A real second process that takes the lock in tmp_path and holds it; yields (Popen, its os.getpid())."""
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-c", HOLDER, ROOT, str(tmp_path)], cwd=ROOT,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = p.stdout.readline()
        assert line.strip().isdigit(), p.stderr.read()
        yield p, int(line)
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=30)


def acquire_eventually(runs, seconds=10):
    """Windows releases a dead process's locks soon but not necessarily instantly; poll (still non-blocking)."""
    t_end = time.time() + seconds
    while True:
        try:
            return run.acquire_lock(runs)
        except RuntimeError:
            if time.time() > t_end:
                raise
            time.sleep(0.1)


def test_another_process_holding_the_lock_blocks_acquire_status_launch_and_run(tmp_path, holder, monkeypatch, capsys):
    runs, (p, pid) = str(tmp_path), holder
    with pytest.raises(RuntimeError, match=rf"already running \(pid {pid}"):
        run.acquire_lock(runs)
    assert run.lock_state(runs) == ("held", run.read_lock(runs)) and run.read_lock(runs)["pid"] == pid
    run.cmd_status(args(limit=1), runs=runs, alive=lambda x: False)  # liveness is not taken from the pid
    assert f"lock: held by pid {pid}" in capsys.readouterr().out
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("spawned"))
    with pytest.raises(RuntimeError, match=rf"already running.*{pid}"):
        run.cmd_launch(args(), runs=runs, alive=lambda x: False)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    with pytest.raises(RuntimeError, match=rf"already running.*{pid}"):
        run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert all_keys(tmp_path) == [] and p.poll() is None
    p.stdin.write("\n")
    p.stdin.flush()
    assert p.stdout.readline().strip() == "released" and p.wait(timeout=30) == 0
    run.release_lock(acquire_eventually(runs))  # released on the holder's normal exit path


def test_the_lock_of_a_killed_holder_is_free_without_any_removal(tmp_path, holder, monkeypatch):
    runs, (p, pid) = str(tmp_path), holder
    removed = []
    monkeypatch.setattr(os, "remove", lambda *a, **k: removed.append(a))
    monkeypatch.setattr(os, "unlink", lambda *a, **k: removed.append(a))
    p.kill()
    p.wait(timeout=30)
    fd = acquire_eventually(runs)
    try:
        assert run.read_lock(runs)["pid"] == os.getpid() and run.lock_state(runs)[0] == "held"
    finally:
        run.release_lock(fd)
    assert removed == [] and os.path.exists(run.lock_path(runs))  # the file is kept, never deleted to reclaim it
    assert run.lock_state(runs)[0] == "free"


def test_a_second_process_can_not_take_the_lock_this_process_holds(tmp_path):
    runs = str(tmp_path)
    with held(runs, pid=os.getpid()):
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", HOLDER, ROOT, runs], cwd=ROOT, input="\n",
                           capture_output=True, text=True, timeout=60)
        assert r.returncode != 0 and "already running" in r.stderr and str(os.getpid()) in r.stderr
        assert run.lock_state(runs)[0] == "held"


def test_lock_path_and_content_while_running(tmp_path, monkeypatch):
    runs, seen = str(tmp_path), {}
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    assert run.lock_path(runs) == os.path.join(runs, "RUNNER.lock")

    def chat(model, messages, tools, seed):
        if not seen:
            seen.update(run.read_lock(runs), state=run.lock_state(runs)[0])
        return det_chat(model, messages, tools, seed)

    run.cmd_run(args(limit=1), runs=runs, chat=chat)
    assert seen["pid"] == os.getpid() and seen["started"] and seen["state"] == "held"
    assert run.lock_state(runs)[0] == "free"


def test_a_second_cmd_run_while_the_first_holds_the_lock_refuses(tmp_path, monkeypatch):
    runs, outcome = str(tmp_path), {}
    monkeypatch.setattr(run, "check_ollama", lambda m: None)

    def chat(model, messages, tools, seed):
        if "second" not in outcome:  # the first run is mid-flight; a second starts now
            try:
                run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
                outcome["second"] = "ran"
            except RuntimeError as e:
                outcome["second"] = str(e)
            outcome["after"] = run.lock_state(runs)[0]
        return det_chat(model, messages, tools, seed)

    run.cmd_run(args(limit=1), runs=runs, chat=chat)
    assert "already running" in outcome["second"] and str(os.getpid()) in outcome["second"]
    assert outcome["after"] == "held"  # the refusal did not release or disturb the first runner's lock
    assert len(all_keys(tmp_path)) == 4


def test_the_old_stale_remover_race_can_not_put_two_runners_through(tmp_path, monkeypatch):
    """Round-3 race: two starters both read a lock naming a dead pid; A reclaims it, B then deleted A's live lock and
    took its own. Now a lock file whose content names a dead pid is just reused (never removed), and while A holds the
    OS lock, B refuses whatever the content says or whatever pid_alive answers."""
    runs = str(tmp_path)
    os.makedirs(runs, exist_ok=True)
    with open(run.lock_path(runs), "w", encoding="utf-8") as f:
        f.write("\n" + json.dumps({"pid": 424242, "started": "2026-01-01T00:00:00+00:00"}))
    monkeypatch.setattr(run, "pid_alive", lambda pid: False)
    a = run.acquire_lock(runs)  # A
    try:
        assert run.read_lock(runs)["pid"] == os.getpid()
        with pytest.raises(RuntimeError, match="already running"):
            run.acquire_lock(runs)  # B, while A is alive
        run._write_lock_info(a, pid=424242)  # even if the displayed pid is dead, B still refuses
        with pytest.raises(RuntimeError, match="already running"):
            run.acquire_lock(runs)
        assert run.lock_state(runs)[0] == "held"
    finally:
        run.release_lock(a)


def test_refusal_comes_before_load_tasks_check_ollama_or_any_write(tmp_path, monkeypatch):
    runs, checked = str(tmp_path), []
    monkeypatch.setattr(run, "check_ollama", checked.append)
    with held(runs, pid=555):
        before = sorted(os.listdir(runs))
        with pytest.raises(RuntimeError, match=r"already running.*555"):
            run.cmd_run(args(pool=str(tmp_path / "no_such_pool.jsonl")), runs=runs, chat=det_chat)
        assert checked == [] and sorted(os.listdir(runs)) == before
        assert run.read_lock(runs)["pid"] == 555 and run.lock_state(runs)[0] == "held"  # the holder's lock untouched


def test_a_left_over_lock_file_does_not_block_and_is_not_removed(tmp_path, monkeypatch, capsys):
    runs = str(tmp_path)
    os.makedirs(runs, exist_ok=True)
    with open(run.lock_path(runs), "w", encoding="utf-8") as f:
        f.write("\n" + json.dumps({"pid": os.getpid(), "started": "x"}))  # even a live pid in the content
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert len(all_keys(tmp_path)) == 4 and os.path.exists(run.lock_path(runs))
    assert not any("stale" in x for x in lines_in(run.run_log_path(runs)))


def test_partial_or_unreadable_lock_content_wedges_nothing(tmp_path, monkeypatch, capsys):
    runs = str(tmp_path)
    for raw in ("", "\n", "\n{\"pid\": 12", "garbage", "\n[1, 2]", "\n{\"started\": \"t\"}"):
        with open(run.lock_path(runs), "w") as f:
            f.write(raw)
        assert run.lock_state(runs)[0] == "free"
        run.cmd_status(args(limit=1), runs=runs, alive=lambda x: False)
        assert "lock: free" in capsys.readouterr().out
        fd = run.acquire_lock(runs)
        try:
            os.ftruncate(fd, 1 + len(raw) // 2)  # as if the holder's write of its content stopped half way
            assert run.lock_state(runs)[0] == "held"
            run.cmd_status(args(limit=1), runs=runs, alive=lambda x: False)
            assert "lock: held by pid ?" in capsys.readouterr().out
            with pytest.raises(RuntimeError, match="already running"):
                run.acquire_lock(runs)
        finally:
            run.release_lock(fd)


def test_a_failed_content_write_releases_the_lock(tmp_path, monkeypatch):
    runs = str(tmp_path)

    def fail(fd, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(run, "_write_lock_info", fail)
    with pytest.raises(OSError, match="disk full"):
        run.acquire_lock(runs)
    assert run.lock_state(runs)[0] == "free"
    monkeypatch.undo()
    run.release_lock(run.acquire_lock(runs))


def test_lock_readers_treat_os_errors_as_unknown(tmp_path, monkeypatch, capsys):
    runs = str(tmp_path)
    os.makedirs(run.lock_path(runs))  # a directory where the lock file should be: open fails (PermissionError on nt)
    assert run.read_lock(runs) == {}
    assert run.lock_state(runs)[0] == "unknown"
    run.cmd_status(args(limit=1), runs=runs, alive=lambda x: False)
    assert "lock: unknown" in capsys.readouterr().out
    real_open = os.open

    def denied(path, *a, **k):
        if os.path.basename(path) == "RUNNER.lock":
            raise PermissionError(13, "denied", path)
        return real_open(path, *a, **k)

    os.rmdir(run.lock_path(runs))
    open(run.lock_path(runs), "w").close()
    monkeypatch.setattr(os, "open", denied)
    assert run.lock_state(runs)[0] == "unknown"
    run.cmd_status(args(limit=1), runs=runs, alive=lambda x: False)
    assert "lock: unknown" in capsys.readouterr().out

    class P:
        pid = 1

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: P())
    run.cmd_launch(args(), runs=runs, alive=lambda x: False)  # unknown does not crash launch; the child decides


def test_lock_released_on_normal_exit_and_on_exceptions(tmp_path, monkeypatch):
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)

    def free():
        return run.lock_state(runs)[0] == "free" and os.path.exists(run.lock_path(runs))

    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert free()
    with pytest.raises(FileExistsError):  # run files exist, no --resume
        run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert free()

    def boom(model, messages, tools, seed):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run.cmd_run(args(limit=2, resume=True), runs=runs, chat=boom)
    assert free()
    monkeypatch.setattr(run, "check_ollama", lambda m: 1 / 0)  # even a failure before the run itself
    with pytest.raises(ZeroDivisionError):
        run.cmd_run(args(limit=2, resume=True), runs=runs, chat=det_chat)
    assert free()
    with pytest.raises(FileNotFoundError):
        run.cmd_run(args(pool=str(tmp_path / "nope.jsonl")), runs=runs, chat=det_chat)
    assert free()


def test_release_frees_only_our_handle_and_tolerates_a_second_call(tmp_path):
    runs = str(tmp_path)
    fd = run.acquire_lock(runs)
    run.release_lock(fd)
    run.release_lock(fd)  # already closed: no error
    assert run.lock_state(runs)[0] == "free"


def test_cmd_launch_refuses_up_front_when_the_lock_is_held(tmp_path, monkeypatch):
    runs = str(tmp_path)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("spawned"))
    with held(runs, pid=555):
        with pytest.raises(RuntimeError, match=r"already running.*555"):
            run.cmd_launch(args(), runs=runs, alive=lambda pid: False)

    class P:
        pid = 1

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: P())
    run.cmd_launch(args(), runs=runs, alive=lambda pid: pid == 555)  # free lock naming a live pid: not a runner


def test_the_pre_spawn_record_names_the_launcher_not_none(tmp_path, monkeypatch):
    runs, seen = str(tmp_path), {}

    class P:
        pid = 4242

    def popen(cmd, **kw):
        seen.update(run.load_state(runs))
        seen["lock"] = run.lock_state(runs)[0]
        return P()

    monkeypatch.setattr(subprocess, "Popen", popen)
    run.cmd_launch(args(), runs=runs)
    assert seen["state"] == "launched" and seen["pid"] == os.getpid()
    assert seen["lock"] == "free"  # the launcher never takes the lock; the child does
    assert run.load_state(runs)["pid"] == 4242  # replaced by Popen's pid once spawned


def test_reentrant_launch_or_run_during_spawn_is_refused(tmp_path, monkeypatch):
    runs, outcome = str(tmp_path), {}
    monkeypatch.setattr(run, "check_ollama", lambda m: None)

    class P:
        pid = 4242

    def popen(cmd, **kw):  # while the first launch is between its record and its spawn
        for name, fn in (("launch", lambda: run.cmd_launch(args(), runs=runs)),
                         ("run", lambda: run.cmd_run(args(limit=1), runs=runs, chat=det_chat))):
            try:
                fn()
                outcome[name] = "started"
            except RuntimeError as e:
                outcome[name] = str(e)
        return P()

    monkeypatch.setattr(subprocess, "Popen", popen)
    run.cmd_launch(args(), runs=runs)
    assert "already running" in outcome["launch"] and "already running" in outcome["run"]
    assert all_keys(tmp_path) == [] and not os.path.exists(run.lock_path(runs))


def test_status_shows_the_holder_from_the_file_and_held_or_free_from_the_os(tmp_path, capsys):
    runs = str(tmp_path)
    run.cmd_status(args(limit=1), runs=runs, alive=lambda pid: False)
    assert "lock: free" in capsys.readouterr().out
    with held(runs, pid=555):
        run.cmd_status(args(limit=1), runs=runs, alive=lambda pid: False)  # pid_alive says dead: irrelevant
        out = capsys.readouterr().out
        assert "lock: held by pid 555" in out and "2026-02-03T04:05:06" in out
    run.cmd_status(args(limit=1), runs=runs, alive=lambda pid: True)  # pid_alive says alive: irrelevant
    out = capsys.readouterr().out
    assert "lock: free" in out and "held by" not in out and "555" in out  # last holder shown for information
    fd = run.acquire_lock(runs)
    try:
        os.ftruncate(fd, 0)  # content without 'pid' or 'started': .get, no KeyError
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, b"\n{}")
        run.cmd_status(args(limit=1), runs=runs, alive=lambda pid: False)
        assert "lock: held by pid ? since ?" in capsys.readouterr().out
    finally:
        run.release_lock(fd)


def test_resume_does_not_relaunch_while_the_lock_is_held(tmp_path):
    runs, launched = str(tmp_path), []
    run.save_state(runs, dict(pool=POOL, models=[MODEL], arms=list(ARMS_D), seeds=[1], limit=None, pid=0))
    with held(runs, pid=555):
        run.cmd_resume(args(), runs=runs, launcher=lambda a, r: launched.append(1), alive=lambda pid: False)
    assert launched == []
    run.cmd_resume(args(), runs=runs, launcher=lambda a, r: launched.append(1), alive=lambda pid: pid == 555)
    assert launched == [1]  # free lock (content naming a live pid does not count) and a dead status pid: relaunch


def test_launcher_spawned_child_refuses_when_the_lock_is_held(tmp_path, monkeypatch):
    runs = str(tmp_path)
    monkeypatch.setattr(run, "pid_alive", lambda pid: pid == 555)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.save_state(runs, dict(state="launched", pid=555))
    with held(runs, pid=555):
        with pytest.raises(RuntimeError, match="already running"):
            run.cmd_run(args(limit=1, stdout_is_log=True), runs=runs, chat=det_chat)
    assert all_keys(tmp_path) == []


# ---- fix round (PREREG review): Python version provenance, guard before resume writes ---------------------------------

def test_cmd_run_records_the_python_version_in_status_and_run_log(tmp_path, monkeypatch):
    import sys as _sys
    runs = str(tmp_path)
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert run.load_state(runs)["python"] == _sys.version
    log = chr(10).join(lines_in(run.run_log_path(runs)))
    assert "python " + _sys.version.split()[0] in log


def test_cmd_resume_refuses_on_mismatch_before_touching_the_flag_or_logs(tmp_path, monkeypatch):
    runs = str(tmp_path)
    open(run.flag_path(runs), "w").close()
    monkeypatch.setattr(run, "guard_confirmatory", _refuse)
    launched = []
    with pytest.raises(SystemExit):
        run.cmd_resume(args(pool=None, models=None, arms=None, seeds=None), runs=runs,
                       launcher=lambda a, r: launched.append(a), alive=lambda pid: False)
    assert os.path.exists(run.flag_path(runs))
    assert not os.path.exists(run.pause_log_path(runs)) and launched == []


def test_cmd_run_and_launch_record_code_table_in_status_and_run_log(tmp_path, monkeypatch):
    runs = str(tmp_path / "run_dev")
    monkeypatch.setattr(run, "guard_confirmatory", lambda: "deviation 1")
    monkeypatch.setattr(run, "check_ollama", lambda m: None)
    run.cmd_run(args(limit=1), runs=runs, chat=det_chat)
    assert run.load_state(runs)["code_table"] == "deviation 1"
    log = "\n".join(lines_in(run.run_log_path(runs)))
    assert "code_table=deviation 1" in log

    runs_l = str(tmp_path / "launch_dev")

    class P:
        pid = 1234

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: P())
    run.cmd_launch(args(limit=1), runs=runs_l)
    assert run.load_state(runs_l)["code_table"] == "deviation 1"
