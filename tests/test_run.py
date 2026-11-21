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
    ns = dict(pool=POOL, models=[MODEL], arms=list(ARMS_D), seeds=[1], limit=None, resume=False, wait=0)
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
