import json
import os

import bfcl_env
import tasks

SETS = os.path.join(bfcl_env.DATA, "sets")


def _ids(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l)["id"] for l in f.read().splitlines()]


def test_counts():
    conf = tasks.confirmatory_tasks()
    assert len(conf) == 450
    for name in ("base", "miss_func", "miss_param"):
        assert sum(1 for t in conf if t["set"] == name) == 150
    assert len(tasks.spike_tasks()) == 50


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


def test_miss_question_and_answer_ids_match():
    for name in ("miss_func", "miss_param"):
        q = _ids(os.path.join(SETS, f"{name}_questions.json"))
        a = _ids(os.path.join(SETS, f"{name}_answers.json"))
        assert len(q) == len(set(q))
        assert set(q) == set(a)
        assert all("ground_truth" in t for t in tasks.load_set(name))


def test_stop_correct_counts():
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
