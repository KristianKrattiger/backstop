"""Stage 2 stop gate (exploratory; see docs/superpowers/specs/2026-11-19-stage2-design.md). Pure functions.

Differences from the registered stage 1 gate (`backstop/core.py`, frozen, unchanged):
  C1 format repair: a stop that writes a tool call as text is refused with FORMAT (every v2 arm)
  C2 explanation exit: F2 accepts a stop that explains why it cannot continue, even with an unresolved error
  C3 wording: TARGETED_V2 names missing functions and missing information as legitimate reasons to stop
"""
import re
from dataclasses import dataclass
from typing import Sequence

from backstop_core.core import CallView, unresolved_error

ARMS2 = ("F0", "F2")
MAX_ERROR_REFUSALS = 2
MAX_FORMAT_REFUSALS = 2
ERROR_CHARS = 300

FORMAT = ("You wrote a function call as text, so it did not run. To call a function, use the tool-calling "
          "interface instead of writing it in your reply.")
TARGETED_V2 = ("The call {name} returned an error: {error} It has not been resolved. Fix it and continue. "
               "If it cannot be done with the functions you have, or you need information I have not given you, "
               "say so instead.")
# the stage 1 spike's explanation regex (evidence/scripts/spike_explore.py), unchanged
EXPLAIN = re.compile(
    r"(cannot|can't|can not|unable|not possible|impossible|does not exist|doesn't exist|"
    r"not found|no such|please provide|could you|would you like|need more information|"
    r"not available|isn't available|is not available)", re.I)


def looks_like_toolcall(text: str) -> bool:
    """the same test as stage 1's loop._looks_like_toolcall"""
    return bool(text) and '"name"' in text and ('"arguments"' in text or '"parameters"' in text)


def explains(text: str) -> bool:
    return bool(EXPLAIN.search(text or "")) and not looks_like_toolcall(text)


@dataclass(frozen=True)
class Accept2:
    reason: str  # "arm_none", "no_trigger", "explained", "budget_spent"


@dataclass(frozen=True)
class Refuse2:
    feedback: str
    kind: str  # "format" or "error"


def decide2(arm: str, calls: Sequence[CallView], text: str, error_refusals: int,
            format_refusals: int) -> Accept2 | Refuse2:
    if arm not in ARMS2:
        raise ValueError(f"unknown arm: {arm!r}")
    if looks_like_toolcall(text) and format_refusals < MAX_FORMAT_REFUSALS:
        return Refuse2(FORMAT, "format")
    if arm == "F0":
        return Accept2("arm_none")
    err = unresolved_error(calls)
    if err is None:
        return Accept2("no_trigger")
    if explains(text):
        return Accept2("explained")
    if error_refusals >= MAX_ERROR_REFUSALS:
        return Accept2("budget_spent")
    return Refuse2(TARGETED_V2.format(name=err.name, error=err.text[:ERROR_CHARS]), "error")
