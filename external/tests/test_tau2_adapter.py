"""CPU-only unit tests for external/tau2_adapter.py (fake chats, no Ollama/network).
Run with: C:/Users/krist/orca/workspaces/backstop-diagnosis/.t2/Scripts/python.exe -m pytest external/tests/test_tau2_adapter.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from external.tau2_adapter import DiagnosedTau2Agent, FloorAgent, run_episode, summarize
from tau2.registry import registry


def _script_chat(replies):
    it = iter(replies)

    def chat(model, messages, tools, seed):
        try:
            return next(it)
        except StopIteration:
            return {"message": {"content": "###STOP###"}}

    return chat


def test_floor_agent_never_calls_tools():
    task = registry.get_tasks_loader("retail")()[0]
    rec = run_episode("retail", task, "floor", "fake", "fake",
                      user_chat=_script_chat([{"message": {"content": "Please help me."}},
                                              {"message": {"content": "###STOP###"}}]))
    assert rec["arm"] == "floor" and rec["tool_calls"] == 0 and rec["passed"] is False


def test_diagnosed_agent_n0_accepts_unresolved_error_stop_while_n2_and_d_refuse():
    task = registry.get_tasks_loader("retail")()[0]
    # Agent calls get_order_details with bad args -> ToolMessage(error=True), then tries to stop -> N0 accepts; N2/D refuse
    bad_call = {"message": {"content": "", "tool_calls": [
        {"function": {"name": "get_order_details", "arguments": {"order_id": "#NONEXISTENT"}}}
    ]}}
    give_up = {"message": {"content": "I could not find that order."}}
    user_script = lambda: _script_chat([{"message": {"content": "Check my order."}},
                                        {"message": {"content": "###STOP###"}}])

    r_n0 = run_episode("retail", task, "N0", "fake", "fake",
                       agent_chat=_script_chat([bad_call, give_up]), user_chat=user_script())
    assert r_n0["tool_calls"] == 1 and r_n0["tool_errors"] == 1
    assert r_n0["trigger_stops"] == 1 and r_n0["error_refusals"] == 0

    r_n2 = run_episode("retail", task, "N2", "fake", "fake",
                       agent_chat=_script_chat([bad_call, give_up, give_up, give_up]), user_chat=user_script())
    assert r_n2["tool_errors"] == 1 and r_n2["error_refusals"] == 2 and r_n2["d_fired"] == 0

    # Arm D calls diagnose on the error refusal (no ground truth passed; error is Order not found -> may or may not fire)
    r_d = run_episode("retail", task, "D", "fake", "fake",
                      agent_chat=_script_chat([bad_call, give_up, give_up, give_up]), user_chat=user_script())
    assert r_d["tool_errors"] == 1 and r_d["error_refusals"] == 2
    assert r_d["stops"][0]["decision"] == "refuse" and r_d["stops"][0]["error_tool"] == "get_order_details"


def test_summarize_formats_paired_and_floor_stats():
    recs = [
        {"task_id": "0", "arm": "floor", "passed": False, "tool_calls": 0, "tool_errors": 0,
         "trigger_stops": 0, "error_refusals": 0, "d_fired": 0, "elapsed_s": 1.0},
        {"task_id": "0", "arm": "N0", "passed": False, "tool_calls": 2, "tool_errors": 1,
         "trigger_stops": 1, "error_refusals": 0, "d_fired": 0, "elapsed_s": 5.0},
        {"task_id": "0", "arm": "D", "passed": True, "tool_calls": 4, "tool_errors": 1,
         "trigger_stops": 1, "error_refusals": 1, "d_fired": 1, "elapsed_s": 7.0},
    ]
    text = summarize(recs, "unit test")
    assert "floor" in text and "D-only=1, N0-only=0" in text
