import pytest

from backstop.core import (
    ARMS,
    GENERIC,
    MAX_REFUSALS,
    Accept,
    CallView,
    Refuse,
    decide,
    unresolved_error,
)


def cd_err(text="no such directory"):
    return CallView("cd", True, True, text)


def cd_ok():
    return CallView("cd", True, False, "ok")


def ls_ok():
    return CallView("ls", True, False, "a b c")


def test_error_then_other_function_success_is_unresolved():
    err = cd_err()
    assert unresolved_error([err, ls_ok()]) == err


def test_error_then_same_function_success_is_resolved():
    assert unresolved_error([cd_err(), cd_ok()]) is None


def test_unexecuted_calls_ignored():
    assert unresolved_error([CallView("cd", False, True, "boom")]) is None


def test_n0_always_accepts():
    assert decide("N0", [cd_err()], 0) == Accept("arm_none")


def test_n1_generic_on_trigger():
    assert decide("N1", [cd_err()], 0) == Refuse(GENERIC, True)


def test_n2_targeted_names_call_and_truncates():
    error = "0123456789" * 100
    assert len(error) == 1000
    result = decide("N2", [cd_err(error)], 0)
    assert isinstance(result, Refuse)
    assert result.trigger is True
    assert "cd" in result.feedback
    assert error[:300] in result.feedback
    assert error[:301] not in result.feedback


@pytest.mark.parametrize("arm", ["N1", "N2"])
def test_n1_n2_accept_without_trigger(arm):
    assert decide(arm, [ls_ok()], 0) == Accept("no_trigger")


def test_n3_refuses_every_stop():
    assert decide("N3", [ls_ok()], 0) == Refuse(GENERIC, False)
    assert decide("N3", [cd_err()], 0) == Refuse(GENERIC, True)


@pytest.mark.parametrize("arm", ["N1", "N2", "N3"])
def test_budget(arm):
    assert MAX_REFUSALS == 2
    assert decide(arm, [cd_err()], 2) == Accept("budget_spent")


def test_no_call_is_not_a_trigger():
    assert decide("N2", [], 0) == Accept("no_trigger")


def test_unknown_arm_raises():
    assert ARMS == ("N0", "N1", "N2", "N3")
    with pytest.raises(ValueError):
        decide("N9", [], 0)
