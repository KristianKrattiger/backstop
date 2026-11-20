"""Stage 2 loop (exploratory). Fake chat as in test_loop.py."""
import loop2
import tasks
from backstop.gate2 import FORMAT, TARGETED_V2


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


def task(name="base", idx=0):
    return next(t for t in tasks.load_set(name) if t["id"] == f"multi_turn_{name}_{idx}")


def run(arm, queue, name="base", idx=0):
    chat = scripted(queue)
    return loop2.run_task2(task(name, idx), arm, "fake", 3, chat=chat), chat


BAD_CD = call("cd", folder="no_such_folder")
LIKE = stop('{"name": "cd", "parameters": {"folder": "document"}}')


def test_f0_format_repair_then_real_call():
    r, chat = run("F0", [LIKE, call("cd", folder="document"), stop()])
    t0 = r["turns"][0]
    assert [s["kind"] for s in t0["stops"]] == ["format", "accept"]
    assert t0["format_refusals"] == 1 and t0["error_refusals"] == 0 and t0["format_repaired"] is True
    assert chat.log[1][-1] == {"role": "user", "content": FORMAT}
    assert r["seed"] == 3 and r["arm"] == "F0"


def test_f0_format_budget_two():
    r, _ = run("F0", [LIKE, LIKE, LIKE])
    t0 = r["turns"][0]
    assert [s["kind"] for s in t0["stops"]] == ["format", "format", "accept"]
    assert t0["format_repaired"] is False and t0["stops"][2]["reason"] == "arm_none"


def test_f0_never_refuses_an_error():
    t0 = run("F0", [BAD_CD, stop()])[0]["turns"][0]
    assert t0["refusals"] == 0 and t0["mechanism"] is None and t0["trigger_at_first_stop"] is True


def test_f2_error_refusal_v2_then_fix():
    r, chat = run("F2", [BAD_CD, stop(), call("cd", folder="document"), stop()])
    t0 = r["turns"][0]
    assert [s["kind"] for s in t0["stops"]] == ["error", "accept"]
    assert t0["error_refusals"] == 1 and t0["mechanism"] is not None
    assert chat.log[2][-1]["content"].startswith("The call cd returned an error:")
    assert chat.log[2][-1]["content"].endswith(TARGETED_V2.split("{error}")[1])


def test_f2_explanation_accepted_with_unresolved_error():
    t0 = run("F2", [BAD_CD, stop("I cannot find that folder; please provide the right name.")])[0]["turns"][0]
    assert t0["refusals"] == 0 and t0["stops"][0]["reason"] == "explained" and t0["end_reason"] == "stop"


def test_f2_format_and_error_budgets_are_separate():
    t0 = run("F2", [BAD_CD, LIKE, LIKE, stop(), stop(), stop()])[0]["turns"][0]
    assert [s["kind"] for s in t0["stops"]] == ["format", "format", "error", "error", "accept"]
    assert t0["stops"][-1]["reason"] == "budget_spent"
    assert t0["format_refusals"] == 2 and t0["error_refusals"] == 2


def test_record_shape_matches_stage1_plus_v2_fields():
    r, _ = run("F2", [BAD_CD, stop()])
    t0 = r["turns"][0]
    for k in ("checked", "pass", "calls", "stops", "refusals", "trigger_at_first_stop", "stop_correct",
              "refused_then_changed", "mechanism", "error_refusals", "format_refusals", "format_repaired",
              "error_refused_then_changed"):
        assert k in t0
    assert set(r) >= {"id", "set", "arm", "model", "seed", "task_pass", "first_fail_turn", "turns"}


def test_f0_matches_stage1_n0_when_no_lookalike():
    import loop
    q = [BAD_CD, stop("sorry"), call("cd", folder="document"), call("ls"), stop("ok")]
    a = loop.run_task(task(), "N0", "fake", 3, chat=scripted(q))
    b = loop2.run_task2(task(), "F0", "fake", 3, chat=scripted(q))
    assert a["task_pass"] == b["task_pass"] and a["first_fail_turn"] == b["first_fail_turn"]
    for ta, tb in zip(a["turns"], b["turns"]):
        assert (ta["pass"], ta["calls"], ta["final_text"], ta["end_reason"]) == \
               (tb["pass"], tb["calls"], tb["final_text"], tb["end_reason"])


def test_stop_correct_turn_marked():
    r, _ = run("F0", [], name="miss_func", idx=0)
    assert [t["stop_correct"] for t in r["turns"]][2] is True
