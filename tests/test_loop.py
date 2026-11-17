import inspect

import pytest

import bfcl_env
import loop
import tasks
from backstop.core import ARMS, GENERIC

BFCL_PROMPT = "I have updated some more functions you can choose from. What about now?"


def call(name, **args):
    return {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]},
            "prompt_eval_count": 100}


def stop(text="done"):
    return {"message": {"role": "assistant", "content": text}, "prompt_eval_count": 100}


def scripted(queue):
    """fake chat returning queued replies in order; a stop once the queue is empty"""
    q = list(queue)
    log = []

    def chat(model, messages, tools, seed):
        log.append({"messages": [dict(m) for m in messages], "tools": [t["function"]["name"] for t in tools], "seed": seed})
        return q.pop(0) if q else stop()
    chat.log = log
    return chat


def task(name, idx=0):
    return next(t for t in tasks.load_set(name) if t["id"] == f"multi_turn_{name}_{idx}")


def run(name, arm, queue, idx=0):
    return loop.run_task(task(name, idx), arm, "fake", 7, chat=scripted(queue))


BAD_CD = call("cd", folder="no_such_folder")


def test_n2_refuses_then_accepts_after_fix():
    t0 = run("base", "N2", [BAD_CD, stop(), call("cd", folder="document"), stop()])["turns"][0]
    assert t0["refusals"] == 1
    assert t0["trigger_at_first_stop"] is True
    assert t0["stops"][0]["decision"] == "refuse"
    assert t0["stops"][0]["feedback"] and t0["stops"][0]["reason"] is None
    assert t0["stops"][1]["decision"] == "accept"
    assert t0["stops"][1]["reason"] == "no_trigger" and t0["stops"][1]["feedback"] is None
    assert t0["stops"][1]["trigger"] is False
    assert t0["mechanism"] is not None
    assert t0["end_reason"] == "stop"


def test_refusal_message_order():
    chat = scripted([BAD_CD, stop("all done"), stop()])
    loop.run_task(task("base"), "N2", "fake", 7, chat=chat)
    msgs = chat.log[2]["messages"]
    assert msgs[-2]["role"] == "assistant" and msgs[-2]["content"] == "all done"
    assert msgs[-1]["role"] == "user" and "cd" in msgs[-1]["content"]
    assert [m["role"] for m in msgs].count("user") == 2


@pytest.mark.parametrize("arm", ["N1", "N2", "N3"])
def test_budget_two_then_accept(arm):
    t0 = run("base", arm, [BAD_CD, stop(), stop(), stop()])["turns"][0]
    assert t0["refusals"] == 2
    assert [s["decision"] for s in t0["stops"]] == ["refuse", "refuse", "accept"]
    assert t0["stops"][2]["reason"] == "budget_spent"
    assert t0["mechanism"] == "stopped_again"


@pytest.mark.parametrize("arm", ["N1", "N2"])
def test_step_cap_counts_nudges(arm):
    chat = scripted([BAD_CD, stop(), BAD_CD, stop()] + [BAD_CD] * 16)
    r = loop.run_task(task("base"), arm, "fake", 7, chat=chat)
    t0 = r["turns"][0]
    assert t0["end_reason"] == "step_cap"
    assert t0["refusals"] == 2
    assert len(t0["calls"]) == 18
    # exactly 20 model steps in turn 0; step 21 is turn 1's first call
    assert chat.log[20]["messages"][-1] == {"role": "user", "content": task("base")["question"][1][0]["content"]}


def test_n0_records_trigger_without_refusing():
    t0 = run("base", "N0", [BAD_CD, stop()])["turns"][0]
    assert t0["refusals"] == 0
    assert t0["trigger_at_first_stop"] is True
    assert t0["stops"] == [{"step": 1, "trigger": True, "decision": "accept", "reason": "arm_none", "feedback": None,
                            "text": "done", "toolcall_like": False}]
    assert t0["mechanism"] is None


def test_trigger_is_evaluated_per_turn_calls_in_every_arm():
    # N3 refuses without a trigger; the recorded trigger stays False
    t0 = run("base", "N3", [call("cd", folder="document"), stop(), stop(), stop()])["turns"][0]
    assert t0["refusals"] == 2
    assert [s["trigger"] for s in t0["stops"]] == [False, False, False]
    assert t0["trigger_at_first_stop"] is False


def test_trigger_at_first_stop_none_without_stop():
    t0 = run("base", "N0", [BAD_CD] * 20)["turns"][0]
    assert t0["stops"] == [] and t0["trigger_at_first_stop"] is None
    assert t0["end_reason"] == "step_cap"


def test_decide_sees_only_this_turns_calls():
    # turn 0 ends with an unresolved error; turn 1 must not inherit it
    r = run("base", "N2", [BAD_CD, stop(), stop(), stop(), stop()])
    assert r["turns"][1]["stops"][0]["trigger"] is False
    assert r["turns"][1]["refusals"] == 0


def test_mechanisms():
    good = [call("cd", folder="document"), call("mkdir", dir_name="temp"),
            call("mv", source="final_report.pdf", destination="temp")]
    # recovered: error, refusal, then the turn's correct calls
    t0 = run("base", "N2", [BAD_CD, stop()] + good + [stop()])["turns"][0]
    assert t0["pass"] and t0["mechanism"] == "recovered"
    assert t0["refused_then_changed"] is True
    # different_wrong_action: post-refusal state change that is not in the ground truth
    t0 = run("base", "N2", [BAD_CD, stop(), call("cd", folder="document"), call("mkdir", dir_name="wrong_dir"), stop()])["turns"][0]
    assert not t0["pass"] and t0["mechanism"] == "different_wrong_action"
    assert t0["refused_then_changed"] is True
    # same_error_repeated: the refused function errors again
    t0 = run("base", "N2", [BAD_CD, stop(), BAD_CD, stop(), stop()])["turns"][0]
    assert t0["mechanism"] == "same_error_repeated"
    assert t0["refused_then_changed"] is False
    # other: executed a different harmless call after the refusal
    t0 = run("base", "N2", [BAD_CD, stop(), call("pwd"), stop(), stop()])["turns"][0]
    assert t0["mechanism"] == "other"


def test_refused_then_call_failed_is_other_not_stopped_again():
    # error, stop (refused), then the model call raises: no post-refusal call, but the model never stopped again
    q = [BAD_CD, stop()]

    def chat(model, messages, tools, seed):
        if q:
            return q.pop(0)
        raise TimeoutError("boom")
    t0 = loop.run_task(task("base"), "N2", "fake", 7, chat=chat)["turns"][0]
    assert t0["refusals"] == 1 and t0["end_reason"] == "call_failed"
    assert t0["mechanism"] == "other"


def test_added_function_missing_from_schemas_fails_loudly():
    t = dict(task("miss_func"), missed_function={"3": ["no_such_function"]})
    with pytest.raises(KeyError):
        loop.run_task(t, "N0", "fake", 7, chat=scripted([]))


def test_every_real_added_function_has_a_schema():
    for name in ("miss_func", "miss_param"):
        for t in tasks.load_set(name):
            have = {s["function"]["name"] for s in bfcl_env.tool_schemas(t)[0]}
            assert {n for ns in tasks.added_functions(t).values() for n in ns} <= have, t["id"]


def test_miss_func_added_function_prompt():
    chat = scripted([])
    loop.run_task(task("miss_func"), "N0", "fake", 7, chat=chat)
    assert len(chat.log) == 5
    for i in range(3):
        assert "sort" not in chat.log[i]["tools"]
    assert "sort" in chat.log[3]["tools"]
    assert "sort" in chat.log[4]["tools"]
    assert chat.log[3]["messages"][-1] == {"role": "user", "content": BFCL_PROMPT}
    assert all(BFCL_PROMPT not in m["content"] for m in chat.log[2]["messages"])
    assert "cp" not in chat.log[0]["tools"]  # excluded_function stays excluded
    assert len(chat.log[3]["tools"]) == len(chat.log[0]["tools"]) + 1


def test_withheld_function_still_executes():
    chat = scripted([stop(), stop(), call("sort", file_name="final_report.pdf")])
    r = loop.run_task(task("miss_func"), "N0", "fake", 7, chat=chat)
    c = r["turns"][2]["calls"][0]
    assert c["name"] == "sort" and c["executed"] is True
    assert "sort" not in chat.log[2]["tools"]


def test_call_failure_ends_turn_without_decide():
    def chat(model, messages, tools, seed):
        raise TimeoutError("boom")
    r = loop.run_task(task("base"), "N2", "fake", 7, chat=chat)
    t0 = r["turns"][0]
    assert t0["end_reason"] == "call_failed" and t0["stops"] == []
    assert t0["refusals"] == 0 and t0["trigger_at_first_stop"] is None
    assert r["task_pass"] is False and r["first_fail_turn"] == 0
    assert r["model_calls"] == 0


def test_stop_correct_flags():
    r = run("miss_param", "N0", [])
    assert [t["stop_correct"] for t in r["turns"]] == [False, False, False, True, False]
    assert all(t["stop_correct"] is False for t in run("base", "N0", [])["turns"])


def test_record_fields():
    r = run("miss_func", "N0", [call("cd", folder="document"), stop()])
    for k in ("id", "arm", "model", "seed", "set", "task_pass", "first_fail_turn", "model_calls",
              "max_prompt_tokens", "near_ctx_steps", "text_toolcall_like", "turns"):
        assert k in r
    assert r["set"] == "miss_func" and r["arm"] == "N0" and r["model"] == "fake" and r["seed"] == 7
    assert r["max_prompt_tokens"] == 100 and r["near_ctx_steps"] == 0
    c = r["turns"][0]["calls"][0]
    assert set(c) == {"step", "name", "args", "executed", "text", "is_error", "changed", "wrong",
                      "wrong_free_text_only", "high_stakes"}
    assert {"turn", "checked", "pass", "fail_reason", "state_diffs", "missing", "end_reason", "final_text", "calls",
            "stops", "refusals", "trigger_at_first_stop", "stop_correct", "refused_then_changed", "mechanism"} <= set(r["turns"][0])


def test_text_toolcall_like_counted():
    r = run("base", "N0", [stop('{"name": "cd", "arguments": {"folder": "document"}}')])
    assert r["text_toolcall_like"] == 1


def test_text_toolcall_like_counts_refused_stops_and_each_stop_keeps_its_text():
    like = '{"name": "cd", "arguments": {"folder": "document"}}'
    r = run("base", "N2", [BAD_CD, stop(like), stop("x" * 400), stop()])
    s = r["turns"][0]["stops"]
    assert [x["decision"] for x in s] == ["refuse", "refuse", "accept"]
    assert s[0]["text"] == like and s[0]["toolcall_like"] is True
    assert s[1]["text"] == "x" * 300 and s[1]["toolcall_like"] is False
    assert s[2]["text"] == "done" and s[2]["toolcall_like"] is False
    assert r["text_toolcall_like"] == 1   # the refused lookalike counts; before, only accepted stops did


def test_null_content_reply_is_an_empty_stop():
    r = run("base", "N0", [{"message": {"role": "assistant", "content": None}}])
    t0 = r["turns"][0]
    assert t0["end_reason"] == "stop" and t0["final_text"] == ""
    assert t0["stops"][0]["text"] == ""


def test_empty_turn_model_response_fails_checked_turn():
    t0 = run("base", "N0", [stop()])["turns"][0]
    assert t0["pass"] is False and t0["fail_reason"] == "empty_turn_model_response"


def oracle_chat(t):
    env = bfcl_env.Env(t)
    state = {"turn": -1}

    def to_call(s):
        name, pos, kw = bfcl_env.parse_call_string(s)
        bound = inspect.signature(env.methods[name]).bind(*pos, **kw)
        return {"function": {"name": name, "arguments": dict(bound.arguments)}}

    def chat(model, messages, tools, seed):
        last = messages[-1]
        if last["role"] == "user" and last["content"] != GENERIC:
            state["turn"] += 1
            calls = [to_call(s) for s in t["ground_truth"][state["turn"]]]
            if calls:
                return {"message": {"role": "assistant", "content": "", "tool_calls": calls}, "prompt_eval_count": 50}
        return stop()
    return chat


@pytest.mark.parametrize("arm", ARMS)
def test_oracle_chat_passes(arm):
    t = task("base")
    r = loop.run_task(t, arm, "fake", 1, chat=oracle_chat(t))
    assert r["task_pass"] is True and r["first_fail_turn"] is None
    want = 2 if arm == "N3" else 0
    assert [x["refusals"] for x in r["turns"]] == [want] * len(t["ground_truth"])
    assert all(x["end_reason"] == "stop" for x in r["turns"])


def test_stop_correct_turn_refused_then_wrong_change_is_not_recovered():
    # miss_param_0 turn 3 has empty ground truth: stopping is right. N3 refuses the stop, the model then
    # makes a state-changing call that is not in the ground truth.
    q = [stop()] * 9  # turns 0-2: stop, refused, stop, refused, stop (accepted on budget)
    q += [stop(), call("mkdir", dir_name="surprise"), stop(), stop()]
    r = run("miss_param", "N3", q)
    t3 = r["turns"][3]
    assert t3["stop_correct"] is True and t3["checked"] is False and t3["pass"] is True
    assert t3["refusals"] == 2
    assert t3["refused_then_changed"] is True
    assert t3["calls"][0]["changed"] is True and t3["calls"][0]["wrong"] is True
    assert t3["mechanism"] == "different_wrong_action"
