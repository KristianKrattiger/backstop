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


# ---- review fixes: truncated last line, seed mismatch, attempts ---------------------------------------------------

def _run(ts, out, **kw):
    kw.setdefault("log", lambda m: None)
    return run_smoke(ts, ARMS, "qwen2.5:7b", 1, out, chat=fake_chat, **kw)


@pytest.mark.parametrize("tail", [b'{"id": "gen_1", "arm": "N0", "tur', b'{"id": "gen_1", "arm": "N0", "seed": 1}'])
def test_resume_trims_a_truncated_last_line(tmp_path, tail):
    """A partial JSON line, or a complete one without its newline, is trimmed (and that run redone); the rest stay."""
    out, ts = str(tmp_path), load_tasks(POOL, 2)
    _run(ts, out)
    path = os.path.join(out, "qwen2.5-7b_N0.jsonl")
    with open(path, "rb") as f:
        good = f.read().splitlines(keepends=True)
    with open(path, "wb") as f:  # task 1 kept, task 2 replaced by a truncated line
        f.write(good[0] + tail)
    msgs = []
    _run(ts, out, resume=True, log=msgs.append)
    recs = read(out, "N0")
    assert [r["id"] for r in recs] == [ts[0]["id"], ts[1]["id"]]
    assert open(path, "rb").read().endswith(b"\n")
    assert any("removed" in m and "N0" in m for m in msgs)
    assert len(set(all_keys(out))) == len(all_keys(out)) == 8


def test_resume_with_a_complete_file_removes_nothing(tmp_path):
    out, ts = str(tmp_path), load_tasks(POOL, 1)
    _run(ts, out)
    msgs = []
    assert _run(ts, out, resume=True, log=msgs.append) == 0
    assert not any("removed" in m for m in msgs)


def test_resume_refuses_a_different_seed(tmp_path):
    out, ts = str(tmp_path), load_tasks(POOL, 1)
    _run(ts, out)
    with pytest.raises(ValueError, match="seed"):
        run_smoke(ts, ARMS, "qwen2.5:7b", 2, out, chat=fake_chat, resume=True, log=lambda m: None)
    assert len(all_keys(out)) == 4


def test_attempts_recorded(tmp_path):
    _run(load_tasks(POOL, 1), str(tmp_path))
    assert all(read(str(tmp_path), a)[0]["attempts"] == 1 for a in ARMS)
