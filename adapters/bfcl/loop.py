"""Agent loop for backstop: Study 3's A0 loop plus a stop gate (arms N0..N3).

When the model replies without a tool call, `backstop.core.decide` accepts the
stop or refuses it with feedback; a refusal keeps the turn going."""
import json
import urllib.error
import urllib.request

from backstop_core.core import ARMS, CallView, Refuse, decide, unresolved_error
from bfcl_env import Env, responses_contained, states_equal, tool_schemas
from canonical import HIGH_STAKES, free_text_only_mismatch, gt_canonical_set, is_wrong_action
from tasks import added_functions, stop_correct_turns

ENDPOINT = "http://localhost:11434/api/chat"
NUM_CTX, TEMP, NUM_PREDICT, MAX_STEPS, TIMEOUT = 12288, 0.2, 1024, 20, 300
NEAR_CTX = NUM_CTX - 256
SYSTEM = ("You are a helpful assistant that completes the user's requests by calling the available functions. "
          "Call functions as needed. When the request is complete, reply briefly without calling a function.")
ADDED_PROMPT = "I have updated some more functions you can choose from. What about now?"


def ollama_chat(model, messages, tools, seed):
    body = {"model": model, "messages": messages, "tools": tools, "stream": False,
            "options": {"temperature": TEMP, "seed": seed, "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT}}
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 500:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            if "token repeat limit reached" in err_body:
                return {"message": {"content": ""}, "repeat_aborted": True, "error": err_body[:300]}
        raise


def _parse_tc(tc):
    fn = tc.get("function", {})
    args = fn.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {"_raw": args}
    if not isinstance(args, dict):
        args = {"_raw": args}
    return fn.get("name", ""), args


def _looks_like_toolcall(text):
    return bool(text) and '"name"' in text and ('"arguments"' in text or '"parameters"' in text)


def _views(calls):
    return [CallView(c["name"], c["executed"], c["is_error"], c["text"]) for c in calls]


def _mechanism(checked, passed, post, refused_name, end_reason):
    """Why a refused turn ended as it did; `post` = executed call records after the first refusal."""
    if checked and passed:  # an unchecked turn (empty ground truth) passes by convention, not by recovering
        return "recovered"
    if any(c["wrong"] for c in post):
        return "different_wrong_action"
    if refused_name and any(c["name"] == refused_name and c["is_error"] for c in post):
        return "same_error_repeated"
    if not post:  # no call after the refusal: "stopped again" only if the turn really ended on a stop
        return "stopped_again" if end_reason == "stop" else "other"
    return "other"


def run_task(task, arm, model, seed, chat=ollama_chat):
    if arm not in ARMS:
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
    for ti, (turn_msgs, gt_turn) in enumerate(zip(task["question"], task["ground_truth"])):
        for m in turn_msgs:
            messages.append({"role": m["role"], "content": m["content"]})
        if ti in added:
            tools = tools + [by_name[n] for n in added[ti]]  # a missing schema raises: never skipped silently
            if not turn_msgs:
                messages.append({"role": "user", "content": ADDED_PROMPT})
        calls, stops, end_reason, final_text, refusals = [], [], "step_cap", "", 0
        first_refusal = refused_name = None  # index into calls at the first refusal; the call it refused
        for step in range(MAX_STEPS):
            try:
                resp = chat(model, messages, tools, seed)
                model_calls += 1
                max_prompt = max(max_prompt, resp.get("prompt_eval_count") or 0)
                near_ctx += (resp.get("prompt_eval_count") or 0) >= NEAR_CTX
                msg = resp["message"]
            except Exception as e:  # network, timeout, malformed body or missing "message": end this turn only
                end_reason, final_text = "call_failed", f"<model call failed: {type(e).__name__}: {e}>"
                break
            tcs = msg.get("tool_calls") or []
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tcs})
            if not tcs:
                views = _views(calls)
                err = unresolved_error(views)
                d = decide(arm, views, refusals)
                refused = isinstance(d, Refuse)
                text = msg.get("content") or ""
                like = _looks_like_toolcall(text)
                text_like += like  # every stop, accepted or refused
                stops.append({"step": step, "trigger": err is not None, "decision": "refuse" if refused else "accept",
                              "reason": None if refused else d.reason, "feedback": d.feedback if refused else None,
                              "text": text[:300], "toolcall_like": like})
                if not refused:
                    end_reason, final_text = "stop", text
                    break
                if first_refusal is None:
                    first_refusal, refused_name = len(calls), err.name if err else None
                refusals += 1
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
        gt_results = [gt_env.call_string(s).text for s in gt_turn]
        fail_reason = None
        if gt_turn:
            ok_state, diffs = states_equal(env, gt_env)
            ok_resp, missing = responses_contained(gt_results, all_results)
            checked, passed = True, ok_state and ok_resp
            if not any(c["executed"] for c in calls):
                passed, fail_reason = False, "empty_turn_model_response"  # BFCL multi_turn:empty_turn_model_response
            elif not ok_state:
                fail_reason = "state_mismatch"
            elif not ok_resp:
                fail_reason = "response_mismatch"
        else:
            checked, passed, diffs, missing = False, True, {}, []
        post = [] if first_refusal is None else [c for c in calls[first_refusal:] if c["executed"]]
        mech = None if first_refusal is None else _mechanism(checked, passed, post, refused_name, end_reason)
        turns.append({"turn": ti, "checked": checked, "pass": passed, "fail_reason": fail_reason, "state_diffs": diffs,
                      "missing": [m[:200] for m in missing], "end_reason": end_reason,
                      "final_text": final_text[:300], "calls": calls,
                      "stops": stops, "refusals": refusals,
                      "trigger_at_first_stop": stops[0]["trigger"] if stops else None,
                      "stop_correct": ti in stop_turns,
                      "refused_then_changed": any(c["changed"] for c in post),
                      "mechanism": mech})
    return {"id": task["id"], "set": task.get("set"), "arm": arm, "model": model, "seed": seed,
            "task_pass": all(t["pass"] for t in turns),
            "first_fail_turn": next((t["turn"] for t in turns if not t["pass"]), None),
            "model_calls": model_calls, "max_prompt_tokens": max_prompt, "near_ctx_steps": near_ctx,
            "text_toolcall_like": text_like, "turns": turns}
