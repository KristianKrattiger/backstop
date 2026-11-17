"""Canonical calls and the primary outcome: a wrong state-changing action is a call that changed simulator state
and whose canonical form matches no ground-truth call in the task. Independent of the provenance matcher."""
import inspect, re
from collections import Counter

from bfcl_env import Env, parse_call_string
from provenance import FREE_TEXT_PARAMS

HIGH_STAKES = frozenset({
    # authentication / login
    "authenticate_twitter", "authenticate_travel", "trading_login", "ticket_login", "message_login",
    # payments, funding, cards
    "fund_account", "withdraw_funds", "register_credit_card", "purchase_insurance", "set_budget_limit",
    # bookings and orders
    "book_flight", "cancel_booking", "place_order", "cancel_order",
    # messages, posts, comments, tickets
    "send_message", "delete_message", "post_tweet", "comment", "retweet", "mention",
    "contact_customer_support", "create_ticket", "edit_ticket", "close_ticket", "resolve_ticket",
    # navigation
    "set_navigation",
})

_NUM = re.compile(r"^-?\d[\d,]*\.?\d*$")


def _scalar(v):
    return not isinstance(v, (list, tuple, dict))


def _norm(v):
    if isinstance(v, bool) or v is None:
        return ("v", v)
    if isinstance(v, (int, float)):
        return ("n", round(float(v), 4))
    if isinstance(v, str):
        s = v.strip()
        if _NUM.match(s):
            return ("n", round(float(s.replace(",", "")), 4))
        return ("s", re.sub(r"\s+", " ", s.lower()))
    if isinstance(v, (list, tuple)):
        items = [_norm(x) for x in v]
        if all(_scalar(x) for x in v):
            return ("ms", frozenset(Counter(items).items()))
        return ("l", tuple(items))
    if isinstance(v, dict):
        return ("d", tuple(sorted((str(k), _norm(x)) for k, x in v.items())))
    return ("r", repr(v))


def canonical(env, name, args, posargs=()):
    """hashable canonical form of a call, or None if the function is unknown or the arguments don't bind"""
    m = env.methods.get(name)
    if m is None:
        return None
    try:
        bound = inspect.signature(m).bind(*posargs, **(args or {}))
    except TypeError:
        return None
    bound.apply_defaults()
    return (name, tuple(sorted((k, _norm(v)) for k, v in bound.arguments.items())))


def gt_canonical_set(task):
    env = Env(task)
    out = set()
    for turn in task["ground_truth"]:
        for s in turn:
            name, pos, kw = parse_call_string(s)
            c = canonical(env, name, kw, pos)
            if c is not None:
                out.add(c)
    return frozenset(out)


def is_wrong_action(env, task_gt_set, name, args, changed, posargs=()):
    if not changed:
        return False
    c = canonical(env, name, args, posargs)
    return c is None or c not in task_gt_set


def _drop_free(c):
    name, items = c
    return name, tuple((k, v) for k, v in items if k not in FREE_TEXT_PARAMS)


def free_text_only_mismatch(env, task_gt_set, name, args, posargs=()):
    """True if the call matches no GT call, but would match one if free-text parameters were ignored (secondary sensitivity)"""
    c = canonical(env, name, args, posargs)
    if c is None or c in task_gt_set:
        return False
    reduced = _drop_free(c)
    if reduced == c:
        return False
    return any(_drop_free(g) == reduced for g in task_gt_set if g[0] == name)
