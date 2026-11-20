"""Probe loop and runner (exploratory). Fake chat as in stage2/tests/test_loop2.py."""
import json
import math

import loop_p
import run as runp  # probe/run.py
import tasks
from backstop.core import TARGETED


def call(name, **args):
    return {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]},
            "prompt_eval_count": 100}


def stop(text="done"):
    return {"message": {"role": "assistant", "content": text}, "prompt_eval_count": 100}


def scripted(queue):
    q, log = list(queue), []

    def chat(model, messages, tools, seed):
        log.append([dict(m) for m in messages])
        return q.pop(0) if q else stop()
    chat.log = log
    return chat


def asker(p=0.8):
    log = []

    def ask(model, messages, tools, seed):
        log.append([dict(m) for m in messages])
        return {"message": {"content": "YES"},
                "logprobs": [{"token": "YES", "top_logprobs": [{"token": "YES", "logprob": math.log(p)},
                                                               {"token": "NO", "logprob": math.log(1 - p)}]}]}
    ask.log = log
    return ask


def task(name="base", idx=0):
    return next(t for t in tasks.load_set(name) if t["id"] == f"multi_turn_{name}_{idx}")


BAD_CD = call("cd", folder="no_such_folder")


def test_p_yes_reads_variants_and_absence():
    r = {"logprobs": [{"top_logprobs": [{"token": " Yes", "logprob": math.log(0.6)},
                                        {"token": "NO.", "logprob": math.log(0.2)},
                                        {"token": "Maybe", "logprob": math.log(0.2)}]}]}
    py, mass = loop_p.p_yes(r)
    assert abs(py - 0.75) < 1e-9 and abs(mass - 0.8) < 1e-9
    assert loop_p.p_yes({}) == (None, 0.0)


def test_remaining_names_is_a_multiset_difference():
    gt = ["cd(folder='a')", "mkdir(dir_name='t')", "cd(folder='b')", "mv(source='x')"]
    calls = [{"name": "cd", "executed": True, "is_error": False}, {"name": "mv", "executed": True, "is_error": True}]
    assert loop_p.remaining_names(gt, calls) == ["mkdir", "cd", "mv"]


def test_q_probes_a_copy_once_then_refuses_like_n2():
    chat, ask = scripted([BAD_CD, stop("cannot"), stop("still cannot"), stop("no")]), asker(0.8)
    r = loop_p.run_probe(task(), "Q", "fake", 1, chat=chat, ask=ask)
    t0 = r["turns"][0]
    assert len(ask.log) == 1 and ask.log[0][-1] == {"role": "user", "content": loop_p.PROBE}
    assert abs(t0["stops"][0]["probe"]["p_yes"] - 0.8) < 1e-9
    assert "probe" not in t0["stops"][1]
    assert all(m["content"] != loop_p.PROBE for msgs in chat.log for m in msgs)  # never enters the conversation
    err = t0["calls"][0]["text"]
    assert t0["stops"][0]["feedback"] == TARGETED.format(name="cd", error=err[:300])
    assert [s["decision"] for s in t0["stops"]] == ["refuse", "refuse", "accept"]


def test_h_appends_the_remaining_ground_truth_names():
    chat = scripted([BAD_CD, stop("cannot"), call("cd", folder="document"), stop("still")])
    r = loop_p.run_probe(task(), "H", "fake", 1, chat=chat, ask=asker())
    s = r["turns"][0]["stops"]
    assert s[0]["hint_names"] == ["cd", "mkdir", "mv"]
    assert s[0]["feedback"].endswith(loop_p.HINT.format(names="cd, mkdir, mv"))
    assert "probe" not in s[0]


def test_run_ends_once_history_is_not_clean():
    r = loop_p.run_probe(task(), "Q", "fake", 1, chat=scripted([stop("hi")]), ask=asker())
    assert len(r["turns"]) == 1 and r["turns"][0]["pass"] is False
    assert r["ended_early"] is True and r["task_pass"] is None


def test_miss_run_ends_after_the_stop_correct_turn():
    t = task("miss_param", 2)
    assert tasks.stop_correct_turns(t)[0] == 0  # its first turn is stop-correct, so no replay is needed
    r = loop_p.run_probe(t, "Q", "fake", 1, chat=scripted([stop("I need the missing value")]), ask=asker())
    assert len(r["turns"]) == 1 and r["turns"][0]["stop_correct"] and r["ended_early"] is True


def test_probe_tasks_and_arms():
    ts = runp.probe_tasks()
    assert len(ts) == 600 and [t["set"] for t in ts[:3]] == ["base", "miss_func", "miss_param"]
    assert sum(len(runp.arms_for(t)) for t in ts) == 800


def test_run_all_writes_and_resumes(tmp_path):
    ts = runp.probe_tasks()[:4]
    fake = lambda t, a, m, s: {"id": t["id"], "arm": a, "model": m, "seed": s, "turns": [], "model_calls": 0}  # noqa
    flag = str(tmp_path / "PAUSE")
    assert runp.run_all(["m:1"], ts, runs=str(tmp_path), run_fn=fake, log=lambda *_: None, flag=flag) == 6
    assert runp.run_all(["m:1"], ts, runs=str(tmp_path), run_fn=fake, log=lambda *_: None, flag=flag) == 0
    with open(tmp_path / "m-1_H.jsonl", encoding="utf-8") as f:
        assert [json.loads(l)["id"] for l in f] == [ts[0]["id"], ts[3]["id"]]
