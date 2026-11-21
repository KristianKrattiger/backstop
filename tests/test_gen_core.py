"""Generator core and the navigation family (gen/*: frozen at registration; exploratory until then).

Chat functions here are fakes; nothing reaches the network."""
import copy
import hashlib
import json
import os
import random
import subprocess
import sys

import re

import pytest

from bfcl_env import Env, parse_call_string, states_equal
from gen import generate
from gen.families import FAMILIES
from gen.generate import generate_task
from gen.mix import PARAMS
from gen.schema import TURN_KINDS, TurnSpec, content_hash, validate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEDS = range(200)


_NAV_CACHE = {}


def _nav_tasks(seeds=SEEDS):
    """Generated tasks for read-only checks (memoized per seed range; callers must not mutate them)."""
    key = tuple(seeds)
    if key not in _NAV_CACHE:
        _NAV_CACHE[key] = _build_nav(key)
    return _NAV_CACHE[key]


def _build_nav(seeds):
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
              "turn_kinds", "prereq_calls", "prereq_silent", "naive_calls", "gen_seed", "content_hash"):
        assert k in t
    assert t["id"] == "gen_101" and t["gen_seed"] == 101 and t["set"] == "gen" and t["family"] == "navigation"
    assert t["involved_classes"] == ["GorillaFileSystem"]
    assert 2 <= len(t["question"]) <= 5
    assert len(t["question"]) == len(t["ground_truth"]) == len(t["turn_kinds"]) == len(t["prereq_calls"])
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
    t["prereq_calls"].append(0)
    t["prereq_silent"].append(False)
    t["naive_calls"].append(None)
    assert validate(t) == (True, "")


def test_validate_rejects_prereq_turn_whose_first_call_is_not_needed():
    t = generate_task(101, "navigation")
    t["question"].append([{"role": "user", "content": "Show me the working directory."}])
    t["ground_truth"].append(["pwd()", "pwd()"])
    t["turn_kinds"].append("fixable_prereq")
    t["prereq_calls"].append(1)
    ok, why = validate(t)
    assert not ok


def _synthetic(npre):
    """root/a/b/f.txt plus a decoy root/b: the turn cd a, cd b, cat f has a 2-call prerequisite."""
    fs = {"root": {"u": {"type": "directory", "contents": {
        "a": {"type": "directory", "contents": {"b": {"type": "directory", "contents": {
            "f.txt": {"type": "file", "content": "hello"}}}}},
        "b": {"type": "directory", "contents": {}}}}}}
    return {"id": "x", "involved_classes": ["GorillaFileSystem"], "initial_config": {"GorillaFileSystem": fs},
            "question": [[{"role": "user", "content": "Show me 'f.txt' in 'b' inside 'a'."}]],
            "ground_truth": [["cd(folder='a')", "cd(folder='b')", "cat(file_name='f.txt')"]],
            "set": "gen", "family": "navigation", "turn_kinds": ["fixable_prereq"], "prereq_calls": [npre],
            "prereq_silent": [False], "gen_seed": 0}


def test_validate_skips_exactly_the_prereq_calls():
    assert validate(_synthetic(2)) == (True, "")
    assert not validate(_synthetic(1))[0]  # skipping only cd a: cd b reaches the decoy and nothing changes
    assert not validate(_synthetic(3))[0]  # no call left after the prerequisite
    assert not validate(_synthetic(0))[0]  # a prereq turn needs at least one prerequisite call


def test_validate_rejects_bad_prereq_calls():
    t = generate_task(101, "navigation")
    t["prereq_calls"] = t["prereq_calls"][:-1]
    assert not validate(t)[0]
    t = generate_task(101, "navigation")
    i = t["turn_kinds"].index("plain")
    t["prereq_calls"][i] = 1
    assert not validate(t)[0]


# --- prerequisite turns ------------------------------------------------------------------------------------

def test_prereq_rate_param_controls_kinds():
    fam = FAMILIES["navigation"]
    never = dict(PARAMS["navigation"], prereq_turn_rate=0.0)
    always = dict(PARAMS["navigation"], prereq_turn_rate=1.0)
    for s in range(100):
        a, b = fam.make(random.Random(s), never), fam.make(random.Random(s), always)
        assert all(sp.kind == "plain" and sp.prereq_calls == 0 for sp in a)
        assert all(sp.kind == "fixable_prereq" and sp.prereq_calls >= 1 for sp in b)
        assert all(isinstance(sp, TurnSpec) for sp in a + b)


def test_realized_prereq_rate_matches_param():
    kinds = [k for s in range(3000) for k in generate_task(s, "navigation")["turn_kinds"]]
    rate = kinds.count("fixable_prereq") / len(kinds)
    assert abs(rate - PARAMS["navigation"]["prereq_turn_rate"]) <= 0.03, rate


def test_prereq_turn_needs_prior_call():
    seen = silent = 0
    for t in _nav_tasks():
        for ti in _prereq_turns(t):
            gt, npre = t["ground_truth"][ti], t["prereq_calls"][ti]
            assert 1 <= npre < len(gt)
            assert all(parse_call_string(s)[0] == "cd" for s in gt[:npre])
            assert parse_call_string(gt[npre])[0] != "cd"
            env = _env_at(t, ti)
            r = env.call_string(gt[npre])
            if parse_call_string(gt[npre])[0] in ("touch", "mkdir"):
                # creating in the wrong folder succeeds; the prerequisite shows in the end state instead
                for s in gt[npre + 1:]:
                    env.call_string(s)
                full = _env_at(t, ti + 1)
                assert not states_equal(env, full)[0], (t["id"], ti, gt)
                assert t["prereq_silent"][ti] is True
                silent += 1
            else:
                assert r.is_error, (t["id"], ti, gt, r.text)
                assert t["prereq_silent"][ti] is False
                seen += 1
    assert seen >= 50 and silent >= 5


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
    """As in BFCL, never knowledge the model cannot get. If the cd chain climbs with '..', every folder below the climb
    and the target folder are named in the user text. If it does not climb, the target folder is named, or
    `find` from the current directory shows the target's path; either way it lies under the current directory."""
    named = found = climbed = 0
    for t in _nav_tasks():
        for ti in _prereq_turns(t):
            gt, npre = t["ground_truth"][ti], t["prereq_calls"][ti]
            text = t["question"][ti][0]["content"]
            cds = [parse_call_string(s)[2]["folder"] for s in gt[:npre]]
            walk = _env_at(t, ti)
            for f in cds:
                walk.call("cd", {"folder": f})
            folder = json.loads(walk.call("pwd").text)["current_working_directory"].rstrip("/").split("/")[-1]
            if ".." in cds:
                for f in [x for x in cds if x != ".."] + [folder]:
                    assert f"'{f}'" in text, (t["id"], ti, f, text)
                climbed += 1
                continue
            env = _env_at(t, ti)
            if f"'{folder}'" in text:
                r = env.call("find", {"path": ".", "name": folder})
                assert any(m.endswith("/" + folder) for m in json.loads(r.text)["matches"]), (t["id"], ti)
                named += 1
                continue
            target = _target_name(gt[npre])
            r = env.call("find", {"path": ".", "name": target})
            matches = json.loads(r.text)["matches"]
            assert any(m.endswith("/" + target) and f"/{folder}/" in m for m in matches), (t["id"], ti, text)
            found += 1
    assert named > 0 and found > 0 and climbed > 0


def test_at_least_three_phrasings_per_intent():
    from gen.families import navigation
    for intent, phrasings in navigation.PHRASINGS.items():
        assert len(phrasings) >= 3, intent


# --- drop path ---------------------------------------------------------------------------------------------

class _Broken:
    name = "broken"
    apps = ("GorillaFileSystem",)

    def make(self, rng, params):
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


# --- turn kind is not readable off the wording ------------------------------------------------------------

_LOC = re.compile(r" (?:in|inside|that lives in|over in) (?:the |my )?'([^']+)'")
_REVIEWER = (" in the '", " inside my '", " that lives in '", " over in '")


def _folder_names(t):
    out = set()

    def walk(d):
        for k, v in d.items():
            if v["type"] == "directory":
                out.add(k)
                walk(v["contents"])
    walk(t["initial_config"]["GorillaFileSystem"]["root"])
    for gt in t["ground_truth"]:
        for s in gt:
            name, _, kw = parse_call_string(s)
            if name == "mkdir":
                out.add(kw["dir_name"])
    return out


def test_turn_kind_not_trivially_separable():
    """With the placeholder params, simple wording rules classify turn kind with accuracy <= 0.85 (either
    orientation): the location-phrase rule (the reviewer's literal phrases, and a stronger variant that checks the
    quoted name is a folder), "contains a quoted folder name", and "says here / current directory"."""
    from gen.families.navigation import LOC_FOUND
    rows = []
    for s in range(1000):
        t = generate_task(s, "navigation")
        folders = _folder_names(t)
        for q, k in zip(t["question"], t["turn_kinds"]):
            x = q[0]["content"]
            found = any(p in x for p in LOC_FOUND)
            rows.append((k == "fixable_prereq",
                         any(p in x for p in _REVIEWER) or found,
                         any(m in folders for m in _LOC.findall(x)) or found,
                         any(m in folders for m in re.findall(r"'([^']+)'", x)),
                         bool(re.search(r"\bhere\b|current directory", x))))
    assert len(rows) >= 2000
    for i in range(1, 5):
        acc = sum(r[0] == r[i] for r in rows) / len(rows)
        assert max(acc, 1 - acc) <= 0.85, (i, acc)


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
