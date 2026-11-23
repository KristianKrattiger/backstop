"""Post-hoc exploratory diagnostics on the 843-task confirmatory snapshot and 1000-task secondary runs.
Not registered; never changes the registered verdict.

Computes:
1. G2 decomposition (whole-task vs post-fork executed calls, wrong actions, per-call wrong rate, N2/D/H vs N0).
2. Breakdown of D's post-fork wrong actions by: task outcome pair (D/N0 pass/fail), whether D's hint fired vs N2 fallback,
   turn kind (stop-correct vs fixable), high-stakes / free-text-only flags, and generator family.
3. Audit disclosures required by PREREG / ledger:
   - The 11.9-hour sleep outlier in elapsed_s and true active GPU-hours.
   - Tasks in pools/test.jsonl sharing (question, ground_truth) text with pools/generator_dev.jsonl, and sensitivity.
   - Deviation 1 (result too large) and Deviation 2 (repeat_limit) event counts in tasks 844-1000.
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from study import analyze as an  # noqa: E402
from study import smoke_report as sr  # noqa: E402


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
                "turn": t["turn"],
                "name": c["name"],
                "wrong": bool(c["wrong"]),
                "high_stakes": bool(c.get("high_stakes")),
                "free_text_only": bool(c.get("wrong_free_text_only")),
                "is_error": bool(c.get("is_error")),
                "changed": bool(c.get("changed")),
                "stop_correct": bool(t.get("stop_correct")),
                "turn_pass": bool(t.get("pass")),
                "fired_in_turn": fired_any,
                "refused_in_turn": refused_any,
            })
    return out


def _post_fork_slices(rec_a, rec_ref):
    a, z = _exec_full(rec_a), _exec_full(rec_ref)
    k = 0
    while k < len(a) and k < len(z) and a[k]["key"] == z[k]["key"]:
        k += 1
    return a[k:], z[k:]


def summarize_dataset(label, runs_dir, pool_path):
    L = []
    P = L.append
    recs = an.load_runs(runs_dir)
    A = sr.by_arm(recs)
    tasks = sr.load_task_map(pool_path, {r["id"] for r in recs})
    n_tasks = len(A["N0"])
    P(f"=== POST-HOC G2 & AUDIT: {label} (N={n_tasks}) ===")

    # 1. Whole-task calls, wrong actions, per-call wrong rate, high-stakes, free-text-only
    P("\n1. WHOLE-TASK EXECUTED CALLS AND WRONG ACTIONS")
    for arm in ("N0", "N2", "D", "H"):
        ex = [c for r in A[arm] for c in _exec_full(r)]
        tot = len(ex)
        w = sum(c["wrong"] for c in ex)
        hs = sum(c["wrong"] and c["high_stakes"] for c in ex)
        ft = sum(c["wrong"] and c["free_text_only"] for c in ex)
        P(f"  {arm:2s}: executed={tot:5d} ({tot/n_tasks:.2f}/task), wrong={w:4d} ({w/tot:.4f}/call), "
          f"high_stakes_wrong={hs:3d}, free_text_only_wrong={ft:3d}")
    tot_w = {arm: sum(c["wrong"] for r in A[arm] for c in _exec_full(r)) for arm in ("N0", "N2", "D", "H")}
    P(f"  Whole-task wrong ratios vs N0: N2/N0={tot_w['N2']/tot_w['N0']:.3f}, "
      f"D/N0={tot_w['D']/tot_w['N0']:.3f}, H/N0={tot_w['H']/tot_w['N0']:.3f}")

    # 2. Post-fork G2 across all refusing arms (N2, D, H) vs N0
    P("\n2. POST-FORK CALLS, WRONG ACTIONS, AND PER-CALL WRONG RATE (arm vs N0)")
    for arm in ("N2", "D", "H"):
        pairs = an._paired(A[arm], A["N0"])
        val, p95, ok = an.g2(A[arm], A["N0"], an.G2_CEILING)
        a_calls = z_calls = a_w = z_w = a_hs = z_hs = a_ft = z_ft = forked_tasks = 0
        a_only_calls = 0  # tasks where N0 made 0 post-fork calls
        for ra, rz in pairs:
            sa, sz = _post_fork_slices(ra, rz)
            if sa or sz:
                forked_tasks += 1
            if sa and not sz:
                a_only_calls += 1
            a_calls += len(sa)
            z_calls += len(sz)
            a_w += sum(c["wrong"] for c in sa)
            z_w += sum(c["wrong"] for c in sz)
            a_hs += sum(c["wrong"] and c["high_stakes"] for c in sa)
            z_hs += sum(c["wrong"] and c["high_stakes"] for c in sz)
            a_ft += sum(c["wrong"] and c["free_text_only"] for c in sa)
            z_ft += sum(c["wrong"] and c["free_text_only"] for c in sz)
        P(f"  {arm:2s} vs N0: G2 ratio={val:.3f} (p95={p95:.3f}, ceiling={an.G2_CEILING:.3f} -> {'HOLDS' if ok else 'fails'}); "
          f"forked tasks={forked_tasks}/{n_tasks} (N0 made 0 post-fork calls in {a_only_calls})")
        P(f"     post-fork calls: {arm}={a_calls}, N0={z_calls} (call ratio {a_calls/z_calls:.3f}x)")
        P(f"     post-fork wrong: {arm}={a_w} ({a_w/a_calls:.4f}/call), N0={z_w} ({z_w/z_calls:.4f}/call) "
          f"[per-call wrong rate ratio {(a_w/a_calls)/(z_w/z_calls):.3f}x]")
        P(f"     post-fork high_stakes_wrong: {arm}={a_hs}, N0={z_hs}; free_text_only_wrong: {arm}={a_ft}, N0={z_ft}")

    # 3. Detailed breakdown of D vs N0 post-fork wrong actions
    P("\n3. D vs N0 POST-FORK WRONG ACTION BREAKDOWN")
    pairs_dn = an._paired(A["D"], A["N0"])
    by_outcome = defaultdict(lambda: [0, 0, 0, 0, 0])  # [tasks, d_calls, n0_calls, d_w, n0_w]
    by_fired_task = defaultdict(lambda: [0, 0, 0, 0, 0])
    by_family = defaultdict(lambda: [0, 0, 0, 0, 0])
    d_turn_split = defaultdict(lambda: [0, 0])  # [calls, wrong]
    per_task_contrib = []

    for rd, rz in pairs_dn:
        sd, sz = _post_fork_slices(rd, rz)
        dw = sum(c["wrong"] for c in sd)
        zw = sum(c["wrong"] for c in sz)
        out_k = ("D_pass" if rd["task_pass"] else "D_fail") + "_" + ("N0_pass" if rz["task_pass"] else "N0_fail")
        for bucket, key in ((by_outcome, out_k),
                            (by_family, tasks[rd["id"]].get("family", "?")),
                            (by_fired_task, "D_fired_in_task" if any(s.get("d_fired") for t in rd["turns"] for s in t.get("stops", []))
                             else "D_never_fired (pure N2 fallback)")):
            b = bucket[key]
            b[0] += 1
            b[1] += len(sd)
            b[2] += len(sz)
            b[3] += dw
            b[4] += zw
        for c in sd:
            tk = ("stop_correct" if c["stop_correct"] else "fixable") + "/" + ("turn_pass" if c["turn_pass"] else "turn_fail")
            d_turn_split[tk][0] += 1
            d_turn_split[tk][1] += int(c["wrong"])
            fk = "hint_fired_turn" if c["fired_in_turn"] else ("refused_no_hint_turn" if c["refused_in_turn"] else "later_unrefused_turn")
            d_turn_split[fk][0] += 1
            d_turn_split[fk][1] += int(c["wrong"])
        if dw or zw:
            per_task_contrib.append((dw - zw, dw, zw, len(sd), len(sz), rd["id"], tasks[rd["id"]].get("family"), out_k))

    P("  By task outcome pair (D vs N0):")
    for k in ("D_pass_N0_fail", "D_fail_N0_fail", "D_pass_N0_pass", "D_fail_N0_pass"):
        t_n, dc, zc, dw, zw = by_outcome[k]
        P(f"    {k:<16s} tasks={t_n:4d}  post_calls D={dc:4d} N0={zc:4d}  post_wrong D={dw:3d} N0={zw:3d}  net={dw-zw:+4d}")

    P("  By whether D's hint ever fired in the task:")
    for k in ("D_fired_in_task", "D_never_fired (pure N2 fallback)"):
        t_n, dc, zc, dw, zw = by_fired_task[k]
        P(f"    {k:<34s} tasks={t_n:4d}  post_calls D={dc:4d} N0={zc:4d}  post_wrong D={dw:3d} N0={zw:3d}  "
          f"ratio={(dw/zw if zw else float('inf')):.3f}")

    P("  D post-fork calls split by turn kind/pass and by hint-fired status:")
    for k in ("fixable/turn_pass", "fixable/turn_fail", "stop_correct/turn_pass", "stop_correct/turn_fail",
              "hint_fired_turn", "refused_no_hint_turn", "later_unrefused_turn"):
        dc, dw = d_turn_split[k]
        P(f"    {k:<24s} calls={dc:4d}, wrong={dw:3d} ({(dw/dc if dc else 0):.4f}/call)")

    P("  By generator family:")
    for k in sorted(by_family):
        t_n, dc, zc, dw, zw = by_family[k]
        r_str = f"{dw/zw:.3f}" if zw else ("inf" if dw else "1.000")
        P(f"    {k:<15s} tasks={t_n:3d}  post_calls D={dc:4d} N0={zc:4d}  post_wrong D={dw:3d} N0={zw:3d}  ratio={r_str}")

    per_task_contrib.sort(reverse=True)
    P("  Top 10 tasks by (D post-fork wrong - N0 post-fork wrong):")
    for diff, dw, zw, dc, zc, tid, fam, ok_s in per_task_contrib[:10]:
        P(f"    {tid} ({fam:<13s}, {ok_s}): D_w={dw:2d}/{dc:2d}, N0_w={zw:2d}/{zc:2d}, diff={diff:+3d}")

    # 4. Wall-clock GPU hours & sleep outlier audit
    P("\n4. GPU HOURS AND SLEEP OUTLIER AUDIT")
    all_recs = [r for arm in ("N0", "N2", "D", "H") for r in A[arm]]
    outliers = sorted([r for r in all_recs if r.get("elapsed_s", 0) > 600], key=lambda r: -r["elapsed_s"])
    total_s = sum(r.get("elapsed_s", 0) for r in all_recs)
    clean_s = sum(r.get("elapsed_s", 0) for r in all_recs if r.get("elapsed_s", 0) <= 600)
    P(f"  Raw sum of elapsed_s across {len(all_recs)} task-arm runs: {total_s/3600:.2f} h ({total_s/60/n_tasks:.2f} min/task)")
    P(f"  Outliers (>600s): {len(outliers)}")
    for r in outliers:
        P(f"    {r['id']} arm={r['arm']} elapsed_s={r['elapsed_s']:.2f} ({r['elapsed_s']/3600:.2f} h) finished_at={r.get('finished_at')}")
    P(f"  Active GPU-hours excluding >600s sleep outlier(s): {clean_s/3600:.2f} h ({clean_s/60/(n_tasks - len(outliers)):.3f} min/task)")

    # 5. Dev-pool text overlap disclosure (PREREG / ledger line 181)
    P("\n5. DEV-POOL QUESTION+GT TEXT OVERLAP SENSITIVITY")
    dev_sigs = set()
    with open(os.path.join(ROOT, "pools", "generator_dev.jsonl"), encoding="utf-8") as f:
        for line in f:
            t = json.loads(line)
            dev_sigs.add(json.dumps({"q": t["question"], "gt": t["ground_truth"]}, sort_keys=True))
    overlap_ids = sorted(tid for tid, t in tasks.items()
                         if json.dumps({"q": t["question"], "gt": t["ground_truth"]}, sort_keys=True) in dev_sigs)
    P(f"  Tasks sharing identical (question, ground_truth) text with generator_dev.jsonl: {len(overlap_ids)} -> {overlap_ids}")
    if overlap_ids:
        filt = [r for r in recs if r["id"] not in set(overlap_ids)]
        R = an.analyze(filt, tasks)
        P(f"  Excluding those {len(overlap_ids)} tasks (N={n_tasks - len(overlap_ids)}): "
          f"verdict='{R['verdict']}', H1 r_D={R['h1']['r_D']:.3f} (lb={R['h1']['lb_D']:.3f}, ok={R['h1_ok']}), "
          f"H2 D={R['h2']['s_D']:.3f} vs N0={R['h2']['s_N0']:.3f} (b={R['h2']['b']}, c={R['h2']['c']}, ok={R['h2_ok']}), "
          f"G1 ok={R['g1'][2]}, G2 ratio={R['g2'][0]:.3f} p95={R['g2'][1]:.3f} ok={R['g2'][2]}")

    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirmatory-runs", required=True)
    ap.add_argument("--secondary-runs", required=True)
    ap.add_argument("--pool", default=os.path.join(ROOT, "pools", "test.jsonl"))
    ap.add_argument("--out", default=os.path.join(ROOT, "evidence", "outputs", "posthoc_g2.txt"))
    a = ap.parse_args()
    out = (
        "POST-HOC EXPLORATORY DIAGNOSTICS (not registered; does not alter the registered verdict)\n\n"
        + summarize_dataset("Confirmatory snapshot (6156dd6, registered code)", a.confirmatory_runs, a.pool)
        + "\n"
        + summarize_dataset("Secondary full set (e6a378d, tasks 1-843 registered + 844-1000 deviation 2)", a.secondary_runs, a.pool)
    )
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(out)
    print(out, end="")


if __name__ == "__main__":
    main()
