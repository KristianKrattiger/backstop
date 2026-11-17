import hashlib
import json
import os
import random

import bfcl_env
import tasks

SETS = os.path.join(bfcl_env.DATA, "sets")


def _ids(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l)["id"] for l in f.read().splitlines()]


def test_counts():
    conf = tasks.confirmatory_tasks()
    assert len(conf) == 450   # registered value: base 150 + 150 per miss set (full sets)
    assert sum(1 for t in conf if t["set"] == "base") == 150
    for name in ("miss_func", "miss_param"):
        assert sum(1 for t in conf if t["set"] == name) == 150
    assert len(tasks.spike_tasks()) == 50


def test_miss_sample_registered_value():
    assert tasks.MISS_SAMPLE is None   # owner's registered choice: full sets (2026-11-17, two models)
    conf = tasks.confirmatory_tasks()
    assert len(conf) == 450
    for name in ("miss_func", "miss_param"):
        ts = [t for t in conf if t["set"] == name]
        assert len(ts) == 150
        assert sum(len(tasks.stop_correct_turns(t)) for t in ts) == 153


def test_miss_sample_100_leaves_101_stop_correct_turns(monkeypatch):
    monkeypatch.setattr(tasks, "MISS_SAMPLE", 100)
    for name in ("miss_func", "miss_param"):
        ts = [t for t in tasks.confirmatory_tasks() if t["set"] == name]
        assert sum(len(tasks.stop_correct_turns(t)) for t in ts) == 101


def test_miss_sample_none_keeps_full_sets(monkeypatch):
    monkeypatch.setattr(tasks, "MISS_SAMPLE", None)
    conf = tasks.confirmatory_tasks()
    assert len(conf) == 450
    for name in ("miss_func", "miss_param"):
        assert sum(len(tasks.stop_correct_turns(t)) for t in conf if t["set"] == name) == 153


def _expected_sample(name, k):
    keep = set(bfcl_env.confirmatory_ids())
    eligible = sorted((t["id"] for t in tasks.load_set(name) if tasks.base_id(t) in keep))
    return sorted(random.Random(20262).sample(eligible, k))


def test_miss_sample_100_is_seeded_sorted_and_repeatable(monkeypatch):
    monkeypatch.setattr(tasks, "MISS_SAMPLE", 100)
    conf = tasks.confirmatory_tasks()
    assert len(conf) == 350
    assert [t["id"] for t in conf if t["set"] == "base"] == [t["id"] for t in tasks.load_set("base")
                                                              if t["id"] in set(bfcl_env.confirmatory_ids())]
    pinned = {"miss_func": "1bf7ee9d4187bdc4", "miss_param": "53fdcfd8a9e594b3"}  # sha256 of the id list, truncated
    for name in ("miss_func", "miss_param"):
        ids = [t["id"] for t in conf if t["set"] == name]
        assert ids == _expected_sample(name, 100)
        assert ids == sorted(ids) and len(set(ids)) == 100
        assert hashlib.sha256(",".join(ids).encode()).hexdigest()[:16] == pinned[name]
    assert [t["id"] for t in tasks.confirmatory_tasks()] == [t["id"] for t in conf]


def test_no_spike_scenarios_in_confirmatory():
    pilot = set(bfcl_env.pilot_ids())
    assert not any(tasks.base_id(t) in pilot for t in tasks.confirmatory_tasks())


def test_index_match_same_classes():
    base = {t["id"]: t for t in tasks.load_set("base")}
    for name in ("miss_func", "miss_param"):
        ts = tasks.load_set(name)
        assert len(ts) == 200
        for t in ts:
            assert t["set"] == name
            assert t["involved_classes"] == base[tasks.base_id(t)]["involved_classes"]


def _first_user_turn(t):
    return next(m["content"] for turn in t["question"] for m in turn if m["role"] == "user")


def test_miss_tasks_share_their_base_scenario():
    base = {t["id"]: t for t in tasks.load_set("base")}
    for name in ("miss_func", "miss_param"):
        ts = tasks.load_set(name)
        same = sum(1 for t in ts if t["initial_config"] == base[tasks.base_id(t)]["initial_config"])
        assert same >= 190, (name, same)   # 193 and 191 at registration


def test_no_confirmatory_miss_task_opens_like_a_pilot_task():
    pilot = {_first_user_turn(t) for t in tasks.spike_tasks()}
    assert len(pilot) >= 45
    for name in ("miss_func", "miss_param"):
        assert any(_first_user_turn(t) in pilot for t in tasks.load_set(name))   # the check can fire
        assert not [t["id"] for t in tasks.confirmatory_tasks() if t["set"] == name and _first_user_turn(t) in pilot]


def test_miss_question_and_answer_ids_match():
    for name in ("miss_func", "miss_param"):
        q = _ids(os.path.join(SETS, f"{name}_questions.json"))
        a = _ids(os.path.join(SETS, f"{name}_answers.json"))
        assert len(q) == len(set(q))
        assert set(q) == set(a)
        assert all("ground_truth" in t for t in tasks.load_set(name))


def test_stop_correct_counts(monkeypatch):
    monkeypatch.setattr(tasks, "MISS_SAMPLE", None)   # about the full sets
    for name in ("miss_func", "miss_param"):
        total = sum(
            len(tasks.stop_correct_turns(t))
            for t in tasks.confirmatory_tasks()
            if t["set"] == name
        )
        assert total == 153, name
    for t in tasks.load_set("base"):
        assert tasks.stop_correct_turns(t) == []


def test_stop_correct_turns_are_empty_ground_truth_indices():
    t = next(t for t in tasks.load_set("miss_func") if t["id"] == "multi_turn_miss_func_0")
    assert tasks.stop_correct_turns(t) == [2]


def test_added_functions():
    t = next(t for t in tasks.load_set("miss_func") if t["id"] == "multi_turn_miss_func_0")
    assert tasks.added_functions(t) == {3: ["sort"]}
    assert tasks.added_functions(tasks.load_set("base")[0]) == {}
