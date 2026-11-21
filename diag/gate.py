"""Stop gate for the diagnosis test (exploratory infrastructure; no confirmatory content). Pure functions.

Arms: N0 (accept every stop), N2 (refuse a stop with an unresolved error, targeted feedback), D (N2 plus a hint
from a diagnoser) and H (N2 plus the oracle's remaining ground-truth function names). Decision order follows
`backstop_core.gate2.decide2` without its explanation exit (stage 2 showed it accepts fixable turns):
  1. format repair (every arm)  2. N0 accepts  3. no unresolved error accepts  4. spent error budget accepts
  5. refuse with TARGETED, plus the hint for D and H.
"""
from dataclasses import dataclass
from typing import Sequence

from backstop_core.core import ERROR_CHARS, TARGETED, CallView, unresolved_error
from backstop_core.gate2 import FORMAT, MAX_FORMAT_REFUSALS, Accept2, Refuse2, looks_like_toolcall
from loop_p import HINT_NONE

ARMS_D = ("N0", "N2", "D", "H")
MAX_ERROR_REFUSALS = 2
HINT = " To complete this request you still need to call: {names}."


@dataclass(frozen=True)
class Hint:
    names: tuple[str, ...]
    reason: str


def decide_d(arm: str, calls: Sequence[CallView], text: str, error_refusals: int, format_refusals: int,
             hint: Hint | None) -> Accept2 | Refuse2:
    """`hint` is used only by D (names plus " (reason)") and H (names, or HINT_NONE when none remain)."""
    if arm not in ARMS_D:
        raise ValueError(f"unknown arm: {arm!r}")
    if looks_like_toolcall(text) and format_refusals < MAX_FORMAT_REFUSALS:
        return Refuse2(FORMAT, "format")
    if arm == "N0":
        return Accept2("arm_none")
    err = unresolved_error(calls)
    if err is None:
        return Accept2("no_trigger")
    if error_refusals >= MAX_ERROR_REFUSALS:
        return Accept2("budget_spent")
    feedback = TARGETED.format(name=err.name, error=err.text[:ERROR_CHARS])
    if hint is not None:
        if arm == "H":
            feedback += HINT.format(names=", ".join(hint.names)) if hint.names else HINT_NONE
        elif arm == "D":
            feedback += HINT.format(names=", ".join(hint.names)) + f" ({hint.reason})"
    return Refuse2(feedback, "error")
