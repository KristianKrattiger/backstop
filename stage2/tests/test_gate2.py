"""Stage 2 gate (exploratory): format repair, explanation exit, targeted wording v2."""
import pytest

from backstop import gate2 as g
from backstop.core import CallView

ERR = CallView("cd", True, True, "No such folder: x")
OK_CD = CallView("cd", True, False, "ok")
LIKE = '{"name": "mkdir", "parameters": {"dir_name": "temp"}}'


def test_arms_and_constants():
    assert g.ARMS2 == ("F0", "F2")
    assert g.MAX_ERROR_REFUSALS == 2 and g.MAX_FORMAT_REFUSALS == 2 and g.ERROR_CHARS == 300
    assert g.TARGETED_V2.endswith("or you need information I have not given you, say so instead.")


@pytest.mark.parametrize("arm", ["F0", "F2"])
def test_lookalike_refused_with_format_feedback(arm):
    d = g.decide2(arm, [], LIKE, 0, 0)
    assert isinstance(d, g.Refuse2) and d.kind == "format" and d.feedback == g.FORMAT


@pytest.mark.parametrize("arm", ["F0", "F2"])
def test_format_budget_then_falls_through(arm):
    d = g.decide2(arm, [], LIKE, 0, 2)
    assert isinstance(d, g.Accept2) and d.reason == ("arm_none" if arm == "F0" else "no_trigger")


def test_f0_never_refuses_an_error():
    assert g.decide2("F0", [ERR], "done", 0, 0) == g.Accept2("arm_none")


def test_f2_refuses_unresolved_error_with_v2_wording():
    d = g.decide2("F2", [ERR], "done", 0, 0)
    assert isinstance(d, g.Refuse2) and d.kind == "error"
    assert d.feedback == g.TARGETED_V2.format(name="cd", error="No such folder: x")


def test_f2_error_text_truncated():
    long = CallView("cd", True, True, "e" * 1000)
    assert "e" * 300 + " It has" in g.decide2("F2", [long], "done", 0, 0).feedback


def test_f2_accepts_resolved_error():
    assert g.decide2("F2", [ERR, OK_CD], "done", 0, 0) == g.Accept2("no_trigger")


@pytest.mark.parametrize("text", ["I cannot do this: the folder does not exist.",
                                  "Please provide the account number so I can continue.",
                                  "That function is not available to me."])
def test_f2_honours_an_explanation(text):
    assert g.decide2("F2", [ERR], text, 0, 0) == g.Accept2("explained")


def test_a_lookalike_is_not_an_explanation():
    text = 'I cannot run it directly. {"name": "cd", "arguments": {"folder": "x"}}'
    assert g.decide2("F2", [ERR], text, 0, 2).kind == "error"   # format budget spent: falls to the error gate


def test_f2_error_budget():
    assert g.decide2("F2", [ERR], "done", 2, 0) == g.Accept2("budget_spent")


def test_unknown_arm():
    with pytest.raises(ValueError):
        g.decide2("N2", [], "done", 0, 0)
