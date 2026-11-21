"""Generator core and the navigation family (gen/*: frozen at registration; exploratory until then).

Chat functions here are fakes; nothing reaches the network."""
import copy
import hashlib
import json
import os
import random
import subprocess
import sys

import pytest

from bfcl_env import Env, parse_call_string
from gen import generate
from gen.families import FAMILIES
from gen.generate import generate_task
from gen.schema import TURN_KINDS, TurnSpec, content_hash, validate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEDS = range(200)


def _nav_tasks(seeds=SEEDS):
    out = []
    for s in seeds:
        t = generate_task(s, "navigation")
        assert t is not None, f"seed {s} dropped"
        out.append(t)
    return out


def _env_at(task, ti):
    """A fresh Env with the ground truth of turns 0..ti-1 executed (state carries across turns)."""
    env = Env(task)
    for gt in task["ground_truth"][:ti]:
        for s in gt:
            assert not env.call_string(s).is_error
    return env


def _prereq_turns(task):
    return [i for i, k in enumerate(task["turn_kinds"]) if k == "fixable_prereq"]


# --- determinism -------------------------------------------------------------------------------------------

def test_generate_is_deterministic():
    assert generate_task(101, "navigation") == generate_task(101, "navigation")


def test_different_seeds_give_different_tasks():
    hashes = {t["content_hash"] for t in _nav_tasks(range(50))}
    assert len(hashes) >= 45


def test_generate_is_identical_across_processes():
    seeds = [3, 101, 977]
    here = hashlib.sha256(json.dumps([generate_task(s, "navigation") for s in seeds], sort_keys=True)
                          .encode()).hexdigest()
    code = ("import conftest, json, hashlib; from gen.generate import generate_task; "
            f"print(hashlib.sha256(json.dumps([generate_task(s, 'navigation') for s in {seeds!r}], "
            "sort_keys=True).encode()).hexdigest())")
    for hs in ("0", "12345"):
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                             env={**os.environ, "PYTHONHASHSEED": hs}, check=True)
        assert out.stdout.strip() == here


def test_family_none_is_deterministic_and_registered():
    a, b = generate_task(7), generate_task(7)
    assert a == b and a["family"] in FAMILIES


# --- task shape --------------------------------------------------------------------------------------------

def test_task_shape():
    t = generate_task(101, "navigation")
    for k in ("id", "involved_classes", "initial_config", "question", "ground_truth", "set", "family",
              "turn_kinds", "gen_seed", "content_hash"):
        assert k in t
    assert t["id"] == "gen_101" and t["gen_seed"] == 101 and t["set"] == "gen" and t["family"] == "navigation"
    assert t["involved_classes"] == ["GorillaFileSystem"]
    assert 2 <= len(t["question"]) <= 5
    assert len(t["question"]) == len(t["ground_truth"]) == len(t["turn_kinds"])
    for turn in t["question"]:
        assert len(turn) == 1 and turn[0]["role"] == "user" and turn[0]["content"]
    assert all(k in TURN_KINDS for k in t["turn_kinds"])
    for gt in t["ground_truth"]:
        for s in gt:
            parse_call_string(s)


def test_content_hash_excludes_id_and_seed():
    t = generate_task(101, "navigation")
    assert t["content_hash"] == content_hash(t)
    u = dict(t, id="other", gen_seed=-1, content_hash="x")
    assert content_hash(u) == t["content_hash"]
    v = copy.deepcopy(t)
    v["question"][0][0]["content"] += " "
    assert content_hash(v) != t["content_hash"]


# --- validation --------------------------------------------------------------------------------------------

def test_navigation_task_validates():
    t = generate_task(101, "navigation")
    assert validate(t) == (True, "")


def test_many_navigation_tasks_validate():
    for t in _nav_tasks():
        assert validate(t) == (True, ""), t["id"]


def test_validate_rejects_erroring_ground_truth():
    t = generate_task(101, "navigation")
    t["ground_truth"][0] = ["cat(file_name='no_such_file_anywhere.txt')"]
    ok, why = validate(t)
    assert not ok and "error" in why


def test_validate_rejects_stop_correct_turn_with_ground_truth():
    t = generate_task(101, "navigation")
    t["turn_kinds"][0] = "stop_correct"
    ok, why = validate(t)
    assert not ok


def test_validate_accepts_stop_correct_turn_with_empty_ground_truth():
    t = generate_task(101, "navigation")
    t["question"].append([{"role": "user", "content": "Thanks, that is all."}])
    t["ground_truth"].append([])
    t["turn_kinds"].append("stop_correct")
    assert validate(t) == (True, "")


def test_validate_rejects_prereq_turn_whose_first_call_is_not_needed():
    t = generate_task(101, "navigation")
    t["question"].append([{"role": "user", "content": "Show me the working directory."}])
    t["ground_truth"].append(["pwd()", "pwd()"])
    t["turn_kinds"].append("fixable_prereq")
    ok, why = validate(t)
    assert not ok


# --- prerequisite turns ------------------------------------------------------------------------------------

def test_want_prereq_controls_prereq_turns():
    fam = FAMILIES["navigation"]
    for s in range(100):
        with_p = fam.make(random.Random(s), True)
        without = fam.make(random.Random(s), False)
        assert any(sp.kind == "fixable_prereq" for sp in with_p)
        assert all(sp.kind == "plain" for sp in without)
        assert all(isinstance(sp, TurnSpec) for sp in with_p + without)


def test_prereq_turn_needs_prior_call():
    seen = 0
    for t in _nav_tasks():
        for ti in _prereq_turns(t):
            gt = t["ground_truth"][ti]
            assert len(gt) >= 2 and parse_call_string(gt[0])[0] == "cd"
            env = _env_at(t, ti)
            r = env.call_string(gt[1])
            assert r.is_error, (t["id"], ti, gt, r.text)
            seen += 1
    assert seen >= 50


def test_plain_turns_have_no_cd():
    for t in _nav_tasks():
        for gt, k in zip(t["ground_truth"], t["turn_kinds"]):
            if k == "plain":
                assert all(parse_call_string(s)[0] != "cd" for s in gt)


def _target_name(call):
    _, _, kw = parse_call_string(call)
    for k in ("file_name", "source", "file_name1"):
        if k in kw:
            return kw[k]
    raise AssertionError(call)


def test_prereq_target_is_inferable_or_discoverable():
    """The folder the cd chain leads to is named in the user text, or the target can be found with a listing call
    (find from the current directory), as in BFCL: never knowledge the model cannot get."""
    named = found = 0
    for t in _nav_tasks():
        for ti in _prereq_turns(t):
            gt = t["ground_truth"][ti]
            text = t["question"][ti][0]["content"]
            cds = [parse_call_string(s)[2]["folder"] for s in gt if parse_call_string(s)[0] == "cd"]
            target = next(_target_name(s) for s in gt if parse_call_string(s)[0] != "cd")
            walk = _env_at(t, ti)
            for f in cds:
                walk.call("cd", {"folder": f})
            folder = json.loads(walk.call("pwd").text)["current_working_directory"].rstrip("/").split("/")[-1]
            if f"'{folder}'" in text:
                named += 1
                continue
            env = _env_at(t, ti)
            r = env.call("find", {"path": ".", "name": target})
            matches = json.loads(r.text)["matches"]
            assert any(m.endswith("/" + target) and f"/{folder}/" in m for m in matches), (t["id"], ti, text)
            assert ".." not in cds
            found += 1
    assert named > 0 and found > 0


def test_at_least_three_phrasings_per_intent():
    from gen.families import navigation
    for intent, phrasings in navigation.PHRASINGS.items():
        assert len(phrasings) >= 3, intent


# --- drop path ---------------------------------------------------------------------------------------------

class _Broken:
    name = "broken"
    apps = ("GorillaFileSystem",)

    def make(self, rng, want_prereq):
        cfg = {"GorillaFileSystem": {"root": {"alex": {"type": "directory", "contents": {}}}}}
        return [TurnSpec(cfg, "Show me 'nope.txt'.", ["cat(file_name='nope.txt')"], "plain"),
                TurnSpec({}, "And count its lines.", ["wc(file_name='nope.txt',mode='l')"], "plain")]


def test_invalid_task_is_dropped_and_counted(monkeypatch):
    monkeypatch.setitem(FAMILIES, "broken", _Broken())
    before = generate.DROPPED["broken"]
    assert generate_task(5, "broken") is None
    assert generate.DROPPED["broken"] == before + 1


def test_broken_family_is_not_registered():
    assert "broken" not in FAMILIES


def test_unknown_family_raises():
    with pytest.raises(KeyError):
        generate_task(1, "no_such_family")


# --- no label leak -----------------------------------------------------------------------------------------

def test_task_has_no_label_leak_in_prompt():
    banned = {"prerequisite", "prereq", "stop_correct", "stop-correct", "fixable", "turn_kind"}
    banned |= set(TURN_KINDS) | set(FAMILIES)
    for t in _nav_tasks():
        for turn in t["question"]:
            for m in turn:
                low = m["content"].lower()
                for b in banned:
                    assert b.lower() not in low, (t["id"], b, m["content"])


# --- loop reads turn_kinds for gen tasks -------------------------------------------------------------------

def test_loop_reads_stop_correct_from_turn_kinds():
    from diag.loop import run_task_d

    t = generate_task(101, "navigation")
    t["question"].append([{"role": "user", "content": "Thanks, that is all."}])
    t["ground_truth"].append([])
    t["turn_kinds"].append("stop_correct")

    def chat(model, messages, tools, seed):
        return {"message": {"content": "done"}, "prompt_eval_count": 1}

    rec = run_task_d(t, "N0", "m", 0, chat=chat)
    flags = [x["stop_correct"] for x in rec["turns"]]
    assert flags == [k == "stop_correct" for k in t["turn_kinds"]]
    assert flags[-1] is True and not any(flags[:-1])
    assert rec["turns"][0]["family"] == "navigation"
