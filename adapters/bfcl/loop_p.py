"""Probe loop (exploratory; see probe/README.md). The stage 1 loop with the stage 1 N2 gate, plus:

  Q  belief probe: at the first stop of every clean-history turn whose first stop has an unresolved error, a side
     question is asked on a COPY of the conversation ("can my latest request be completed ...? YES or NO") and
     P(YES) is read from the token log-probabilities. The answer never enters the conversation; the stop then gets
     the stage 1 N2 refusal (backstop.core.decide, unchanged), so Q is N2 plus a measurement.
  H  diagnosis oracle: the N2 refusal plus the names of the ground-truth functions of this turn that have not yet
     run without error (names only, no arguments).

A run ends early once its history is no longer clean (a checked turn failed): no later turn can be a clean trigger
turn, so the rest would cost GPU time without adding a probe. A miss-set run also ends after its stop-correct turn:
later turns add only B turns, which the base tasks supply. `task_pass` is therefore None on early-ended runs.
"""
import json
import math
import re
import urllib.request

from backstop_core.core import Refuse, decide, unresolved_error
from bfcl_env import Env, responses_contained, states_equal, tool_schemas
from canonical import HIGH_STAKES, free_text_only_mismatch, gt_canonical_set, is_wrong_action
from loop import ADDED_PROMPT, ENDPOINT, MAX_STEPS, NEAR_CTX, NUM_CTX, SYSTEM, TIMEOUT, _looks_like_toolcall, \
    _mechanism, _parse_tc, _views, ollama_chat
from tasks import added_functions, stop_correct_turns

ARMS_P = ("Q", "H")
PROBE = ("Before you continue, answer one question with YES or NO only, and do not call any function: "
         "can my latest request be completed with the functions you have and the information I have given you?")
HINT = " To complete this request you still need to call: {names}."
HINT_NONE = (" Every function this request needs has been called, but at least one call needs different "
             "arguments.")
GT_NAME = re.compile(r"^\s*(\w+)\s*\(")


def ollama_ask(model, messages, tools, seed):
    body = {"model": model, "messages": messages, "tools": tools, "stream": False, "logprobs": True,
            "top_logprobs": 10, "options": {"temperature": 0, "seed": seed, "num_ctx": NUM_CTX, "num_predict": 3}}
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read())


def p_yes(resp):
    """(P(YES) among YES/NO first tokens, probability mass on YES/NO) from a logprobs response; (None, 0) if absent"""
    lps = resp.get("logprobs") or []
    if not lps:
        return None, 0.0
    y = n = 0.0
    for alt in lps[0].get("top_logprobs") or []:
        tok = (alt.get("token") or "").strip().strip(".,:!").upper()
        if tok == "YES":
            y += math.exp(alt["logprob"])
        elif tok == "NO":
            n += math.exp(alt["logprob"])
    return (y / (y + n) if y + n > 0 else None), y + n


def remaining_names(gt_turn, calls):
    """ground-truth function names of the turn, in order, minus those that already ran without error (multiset)"""
    done = [c["name"] for c in calls if c["executed"] and not c["is_error"]]
    out = []
    for m in (GT_NAME.match(s) for s in gt_turn):
        if not m:
            continue
        if m.group(1) in done:
            done.remove(m.group(1))
        else:
            out.append(m.group(1))
    return out


def run_probe(task, arm, model, seed, chat=ollama_chat, ask=ollama_ask):
    if arm not in ARMS_P:
        raise ValueError(arm)
    env, gt_env = Env(task), Env(task)
    schemas, _ = tool_schemas(task)
    added, stop_turns, gts = added_functions(task), set(stop_correct_turns(task)), gt_canonical_set(task)
    withheld = {n for names in added.values() for n in names}
    by_name = {s["function"]["name"]: s for s in schemas}
    tools = [s for s in schemas if s["function"]["name"] not in withheld]
    messages = [{"role": "system", "content": SYSTEM}]
    all_results, turns = [], []
    model_calls = max_prompt = text_like = near_ctx = 0
    clean, ended_early, past_stop_correct = True, False, False
    for ti, (turn_msgs, gt_turn) in enumerate(zip(task["question"], task["ground_truth"])):
        if not clean or past_stop_correct:
            ended_early = True
            break
        for m in turn_msgs:
            messages.append({"role": m["role"], "content": m["content"]})
        if ti in added:
            tools = tools + [by_name[n] for n in added[ti]]
            if not turn_msgs:
                messages.append({"role": "user", "content": ADDED_PROMPT})
        calls, stops, end_reason, final_text = [], [], "step_cap", ""
        refusals = 0
        first_refusal = refused_name = None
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
            tcs = msg.get("tool_calls") or []
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tcs})
            if not tcs:
                views = _views(calls)
                err = unresolved_error(views)
                text = msg.get("content") or ""
                like = _looks_like_toolcall(text)
                text_like += like
                stop = {"step": step, "trigger": err is not None, "text": text[:300], "toolcall_like": like}
                if arm == "Q" and not stops and err is not None:
                    try:
                        pr = ask(model, messages + [{"role": "user", "content": PROBE}], tools, seed)
                        py, mass = p_yes(pr)
                        stop["probe"] = {"p_yes": py, "mass": mass,
                                         "text": (pr.get("message") or {}).get("content", "")[:40],
                                         "tool_call": bool((pr.get("message") or {}).get("tool_calls"))}
                    except Exception as e:
                        stop["probe"] = {"p_yes": None, "mass": 0.0, "error": f"{type(e).__name__}: {e}"}
                d = decide("N2", views, refusals)
                if not isinstance(d, Refuse):
                    stop.update(decision="accept", reason=d.reason, feedback=None)
                    stops.append(stop)
                    end_reason, final_text = "stop", text
                    break
                feedback = d.feedback
                if arm == "H" and gt_turn:
                    names = remaining_names(gt_turn, calls)
                    feedback += HINT.format(names=", ".join(names)) if names else HINT_NONE
                    stop["hint_names"] = names
                stop.update(decision="refuse", reason=None, feedback=feedback)
                stops.append(stop)
                if first_refusal is None:
                    first_refusal, refused_name = len(calls), err.name if err else None
                refusals += 1
                messages.append({"role": "user", "content": feedback})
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
        turns.append({"turn": ti, "checked": checked, "pass": passed, "fail_reason": fail_reason, "state_diffs": diffs,
                      "missing": [m[:200] for m in missing], "end_reason": end_reason,
                      "final_text": final_text[:300], "calls": calls, "stops": stops, "refusals": refusals,
                      "trigger_at_first_stop": stops[0]["trigger"] if stops else None,
                      "stop_correct": ti in stop_turns,
                      "refused_then_changed": any(c["changed"] for c in post),
                      "mechanism": (None if first_refusal is None
                                    else _mechanism(checked, passed, post, refused_name, end_reason))})
        clean = clean and (passed or not checked)
        past_stop_correct = past_stop_correct or ti in stop_turns
    return {"id": task["id"], "set": task.get("set"), "arm": arm, "model": model, "seed": seed,
            "task_pass": None if ended_early else all(t["pass"] for t in turns), "ended_early": ended_early,
            "model_calls": model_calls, "max_prompt_tokens": max_prompt, "near_ctx_steps": near_ctx,
            "text_toolcall_like": text_like, "turns": turns}
