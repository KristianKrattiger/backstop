"""study/smoke.py: interleaving, resume, timing (exploratory; fake chat, nothing here reaches the network)."""
import json
import os

import pytest

from diag.loop import run_task_d
from study import smoke
from study.smoke import ARMS, load_tasks, run_smoke

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POOL = os.path.join(ROOT, "pools", "generator_dev.jsonl")


def fake_chat(model, messages, tools, seed):
    return {"message": {"content": "done"}, "prompt_eval_count": 5}


def failing_chat(model, messages, tools, seed):
    raise ConnectionError("connection refused")


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 2.5
        return self.t


def read(out, arm, model="qwen2.5:7b"):
    path = os.path.join(out, f"{model.replace(':', '-')}_{arm}.jsonl")
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def all_keys(out):
    return [(r["id"], r["arm"]) for a in ARMS for r in read(out, a)]


def spy_runner(calls, fail_after=None):
    def run(task, arm, model, seed, chat):
        if fail_after is not None and len(calls) >= fail_after:
            raise KeyboardInterrupt
        calls.append((task["id"], arm))
        return run_task_d(task, arm, model, seed, chat=chat)
    return run


def test_load_tasks_first_n_in_file_order():
    ts = load_tasks(POOL, 3)
    with open(POOL, encoding="utf-8") as f:
        first = [json.loads(next(f))["id"] for _ in range(3)]
    assert [t["id"] for t in ts] == first


def test_interleaves_arms_per_task(tmp_path):
    ts, calls = load_tasks(POOL, 2), []
    run_smoke(ts, ARMS, "qwen2.5:7b", 1, str(tmp_path), chat=fake_chat, run_fn=spy_runner(calls), log=lambda m: None)
    assert calls == [(t["id"], a) for t in ts for a in ("N0", "N2", "D", "H")]
    assert all(len(read(str(tmp_path), a)) == 2 for a in ARMS)


def test_elapsed_s_recorded_and_log_written(tmp_path):
    ts = load_tasks(POOL, 1)
    run_smoke(ts, ARMS, "qwen2.5:7b", 1, str(tmp_path), chat=fake_chat, clock=Clock(), log=lambda m: None)
    for a in ARMS:
        (rec,) = read(str(tmp_path), a)
        assert rec["elapsed_s"] == 2.5 and rec["seed"] == 1 and rec["arm"] == a and "turns" in rec
    lines = [x for x in open(os.path.join(tmp_path, "smoke.log"), encoding="utf-8").read().splitlines()
             if " s1] " in x]  # progress lines (the log also has start and done lines)
    assert len(lines) == 4 and "N0" in lines[0] and "1/4" in lines[0] and "4/4" in lines[3]


def test_resume_neither_duplicates_nor_skips(tmp_path):
    out, ts, calls = str(tmp_path), load_tasks(POOL, 3), []
    with pytest.raises(KeyboardInterrupt):  # crash after 5 of 12 runs
        run_smoke(ts, ARMS, "qwen2.5:7b", 1, out, chat=fake_chat, run_fn=spy_runner(calls, fail_after=5),
                  log=lambda m: None)
    assert len(all_keys(out)) == 5
    calls2 = []
    run_smoke(ts, ARMS, "qwen2.5:7b", 1, out, chat=fake_chat, resume=True, run_fn=spy_runner(calls2),
              log=lambda m: None)
    assert len(calls2) == 7
    keys = all_keys(out)
    assert len(keys) == 12 and len(set(keys)) == 12
    assert set(keys) == {(t["id"], a) for t in ts for a in ARMS}


def test_resume_extends_to_larger_n(tmp_path):
    out = str(tmp_path)
    run_smoke(load_tasks(POOL, 1), ARMS, "qwen2.5:7b", 1, out, chat=fake_chat, log=lambda m: None)
    calls = []
    run_smoke(load_tasks(POOL, 2), ARMS, "qwen2.5:7b", 1, out, chat=fake_chat, resume=True,
              run_fn=spy_runner(calls), log=lambda m: None)
    assert len(calls) == 4 and len(set(all_keys(out))) == 8


def test_existing_files_without_resume_refuse(tmp_path):
    out = str(tmp_path)
    run_smoke(load_tasks(POOL, 1), ARMS, "qwen2.5:7b", 1, out, chat=fake_chat, log=lambda m: None)
    with pytest.raises(FileExistsError):
        run_smoke(load_tasks(POOL, 1), ARMS, "qwen2.5:7b", 1, out, chat=fake_chat, log=lambda m: None)
    assert len(all_keys(out)) == 4


def test_failed_model_call_is_not_written(tmp_path):
    out = str(tmp_path)
    with pytest.raises(smoke.ModelUnavailable):
        run_smoke(load_tasks(POOL, 1), ARMS, "qwen2.5:7b", 1, out, chat=failing_chat, log=lambda m: None,
                  retries=1)
    assert not any(os.path.exists(os.path.join(out, f"qwen2.5-7b_{a}.jsonl")) and read(out, a) for a in ARMS)
