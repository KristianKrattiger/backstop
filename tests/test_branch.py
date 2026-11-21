"""diag/branch.py (Amendment 1, P1) and the branched smoke runner. Exploratory infrastructure; no confirmatory
content. All chat functions are fakes; nothing here reaches the network."""
import copy
import json
import os
import random

import pytest

import tasks
from bfcl_env import Env
from diag.branch import SharedChat, prompt_key
from diag.gate import ARMS_D
from diag.loop import run_task_d
from study import smoke
from study.smoke import load_tasks, run_smoke

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POOL = os.path.join(ROOT, "pools", "generator_dev.jsonl")
MV = {"function": {"name": "mv", "arguments": {"source": "final_report.pdf", "destination": "temp"}}}
CD = {"function": {"name": "cd", "arguments": {"folder": "document"}}}
NO_HINT = lambda **kw: None  # noqa: E731


def base_task():
    t = copy.deepcopy(tasks.load_set("base")[0])
    t["family"] = "fam-x"
    return t


# ---- fake chats -----------------------------------------------------------------------------------------------------

def det_chat(model, messages, tools, seed):
    """Deterministic: the reply is a function of the prompt key (a stop, or a call of some visible tool, no args)."""
    h = int(prompt_key(model, messages, tools, seed), 16)
    names = [t["function"]["name"] for t in tools]
    if h % 4 == 0 or not names:
        return {"message": {"content": f"stop-{h % 1000}"}, "prompt_eval_count": h % 50}
    call = {"function": {"name": names[(h >> 8) % len(names)], "arguments": {}}}
    return {"message": {"content": "", "tool_calls": [call]}, "prompt_eval_count": h % 50}


class NoisyChat:
    """Stochastic: every call draws from its own RNG, so two independent calls with one input differ (their text
    does). scenario "quiet": a correct first call (cd), then a stop. scenario "refuse": a failing first call (mv before
    its cd and mkdir), then a stop; after a refusal it draws a random tool call or a stop."""

    def __init__(self, scenario, seed=0):
        self.scenario, self.rng = scenario, random.Random(seed)

    def __call__(self, model, messages, tools, seed):
        r = self.rng
        if not any(m["role"] == "tool" for m in messages):
            call = CD if self.scenario == "quiet" else MV
            return {"message": {"content": "", "tool_calls": [call]}, "prompt_eval_count": 3}
        refused = sum(1 for m in messages if m["role"] == "user") > 1  # a refusal feedback is in the history
        if self.scenario == "refuse" and refused and r.random() < 0.5:
            return {"message": {"content": "", "tool_calls": [r.choice([CD, MV])]}, "prompt_eval_count": 3}
        return {"message": {"content": f"done {r.random():.9f}"}, "prompt_eval_count": 3}


# ---- 1. equivalence with the plain chat under a deterministic model -----------------------------------------------

def test_deterministic_equivalence():
    ts = load_tasks(POOL, 5)
    shared_hits = 0
    for task in ts:
        shared = SharedChat(det_chat)
        shared.start_task(task["id"])
        for arm in ARMS_D:
            plain = run_task_d(task, arm, "m", 1, chat=det_chat, diagnose=NO_HINT)
            via = run_task_d(task, arm, "m", 1, chat=shared, diagnose=NO_HINT)
            assert via == plain, (task["id"], arm)
        shared_hits += shared.hits
    assert shared_hits > 0  # the arms really did share calls


# ---- 2. shared prefix under a stochastic model ---------------------------------------------------------------------

def _first_refusal_prefix(rec, n0):
    """Walk the turns: before the first turn with a refusal they must equal N0's; in it, the calls before the refusal
    must equal N0's calls over the same prefix. Returns (mine, theirs) there, or None when the arm never refused."""
    for t, t0 in zip(rec["turns"], n0["turns"]):
        if t["refusals"]:
            cut = next(s["step"] for s in t["stops"] if s["decision"] == "refuse")
            return [c for c in t["calls"] if c["step"] < cut], [c for c in t0["calls"] if c["step"] < cut]
        assert t == t0
    return None


def _strip_arm(rec):
    """The record without what names the arm: `arm`, and each stop's `reason` (N0's gate says "arm_none" where the
    other arms say "no_trigger" for the same accepted stop)."""
    out = {k: v for k, v in rec.items() if k != "arm"}
    out["turns"] = [dict(t, stops=[{k: v for k, v in s.items() if k != "reason"} for s in t["stops"]])
                    for t in rec["turns"]]
    return out


def test_shared_prefix_under_noise():
    task = base_task()
    seen_quiet = seen_refusal = False
    for scenario in ("quiet", "refuse"):
        shared = SharedChat(NoisyChat(scenario, seed=7))
        shared.start_task(task["id"])
        recs = {a: run_task_d(task, a, "m", 1, chat=shared, diagnose=NO_HINT) for a in ARMS_D}
        refused = any(t["refusals"] for r in recs.values() for t in r["turns"])
        if not refused:
            seen_quiet = True
            same = [_strip_arm(r) for r in recs.values()]
            assert all(x == same[0] for x in same)
        else:
            seen_refusal = True
            assert any(t["refusals"] for t in recs["N2"]["turns"])
            for a in ("N2", "D", "H"):
                got = _first_refusal_prefix(recs[a], recs["N0"])
                assert got is not None
                mine, theirs = got
                assert mine and mine == theirs
    assert seen_quiet and seen_refusal
    # without sharing, independent draws make the arms differ even where no arm refuses
    plain = [run_task_d(task, a, "m", 1, chat=NoisyChat("quiet", seed=i)) for i, a in enumerate(ARMS_D)]
    assert any(p != plain[0] for p in plain[1:])


# ---- 3. cache isolation ---------------------------------------------------------------------------------------------

def test_cache_isolation():
    n = {"calls": 0}

    def chat(model, messages, tools, seed):
        n["calls"] += 1
        return {"message": {"content": "hi", "tool_calls": []}, "prompt_eval_count": 1}

    msg = [{"role": "user", "content": "x"}]
    s = SharedChat(chat)
    s.start_task("t1")
    first = s("m", msg, [], 1)
    first["message"]["content"] = "MUTATED"          # the miss return can not reach the cache
    second = s("m", msg, [], 1)
    assert second["message"]["content"] == "hi" and (s.hits, s.misses, n["calls"]) == (1, 1, 1)
    second["message"]["tool_calls"].append("junk")   # nor can a hit return
    assert s("m", msg, [], 1)["message"]["tool_calls"] == []
    s("m", [{"role": "user", "content": "y"}], [], 1)  # another input, seed or model is a miss
    s("m", msg, [], 2)
    s("m2", msg, [], 1)
    assert s.misses == 4
    s.start_task("t2")                                 # clears the cache and the counters
    assert (s.hits, s.misses) == (0, 0)
    s("m", msg, [], 1)
    assert (s.hits, s.misses, n["calls"]) == (0, 1, 5)


def test_exceptions_are_not_cached():
    state = {"fail": True}

    def chat(model, messages, tools, seed):
        if state["fail"]:
            raise ConnectionError("down")
        return {"message": {"content": "ok"}}

    s = SharedChat(chat)
    s.start_task("t")
    with pytest.raises(ConnectionError):
        s("m", [], [], 1)
    assert (s.hits, s.misses) == (0, 0)
    state["fail"] = False
    assert s("m", [], [], 1)["message"]["content"] == "ok" and (s.hits, s.misses) == (0, 1)


def test_prompt_key_depends_on_every_part():
    base = ("m", [{"role": "user", "content": "x"}], [{"function": {"name": "f"}}], 1)
    k = prompt_key(*base)
    assert len(k) == 64 and k == prompt_key(*copy.deepcopy(base))
    assert len({k, prompt_key("n", *base[1:]), prompt_key(base[0], [], base[2], 1),
                prompt_key(base[0], base[1], [], 1), prompt_key(*base[:3], 2)}) == 5


# ---- 4. store and resume --------------------------------------------------------------------------------------------

def test_store_resume(tmp_path):
    store = str(tmp_path / "responses.jsonl")
    s = SharedChat(det_chat, store)
    s.start_task("a")
    s("m", [{"role": "user", "content": "1"}], [], 1)
    s.start_task("b")
    s("m", [{"role": "user", "content": "2"}], [], 1)
    with open(store, encoding="utf-8") as f:
        rows = [json.loads(x) for x in f]
    assert [r["task_id"] for r in rows] == ["a", "b"] and set(rows[0]) == {"key", "task_id", "response"}
    with open(store, "a", encoding="utf-8") as f:
        f.write('{"key": "cut-off')                    # a crash mid-write

    def never(*a):
        pytest.fail("must not call the model")

    r = SharedChat(never)
    r.start_task("a")
    assert r.load(store, "a") == 1
    r("m", [{"role": "user", "content": "1"}], [], 1)
    assert (r.hits, r.misses) == (1, 0)
    assert r.load(store, "zzz") == 0 and r.load(str(tmp_path / "missing.jsonl"), "a") == 0


# ---- 5. the environment is deterministic ----------------------------------------------------------------------------

def test_env_deterministic():
    for task in load_tasks(POOL, 30):
        runs = []
        for _ in range(2):
            env = Env(task)
            runs.append([env.call_string(s).text for turn in task["ground_truth"] for s in turn])
        assert runs[0] == runs[1], task["id"]


# ---- 6. the branched smoke runner -----------------------------------------------------------------------------------

def read(out, arm, model="qwen2.5:7b"):
    with open(os.path.join(out, f"{model.replace(':', '-')}_{arm}.jsonl"), encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def test_branched_smoke_writes_fields_and_store(tmp_path):
    out, ts = str(tmp_path), load_tasks(POOL, 3)
    run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, out, chat=det_chat, branched=True, log=lambda m: None)
    with open(os.path.join(out, "responses_qwen2.5-7b.jsonl"), encoding="utf-8") as f:
        rows = [json.loads(x) for x in f]
    assert {r["task_id"] for r in rows} == {t["id"] for t in ts}
    fresh_total = 0
    for a in smoke.ARMS:
        for rec in read(out, a):
            assert rec["cached_calls"] + rec["fresh_calls"] == rec["model_calls"]
            assert sorted(rec["arm_order"]) == sorted(smoke.ARMS) and rec["arm_order"][rec["arm_position"]] == a
            fresh_total += rec["fresh_calls"]
    assert fresh_total == len(rows)                    # every fresh call is one stored response, and no other
    assert any(rec["cached_calls"] for a in smoke.ARMS for rec in read(out, a))
    with open(os.path.join(out, "smoke.log"), encoding="utf-8") as f:
        log = f.read()
    assert "cached=" in log and "fresh=" in log


def test_branched_arm_order_reproducible(tmp_path):
    ts = load_tasks(POOL, 6)
    orders = []
    for i in range(2):
        out = str(tmp_path / f"r{i}")
        run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, out, chat=det_chat, branched=True, log=lambda m: None)
        orders.append({r["id"]: r["arm_order"] for r in read(out, "N0")})
    assert orders[0] == orders[1]
    for tid, order in orders[0].items():
        expect = list(smoke.ARMS)
        random.Random(f"1:{tid}").shuffle(expect)
        assert order == expect
    assert len({tuple(o) for o in orders[0].values()}) > 1  # not always the same order


def test_branched_resume_replays_from_store(tmp_path):
    out, ts = str(tmp_path), load_tasks(POOL, 2)
    ran = []

    def crash_after_five(task, arm, model, seed, chat):
        if len(ran) >= 5:
            raise KeyboardInterrupt
        ran.append((task["id"], arm))
        return run_task_d(task, arm, model, seed, chat=chat)

    with pytest.raises(KeyboardInterrupt):
        run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, out, chat=det_chat, branched=True, run_fn=crash_after_five,
                  log=lambda m: None)
    assert sum(len(read(out, a)) for a in smoke.ARMS) == 5

    run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, out, chat=det_chat, branched=True, resume=True, log=lambda m: None)
    whole = str(tmp_path / "whole")
    run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, whole, chat=det_chat, branched=True, log=lambda m: None,
              )
    got = {(r["id"], r["arm"]): r for a in smoke.ARMS for r in read(out, a)}
    ref = {(r["id"], r["arm"]): r for a in smoke.ARMS for r in read(whole, a)}
    assert set(got) == set(ref) and len(got) == 8
    for k in got:  # same trajectories as an uninterrupted run
        assert got[k]["turns"] == ref[k]["turns"] and got[k]["arm_order"] == ref[k]["arm_order"]

    def stored(d):
        with open(os.path.join(d, "responses_qwen2.5-7b.jsonl"), encoding="utf-8") as f:
            return [json.loads(x)["key"] for x in f]

    # the resume loaded the store, so no prompt was paid for twice
    assert sorted(stored(out)) == sorted(stored(whole)) and len(set(stored(out))) == len(stored(out))


def test_branched_existing_store_without_resume_refuses(tmp_path):
    out, ts = str(tmp_path), load_tasks(POOL, 1)
    with open(os.path.join(out, "responses_qwen2.5-7b.jsonl"), "w", encoding="utf-8") as f:
        f.write("{}\n")
    with pytest.raises(FileExistsError):
        run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, out, chat=det_chat, branched=True, log=lambda m: None)


def test_unbranched_records_have_no_branch_fields(tmp_path):
    run_smoke(load_tasks(POOL, 1), smoke.ARMS, "qwen2.5:7b", 1, str(tmp_path), chat=det_chat, log=lambda m: None)
    rec = read(str(tmp_path), "N0")[0]
    assert not {"cached_calls", "fresh_calls", "arm_order", "arm_position"} & set(rec)
    assert not any(f.startswith("responses_") for f in os.listdir(tmp_path))


def test_main_passes_branched_flag(monkeypatch, tmp_path):
    got = {}
    monkeypatch.setattr(smoke, "check_ollama", lambda model: None)
    monkeypatch.setattr(smoke, "run_smoke", lambda *a, **kw: got.update(kw))
    smoke.main(["--n", "1", "--out", str(tmp_path), "--branched"])
    assert got["branched"] is True
    smoke.main(["--n", "1", "--out", str(tmp_path)])
    assert got["branched"] is False


# ---- 6b. smoke_report section 11 ------------------------------------------------------------------------------------

from study import smoke_report as sr  # noqa: E402


def _call(name, step=0):
    return {"step": step, "name": name, "args": {"a": 1}, "executed": True, "text": "x", "is_error": False,
            "changed": True, "wrong": False}


def _turn(ok=True, refusals=0, calls=("f",)):
    return {"turn": 0, "checked": True, "pass": ok, "trigger_at_first_stop": bool(refusals), "stop_correct": False,
            "calls": [_call(c, i) for i, c in enumerate(calls)],
            "stops": [{"step": len(calls), "trigger": bool(refusals), "decision": "accept", "kind": "accept",
                       "hint_names": None, "hint_source": None, "d_fired": False}], "error_refusals": refusals,
            "refusals": refusals, "refused_then_changed": False, "family": "fam"}


def _rec(tid, arm, ok=True, refusals=0, calls=("f",), cached=0, fresh=2):
    return {"id": tid, "arm": arm, "model": "m", "seed": 1, "task_pass": ok, "turns": [_turn(ok, refusals, calls)],
            "elapsed_s": 60.0, "model_calls": cached + fresh, "cached_calls": cached, "fresh_calls": fresh}


def _four(tid, oks=(True, True, True, True), refusals=(0, 0, 0, 0), calls=None):
    calls = calls or {}
    return [_rec(tid, a, ok, r, calls.get(a, ("f",)), cached=0 if a == "N0" else 2, fresh=2 if a == "N0" else 0)
            for a, ok, r in zip(ARMS_D, oks, refusals)]


def test_branching_stats_known_answer():
    recs = (_four("q1")                                                             # quiet, identical, all pass
            + _four("q2", oks=(True, True, True, True))                             # quiet, identical
            + _four("r1", oks=(False, False, True, False), refusals=(0, 1, 1, 1),
                    calls={"N0": ("f",), "N2": ("f", "g"), "D": ("f", "g"), "H": ("f", "g")})  # refused: D gains
            + _four("r2", oks=(True, False, False, False), refusals=(0, 1, 1, 0),
                    calls={"N2": ("f", "h")}))                                      # refused: D loses, trajectories differ
    b = sr.branching(recs)
    assert b["cached"] == {"N0": 0, "N2": 8, "D": 8, "H": 8} and b["fresh"] == {"N0": 8, "N2": 0, "D": 0, "H": 0}
    assert (b["tasks"], b["identical"]) == (4, 2)
    assert (b["quiet"], b["quiet_disagree"]) == (2, 0)
    # D vs N0, paired: b = N0 pass and D fail (r2), c = D pass and N0 fail (r1)
    assert (b["dn0"]["b"], b["dn0"]["c"], b["dn0"]["n"]) == (1, 1, 4)
    assert (b["dn0_refused"]["b"], b["dn0_refused"]["c"], b["dn0_refused"]["n"]) == (1, 1, 2)


def test_report_section_11_renders_and_flags_nonzero():
    ok_recs = _four("q1") + _four("r1", oks=(False, False, True, False), refusals=(0, 1, 1, 1))
    text = sr.build_report(ok_recs, {r["id"]: {"id": r["id"], "ground_truth": [["f()"]]} for r in ok_recs})
    sec = text[text.index("11. BRANCHING"):]
    assert "NONZERO" not in sec and "(must be 0): 0 of 1" in sec
    assert "cached" in sec and "D vs N0" in sec
    bad = _four("q1", oks=(True, False, True, True)) + _four("q2")                   # quiet task, outcomes disagree
    text = sr.build_report(bad, {r["id"]: {"id": r["id"], "ground_truth": [["f()"]]} for r in bad})
    assert "NONZERO: branching failed" in text[text.index("11. BRANCHING"):]


def test_report_has_no_section_11_without_branch_fields():
    recs = [{k: v for k, v in r.items() if k not in ("cached_calls", "fresh_calls")} for r in _four("q1")]
    text = sr.build_report(recs, {"q1": {"id": "q1", "ground_truth": [["f()"]]}})
    assert "11. BRANCHING" not in text


# ---- fix round: store repair on resume, caveat in section 11, no mixing of modes ------------------------------------

def test_branched_resume_repairs_truncated_store(tmp_path):
    out, ts = str(tmp_path), load_tasks(POOL, 2)
    ran = []

    def crash_after_two(task, arm, model, seed, chat):
        if len(ran) >= 2:
            raise KeyboardInterrupt
        ran.append(arm)
        return run_task_d(task, arm, model, seed, chat=chat)

    with pytest.raises(KeyboardInterrupt):
        run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, out, chat=det_chat, branched=True, run_fn=crash_after_two,
                  log=lambda m: None)
    store = os.path.join(out, "responses_qwen2.5-7b.jsonl")
    with open(store, "ab") as f:
        f.write(b'{"key": "abc", "task_id": "' + ts[0]["id"].encode() + b'", "resp')  # a crash mid-write
    lines = []
    run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, out, chat=det_chat, branched=True, resume=True, log=lines.append)
    assert any("responses_qwen2.5-7b.jsonl" in x and "truncated" in x for x in lines)
    with open(store, encoding="utf-8") as f:
        rows = [json.loads(x) for x in f]                  # every line parses: no fragment merged with a new row
    assert len({r["key"] for r in rows}) == len(rows)
    s = SharedChat(lambda *a: pytest.fail("model called"))
    s.start_task(ts[1]["id"])
    assert s.load(store, ts[1]["id"]) == sum(1 for r in rows if r["task_id"] == ts[1]["id"]) > 0


def test_section_11_caveat_and_exploratory_label():
    recs = _four("q1")
    text = sr.build_report(recs, {"q1": {"id": "q1", "ground_truth": [["f()"]]}})
    sec = text[text.index("11. BRANCHING"):]
    assert "11. BRANCHING (exploratory" in sec
    line = next(x for x in sec.splitlines() if "cached" in x and "fresh" in x)
    assert "arm order" in sec and "only the totals" in sec and line


def test_modes_do_not_mix_in_one_out_dir(tmp_path):
    ts = load_tasks(POOL, 1)
    plain, br = str(tmp_path / "plain"), str(tmp_path / "br")
    run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, plain, chat=det_chat, log=lambda m: None)
    run_smoke(ts, smoke.ARMS, "qwen2.5:7b", 1, br, chat=det_chat, branched=True, log=lambda m: None)
    with pytest.raises(ValueError, match="without cached_calls"):
        run_smoke(load_tasks(POOL, 2), smoke.ARMS, "qwen2.5:7b", 1, plain, chat=det_chat, branched=True, resume=True,
                  log=lambda m: None)
    with pytest.raises(ValueError, match="cached_calls"):
        run_smoke(load_tasks(POOL, 2), smoke.ARMS, "qwen2.5:7b", 1, br, chat=det_chat, resume=True,
                  log=lambda m: None)
    assert len(read(plain, "N0")) == 1 and len(read(br, "N0")) == 1  # nothing was written by the refused runs
