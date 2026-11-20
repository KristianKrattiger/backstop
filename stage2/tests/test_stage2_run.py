"""Stage 2 pilot runner (exploratory): task set, interleaving, resume, pause."""
import json
import threading
import time

import pytest

import bfcl_env
import run as s2  # stage2/run.py; stage2/ is on sys.path via stage2/tests/conftest.py
import tasks


def fake_run(order):
    def run_fn(t, arm, model, seed):
        order.append((t["id"], arm, seed))
        return {"id": t["id"], "set": t["set"], "arm": arm, "model": model, "seed": seed, "task_pass": False,
                "model_calls": 1, "turns": []}
    return run_fn


TASKS = [{"id": f"t{i}", "set": "base"} for i in range(3)]


def test_pilot_tasks_are_the_pilot_scenarios_only():
    ts = s2.pilot_tasks()
    assert len(ts) == 150
    assert [sum(t["set"] == n for t in ts) for n in ("base", "miss_func", "miss_param")] == [50, 50, 50]
    assert {tasks.base_id(t) for t in ts} == set(bfcl_env.pilot_ids())
    assert not {tasks.base_id(t) for t in ts} & set(bfcl_env.confirmatory_ids())


def test_interleaved_order_and_files(tmp_path):
    order = []
    n = s2.run_interleaved(["m:1"], ["F0", "F2"], [1, 2], TASKS, runs=str(tmp_path), run_fn=fake_run(order),
                           log=lambda m: None, flag=str(tmp_path / "PAUSE"))
    assert n == 12
    assert order[:4] == [("t0", "F0", 1), ("t0", "F0", 2), ("t0", "F2", 1), ("t0", "F2", 2)]
    for arm in ("F0", "F2"):
        for seed in (1, 2):
            with open(s2.out_path("m:1", arm, seed, runs=str(tmp_path)), encoding="utf-8") as f:
                assert [json.loads(l)["id"] for l in f] == ["t0", "t1", "t2"]


def test_resume_skips_done_and_refuses_foreign_file(tmp_path):
    order = []
    s2.run_interleaved(["m"], ["F0"], [1], TASKS[:2], runs=str(tmp_path), run_fn=fake_run(order),
                       log=lambda m: None, flag=str(tmp_path / "PAUSE"))
    order.clear()
    assert s2.run_interleaved(["m"], ["F0"], [1], TASKS, runs=str(tmp_path), run_fn=fake_run(order),
                              log=lambda m: None, flag=str(tmp_path / "PAUSE")) == 1
    assert order == [("t2", "F0", 1)]
    p = s2.out_path("m", "F2", 1, runs=str(tmp_path))
    with open(p, "w", encoding="utf-8") as f:
        f.write(json.dumps({"id": "t0", "model": "m", "arm": "F0", "seed": 1}) + "\n")
    with pytest.raises(ValueError):
        s2.run_interleaved(["m"], ["F2"], [1], TASKS, runs=str(tmp_path), run_fn=fake_run([]),
                           log=lambda m: None, flag=str(tmp_path / "PAUSE"))


def test_pause_flag_holds_before_the_next_task_run(tmp_path):
    flag = tmp_path / "PAUSE"
    flag.write_text("")
    order, waited = [], []

    def wait_paused(model):
        waited.append(model)
        while flag.exists():
            time.sleep(0.01)

    t = threading.Thread(target=s2.run_interleaved, daemon=True,
                         args=(["m"], ["F0"], [1], TASKS, str(tmp_path), fake_run(order), lambda m: None, str(flag),
                               wait_paused))
    t.start()
    time.sleep(0.2)
    assert order == [] and waited == ["m"]
    flag.unlink()
    t.join(timeout=10)
    assert [o[0] for o in order] == ["t0", "t1", "t2"]
