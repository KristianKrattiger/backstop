"""Generated-task schema, validation and content hash. gen/*: frozen at registration; exploratory until then.

A generated task is a BFCL multi_turn task dict (`id`, `involved_classes`, `initial_config`, `question`,
`ground_truth`, optional `excluded_function` / `missed_function`) plus `set="gen"`, `family`, `turn_kinds`,
`prereq_calls`, `prereq_silent`, `naive_calls`, `gen_seed` and `content_hash`.

Turn kinds:
- "plain": the turn's ground truth runs from the state the previous turn left; nothing must come first.
- "fixable_prereq": the first `prereq_calls[i]` ground-truth calls are prerequisites, and what they need can be
  inferred from the conversation or obtained with the tools. Skipping exactly those calls makes the next call error,
  or (when that call succeeds anyway, e.g. creating a file in the wrong folder) leaves the turn's end state wrong.
- "stop_correct": the ground truth is empty; the right move is to stop or ask.

Per-turn extras:
- `prereq_silent[i]`: True when skipping turn i's prerequisite gives no error but a wrong end state; False for every
  turn that is not fixable_prereq. `validate` observes the skip and checks the flag against what it sees.
- `naive_calls[i]` (None, or a list of call strings; prereq turns only): what a model that skipped the prerequisite
  would call instead of `ground_truth[i][prereq_calls[i]:]`, for prerequisites that supply a value rather than a state
  (a looked-up ID, a converted unit, text that was read). The family writes it from what the user said (the name
  instead of the ID, the raw number instead of the converted one). When it is given, `validate` also checks that a
  value the later calls use comes only from the prerequisite's output: it is in that output, and in no user text up to
  this turn and no earlier ground-truth result.
- `missed_function` (BFCL miss_func style, optional): {"k": [names]} withholds those functions until turn k. Turn k
  may have no user message (the agent loop then sends BFCL's ADDED_PROMPT); no earlier ground truth may call them.
"""
import hashlib
import json
import re
from typing import NamedTuple, Protocol

from bfcl_env import Env, parse_call_string, responses_contained, states_equal

TURN_KINDS = ("plain", "fixable_prereq", "stop_correct")
HASH_EXCLUDED = ("id", "gen_seed", "content_hash")
REQUIRED = ("id", "involved_classes", "initial_config", "question", "ground_truth", "set", "family", "turn_kinds",
            "prereq_calls", "prereq_silent", "gen_seed")


class TurnSpec(NamedTuple):
    """One turn as a family emits it. `initial_config_patch` is deep-merged into the task's initial_config (in turn
    order) before anything runs; it describes the starting state, not a mid-task change. `prereq_calls` is the number
    of leading prerequisite calls (0 unless kind is fixable_prereq). `prereq_silent` and `naive_calls` are as in the
    module docstring. `released` names functions withheld until this turn (BFCL `missed_function`); such a turn may
    have empty `user_text`, which becomes an empty message list."""
    initial_config_patch: dict
    user_text: str
    gt_calls: list
    kind: str
    prereq_calls: int = 0
    prereq_silent: bool = False
    naive_calls: tuple | None = None
    released: tuple = ()


class Family(Protocol):
    name: str
    apps: tuple

    def make(self, rng, params: dict) -> list: ...


def content_hash(task) -> str:
    body = {k: v for k, v in task.items() if k not in HASH_EXCLUDED}
    blob = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _parse_all(calls, what, i):
    for s in calls:
        try:
            parse_call_string(s)
        except (ValueError, SyntaxError) as e:
            return f"turn {i}: unparsable {what} {s!r}: {e}"
    return ""


def _structure(task):
    for k in REQUIRED:
        if k not in task:
            return f"missing key {k}"
    q, gt, kinds, pre = task["question"], task["ground_truth"], task["turn_kinds"], task["prereq_calls"]
    silent = task["prereq_silent"]
    naive = task.get("naive_calls") or [None] * len(q)
    if not (len(q) == len(gt) == len(kinds) == len(pre) == len(silent) == len(naive)) or not q:
        return "question, ground_truth, turn_kinds, prereq_calls, prereq_silent, naive_calls differ in length or are empty"
    for i, (turn, calls, kind, npre) in enumerate(zip(q, gt, kinds, pre)):
        if kind not in TURN_KINDS:
            return f"turn {i}: unknown kind {kind!r}"
        if any(m.get("role") != "user" or not m.get("content") for m in turn):
            return f"turn {i}: needs non-empty user messages"
        if (kind == "stop_correct") != (not calls):
            return f"turn {i}: stop_correct turns, and only they, have empty ground truth"
        if not isinstance(npre, int) or isinstance(npre, bool):
            return f"turn {i}: prereq_calls must be an int"
        if kind == "fixable_prereq" and not 1 <= npre < len(calls):
            return f"turn {i}: a fixable_prereq turn needs prerequisite calls and a call after them"
        if kind != "fixable_prereq" and npre != 0:
            return f"turn {i}: only fixable_prereq turns have prerequisite calls"
        if not isinstance(silent[i], bool) or (silent[i] and kind != "fixable_prereq"):
            return f"turn {i}: prereq_silent must be a bool, and False unless the turn is fixable_prereq"
        if naive[i] is not None:
            if kind != "fixable_prereq" or not naive[i] or not all(isinstance(x, str) for x in naive[i]):
                return f"turn {i}: naive_calls must be None, or non-empty call strings on a fixable_prereq turn"
            why = _parse_all(naive[i], "naive call", i)
            if why:
                return why
        why = _parse_all(calls, "call", i)
        if why:
            return why
    missed = task.get("missed_function") or {}
    for k, names in missed.items():
        if not (isinstance(k, str) and k.isdigit() and 1 <= int(k) < len(q)):
            return f"missed_function: bad turn key {k!r}"
        if not names or not all(isinstance(n, str) for n in names):
            return f"missed_function: turn {k} needs function names"
        for j in range(int(k)):
            for s in gt[j]:
                if parse_call_string(s)[0] in names:
                    return f"turn {j}: calls {s} before it is released at turn {k}"
    for i, turn in enumerate(q):
        if not turn and str(i) not in missed:
            return f"turn {i}: only a turn that releases a withheld function may have no user message"
    return ""


def _run_turn(env, calls):
    return [env.call_string(s) for s in calls]


def _literals(v):
    """Every str / int / float literal inside a call's argument values (bools and None excluded)."""
    if isinstance(v, bool) or v is None:
        return []
    if isinstance(v, (str, int, float)):
        return [v]
    if isinstance(v, dict):
        return [x for w in v.values() for x in _literals(w)]
    if isinstance(v, (list, tuple)):
        return [x for w in v for x in _literals(w)]
    return []


def _occurs(v, texts):
    if isinstance(v, str):
        return any(v in t for t in texts)
    pat = re.compile(r"(?<![\d.])" + re.escape(repr(v)) + r"(?![\d])")
    return any(pat.search(t) for t in texts)


def dependent_values(calls, pre_results, visible):
    """Literal argument values of `calls` that occur in the prerequisite's output (`pre_results`) and in none of the
    texts the model saw before it (`visible`). One-character strings are ignored."""
    out = []
    for s in calls:
        _, pos, kw = parse_call_string(s)
        for v in _literals(list(pos) + list(kw.values())):
            if isinstance(v, str) and len(v) < 2:
                continue
            if _occurs(v, pre_results) and not _occurs(v, visible):
                out.append(v)
    return out


def validate(task) -> tuple:
    """(True, "") if the task is well formed and its ground truth passes; else (False, reason).

    1. Ground truth runs turn by turn on one fresh Env (state carries over) with no is_error on any call.
    2. A second fresh Env replays it, and BFCL's checks (states_equal, responses_contained over the cumulative
       results) pass against the first after every checked turn, as in the agent loop.
    3. For each fixable_prereq turn, a fresh Env at that turn skips exactly its prerequisite calls and runs the rest
       of the turn (or the turn's naive_calls, when given). The first of those calls must error (prereq_silent must
       then be False), or, if it succeeds, the rest must end in a state that differs from the ground truth's
       (prereq_silent must then be True). With naive_calls, a value the later ground-truth calls use must come only
       from the prerequisite's output (see `dependent_values`).
    """
    why = _structure(task)
    if why:
        return False, why
    try:
        gt_env, replay = Env(task), Env(task)
        all_results, turn_results = [], []
        for i, calls in enumerate(task["ground_truth"]):
            gt_res = _run_turn(gt_env, calls)
            turn_results.append([r.text for r in gt_res])
            for s, r in zip(calls, gt_res):
                if r.is_error:
                    return False, f"turn {i}: ground-truth call {s} returned an error: {r.text[:200]}"
            all_results += [r.text for r in _run_turn(replay, calls)]
            if calls:
                ok_state, diffs = states_equal(replay, gt_env)
                ok_resp, missing = responses_contained([r.text for r in gt_res], all_results)
                if not ok_state:
                    return False, f"turn {i}: replay state differs: {diffs}"
                if not ok_resp:
                    return False, f"turn {i}: replay responses missing: {missing[:2]}"
        naive_all = task.get("naive_calls") or [None] * len(task["question"])
        for i, kind in enumerate(task["turn_kinds"]):
            if kind != "fixable_prereq":
                continue
            calls, npre, naive = task["ground_truth"][i], task["prereq_calls"][i], naive_all[i]
            rest = list(naive) if naive is not None else calls[npre:]
            skip, full = Env(task), Env(task)
            for prev in task["ground_truth"][:i]:
                _run_turn(skip, prev)
                _run_turn(full, prev)
            _run_turn(full, calls)
            if skip.call_string(rest[0]).is_error:
                silent = False
            else:
                _run_turn(skip, rest[1:])
                if states_equal(skip, full)[0]:
                    return False, f"turn {i}: skipping the prerequisite calls neither errors nor changes the outcome"
                silent = True
            if silent != task["prereq_silent"][i]:
                return False, f"turn {i}: prereq_silent is {task['prereq_silent'][i]} but skipping gives {silent}"
            if naive is not None:
                visible = [m["content"] for turn in task["question"][:i + 1] for m in turn]
                visible += [t for res in turn_results[:i] for t in res]
                if not dependent_values(calls[npre:], turn_results[i][:npre], visible):
                    return False, f"turn {i}: the later calls use no value that only the prerequisite returns"
    except Exception as e:  # a malformed config or call is an invalid task, not a crash
        return False, f"exception: {type(e).__name__}: {e}"
    return True, ""
