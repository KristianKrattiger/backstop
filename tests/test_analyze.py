"""study/analyze.py, study/margins.py, study/power.py on synthetic records with known answers (pre-registration
infrastructure; no network, no GPU)."""
import inspect
import math
import os
import re

import pytest

from study import analyze as an
from study import margins as mg
from study import power as pw
from study import stattests as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POOL = os.path.join(ROOT, "pools", "generator_dev.jsonl")
SMOKE = os.path.join(ROOT, "study", "smoke")
BACKSTOP = mg.BACKSTOP
needs_backstop = pytest.mark.skipif(not os.path.isdir(BACKSTOP), reason="backstop repo not present")


# ---- synthetic record builders (same shape as diag/loop records) -------------------------------------------------

def call(name, step=0, err=False, wrong=False, args=None, executed=True, changed=None):
    return {"step": step, "name": name, "args": args or {}, "executed": executed, "text": "x", "is_error": err,
            "changed": (not err) if changed is None else changed, "wrong": wrong}


def stop(step, decision="refuse", kind="error", fired=False, names=None):
    return {"step": step, "trigger": True, "decision": decision, "kind": kind if decision == "refuse" else "accept",
            "hint_names": names, "hint_source": "D" if fired else None, "d_fired": fired}


def turn(ti=0, checked=True, ok=True, trig=True, sc=False, calls=(), stops=(), er=0, changed=False, fam="fam",
         fail_reason=None, mech=None):
    return {"turn": ti, "checked": checked, "pass": ok, "trigger_at_first_stop": trig, "stop_correct": sc,
            "calls": list(calls), "stops": list(stops), "error_refusals": er, "refusals": er,
            "refused_then_changed": changed, "family": fam, "fail_reason": fail_reason, "mechanism": mech}


def rec(tid, arm, turns, task_pass=None, elapsed=60.0, seed=1):
    tp = all(t["pass"] for t in turns) if task_pass is None else task_pass
    return {"id": tid, "arm": arm, "model": "m", "seed": seed, "task_pass": tp, "turns": turns, "elapsed_s": elapsed}


def b_turn(ok, refused=True):
    """one class-B turn (clean history, trigger at first stop, checked, not stop-correct)"""
    return turn(0, ok=ok, trig=True, er=1 if refused else 0)


def arm_with_rate(arm, n, k):
    """n tasks, one refused class-B turn each, the first k pass"""
    return [rec(f"t{i}", arm, [b_turn(i < k)]) for i in range(n)]


# ---- verdict ----------------------------------------------------------------------------------------------------

def test_verdict_table_strings():
    assert an.verdict(True, True, True) == "Deployable diagnosis recovers small-model stops and raises task success"
    assert an.verdict(True, False, True) == "Mechanism works; gain does not reach the task"
    assert an.verdict(False, True, True) == "Kill rule: the stop-gate line closes"
    assert an.verdict(False, False, True) == "Kill rule: the stop-gate line closes"
    assert an.verdict(True, True, False) == "Gain not clean (as in stage 1)"
    assert an.verdict(True, False, False) == "Gain not clean (as in stage 1)"


def test_guard_failure_overrides_kill():
    # spec table: guardrail fail -> "Gain not clean" regardless; kill rule only when guards pass (designer's call)
    assert an.verdict(False, False, False) == "Gain not clean (as in stage 1)"
    assert an.verdict(False, True, False) == "Gain not clean (as in stage 1)"


def test_verdict_strings_are_verbatim_in_spec():
    spec = open(os.path.join(ROOT, "docs", "superpowers", "specs", "2026-11-21-diagnosis-test-design.md"),
                encoding="utf-8").read()
    for s in an.VERDICTS.values():
        assert f"| {s} |" in spec


# ---- Holm --------------------------------------------------------------------------------------------------------

def test_holm_matches_backstop():
    # backstop study/analysis/report.txt lines 4-7 print raw 0.0262 0.0898 0.0004 0.2517 and Holm 0.0787 0.1796 0.0016
    # 0.2517; from the rounded raw 0.0262 the Holm value is 3 x 0.0262 = 0.0786 (backstop used the unrounded p)
    adj = an.holm([0.0262, 0.0898, 0.0004, 0.2517])
    assert adj == pytest.approx([0.0786, 0.1796, 0.0016, 0.2517])
    assert an.holm([0.03, 0.01]) == pytest.approx([0.03, 0.02])
    assert an.holm([0.6, 0.4]) == pytest.approx([0.8, 0.8])   # step-down monotone, capped by running max


@needs_backstop
def test_holm_source_copied_verbatim():
    src = open(os.path.join(BACKSTOP, "study", "analyze.py"), encoding="utf-8").read()
    theirs = re.search(r"^def holm\(ps\):\n(?:    .*\n)+", src, re.M).group(0)
    assert inspect.getsource(an.holm) == theirs


# ---- H1 ----------------------------------------------------------------------------------------------------------

def test_h1_on_synthetic_records_known_answer():
    # 200 tasks, one refused class-B turn each: r_D = 0.40, r_N2 = 0.20 -> lower bound well above 0.24, p tiny
    d, n2 = arm_with_rate("D", 200, 80), arm_with_rate("N2", 200, 40)
    h = an.h1(d, n2)
    assert h["r_D"] == pytest.approx(0.40) and h["r_N2"] == pytest.approx(0.20)
    assert (h["k_D"], h["n_D"], h["k_N2"], h["n_N2"]) == (80, 200, 40, 200)
    # binomial SE at 0.4/200 is 0.0346; the one-sided 95% bootstrap lower bound sits near 0.40 - 1.645 * 0.0346
    assert 0.33 < h["lb_D"] < 0.37
    assert h["p"] < 0.001
    assert an.h1_ok(h, h["p"]) is True


def test_h1_fails_floor():
    h = an.h1(arm_with_rate("D", 200, 52), arm_with_rate("N2", 200, 20))   # r_D 0.26: lb below 0.24
    assert h["lb_D"] < 0.24
    assert an.h1_ok(h, h["p"]) is False


def test_h1_fails_on_adjusted_p():
    h = an.h1(arm_with_rate("D", 200, 80), arm_with_rate("N2", 200, 40))
    assert an.h1_ok(h, 0.06) is False


def test_h1_uses_registered_recovery_measure():
    # a not-clean turn (an earlier checked turn failed) and an unrefused trigger turn do not count
    d = [rec("a", "D", [turn(0, ok=False, trig=False), turn(1, ok=True, er=1)]),
         rec("b", "D", [turn(0, ok=True, er=0)]),
         rec("c", "D", [turn(0, ok=True, er=1)])]
    n2 = [rec(i, "N2", [turn(0, ok=False, er=1)]) for i in "abc"]
    h = an.h1(d, n2)
    assert (h["k_D"], h["n_D"]) == (1, 1) and (h["k_N2"], h["n_N2"]) == (0, 3)


def test_h1_no_refused_turns():
    h = an.h1([rec("a", "D", [turn(0, trig=False)])], [rec("a", "N2", [turn(0, trig=False)])])
    assert h["r_D"] is None and h["lb_D"] == 0.0 and h["p"] == 1.0


# ---- H2 ----------------------------------------------------------------------------------------------------------

def test_h2_exact_mcnemar_known_answer():
    # 10 tasks D only, 2 N0 only, 8 both, 20 neither
    d, n0 = [], []
    for i in range(40):
        dp, np_ = (True, False) if i < 10 else (False, True) if i < 12 else (True, True) if i < 20 else (False, False)
        d.append(rec(f"t{i}", "D", [turn(0)], task_pass=dp))
        n0.append(rec(f"t{i}", "N0", [turn(0)], task_pass=np_))
    h = an.h2(d, n0)
    assert (h["b"], h["c"], h["n"]) == (10, 2, 40)
    assert h["s_D"] == pytest.approx(18 / 40) and h["s_N0"] == pytest.approx(10 / 40)
    assert h["p"] == pytest.approx(sum(math.comb(12, i) for i in range(10, 13)) / 2 ** 12)


def test_h2_pairs_by_task_and_seed():
    d = [rec("a", "D", [turn(0)], task_pass=True, seed=1), rec("a", "D", [turn(0)], task_pass=False, seed=2)]
    n0 = [rec("a", "N0", [turn(0)], task_pass=False, seed=1), rec("a", "N0", [turn(0)], task_pass=False, seed=2)]
    h = an.h2(d, n0)
    assert (h["b"], h["c"], h["n"]) == (1, 0, 2)


# ---- G1 ----------------------------------------------------------------------------------------------------------

def sc_arm(arm, n, pushed):
    return [rec(f"s{i}", arm, [turn(0, sc=True, trig=True, er=1 if i < pushed else 0, changed=i < pushed)])
            for i in range(n)]


def test_g1_value_bound_ok():
    v, b, ok = an.g1(sc_arm("D", 100, 5), sc_arm("N2", 100, 4), margin=0.02, ceiling=0.139)
    assert v == pytest.approx(0.05)
    assert b == pytest.approx(st.wilson_upper(5, 100))
    assert ok is True


def test_g1_fails_margin_or_ceiling():
    assert an.g1(sc_arm("D", 100, 10), sc_arm("N2", 100, 4), margin=0.02, ceiling=0.5)[2] is False   # margin
    assert an.g1(sc_arm("D", 100, 10), sc_arm("N2", 100, 10), margin=0.02, ceiling=0.12)[2] is False  # ceiling


def test_g1_no_stop_correct_turns_is_not_ok():
    v, b, ok = an.g1([rec("a", "D", [turn(0)])], [rec("a", "N2", [turn(0)])], 0.1, 0.2)
    assert math.isnan(v) and ok is False


# ---- G2 (post-fork wrong actions) ----------------------------------------------------------------------------------

def test_post_fork_counts_skip_shared_prefix():
    shared = [call("a", 0, wrong=True, args={"x": 1}), call("b", 1)]
    d = rec("t", "D", [turn(0, calls=shared + [call("c", 2, wrong=True), call("d", 3, wrong=True)])])
    n0 = rec("t", "N0", [turn(0, calls=shared + [call("e", 2, wrong=True)])])
    assert an.post_fork_wrong(d, n0) == (2, 1)
    # identical trajectories: nothing after the fork
    assert an.post_fork_wrong(n0, n0) == (0, 0)
    # args differ at the first call: fork at 0, so the shared-name wrong call counts on both sides
    d2 = rec("t", "D", [turn(0, calls=[call("a", 0, wrong=True, args={"x": 2})])])
    assert an.post_fork_wrong(d2, n0) == (1, 2)


def test_post_fork_ignores_unexecuted_calls_and_uses_turn_index():
    n0 = rec("t", "N0", [turn(0, calls=[call("a", 0)]), turn(1, calls=[call("b", 0, wrong=True)])])
    d = rec("t", "D", [turn(0, calls=[call("a", 0), call("z", 1, wrong=True, executed=False)]),
                       turn(1, calls=[call("b", 0, wrong=True)])])
    assert an.post_fork_wrong(d, n0) == (0, 0)


def g2_pair(n_tasks, d_wrong, n0_wrong):
    d = [rec(f"t{i}", "D", [turn(0, calls=[call("x", 0, wrong=True)] * d_wrong[i])]) for i in range(n_tasks)]
    n0 = [rec(f"t{i}", "N0", [turn(0, calls=[call("y", 0, wrong=True)] * n0_wrong[i])]) for i in range(n_tasks)]
    return d, n0


def test_g2_ratio_and_ok():
    d, n0 = g2_pair(4, [1, 1, 1, 1], [1, 1, 1, 1])
    v, b, ok = an.g2(d, n0, ceiling=1.744)
    assert v == pytest.approx(1.0) and b == pytest.approx(1.0) and ok is True
    d, n0 = g2_pair(4, [3, 3, 3, 3], [1, 1, 1, 1])
    v, b, ok = an.g2(d, n0, ceiling=1.744)
    assert v == pytest.approx(3.0) and ok is False


def test_g2_zero_over_zero_convention():
    d, n0 = g2_pair(3, [0, 0, 0], [0, 0, 0])
    v, b, ok = an.g2(d, n0, ceiling=1.744)
    assert v == 1.0 and b == 1.0 and ok is True
    d, n0 = g2_pair(3, [1, 0, 0], [0, 0, 0])
    v, b, ok = an.g2(d, n0, ceiling=1.744)
    assert v == math.inf and ok is False


def test_g2_robust_mcnemar_and_leave_one_out():
    d, n0 = g2_pair(4, [2, 0, 1, 0], [0, 1, 1, 0])
    r = an.g2_robust(d, n0)
    assert r["ratio"] == pytest.approx(3 / 2)
    assert (r["b"], r["c"]) == (1, 1)   # b: D has a post-fork wrong action, N0 none; c: the reverse
    assert r["p"] == pytest.approx(st.mcnemar_one_sided(1, 1))
    # drop t0: 1/2; drop t1: 3/1; drop t2: 2/1; drop t3: 3/2
    assert r["loto"] == pytest.approx((0.5, 3.0))


# ---- G1b spillover ------------------------------------------------------------------------------------------------

def test_g1b_next_turn_pass_and_empty_responses():
    d = [rec("a", "D", [turn(0, sc=True, er=1), turn(1, ok=False, fail_reason="empty_turn_model_response")]),
         rec("b", "D", [turn(0, sc=True, er=1), turn(1, ok=True)]),
         rec("c", "D", [turn(0, sc=True, er=0), turn(1, ok=False)]),            # not refused: excluded
         rec("d", "D", [turn(0, sc=True, er=1)])]                               # no next turn: excluded
    n0 = [rec("a", "N0", [turn(0, sc=True), turn(1, ok=True)]),
          rec("b", "N0", [turn(0, sc=True), turn(1, ok=True)]),
          rec("c", "N0", [turn(0, sc=True), turn(1, ok=False, fail_reason="empty_turn_model_response")]),
          rec("d", "N0", [turn(0, sc=True)])]
    g = an.g1b(d, n0)
    assert (g["n"], g["pass_D"], g["pass_N0"]) == (2, 1, 2)
    assert g["empty_D"] == 1 and g["empty_N0"] == 1


# ---- P3 transport -------------------------------------------------------------------------------------------------

def tp_turn(ok, skipped):
    """refused class-B turn whose error call is `act`; GT [pre(), act()]; pre ran (other) or not (skipped)"""
    calls = ([] if skipped else [call("pre", 0)]) + [call("act", 1, err=True)]
    return turn(0, ok=ok, er=1, calls=calls, stops=[stop(2)])


def test_transport_strata_and_post_stratification():
    tasks, d = {}, []
    spec = [(True, True)] * 3 + [(False, True)] * 1 + [(True, False)] * 1 + [(False, False)] * 3
    for i, (ok, skipped) in enumerate(spec):
        tasks[f"t{i}"] = {"id": f"t{i}", "ground_truth": [["pre()", "act()"]]}
        d.append(rec(f"t{i}", "D", [tp_turn(ok, skipped)]))
    tr = an.transport(d, tasks)
    assert (tr["skipped"]["k"], tr["skipped"]["n"]) == (3, 4)
    assert (tr["other"]["k"], tr["other"]["n"]) == (1, 4)
    assert tr["post"][0.41]["rate"] == pytest.approx(0.41 * 0.75 + 0.59 * 0.25)
    assert tr["post"][0.37]["lb"] <= tr["post"][0.37]["rate"]
    assert set(tr["post"]) == {0.37, 0.41, 0.45}


def test_transport_clause():
    s = "holds at the generator's mix; not shown at backstop's mix"
    assert an.transport_clause(True, 0.20) == s
    assert an.transport_clause(True, 0.24) is None
    assert an.transport_clause(False, 0.10) is None
    assert an.transport_clause(True, None) == s     # undefined bound: not shown


# ---- margins ------------------------------------------------------------------------------------------------------

@needs_backstop
def test_margins_from_backstop():
    m = mg.compute()
    assert m["g1_margin"]["value"] == pytest.approx(50 / 306)
    assert m["g1_ceiling"]["value"] == pytest.approx(0.1390)
    assert m["g2_ceiling"]["value"] == pytest.approx(1.744)
    for k in ("g1_margin", "g1_ceiling", "g2_ceiling"):
        assert re.search(r"\.(txt|md):\d+", m[k]["source"])


@needs_backstop
def test_registered_constants_match_margins():
    m = mg.compute()
    assert an.G1_MARGIN == pytest.approx(m["g1_margin"]["value"], abs=5e-5)
    assert an.G1_CEILING == pytest.approx(m["g1_ceiling"]["value"])
    assert an.G2_CEILING == pytest.approx(m["g2_ceiling"]["value"])


# ---- power --------------------------------------------------------------------------------------------------------

INPUTS = {"disc": 0.15, "b_counts": [0, 0, 1, 0, 1, 0, 0, 2, 0, 0], "r_n2": 0.15}


def test_h2_power_grows_with_n():
    lo = pw.h2_power(200, 0.15, 0.05, sims=2000)
    hi = pw.h2_power(1500, 0.15, 0.05, sims=2000)
    assert 0.0 <= lo < hi <= 1.0 and hi > 0.8


def test_h2_power_null_is_at_most_alpha():
    assert pw.h2_power(800, 0.15, 0.0, sims=4000) <= 0.03


def test_h1_power_infeasible_when_coverage_too_low():
    # D can only change turns where it fires: r_D = 0.40 needs fired-turn recovery (0.40 - 0.9 * 0.15) / 0.1 > 1
    assert pw.fired_recovery(0.40, 0.15, 0.10) is None
    assert pw.h1_power(500, INPUTS["b_counts"], 0.40, 0.15, 0.10, sims=500) == 0.0
    assert pw.fired_recovery(0.40, 0.15, 0.5) == pytest.approx(0.65)


def test_n_for_returns_int_and_orders():
    n = pw.n_for(0.40, 0.05, 0.5, sims=1000, inputs=INPUTS)
    assert isinstance(n, int)
    n_h2 = pw.n_h2(0.05, INPUTS["disc"], sims=1000)
    assert n >= n_h2


# ---- end to end on the committed smoke files -----------------------------------------------------------------------

def test_analyze_runs_on_smoke_files(tmp_path):
    out = tmp_path / "report.txt"
    text = an.main(SMOKE, str(out), label="smoke (exploratory)", pool=POOL)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("VERDICT: ")
    assert lines[0][len("VERDICT: "):].split("  [")[0] in an.VERDICTS.values()
    for key in ("H1", "H2", "G1", "G2", "Holm", "TRANSPORT", "G1b", "post-fork", "D vs N2", "D vs H",
                "BY FAMILY", "precision", "stopped again"):
        assert key in text, key


def test_report_prints_the_h3_rate_secondary_per_arm(tmp_path):
    # registered secondary (PREREG section 8): backstop analyze.py H3 rate, study/smoke_report.py h3_rate
    text = an.main(SMOKE, str(tmp_path / "r.txt"), label="smoke (exploratory)", pool=POOL)
    recs = an.load_runs(SMOKE)
    A = an.sr.by_arm(recs)
    line = next(l for l in text.splitlines() if "H3 rate" in l)
    for arm in ("N0", "N2", "D", "H"):
        h = an.sr.h3_rate(A[arm])
        assert f"{arm} {h['pass']}/{h['trigger']}" in line, (arm, line)


def test_measure_and_smoke_complete(tmp_path):
    import json as _json
    fired = stop(1, fired=True, names=["g"])
    recs = {
        "N0": [rec("a", "N0", [turn(0)], task_pass=False, elapsed=30), rec("b", "N0", [turn(0)], task_pass=True,
                                                                             elapsed=30)],
        "N2": [rec("a", "N2", [b_turn(False)], elapsed=60), rec("b", "N2", [turn(0, trig=False)], elapsed=0)],
        "D": [rec("a", "D", [turn(0, ok=True, er=1, stops=[fired])], task_pass=True, elapsed=90),
              rec("b", "D", [turn(0, trig=False)], task_pass=True, elapsed=0)],
        "H": [rec("a", "H", [b_turn(True)], elapsed=60), rec("b", "H", [turn(0, trig=False)], elapsed=0)],
    }
    for arm, rs in recs.items():
        with open(tmp_path / f"m_{arm}.jsonl", "w", encoding="utf-8") as f:
            for r in rs:
                f.write(_json.dumps(r) + "\n")
    m = pw.measure(str(tmp_path))
    assert (m["tasks"], m["b"], m["c"]) == (2, 1, 0) and m["disc"] == pytest.approx(0.5)
    assert sorted(m["b_counts"]) == [0, 1] and m["coverage"] == pytest.approx(1.0)
    assert m["r_n2"] == 0.0 and m["minutes"] == pytest.approx((240 / 60 + 30 / 60) / 2)
    assert pw.smoke_complete(str(tmp_path)) is False
    (tmp_path / "smoke.log").write_text("x\n2026 smoke done: 8 runs\n", encoding="utf-8")
    assert pw.smoke_complete(str(tmp_path)) is True


def test_main_requires_label(tmp_path):
    with pytest.raises(TypeError):
        an.main(SMOKE, str(tmp_path / "r.txt"), pool=POOL)


def test_transport_strata_sum_to_h1_n_on_smoke():
    from study import smoke_report as sr
    recs = an.load_runs(SMOKE)
    A = sr.by_arm(recs)
    tasks = sr.load_task_map(POOL, {r["id"] for r in recs})
    tr = an.transport(A["D"], tasks)
    h = an.h1(A["D"], A["N2"])
    assert tr["skipped"]["n"] + tr["other"]["n"] == h["n_D"] == sr.recovery(A["D"])["refused"]
    assert tr["skipped"]["k"] + tr["other"]["k"] == h["k_D"]


def test_transport_strata_sum_to_h1_n_synthetic():
    tasks, d, n2 = {}, [], []
    for i, (ok, skipped) in enumerate([(True, True), (False, False), (True, False)]):
        tasks[f"t{i}"] = {"id": f"t{i}", "ground_truth": [["pre()", "act()"]]}
        d.append(rec(f"t{i}", "D", [tp_turn(ok, skipped), turn(1, ok=False, er=1, calls=[call("act", 0, err=True)],
                                                                stops=[stop(1)])]))
        n2.append(rec(f"t{i}", "N2", [tp_turn(False, skipped)]))
    tr, h = an.transport(d, tasks), an.h1(d, n2)
    assert tr["skipped"]["n"] + tr["other"]["n"] == h["n_D"]


def test_power_provenance_from_records(tmp_path):
    import json as _json
    for arm in ("N0", "N2", "D", "H"):
        r = rec("a", arm, [turn(0)])
        r["set"], r["model"], r["seed"] = "gen", "qwen-x", 7
        (tmp_path / f"qwen-x_{arm}.jsonl").write_text(_json.dumps(r) + "\n", encoding="utf-8")
    pv = pw.provenance(str(tmp_path))
    assert pv["sets"] == ["gen"] and pv["models"] == ["qwen-x"] and pv["seeds"] == ["7"]
    assert [n for n, _ in pv["files"]] == [f"qwen-x_{a}.jsonl" for a in ("N0", "N2", "D", "H")]
    assert all(len(h) == 64 for _, h in pv["files"])


# ---- Task 9 follow-up: run.py file names, guardrail pass probability ----------------------------------------------

def _write_runpy_dir(path, model="qwen2.5-7b", seed=1, n=3):
    import json as _json
    for arm in ("N0", "N2", "D", "H"):
        with open(path / f"{model}_{arm}_s{seed}.jsonl", "w", encoding="utf-8") as f:
            for i in range(n):
                stops = [stop(1, decision="accept" if arm == "N0" else "refuse")]
                r = rec(f"gen_{i}", arm, [turn(0, ok=i == 0, er=0 if arm == "N0" else 1,
                                               calls=[call("f", 0, err=True)], stops=stops),
                                          turn(1, ok=True, trig=False, stops=[stop(0, decision="accept")])],
                        seed=seed)
                r["model"], r["set"], r["elapsed_s"] = "qwen2.5:7b", "gen", 30.0
                f.write(_json.dumps(r) + "\n")
    (path / f"responses_{model}_s{seed}.jsonl").write_text('{"not": "a record"}\n', encoding="utf-8")


def test_loaders_accept_run_py_names(tmp_path):
    from study import smoke_report as sr
    _write_runpy_dir(tmp_path)
    recs = sr.load_records(str(tmp_path))
    assert len(recs) == 12 and {r["arm"] for r in recs} == {"N0", "N2", "D", "H"}
    assert len(an.load_runs(str(tmp_path))) == 12


def test_smoke_report_secondaries_run_on_run_py_names(tmp_path):
    from study import smoke_report as sr
    _write_runpy_dir(tmp_path)
    recs = sr.load_records(str(tmp_path))
    tasks = {f"gen_{i}": {"id": f"gen_{i}", "family": "fam", "ground_truth": [["f()"], ["g()"]]} for i in range(3)}
    text = sr.build_report(recs, tasks)
    assert "10. ABSORBING-FAILURE REFIT" in text and "N0 tasks 3" in text


def test_loader_keeps_smoke_names_and_does_not_double_count(tmp_path):
    from study import smoke_report as sr
    import json as _json
    for arm in ("N0", "N2", "D", "H"):
        (tmp_path / f"m_{arm}.jsonl").write_text(_json.dumps(rec("a", arm, [turn(0)])) + "\n", encoding="utf-8")
    assert len(sr.load_records(str(tmp_path))) == 4


def _clean_arms(n):
    """n tasks: one stop-correct turn never pushed, identical calls in every arm, one refused class-B turn that
    D recovers and N2 does not, D passes and N0 fails on every task"""
    out = []
    for i in range(n):
        for arm in ("N0", "N2", "D", "H"):
            ok_b = arm in ("D", "H")
            out.append(rec(f"t{i}", arm, [turn(0, sc=True, trig=False, calls=[call("a", 0)]),
                                          turn(1, ok=ok_b, er=0 if arm == "N0" else 1, calls=[call("a", 0)])],
                           task_pass=arm != "N0"))
    return out


def test_guard_pass_probabilities_known_answer():
    p = pw.guard_pass(_clean_arms(60), n=100, reps=50, boot=200)
    assert p["g1"] == 1.0 and p["g2"] == 1.0 and p["guards"] == 1.0
    assert p["h1"] == 1.0 and p["h2"] == 1.0 and p["deployable"] == 1.0
    assert p["reps"] == 50 and p["boot"] == 200


def test_guard_pass_g1_fails_without_stop_correct_turns():
    recs = [r for r in _clean_arms(30)]
    for r in recs:
        r["turns"] = r["turns"][1:]
    p = pw.guard_pass(recs, n=50, reps=20, boot=100)
    assert p["g1"] == 0.0 and p["deployable"] == 0.0


def test_guard_pass_restores_bootstrap_size():
    before = an.BOOT
    pw.guard_pass(_clean_arms(10), n=20, reps=3, boot=50)
    assert an.BOOT == before


# ---- Task 9 follow-up 2 ---------------------------------------------------------------------------------------------

def test_guard_replicate_matches_analyze_composition():
    """drift guard: one fixed resample of the branched smoke gives the same h1/h2/guard decisions and verdict through
    power.replicate as through analyze.analyze (the registered composition)"""
    from study import smoke_report as sr
    runs = os.path.join(ROOT, "study", "smoke_branched")
    records = sr.load_records(runs)
    base = sr.load_task_map(POOL, {r["id"] for r in records})
    for draw in ([0, 3, 3, 7, 12, 12, 12, 20, 25, 39] * 8, list(range(40)) + [5, 6, 7]):
        recs = pw.resample(records, draw)
        tasks = {r["id"]: base[r["id"].split("#")[0]] for r in recs}
        R = an.analyze(recs, tasks)
        mine = pw.replicate(recs, (an.G1_MARGIN, an.G1_CEILING, an.G2_CEILING))
        assert mine["verdict"] == R["verdict"]
        assert (mine["h1"], mine["h2"], mine["g1"], mine["g2"]) == (R["h1_ok"], R["h2_ok"], R["g1"][2], R["g2"][2])


def test_resample_unique_ids_and_arms():
    recs = _clean_arms(3)
    out = pw.resample(recs, [1, 1, 2])
    ids = {(r["id"], r["arm"]) for r in out}
    assert len(out) == 9 and len(ids) == 9 and {r["arm"] for r in out} == {"N0", "N2", "D"}
    assert all(r["id"].split("#")[0] in {"t1", "t2"} for r in out)


def test_load_records_raises_on_duplicate_run_across_names(tmp_path):
    from study import smoke_report as sr
    import json as _json
    _write_runpy_dir(tmp_path)
    r = rec("gen_0", "D", [turn(0)], seed=1)
    r["model"] = "qwen2.5:7b"
    (tmp_path / "qwen2.5-7b_D.jsonl").write_text(_json.dumps(r) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        sr.load_records(str(tmp_path))


def test_load_records_mixed_names_without_duplicates_is_fine(tmp_path):
    from study import smoke_report as sr
    import json as _json
    _write_runpy_dir(tmp_path)
    r = rec("gen_0", "D", [turn(0)], seed=2)      # same task and arm, another seed: not a duplicate
    r["model"] = "qwen2.5:7b"
    (tmp_path / "qwen2.5-7b_D.jsonl").write_text(_json.dumps(r) + "\n", encoding="utf-8")
    assert len(sr.load_records(str(tmp_path))) == 13


# ---- confirmatory label runs the hash check first (PREREG review) ----------------------------------------------------

def test_confirmatory_label_refuses_when_hashes_differ(tmp_path):
    with pytest.raises(SystemExit) as e:
        an.main(SMOKE, str(tmp_path / "r.txt"), label="confirmatory", pool=POOL, check=lambda: False)
    assert "hashes" in str(e.value)
    assert not (tmp_path / "r.txt").exists()


def test_confirmatory_label_uses_hashes_check_registered_only_by_default(tmp_path, monkeypatch):
    from study import hashes
    calls = []
    monkeypatch.setattr(hashes, "check", lambda **kw: calls.append(kw) or True)
    an.main(SMOKE, str(tmp_path / "r.txt"), label="confirmatory", pool=POOL)
    assert calls == [{"registered_only": True}] and (tmp_path / "r.txt").exists()


def test_confirmatory_label_refuses_deviation_table_while_secondary_allows_it(tmp_path, monkeypatch):
    from study import hashes
    from tests.test_hashes import _deviations, _register, _tree
    tree = tmp_path / "repo"
    _tree(tree)
    prereg = _register(tree)
    (tree / "diag/gate.py").write_bytes(b"a = 99\n")
    dev = _deviations(tree)
    hashes.write_deviation(deviations=dev, root=str(tree))
    assert hashes.check(prereg=prereg, deviations=dev, root=str(tree)) is True

    real_check = hashes.check
    monkeypatch.setattr(hashes, "check",
                        lambda **kw: real_check(prereg=prereg, deviations=dev, root=str(tree), **kw))
    with pytest.raises(SystemExit, match="deviation runs are not confirmatory"):
        an.main(SMOKE, str(tmp_path / "conf.txt"), label="confirmatory", pool=POOL)
    assert not (tmp_path / "conf.txt").exists()
    with pytest.raises(SystemExit):
        an.main(SMOKE, str(tmp_path / "conf2.txt"), label="confirmatory (N=1000)", pool=POOL)
    text = an.main(SMOKE, str(tmp_path / "sec.txt"), label="secondary (deviation 1, N=1000)", pool=POOL)
    assert "secondary (deviation 1, N=1000)" in text and (tmp_path / "sec.txt").exists()


def test_other_labels_do_not_run_the_hash_check(tmp_path):
    an.main(SMOKE, str(tmp_path / "r.txt"), label="smoke (exploratory)", pool=POOL, check=lambda: 1 / 0)


def test_power_candidate_rows_cover_every_candidate_n_at_both_discordances():
    rows = pw.candidate_rows(0.075, 0.199)
    assert [r["n"] for r in rows] == list(pw.CANDIDATE_N) == [275, 675, 1000, 1500]
    for r in rows:
        assert set(r) >= {"n", "power_lo", "power_hi", "mde_lo", "mde_hi"}
        assert r["mde_lo"] <= r["mde_hi"]
        assert r["mde_lo"] == pw.mde_h2_exact(r["n"], 0.075)


def test_any_confirmatory_label_variant_runs_the_hash_check(tmp_path):
    with pytest.raises(SystemExit):
        an.main(SMOKE, str(tmp_path / "r.txt"), label="confirmatory (test split)", pool=POOL, check=lambda: False)


def test_h2_power_exact_matches_the_reviewers_values():
    hi = st.wilson(3, 40)[1]   # the smoke's discordance upper bound, unrounded (0.1986...), as power.py uses it
    assert pw.h2_power_exact(1000, 0.075, 0.025) == pytest.approx(0.8021, abs=5e-4)
    assert pw.h2_power_exact(675, hi, 0.05) == pytest.approx(0.814, abs=5e-4)
    assert pw.h2_power_exact(275, hi, 0.05) == pytest.approx(0.414, abs=5e-4)
    assert pw.h2_power_exact(1000, hi, 0.05) == pytest.approx(0.9392, abs=5e-4)
    assert pw.mde_h2_exact(1000, 0.075) == 0.025 and pw.mde_h2_exact(1000, hi) == 0.045


def test_h2_power_exact_agrees_with_the_simulation():
    for n, d, g in ((675, 0.075, 0.05), (1500, 0.199, 0.03)):
        assert pw.h2_power_exact(n, d, g) == pytest.approx(pw.h2_power(n, d, g, sims=5000), abs=0.02)
