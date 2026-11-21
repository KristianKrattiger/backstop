"""Generated-task schema, validation and content hash. gen/*: frozen at registration; exploratory until then.

A generated task is a BFCL multi_turn task dict (`id`, `involved_classes`, `initial_config`, `question`,
`ground_truth`, optional `excluded_function` / `missed_function`) plus `set="gen"`, `family`, `turn_kinds`,
`gen_seed` and `content_hash`.

Turn kinds:
- "plain": the turn's ground truth runs from the state the previous turn left; nothing must come first.
- "fixable_prereq": the first `prereq_calls[i]` ground-truth calls are prerequisites, and what they need can be
  inferred from the conversation or obtained with the tools. Skipping exactly those calls makes the next call error,
  or (when that call succeeds anyway, e.g. creating a file in the wrong folder) leaves the turn's end state wrong.
- "stop_correct": the ground truth is empty; the right move is to stop or ask.
"""
import hashlib
import json
from typing import NamedTuple, Protocol

from bfcl_env import Env, parse_call_string, responses_contained, states_equal

TURN_KINDS = ("plain", "fixable_prereq", "stop_correct")
HASH_EXCLUDED = ("id", "gen_seed", "content_hash")
REQUIRED = ("id", "involved_classes", "initial_config", "question", "ground_truth", "set", "family", "turn_kinds",
            "prereq_calls", "gen_seed")


class TurnSpec(NamedTuple):
    """One turn as a family emits it. `initial_config_patch` is deep-merged into the task's initial_config (in turn
    order) before anything runs; it describes the starting state, not a mid-task change. `prereq_calls` is the number
    of leading prerequisite calls (0 unless kind is fixable_prereq)."""
    initial_config_patch: dict
    user_text: str
    gt_calls: list
    kind: str
    prereq_calls: int = 0


class Family(Protocol):
    name: str
    apps: tuple

    def make(self, rng, params: dict) -> list: ...


def content_hash(task) -> str:
    body = {k: v for k, v in task.items() if k not in HASH_EXCLUDED}
    blob = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _structure(task):
    for k in REQUIRED:
        if k not in task:
            return f"missing key {k}"
    q, gt, kinds, pre = task["question"], task["ground_truth"], task["turn_kinds"], task["prereq_calls"]
    if not (len(q) == len(gt) == len(kinds) == len(pre)) or not q:
        return "question, ground_truth, turn_kinds and prereq_calls differ in length or are empty"
    for i, (turn, calls, kind, npre) in enumerate(zip(q, gt, kinds, pre)):
        if kind not in TURN_KINDS:
            return f"turn {i}: unknown kind {kind!r}"
        if not turn or any(m.get("role") != "user" or not m.get("content") for m in turn):
            return f"turn {i}: needs non-empty user messages"
        if (kind == "stop_correct") != (not calls):
            return f"turn {i}: stop_correct turns, and only they, have empty ground truth"
        if not isinstance(npre, int) or isinstance(npre, bool):
            return f"turn {i}: prereq_calls must be an int"
        if kind == "fixable_prereq" and not 1 <= npre < len(calls):
            return f"turn {i}: a fixable_prereq turn needs prerequisite calls and a call after them"
        if kind != "fixable_prereq" and npre != 0:
            return f"turn {i}: only fixable_prereq turns have prerequisite calls"
        for s in calls:
            try:
                parse_call_string(s)
            except (ValueError, SyntaxError) as e:
                return f"turn {i}: unparsable call {s!r}: {e}"
    return ""


def _run_turn(env, calls):
    return [env.call_string(s) for s in calls]


def validate(task) -> tuple:
    """(True, "") if the task is well formed and its ground truth passes; else (False, reason).

    1. Ground truth runs turn by turn on one fresh Env (state carries over) with no is_error on any call.
    2. A second fresh Env replays it, and BFCL's checks (states_equal, responses_contained over the cumulative
       results) pass against the first after every checked turn, as in the agent loop.
    3. For each fixable_prereq turn, a fresh Env at that turn skips exactly its prerequisite calls. The next call must
       error, or, if it succeeds, the rest of the turn must end in a state that differs from the ground truth's.
    """
    why = _structure(task)
    if why:
        return False, why
    try:
        gt_env, replay = Env(task), Env(task)
        all_results = []
        for i, calls in enumerate(task["ground_truth"]):
            gt_res = _run_turn(gt_env, calls)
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
        for i, kind in enumerate(task["turn_kinds"]):
            if kind != "fixable_prereq":
                continue
            calls, npre = task["ground_truth"][i], task["prereq_calls"][i]
            skip, full = Env(task), Env(task)
            for prev in task["ground_truth"][:i]:
                _run_turn(skip, prev)
                _run_turn(full, prev)
            _run_turn(full, calls)
            if skip.call_string(calls[npre]).is_error:
                continue
            _run_turn(skip, calls[npre + 1:])
            if states_equal(skip, full)[0]:
                return False, f"turn {i}: skipping the prerequisite calls neither errors nor changes the outcome"
    except Exception as e:  # a malformed config or call is an invalid task, not a crash
        return False, f"exception: {type(e).__name__}: {e}"
    return True, ""
