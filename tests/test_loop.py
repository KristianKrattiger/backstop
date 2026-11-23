"""Exploratory infrastructure; no confirmatory content. All chat functions are fakes; nothing here reaches
the network."""
import copy
import importlib.util

import pytest

import tasks
from backstop_core.core import CallView
from diag.gate import Hint
from diag.loop import run_task_d
from loop_p import HINT_NONE

MV = {"function": {"name": "mv", "arguments": {"source": "final_report.pdf", "destination": "temp"}}}
HINT_TAIL = " To complete this request you still need to call: cd. (x)"


def task():
    t = copy.deepcopy(tasks.load_set("base")[0])
    t["family"] = "fam-x"
    return t


class Script:
    """Scripted fake chat: pops one reply per call, then answers 'done' with no tool call."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    def __call__(self, model, messages, tools, seed):
        self.seen.append({"tools": copy.deepcopy(tools), "n": len(messages)})
        r = self.replies.pop(0) if self.replies else {"content": "done"}
        return {"message": r, "prompt_eval_count": 10}


def err_then_stop():
    return Script({"content": "", "tool_calls": [MV]}, {"content": "done"})


class Spy:
    def __init__(self, ret=None):
        self.ret, self.calls = ret, []

    def __call__(self, **kw):
        self.calls.append(kw)
        return self.ret


def test_loop_diagnose_receives_no_ground_truth():
    spy = Spy(Hint(("cd",), "x"))
    run_task_d(task(), "D", "m", 0, chat=err_then_stop(), diagnose=spy)
    assert len(spy.calls) >= 1
    for kw in spy.calls:
        assert set(kw) == {"error_text", "failed_call", "schemas", "conversation"}
    kw = spy.calls[0]
    assert isinstance(kw["failed_call"], CallView) and kw["failed_call"].name == "mv"
    assert kw["error_text"] == kw["failed_call"].text[:300]
    assert all("function" in s for s in kw["schemas"])
    blob = repr(kw)
    assert "ground_truth" not in blob and "fam-x" not in blob


def test_diagnose_gets_visible_tools_and_a_copy_of_the_conversation():
    seen = {}

    def mutating(**kw):
        seen.update(kw)
        kw["conversation"].append({"role": "user", "content": "INJECTED"})
        kw["schemas"].clear()
        return None

    chat = err_then_stop()
    rec = run_task_d(task(), "D", "m", 0, chat=chat, diagnose=mutating)
    assert seen["schemas"] == []  # cleared by the stub, but the loop's own tool list is untouched
    assert chat.seen[-1]["tools"] and len(chat.seen) >= 3  # calls after the stub's clear() still see every tool
    assert seen["conversation"][0]["role"] == "system"
    assert "INJECTED" not in repr(rec)


def test_diagnose_schemas_are_the_tools_visible_to_the_model():
    got = []

    def spy(**kw):
        got.append(kw["schemas"])

    chat = err_then_stop()
    run_task_d(task(), "D", "m", 0, chat=chat, diagnose=spy)
    assert got[0] == chat.seen[0]["tools"]


def test_loop_records_hint_fields():
    rec = run_task_d(task(), "D", "m", 0, chat=err_then_stop(), diagnose=Spy(Hint(("cd",), "x")))
    t0 = rec["turns"][0]
    first, last = t0["stops"][0], t0["stops"][-1]
    assert first["trigger"] is True and first["kind"] == "error" and first["decision"] == "refuse"
    assert first["hint_names"] == ["cd"] and first["hint_source"] == "D" and first["d_fired"] is True
    assert first["feedback"].startswith("The call mv returned an error:")
    assert first["feedback"].endswith(HINT_TAIL)
    assert last["decision"] == "accept" and last["reason"] == "budget_spent"
    assert last["hint_names"] is None and last["hint_source"] is None and last["d_fired"] is False
    assert t0["family"] == "fam-x" and rec["id"] == task()["id"]
    assert t0["trigger_at_first_stop"] is True and t0["stop_correct"] is False
    assert "refused_then_changed" in t0 and t0["error_refusals"] == 2


def test_d_with_no_hint_records_none_and_equals_n2_feedback():
    d = run_task_d(task(), "D", "m", 0, chat=err_then_stop(), diagnose=Spy(None))
    n2 = run_task_d(task(), "N2", "m", 0, chat=err_then_stop())
    s = d["turns"][0]["stops"][0]
    assert s["hint_names"] is None and s["hint_source"] is None and s["d_fired"] is False
    assert s["feedback"] == n2["turns"][0]["stops"][0]["feedback"]
    assert "To complete this request" not in s["feedback"]


def test_h_uses_remaining_ground_truth_names_and_never_calls_diagnose():
    spy = Spy(Hint(("zzz",), "no"))
    rec = run_task_d(task(), "H", "m", 0, chat=err_then_stop(), diagnose=spy)
    assert spy.calls == []
    s = rec["turns"][0]["stops"][0]
    assert s["hint_source"] == "H" and s["d_fired"] is False
    assert s["hint_names"] == ["cd", "mkdir", "mv"]
    assert s["feedback"].endswith(" To complete this request you still need to call: cd, mkdir, mv.")


def test_h_with_everything_called_uses_hint_none():
    ok = [{"function": {"name": "cd", "arguments": {"folder": "document"}}},
          {"function": {"name": "mkdir", "arguments": {"dir_name": "temp"}}},
          {"function": {"name": "mv", "arguments": {"source": "final_report.pdf", "destination": "temp"}}}]
    bad = {"function": {"name": "cd", "arguments": {"folder": "nonexistent_zz"}}}
    chat = Script(*[{"content": "", "tool_calls": [c]} for c in ok], {"content": "", "tool_calls": [bad]},
                  {"content": "done"})
    rec = run_task_d(task(), "H", "m", 0, chat=chat)
    s = rec["turns"][0]["stops"][0]
    assert s["hint_names"] == [] and s["hint_source"] == "H"
    assert s["feedback"].endswith(HINT_NONE)


def test_n0_and_n2_record_no_hint_and_never_diagnose():
    spy = Spy(Hint(("cd",), "x"))
    n0 = run_task_d(task(), "N0", "m", 0, chat=err_then_stop(), diagnose=spy)
    n2 = run_task_d(task(), "N2", "m", 0, chat=err_then_stop(), diagnose=spy)
    assert spy.calls == []
    assert n0["turns"][0]["stops"][0]["reason"] == "arm_none" and n0["turns"][0]["error_refusals"] == 0
    s = n2["turns"][0]["stops"][0]
    assert (s["hint_names"], s["hint_source"], s["d_fired"]) == (None, None, False)


def test_format_refusal_needs_no_diagnosis():
    spy = Spy(Hint(("cd",), "x"))
    chat = Script({"content": '{"name": "cd", "arguments": {"folder": "document"}}'}, {"content": "done"})
    rec = run_task_d(task(), "D", "m", 0, chat=chat, diagnose=spy)
    s = rec["turns"][0]["stops"][0]
    assert s["kind"] == "format" and s["toolcall_like"] is True and s["hint_source"] is None
    assert spy.calls == [] and rec["turns"][0]["format_refusals"] == 1


def test_arm_d_default_diagnose_is_a_lazy_import():
    # N2 and H never import diag.diagnose (Task 4 creates it); D without a diagnose argument does
    run_task_d(task(), "N2", "m", 0, chat=err_then_stop())
    run_task_d(task(), "H", "m", 0, chat=err_then_stop())
    if importlib.util.find_spec("diag.diagnose") is None:
        with pytest.raises(ImportError):
            run_task_d(task(), "D", "m", 0, chat=err_then_stop())


def test_unknown_arm():
    with pytest.raises(ValueError):
        run_task_d(task(), "F0", "m", 0, chat=Script())


def test_call_failure_is_recorded_not_raised():
    def boom(model, messages, tools, seed):
        raise RuntimeError("no network")

    rec = run_task_d(task(), "N2", "m", 0, chat=boom)
    assert rec["turns"][0]["end_reason"] == "call_failed"


def test_h_gives_plain_n2_feedback_on_a_stop_correct_turn():
    t = task()
    t["ground_truth"] = [[]]  # empty ground-truth turn: stopping is right, nothing remains to be called
    t["question"] = t["question"][:1]
    rec = run_task_d(t, "H", "m", 0, chat=err_then_stop())
    s = rec["turns"][0]["stops"][0]
    assert s["kind"] == "error" and s["hint_names"] is None and s["hint_source"] is None
    assert "To complete this request" not in s["feedback"] and "Every function" not in s["feedback"]
    n2 = run_task_d(t, "N2", "m", 0, chat=err_then_stop())
    assert s["feedback"] == n2["turns"][0]["stops"][0]["feedback"]


def test_h_on_a_real_miss_set_stop_correct_turn_has_no_hint():
    t = next(x for x in tasks.load_set("miss_func") if tasks.stop_correct_turns(x))
    ti = tasks.stop_correct_turns(t)[0]
    assert t["ground_truth"][ti] == []
    # replay earlier turns with 'done' (accepted, no error), then error at the stop-correct turn
    replies = [{"content": "done"} for _ in range(ti)] + [{"content": "", "tool_calls": [MV]}, {"content": "done"}]
    rec = run_task_d(t, "H", "m", 0, chat=Script(*replies))
    assert any(s["trigger"] for s in rec["turns"][ti]["stops"])  # the error is real, so the gate did refuse
    for s in rec["turns"][ti]["stops"]:
        assert s["hint_source"] is None and s["hint_names"] is None


def test_ollama_chat_converts_token_repeat_limit_500_and_reraises_other_errors(monkeypatch):
    import io
    import urllib.error
    import urllib.request
    import loop

    def fake_repeat(req, timeout=None):
        raise urllib.error.HTTPError(
            loop.ENDPOINT, 500, "Internal Server Error", {},
            io.BytesIO(b'{"error":"prediction aborted, token repeat limit reached"}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_repeat)
    resp = loop.ollama_chat("qwen2.5:7b", [], [], 1)
    assert resp["repeat_aborted"] is True and resp["message"] == {"content": ""}
    assert "token repeat limit reached" in resp["error"]

    def fake_other_500(req, timeout=None):
        raise urllib.error.HTTPError(
            loop.ENDPOINT, 500, "Internal Server Error", {},
            io.BytesIO(b'{"error":"out of memory"}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_other_500)
    with pytest.raises(urllib.error.HTTPError):
        loop.ollama_chat("qwen2.5:7b", [], [], 1)


def test_run_task_d_records_repeat_limit_without_call_failed_and_caches_in_shared_chat():
    from diag.branch import SharedChat
    from study.runlib import _failed_calls

    calls = [0]

    def chat(model, messages, tools, seed):
        calls[0] += 1
        if calls[0] == 1:
            return {"message": {"content": ""}, "repeat_aborted": True,
                    "error": '{"error":"prediction aborted, token repeat limit reached"}'}
        return {"message": {"content": "done"}, "prompt_eval_count": 10}

    t = task()
    sc = SharedChat(chat, None)
    sc.start_task(t["id"])
    rec_n0 = run_task_d(t, "N0", "m", 1, chat=sc)
    rec_d = run_task_d(t, "D", "m", 1, chat=sc)
    assert rec_n0["turns"][0]["end_reason"] == "repeat_limit"
    assert rec_d["turns"][0]["end_reason"] == "repeat_limit"
    assert "token repeat limit reached" in rec_n0["turns"][0]["final_text"]
    assert rec_n0["turns"][0]["stops"] == [] and rec_d["turns"][0]["stops"] == []
    assert _failed_calls(rec_n0) == [] and _failed_calls(rec_d) == []
    assert sc.hits >= 1  # second arm replayed cached repeat_aborted without calling chat again
