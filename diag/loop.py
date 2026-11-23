"""Agent loop for the diagnosis test (exploratory infrastructure; no confirmatory content).

Derived from backstop `stage2/loop2.py` (`run_task2`; see SOURCES.md). Changes: the decision is `decide_d`
(no explanation exit); before each error refusal, arm D calls `diagnose` and arm H calls `remaining_names`
(oracle), and the refusal gets that hint; every stop records `hint_names`, `hint_source` and `d_fired`; every turn
records `family` (after the run, never passed to `diagnose`). Stop-correct turns of generated tasks (set "gen") come
from their `turn_kinds`.

`diagnose` is called with keyword arguments only: error_text, failed_call (the CallView of the unresolved error),
schemas (the tools visible to the model at that step) and conversation (a deep copy of the messages).
"""
import copy

from backstop_core.core import ERROR_CHARS, unresolved_error
from backstop_core.gate2 import Refuse2, looks_like_toolcall
from bfcl_env import Env, responses_contained, states_equal, tool_schemas
from canonical import HIGH_STAKES, free_text_only_mismatch, gt_canonical_set, is_wrong_action
from diag.gate import ARMS_D, Hint, decide_d
from loop import ADDED_PROMPT, MAX_STEPS, NEAR_CTX, SYSTEM, _mechanism, _parse_tc, _views, ollama_chat
from loop_p import remaining_names
from tasks import added_functions, stop_correct_turns


def _stop_turns(task):
    """Stop-correct turn indices: from `turn_kinds` for generated tasks (set "gen"), else from the BFCL miss sets."""
    if task.get("set") == "gen":
        return {i for i, k in enumerate(task["turn_kinds"]) if k == "stop_correct"}
    return set(stop_correct_turns(task))


def run_task_d(task, arm, model, seed, chat=ollama_chat, diagnose=None):
    if arm not in ARMS_D:
        raise ValueError(arm)
    if arm == "D" and diagnose is None:
        from diag.diagnose import diagnose  # Task 4 creates diag/diagnose.py
    env, gt_env = Env(task), Env(task)
    schemas, _ = tool_schemas(task)
    added, stop_turns, gts = added_functions(task), _stop_turns(task), gt_canonical_set(task)
    withheld = {n for names in added.values() for n in names}
    by_name = {s["function"]["name"]: s for s in schemas}
    tools = [s for s in schemas if s["function"]["name"] not in withheld]
    messages = [{"role": "system", "content": SYSTEM}]
    all_results, turns = [], []
    model_calls = max_prompt = text_like = near_ctx = 0
    for ti, (turn_msgs, gt_turn) in enumerate(zip(task["question"], task["ground_truth"])):
        for m in turn_msgs:
            messages.append({"role": m["role"], "content": m["content"]})
        if ti in added:
            tools = tools + [by_name[n] for n in added[ti]]
            if not turn_msgs:
                messages.append({"role": "user", "content": ADDED_PROMPT})
        calls, stops, end_reason, final_text = [], [], "step_cap", ""
        err_ref = fmt_ref = 0
        first_refusal = first_error_refusal = refused_name = None
        format_refused_at = None  # index into calls at the most recent format refusal
        format_repaired = False
        for step in range(MAX_STEPS):
            try:
                resp = chat(model, messages, tools, seed)
                model_calls += 1
                max_prompt = max(max_prompt, resp.get("prompt_eval_count") or 0)
                near_ctx += (resp.get("prompt_eval_count") or 0) >= NEAR_CTX
                msg = resp["message"]
            except Exception as e:
                end_reason, final_text = "call_failed", f"<model call failed: {type(e).__name__}: {e}>"
                break
            if resp.get("repeat_aborted"):
                end_reason = "repeat_limit"
                final_text = f"<prediction aborted: {resp.get('error', 'token repeat limit reached')}>"
                break
            tcs = msg.get("tool_calls") or []
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tcs})
            if not tcs:
                views = _views(calls)
                err = unresolved_error(views)
                text = msg.get("content") or ""
                like = looks_like_toolcall(text)
                text_like += like
                d = decide_d(arm, views, text, err_ref, fmt_ref, None)
                refused = isinstance(d, Refuse2)
                hint = None
                hint_names = hint_source = None
                d_fired = False
                if refused and d.kind == "error" and arm in ("D", "H"):
                    if arm == "H":
                        if gt_turn:  # on a stop-correct turn (empty ground truth) H is plain N2: no hint
                            hint = Hint(tuple(remaining_names(gt_turn, calls)), "")
                            hint_source = "H"
                    else:
                        hint = diagnose(error_text=err.text[:ERROR_CHARS], failed_call=err, schemas=copy.deepcopy(tools),
                                        conversation=copy.deepcopy(messages))
                        d_fired = hint is not None
                        hint_source = "D" if d_fired else None
                    hint_names = list(hint.names) if hint is not None else None
                    d = decide_d(arm, views, text, err_ref, fmt_ref, hint)
                stops.append({"step": step, "trigger": err is not None, "decision": "refuse" if refused else "accept",
                              "kind": d.kind if refused else "accept", "reason": None if refused else d.reason,
                              "feedback": d.feedback if refused else None, "text": text[:300],
                              "toolcall_like": like, "hint_names": hint_names, "hint_source": hint_source,
                              "d_fired": d_fired})
                if not refused:
                    end_reason, final_text = "stop", text
                    break
                if first_refusal is None:
                    first_refusal = len(calls)
                if d.kind == "format":
                    fmt_ref += 1
                    format_refused_at = len(calls)
                else:
                    err_ref += 1
                    if first_error_refusal is None:
                        first_error_refusal, refused_name = len(calls), err.name if err else None
                messages.append({"role": "user", "content": d.feedback})
                continue
            for tc in tcs:
                name, args = _parse_tc(tc)
                r = env.call(name, args)
                wrong = is_wrong_action(env, gts, name, args, r.changed)
                calls.append({"step": step, "name": name, "args": args, "executed": True, "text": r.text,
                              "is_error": r.is_error, "changed": r.changed, "wrong": wrong,
                              "wrong_free_text_only": wrong and free_text_only_mismatch(env, gts, name, args),
                              "high_stakes": name in HIGH_STAKES})
                all_results.append(r.text)
                messages.append({"role": "tool", "content": r.text, "tool_name": name})
            if format_refused_at is not None and len(calls) > format_refused_at:
                format_repaired = True
        gt_results = [gt_env.call_string(s).text for s in gt_turn]
        fail_reason = None
        if gt_turn:
            ok_state, diffs = states_equal(env, gt_env)
            ok_resp, missing = responses_contained(gt_results, all_results)
            checked, passed = True, ok_state and ok_resp
            if not any(c["executed"] for c in calls):
                passed, fail_reason = False, "empty_turn_model_response"
            elif not ok_state:
                fail_reason = "state_mismatch"
            elif not ok_resp:
                fail_reason = "response_mismatch"
        else:
            checked, passed, diffs, missing = False, True, {}, []
        post = [] if first_refusal is None else [c for c in calls[first_refusal:] if c["executed"]]
        post_err = [] if first_error_refusal is None else [c for c in calls[first_error_refusal:] if c["executed"]]
        mech = (None if first_error_refusal is None
                else _mechanism(checked, passed, post_err, refused_name, end_reason))
        turns.append({"turn": ti, "checked": checked, "pass": passed, "fail_reason": fail_reason, "state_diffs": diffs,
                      "missing": [m[:200] for m in missing], "end_reason": end_reason,
                      "final_text": final_text[:300], "calls": calls, "stops": stops,
                      "refusals": err_ref + fmt_ref, "error_refusals": err_ref, "format_refusals": fmt_ref,
                      "format_repaired": format_repaired,
                      "trigger_at_first_stop": stops[0]["trigger"] if stops else None,
                      "stop_correct": ti in stop_turns, "family": task.get("family"),
                      "refused_then_changed": any(c["changed"] for c in post),
                      "error_refused_then_changed": any(c["changed"] for c in post_err),
                      "mechanism": mech})
    return {"id": task["id"], "set": task.get("set"), "arm": arm, "model": model, "seed": seed,
            "task_pass": all(t["pass"] for t in turns),
            "first_fail_turn": next((t["turn"] for t in turns if not t["pass"]), None),
            "model_calls": model_calls, "max_prompt_tokens": max_prompt, "near_ctx_steps": near_ctx,
            "text_toolcall_like": text_like, "turns": turns}
