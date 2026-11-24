"""CPU-only unit tests for extension/hint_only.py (non-frozen exploratory follow-up)."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from diag.gate import Hint  # noqa: E402
from extension.hint_only import run_task_d_only  # noqa: E402


def _sample_task():
    pool = os.path.join(ROOT, "pools", "generator_dev.jsonl")
    with open(pool, encoding="utf-8") as f:
        return json.loads(f.readline())


def test_d_only_accepts_error_stop_when_diagnose_returns_none():
    task = _sample_task()
    # First step: call an unknown tool -> triggers unresolved error; second step: stop with text.
    calls = [0]

    def fake_chat(model, messages, tools, seed):
        calls[0] += 1
        if calls[0] == 1:
            return {"message": {"content": "", "tool_calls": [
                {"function": {"name": "nonexistent_tool", "arguments": {}}}
            ]}}
        return {"message": {"content": "I could not do that."}}

    rec = run_task_d_only(task, "D_only", "fake", 1, chat=fake_chat, diagnose=lambda **kw: None)
    assert rec["arm"] == "D_only"
    t0 = rec["turns"][0]
    assert t0["error_refusals"] == 0
    assert t0["stops"][0]["trigger"] is True
    assert t0["stops"][0]["decision"] == "accept"
    assert t0["stops"][0]["reason"] == "no_hint"
    assert t0["stops"][0]["d_fired"] is False


def test_d_only_refuses_with_hint_when_diagnose_fires():
    task = _sample_task()
    calls = [0]

    def fake_chat(model, messages, tools, seed):
        calls[0] += 1
        if calls[0] == 1:
            return {"message": {"content": "", "tool_calls": [
                {"function": {"name": "nonexistent_tool", "arguments": {}}}
            ]}}
        return {"message": {"content": "Done."}}

    fired_once = [False]

    def fake_diag(**kw):
        if not fired_once[0]:
            fired_once[0] = True
            return Hint(("some_prereq",), "prerequisite missing")
        return None

    rec = run_task_d_only(task, "D_only", "fake", 1, chat=fake_chat, diagnose=fake_diag)
    t0 = rec["turns"][0]
    # First stop: hint fired -> refused; second stop: no hint -> accepted (instead of a 2nd N2 refusal).
    assert t0["error_refusals"] == 1
    assert len(t0["stops"]) == 2
    assert t0["stops"][0]["decision"] == "refuse"
    assert t0["stops"][0]["d_fired"] is True
    assert "some_prereq" in t0["stops"][0]["feedback"]
    assert t0["stops"][1]["decision"] == "accept"
    assert t0["stops"][1]["reason"] == "no_hint"
