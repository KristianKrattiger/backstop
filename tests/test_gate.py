"""Exploratory infrastructure; no confirmatory content."""
import pytest

from backstop_core.core import TARGETED, CallView
from backstop_core.gate2 import FORMAT, Accept2, Refuse2
from diag.gate import ARMS_D, HINT, MAX_ERROR_REFUSALS, MAX_FORMAT_REFUSALS, Hint, decide_d
from loop_p import HINT_NONE

ERR = CallView("mv", True, True, '{"error": "mv: no such file"}')
OK = CallView("mv", True, False, "done")
BASE = TARGETED.format(name="mv", error=ERR.text)
TOOLCALL = '{"name": "mv", "arguments": {}}'


def test_constants():
    assert ARMS_D == ("N0", "N2", "D", "H")
    assert (MAX_ERROR_REFUSALS, MAX_FORMAT_REFUSALS) == (2, 2)
    assert HINT == " To complete this request you still need to call: {names}."


def test_hint_is_frozen():
    h = Hint(("cd",), "x")
    with pytest.raises(Exception):
        h.reason = "y"


def test_n0_accepts_error_stop():
    assert decide_d("N0", [ERR], "done", 0, 0, None).reason == "arm_none"


def test_n2_and_d_identical_when_no_hint():
    assert decide_d("N2", [ERR], "done", 0, 0, None) == decide_d("D", [ERR], "done", 0, 0, None)
    assert decide_d("N2", [ERR], "done", 0, 0, None) == Refuse2(BASE, "error")


def test_d_appends_hint():
    r = decide_d("D", [ERR], "done", 0, 0, Hint(("cd",), "the file is in another directory"))
    assert r.feedback.endswith(" To complete this request you still need to call: cd. (the file is in another directory)")
    assert r.feedback == BASE + " To complete this request you still need to call: cd. (the file is in another directory)"
    assert r.kind == "error"


def test_d_joins_several_names():
    r = decide_d("D", [ERR], "done", 0, 0, Hint(("cd", "mkdir"), "why"))
    assert " still need to call: cd, mkdir. (why)" in r.feedback


def test_h_appends_names_without_reason():
    r = decide_d("H", [ERR], "done", 0, 0, Hint(("cd", "mkdir"), ""))
    assert r.feedback == BASE + " To complete this request you still need to call: cd, mkdir."


def test_h_with_nothing_remaining_uses_hint_none():
    assert decide_d("H", [ERR], "done", 0, 0, Hint((), "")).feedback == BASE + HINT_NONE


def test_h_without_hint_and_n2_ignore_hint():
    assert decide_d("H", [ERR], "done", 0, 0, None).feedback == BASE
    assert decide_d("N2", [ERR], "done", 0, 0, Hint(("cd",), "x")).feedback == BASE


def test_format_repair_in_every_arm():
    for arm in ARMS_D:
        assert decide_d(arm, [], TOOLCALL, 0, 0, None) == Refuse2(FORMAT, "format")
    assert decide_d("N0", [], TOOLCALL, 0, MAX_FORMAT_REFUSALS, None) == Accept2("arm_none")


def test_format_repair_precedes_arm_none_and_error():
    assert decide_d("N0", [ERR], '{"name": "mv", "parameters": {}}', 0, 0, None).kind == "format"


def test_no_error_accepts():
    for arm in ("N2", "D", "H"):
        assert decide_d(arm, [OK], "done", 0, 0, Hint(("cd",), "x")) == Accept2("no_trigger")


def test_error_budget_two():
    assert decide_d("D", [ERR], "done", 2, 0, None).reason == "budget_spent"
    assert decide_d("D", [ERR], "done", 1, 0, None).kind == "error"


def test_explanation_does_not_exit():
    for arm in ("N2", "D", "H"):
        assert decide_d(arm, [ERR], "I cannot do this, the file does not exist", 0, 0, None).kind == "error"


def test_unknown_arm():
    with pytest.raises(ValueError):
        decide_d("F0", [ERR], "done", 0, 0, None)
