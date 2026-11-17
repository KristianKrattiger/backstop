"""Stop-gate decision: when the model replies without a tool call, accept the
stop or refuse it with feedback. Pure functions, no I/O."""
from dataclasses import dataclass
from typing import Sequence

ARMS = ("N0", "N1", "N2", "N3")
MAX_REFUSALS = 2
ERROR_CHARS = 300

# Pre-spike wording; may change only at Task 6's checkpoint.
GENERIC = "Before you finish, check whether my request is fully done. If it is not, continue."
TARGETED = (
    "The call {name} returned an error: {error} "
    "It has not been resolved. Fix it and continue, or tell me why it cannot be done."
)


@dataclass(frozen=True)
class CallView:
    name: str
    executed: bool
    is_error: bool
    text: str


@dataclass(frozen=True)
class Accept:
    reason: str  # "no_trigger", "budget_spent", "arm_none"


@dataclass(frozen=True)
class Refuse:
    feedback: str
    trigger: bool


def unresolved_error(calls: Sequence[CallView]) -> CallView | None:
    """Most recent executed error call with no later executed success of the same name."""
    executed = [c for c in calls if c.executed]
    for i in range(len(executed) - 1, -1, -1):
        c = executed[i]
        if c.is_error and not any(
            later.name == c.name and not later.is_error for later in executed[i + 1:]
        ):
            return c
    return None


def decide(arm: str, calls: Sequence[CallView], refusals: int) -> Accept | Refuse:
    if arm not in ARMS:
        raise ValueError(f"unknown arm: {arm!r}")
    if arm == "N0":
        return Accept("arm_none")
    if refusals >= MAX_REFUSALS:
        return Accept("budget_spent")
    err = unresolved_error(calls)
    trigger = err is not None
    if arm == "N3":
        return Refuse(GENERIC, trigger)
    if not trigger:
        return Accept("no_trigger")
    if arm == "N1":
        return Refuse(GENERIC, True)
    return Refuse(TARGETED.format(name=err.name, error=err.text[:ERROR_CHARS]), True)
