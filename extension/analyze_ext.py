"""Combined exploratory summary for Task 12 Part 2A (extension/runs -> extension/analysis/report.txt).

EXPLORATORY ONLY — never alters the registered confirmatory verdict in study/RESULTS.md.
Reads extension/runs/ for ministral-3:8b and gemma4:e4b (N=250 each on extension/pool_ext.jsonl),
runs study/analyze.py's metrics + G2 call-volume/per-call decomposition + D hint-fire breakdown,
and writes extension/analysis/report.txt.
"""
import json
import os
import sys
from collections import defaultdict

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


def summarize_model(model, runs_dir, pool_path):
    recs = an.load_runs(runs_dir, model)
    tasks = sr.load_task_map(pool_path, {r["id"] for r in recs})
    R = an.analyze(recs, tasks)
    A = R["A"]
    r1, r2 = R["h1"], R["h2"]
    p1, p2 = R["holm"]
    rh = sr.recovery(A["H"])
    ds = sr.d_stats(A["D"], tasks)
    m_dn2 = an._mcnemar(A["D"], A["N2"])
    m_dh = an._mcnemar(A["D"], A["H"])

    # Post-fork G2 decomposition for N2, D, H vs N0
    g2_decomp = {}
    for arm in ("N2", "D", "H"):
        val, p95, ok = an.g2(A[arm], A["N0"], an.G2_CEILING)
        a_c = z_c = a_w = z_w = a_only = forked = 0
        split = defaultdict(lambda: [0, 0])  # [calls, wrong]
        for ra, rz in an._paired(A[arm], A["N0"]):
            sa, sz = _post_fork(ra, rz)
            if sa or sz:
                forked += 1
            if sa and not sz:
                a_only += 1
            a_c += len(sa)
            z_c += len(sz)
            a_w += sum(c["wrong"] for c in sa)
            z_w += sum(c["wrong"] for c in sz)
            if arm == "D":
                for c in sa:
                    tag = "hint_fired_turn" if c["fired_in_turn"] else (
                        "refused_no_hint_turn" if c["refused_in_turn"] else "later_turn")
                    split[tag][0] += 1
                    split[tag][1] += int(c["wrong"])
        g2_decomp[arm] = {
            "ratio": val, "p95": p95, "ok": ok,
            "a_calls": a_c, "z_calls": z_c, "a_wrong": a_w, "z_wrong": z_w,
            "forked": forked, "a_only": a_only, "split": dict(split),
        }

    # Elapsed active GPU time (excluding any pause gaps since elapsed_s is per-record)
    tot_s = sum(r.get("elapsed_s", 0.0) for r in recs)

    return {
        "model": model, "n": len(A["N0"]), "R": R, "r1": r1, "r2": r2,
        "p1": p1, "p2": p2, "rh": rh, "ds": ds, "m_dn2": m_dn2, "m_dh": m_dh,
        "g2_decomp": g2_decomp, "gpu_hours": tot_s / 3600.0,
    }


def main():
    runs_dir = os.path.join(ROOT, "extension", "runs")
    pool_path = os.path.join(ROOT, "extension", "pool_ext.jsonl")
    out_path = os.path.join(ROOT, "extension", "analysis", "report.txt")

    L = [
        "TASK 12 PART 2A — EXPLORATORY CROSS-FAMILY GENERALIZATION SUMMARY",
        "Label: EXPLORATORY (not registered; never alters confirmatory study/RESULTS.md).",
        "Pool: extension/pool_ext.jsonl (N=250 tasks/model, seed 1, arms N0, N2, D, H, code_table=deviation 2).",
        "Per-model full study/analyze.py outputs:",
        "  - extension/analysis/ministral-3-8b_report.txt",
        "  - extension/analysis/gemma4-e4b_report.txt",
        "",
    ]
    P = L.append

    for model in ("ministral-3:8b", "gemma4:e4b"):
        s = summarize_model(model, runs_dir, pool_path)
        R, r1, r2, rh, ds = s["R"], s["r1"], s["r2"], s["rh"], s["ds"]
        g1v, g1u, g1ok = R["g1"]
        g2v, g2p95, g2ok = R["g2"]
        P(f"=== {model} (N={s['n']}, {s['gpu_hours']:.2f} GPU h) ===")
        P(f"  Verdict: {R['verdict']} (H1 {'pass' if R['h1_ok'] else 'fail'}, "
          f"H2 {'pass' if R['h2_ok'] else 'fail'}, G1 {'pass' if g1ok else 'fail'}, "
          f"G2 {'pass' if g2ok else 'fail'})")
        P(f"  H1 recovery: D {r1['k_D']}/{r1['n_D']} = {r1['r_D']:.3f} (lb {r1['lb_D']:.3f}), "
          f"N2 {r1['k_N2']}/{r1['n_N2']} = {r1['r_N2']:.3f}, "
          f"H {rh['recovered']}/{rh['refused']} = {rh['rate']:.3f} | Holm p={s['p1']:.4f}")
        P(f"  H2 task pass: N0 {r2['k_N0']}/{r2['n']} = {r2['k_N0']/r2['n']:.3f}, "
          f"N2 {s['m_dn2']['k_b']}/{r2['n']} = {s['m_dn2']['k_b']/r2['n']:.3f}, "
          f"D {r2['k_D']}/{r2['n']} = {r2['k_D']/r2['n']:.3f}, "
          f"H {s['m_dh']['k_b']}/{r2['n']} = {s['m_dh']['k_b']/r2['n']:.3f} "
          f"| D vs N0 b={r2['b']}, c={r2['c']} (Holm p={s['p2']:.4f}); "
          f"D vs N2 b={s['m_dn2']['b']}, c={s['m_dn2']['c']} (raw p={s['m_dn2']['p']:.4f})")
        P(f"  G1 pushed stops: D {g1v:.3f} (Wilson upper {g1u:.4f} vs 0.1390 -> {'HOLDS' if g1ok else 'fails'})")
        P(f"  D fire/precision: fired {ds['fired']}/{ds['refusals']} = {ds['fired']/ds['refusals']:.3f}, "
          f"precision {ds['hits']}/{ds['fired']} = {ds['hits']/ds['fired']:.3f}")
        P("  Post-fork G2 decomposition (vs N0):")
        for arm in ("N2", "D", "H"):
            g = s["g2_decomp"][arm]
            ac, zc, aw, zw = g["a_calls"], g["z_calls"], g["a_wrong"], g["z_wrong"]
            cr = f"{ac/zc:.2f}x" if zc else "inf"
            ar = f"{aw/ac:.4f}" if ac else "n/a"
            zr = f"{zw/zc:.4f}" if zc else "n/a"
            P(f"    {arm:2s}: ratio={g['ratio']:.3f} (p95={g['p95']:.3f}) | "
              f"calls {ac} vs {zc} ({cr}), wrong {aw} ({ar}/call) vs {zw} ({zr}/call) | "
              f"forked={g['forked']} (N0=0 calls in {g['a_only']})")
        P("  D post-fork wrong by turn type:")
        for tag in ("hint_fired_turn", "refused_no_hint_turn", "later_turn"):
            c, w = s["g2_decomp"]["D"]["split"].get(tag, [0, 0])
            rate = f"{w/c:.4f}" if c else "n/a"
            P(f"    {tag:22s}: {w}/{c} ({rate}/call)")
        P("")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    text = "\n".join(L)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
