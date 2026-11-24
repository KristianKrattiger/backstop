"""Exploratory follow-up (Option 2): Hint-gated stop gate (`D_only`).

EXPLORATORY ONLY — lives under extension/, never edits any frozen file, and never alters the
registered confirmatory verdict in study/RESULTS.md.

Motivation: Post-hoc G2 breakdown across all three model families (qwen2.5:7b, ministral-3:8b,
gemma4:e4b) showed that arm D's no-hint N2 fallback turns produced ~0.17-0.18 wrong actions/call
uniformly, while hint-fired turns were 1.7x-8.7x cleaner (0.061, 0.108, 0.020).

Rule (`D_only`): Identical to arm D in diag/loop.py, EXCEPT when an unresolved-error stop occurs
and `diagnose(...)` returns `None`, `D_only` ACCEPTS the stop (`Accept2("no_hint")`) instead of
falling back to plain N2 refusal. Format repair (toolcall-like text stops) remains active as in
all arms (N0, N2, D, H).
"""
import argparse
import copy
import json
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backstop_core.core import ERROR_CHARS, unresolved_error  # noqa: E402
from backstop_core.gate2 import Accept2, Refuse2, looks_like_toolcall  # noqa: E402
from bfcl_env import Env, responses_contained, states_equal, tool_schemas  # noqa: E402
from canonical import HIGH_STAKES, free_text_only_mismatch, gt_canonical_set, is_wrong_action  # noqa: E402
from diag.branch import SharedChat  # noqa: E402
from diag.diagnose import diagnose as default_diagnose  # noqa: E402
from diag.gate import decide_d  # noqa: E402
from diag.loop import _stop_turns, run_task_d  # noqa: E402
from extension.run_ext import ext_ollama_chat  # noqa: E402
from loop import ADDED_PROMPT, MAX_STEPS, NEAR_CTX, SYSTEM, _mechanism, _parse_tc, _views  # noqa: E402
from study import analyze as an  # noqa: E402
from study import runlib as rl  # noqa: E402
from study import smoke_report as sr  # noqa: E402
from tasks import added_functions  # noqa: E402

HINT_ONLY_RUNS = os.path.join(ROOT, "extension", "hint_only_runs")


def run_task_d_only(task, arm, model, seed, chat=ext_ollama_chat, diagnose=None):
    """Run one task under arm `D_only` (or delegate to `run_task_d` for N0/N2/D/H)."""
    if arm != "D_only":
        return run_task_d(task, arm, model, seed, chat=chat, diagnose=diagnose)
    if diagnose is None:
        diagnose = default_diagnose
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
        format_refused_at = None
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
                d = decide_d("D", views, text, err_ref, fmt_ref, None)
                refused = isinstance(d, Refuse2)
                hint = None
                hint_names = hint_source = None
                d_fired = False
                if refused and d.kind == "error":
                    hint = diagnose(
                        error_text=err.text[:ERROR_CHARS],
                        failed_call=err,
                        schemas=copy.deepcopy(tools),
                        conversation=copy.deepcopy(messages),
                    )
                    if hint is not None:
                        d_fired = True
                        hint_source = "D"
                        hint_names = list(hint.names)
                        d = decide_d("D", views, text, err_ref, fmt_ref, hint)
                    else:
                        # Hint-gated difference: accept the stop instead of falling back to plain N2.
                        d = Accept2("no_hint")
                        refused = False
                stops.append({
                    "step": step, "trigger": err is not None,
                    "decision": "refuse" if refused else "accept",
                    "kind": d.kind if refused else "accept",
                    "reason": None if refused else d.reason,
                    "feedback": d.feedback if refused else None,
                    "text": text[:300], "toolcall_like": like,
                    "hint_names": hint_names, "hint_source": hint_source, "d_fired": d_fired,
                })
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
                calls.append({
                    "step": step, "name": name, "args": args, "executed": True, "text": r.text,
                    "is_error": r.is_error, "changed": r.changed, "wrong": wrong,
                    "wrong_free_text_only": wrong and free_text_only_mismatch(env, gts, name, args),
                    "high_stakes": name in HIGH_STAKES,
                })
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
        turns.append({
            "turn": ti, "checked": checked, "pass": passed, "fail_reason": fail_reason,
            "state_diffs": diffs, "missing": [m[:200] for m in missing], "end_reason": end_reason,
            "final_text": final_text[:300], "calls": calls, "stops": stops,
            "refusals": err_ref + fmt_ref, "error_refusals": err_ref, "format_refusals": fmt_ref,
            "format_repaired": format_repaired,
            "trigger_at_first_stop": stops[0]["trigger"] if stops else None,
            "stop_correct": ti in stop_turns, "family": task.get("family"),
            "refused_then_changed": any(c["changed"] for c in post),
            "error_refused_then_changed": any(c["changed"] for c in post_err),
            "mechanism": mech,
        })
    return {
        "id": task["id"], "set": task.get("set"), "arm": "D_only", "model": model, "seed": seed,
        "task_pass": all(t["pass"] for t in turns),
        "first_fail_turn": next((t["turn"] for t in turns if not t["pass"]), None),
        "model_calls": model_calls, "max_prompt_tokens": max_prompt, "near_ctx_steps": near_ctx,
        "text_toolcall_like": text_like, "turns": turns,
    }


def _index_cache(path):
    """Index a read-only SharedChat JSONL store by task_id -> {key: response}."""
    idx = defaultdict(dict)
    if not path or not os.path.exists(path):
        return idx
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            tid = row.get("task_id")
            if tid is not None and "key" in row and "response" in row:
                idx[tid][row["key"]] = row["response"]
    return idx


def cmd_run(args):
    os.makedirs(args.out_dir, exist_ok=True)
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    slug = args.model.replace(":", "-")
    with open(args.pool, encoding="utf-8") as f:
        tasks = [json.loads(line) for line in f if line.strip()]
    tasks = tasks[args.offset: args.offset + args.limit] if args.limit else tasks[args.offset:]

    base_idx = _index_cache(args.base_cache) if args.base_cache else defaultdict(dict)
    store_path = os.path.join(args.out_dir, f"responses_{slug}_s{args.seed}.jsonl")
    own_idx = _index_cache(store_path)

    out_paths = {arm: os.path.join(args.out_dir, f"{slug}_{arm}_s{args.seed}.jsonl") for arm in arms}
    done = {}
    for arm, p in out_paths.items():
        rl._repair(p, lambda m: print(m, flush=True))
        done[arm] = rl._done(p, args.seed)

    rl.check_ollama(args.model)
    shared = SharedChat(ext_ollama_chat, store_path=store_path)

    total = len(tasks) * len(arms)
    completed = sum(len(done[a] & {t["id"] for t in tasks}) for a in arms)
    print(f"[hint_only] start model={args.model} arms={arms} tasks={len(tasks)} "
          f"(offset={args.offset}) already_done={completed}/{total} base_cache_tasks={len(base_idx)}",
          flush=True)

    fresh_tasks = 0
    for ti, task in enumerate(tasks, 1):
        tid = task["id"]
        todo = [a for a in rl.arm_order(arms, args.seed, tid) if tid not in done[a]]
        if not todo:
            continue
        shared.start_task(tid)
        if tid in base_idx:
            shared.cache.update(base_idx[tid])
        if tid in own_idx:
            shared.cache.update(own_idx[tid])
        order = rl.arm_order(arms, args.seed, tid)
        for arm in todo:
            rec, extra = rl.execute_run(
                run_task_d_only, task, arm, args.model, args.seed,
                chat=ext_ollama_chat, say=lambda m: print(m, flush=True),
                shared=shared, order=order,
            )
            with open(out_paths[arm], "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, default=str) + "\n")
                f.flush()
            done[arm].add(tid)
            completed += 1
            if rec.get("fresh_calls", 0) > 0:
                fresh_tasks += 1
                print(f"{rl._now()} [{args.model} {arm} s{args.seed}] {completed}/{total} {tid} "
                      f"pass={rec['task_pass']} calls={rec['model_calls']}{extra} {rec['elapsed_s']:.0f}s",
                      flush=True)
        if ti % 100 == 0 or ti == len(tasks):
            print(f"{rl._now()} [progress] {ti}/{len(tasks)} tasks ({completed}/{total} runs, "
                  f"{fresh_tasks} fresh-GPU runs)", flush=True)
    print(f"[hint_only] complete: {completed}/{total} runs ({fresh_tasks} required fresh GPU calls)", flush=True)


def _exec_full(rec):
    out = []
    for t in rec["turns"]:
        fired_any = any(s.get("d_fired") for s in t.get("stops", []))
        refused_any = t.get("error_refusals", 0) > 0 or t.get("refusals", 0) > 0
        for c in t["calls"]:
            if not c["executed"]:
                continue
            out.append({
                "key": (t["turn"], c["name"], json.dumps(c["args"], sort_keys=True, default=str)),
                "wrong": bool(c["wrong"]),
                "high_stakes": bool(c.get("high_stakes")),
                "fired_in_turn": fired_any,
                "refused_in_turn": refused_any,
            })
    return out


def _post_fork(ra, rz):
    a, z = _exec_full(ra), _exec_full(rz)
    k = 0
    while k < len(a) and k < len(z) and a[k]["key"] == z[k]["key"]:
        k += 1
    return a[k:], z[k:]


def compare_d_only(label, base_runs_dir, d_only_path, pool_path, model, limit=None):
    base_recs = an.load_runs(base_runs_dir, model)
    A = sr.by_arm(base_recs)
    with open(d_only_path, encoding="utf-8") as f:
        do_recs = [json.loads(line) for line in f if line.strip()]
    if limit:
        ids = [r["id"] for r in A["N0"][:limit]]
        idset = set(ids)
        A = {k: [r for r in v if r["id"] in idset] for k, v in A.items()}
        do_recs = [r for r in do_recs if r["id"] in idset]
    else:
        idset = {r["id"] for r in A["N0"]} & {r["id"] for r in do_recs}
        A = {k: [r for r in v if r["id"] in idset] for k, v in A.items()}
        do_recs = [r for r in do_recs if r["id"] in idset]

    tasks = sr.load_task_map(pool_path, {r["id"] for r in A["N0"]})
    # Run registered metrics with D_only aliased to "D" for direct apples-to-apples comparison
    syn = list(A["N0"]) + list(A["N2"]) + [dict(r, arm="D") for r in do_recs]
    if "H" in A:
        syn += list(A["H"])
    R_do = an.analyze(syn, tasks)
    R_d = an.analyze(list(A["N0"]) + list(A["N2"]) + list(A["D"]) + list(A.get("H", [])), tasks)

    m_do_n2 = an._mcnemar(do_recs, A["N2"])
    m_do_d = an._mcnemar(do_recs, A["D"])

    # Post-fork call-volume & wrong-rate stats
    pf = {}
    for name, recs in (("D", A["D"]), ("D_only", do_recs)):
        ac = zc = aw = zw = ahs = zhs = forked = a_only = 0
        for ra, rz in an._paired(recs, A["N0"]):
            sa, sz = _post_fork(ra, rz)
            if sa or sz:
                forked += 1
            if sa and not sz:
                a_only += 1
            ac += len(sa); zc += len(sz)
            aw += sum(c["wrong"] for c in sa); zw += sum(c["wrong"] for c in sz)
            ahs += sum(c["wrong"] and c["high_stakes"] for c in sa)
            zhs += sum(c["wrong"] and c["high_stakes"] for c in sz)
        pf[name] = (ac, zc, aw, zw, ahs, zhs, forked, a_only)

    L = []
    P = L.append
    n = len(do_recs)
    r1_do, r2_do = R_do["h1"], R_do["h2"]
    p1_do, p2_do = R_do["holm"]
    g1v, g1u, g1ok = R_do["g1"]
    g2v, g2p95, g2ok = R_do["g2"]
    r2_d = R_d["h2"]
    g2v_d, g2p95_d, _ = R_d["g2"]

    P(f"=== {label} (model={model}, N={n}) ===")
    P(f"  D_only Verdict: {R_do['verdict']} (H1={'pass' if R_do['h1_ok'] else 'fail'}, "
      f"H2={'pass' if R_do['h2_ok'] else 'fail'}, G1={'pass' if g1ok else 'fail'}, "
      f"G2={'pass' if g2ok else 'fail'})")
    P(f"  H2 task success (full-population paired):")
    P(f"    N0     : {r2_d['k_N0']}/{n} = {r2_d['k_N0']/n:.3f}")
    P(f"    N2     : {m_do_n2['k_b']}/{n} = {m_do_n2['k_b']/n:.3f}")
    P(f"    D      : {r2_d['k_D']}/{n} = {r2_d['k_D']/n:.3f}  (vs N0: b={r2_d['b']}, c={r2_d['c']})")
    P(f"    D_only : {r2_do['k_D']}/{n} = {r2_do['k_D']/n:.3f}  (vs N0: b={r2_do['b']}, c={r2_do['c']}, Holm p={p2_do:.4f})")
    P(f"    D_only vs N2: b={m_do_n2['b']}, c={m_do_n2['c']} (one-sided p={m_do_n2['p']:.4f})")
    P(f"    D_only vs D : D_only-only={m_do_d['b']}, D-only={m_do_d['c']}")
    P(f"  H1 recovery (NOTE: D_only refuses only hint-fired stops, changing denominator):")
    P(f"    D_only {r1_do['k_D']}/{r1_do['n_D']} = {r1_do['r_D']:.3f} (lb {r1_do['lb_D']:.3f}) "
      f"vs N2 {r1_do['k_N2']}/{r1_do['n_N2']} = {r1_do['r_N2']:.3f} (Holm p={p1_do:.4f})")
    P(f"  G1 pushed stops (stop-correct turns refused then changed):")
    P(f"    D      : {R_d['g1'][0]:.4f} (Wilson upper {R_d['g1'][1]:.4f})")
    P(f"    D_only : {g1v:.4f} (Wilson upper {g1u:.4f} vs 0.1390 -> {'HOLDS' if g1ok else 'fails'})")
    P(f"  G2 post-fork wrong actions vs N0 (ceiling 1.744):")
    ac, zc, aw, zw, ahs, zhs, forked, a_only = pf["D"]
    P(f"    D      : wrong {aw} vs {zw}, ratio {g2v_d:.3f} (p95 {g2p95_d:.3f}) | "
      f"calls {ac} vs {zc} ({ac/zc if zc else float('inf'):.2f}x), rate {aw/ac if ac else 0:.4f} vs {zw/zc if zc else 0:.4f} | "
      f"high_stakes {ahs} vs {zhs} | forked={forked}")
    ac, zc, aw, zw, ahs, zhs, forked, a_only = pf["D_only"]
    g2r = R_do["g2r"]
    P(f"    D_only : wrong {aw} vs {zw}, ratio {g2v:.3f} (p95 {g2p95:.3f} -> {'HOLDS' if g2ok else 'fails'}) | "
      f"calls {ac} vs {zc} ({ac/zc if zc else float('inf'):.2f}x), rate {aw/ac if ac else 0:.4f} vs {zw/zc if zc else 0:.4f} | "
      f"high_stakes {ahs} vs {zhs} | forked={forked} (N0=0 calls in {a_only})")
    P(f"    D_only G2 robust: LOTO [{g2r['loto'][0]:.3f}, {g2r['loto'][1]:.3f}], "
      f"McNemar any-wrong D_only-only={g2r['b']}, N0-only={g2r['c']} (p={g2r['p']:.4f})")
    # Whole-task wrong action counts
    wt_n0 = sum(c["wrong"] for r in A["N0"] for c in _exec_full(r))
    wt_d = sum(c["wrong"] for r in A["D"] for c in _exec_full(r))
    wt_do = sum(c["wrong"] for r in do_recs for c in _exec_full(r))
    P(f"  Whole-task wrong actions: N0={wt_n0}, D={wt_d} ({wt_d/wt_n0:.3f}x), D_only={wt_do} ({wt_do/wt_n0:.3f}x)")
    return "\n".join(L) + "\n"


def cmd_analyze(args):
    text = compare_d_only(args.label, args.base_runs, args.d_only_file, args.pool, args.model, args.limit)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print(text, end="")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    rp = sub.add_parser("run")
    rp.add_argument("--pool", required=True)
    rp.add_argument("--model", required=True)
    rp.add_argument("--arms", default="D_only")
    rp.add_argument("--seed", type=int, default=1)
    rp.add_argument("--offset", type=int, default=0)
    rp.add_argument("--limit", type=int, default=None)
    rp.add_argument("--base-cache", default=None)
    rp.add_argument("--out-dir", default=HINT_ONLY_RUNS)
    rp.set_defaults(fn=cmd_run)

    ap2 = sub.add_parser("analyze")
    ap2.add_argument("--label", required=True)
    ap2.add_argument("--base-runs", required=True)
    ap2.add_argument("--d-only-file", required=True)
    ap2.add_argument("--pool", required=True)
    ap2.add_argument("--model", required=True)
    ap2.add_argument("--limit", type=int, default=None)
    ap2.add_argument("--out", default=None)
    ap2.set_defaults(fn=cmd_analyze)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
