import json, math, os, re, subprocess, sys

import numpy as np
import pytest
from scipy.stats import binomtest

from study import analyze
from study.analyze import (BOOT, expected_miss, g1, g2, holm, load, paired_success_test, reading, recovery_test,
                           report, trigger_turns, wilson_upper)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Z = 1.6449


def turn(trig=None, checked=True, passed=True, stop_correct=False, rtc=False, calls=(), refusals=0, mech=None,
         end="stop"):
    return {"turn": 0, "checked": checked, "pass": passed, "trigger_at_first_stop": trig, "stop_correct": stop_correct,
            "refused_then_changed": rtc, "calls": list(calls), "refusals": refusals, "mechanism": mech,
            "end_reason": end, "stops": [{"step": 0}]}


def call(wrong=False, changed=True, executed=True):
    return {"step": 0, "name": "f", "executed": executed, "wrong": wrong, "changed": changed}


def rec(tid, arm="N0", passed=False, set_="base", turns=None, model="m1"):
    return {"id": tid, "arm": arm, "model": model, "seed": 1, "set": set_, "task_pass": passed,
            "model_calls": 2, "near_ctx_steps": 0, "text_toolcall_like": 0,
            "turns": turns if turns is not None else [turn(passed=passed)]}


def recs(pairs, prefix="t", **kw):
    """{task_id: record} from a list of pass flags"""
    return {f"{prefix}{i}": rec(f"{prefix}{i}", passed=p, **kw) for i, p in enumerate(pairs)}


def two_arms(both, arm_only, n0_only, neither, prefix="t"):
    a = [True] * both + [True] * arm_only + [False] * n0_only + [False] * neither
    z = [True] * both + [False] * arm_only + [True] * n0_only + [False] * neither
    return recs(a, prefix, arm="N2"), recs(z, prefix)


# --- paired_success_test -------------------------------------------------------------------------------------------

def test_paired_success_pools_discordant_pairs_over_families():
    a1, z1 = two_arms(3, 5, 1, 2, "a")   # family m1: c=5, b=1
    a2, z2 = two_arms(2, 3, 1, 3, "b")   # family m2: c=3, b=1
    b, c, p = paired_success_test({"m1": a1, "m2": a2}, {"m1": z1, "m2": z2}, ["m1", "m2"])
    assert (b, c) == (2, 8)
    assert p == pytest.approx(binomtest(8, 10, 0.5, alternative="greater").pvalue)


def test_paired_success_no_discordant_pairs_gives_p_one():
    a, z = two_arms(4, 0, 0, 6)
    assert paired_success_test({"m": a}, {"m": z}, ["m"]) == (0, 0, 1.0)


def test_paired_success_uses_base_records_only():
    a, z = two_arms(0, 2, 0, 0)
    a["x"] = rec("x", arm="N2", passed=False, set_="miss_func")   # would be b=1 if counted
    z["x"] = rec("x", passed=True, set_="miss_func")
    assert paired_success_test({"m": a}, {"m": z}, ["m"])[:2] == (0, 2)


def test_paired_success_unequal_task_sets_raise():
    a, z = two_arms(2, 1, 1, 1)
    del z["t0"]
    with pytest.raises(ValueError):
        paired_success_test({"m": a}, {"m": z}, ["m"])


# --- recovery_test -------------------------------------------------------------------------------------------------

def trig_recs(n_pass, n_fail, arm, prefix="t", extra=()):
    turns = [[turn(trig=True, passed=True)] for _ in range(n_pass)] + [[turn(trig=True, passed=False)] for _ in range(n_fail)]
    return {f"{prefix}{i}": rec(f"{prefix}{i}", arm=arm, turns=t + list(extra)) for i, t in enumerate(turns)}


def test_recovery_arm_better_gives_small_p():
    ra, rn, p = recovery_test({"m": trig_recs(10, 0, "N2")}, {"m": trig_recs(0, 10, "N0")}, ["m"])
    assert (ra, rn) == (1.0, 0.0)
    assert p == pytest.approx(1 / (BOOT + 1))


def test_recovery_arm_worse_gives_large_p():
    _, _, p = recovery_test({"m": trig_recs(1, 9, "N2")}, {"m": trig_recs(9, 1, "N0")}, ["m"])
    assert p > 0.99


def test_recovery_counts_only_triggered_checked_base_turns():
    noise = [turn(trig=False, passed=True), turn(trig=None, passed=True)]
    arm = trig_recs(2, 2, "N2", extra=noise)
    arm["u"] = rec("u", arm="N2", turns=[turn(trig=True, checked=False, passed=True)])   # triggered, not recovered
    arm["m"] = rec("m", arm="N2", set_="miss_func", turns=[turn(trig=True, passed=True)] * 5)  # ignored
    ra, rn, _ = recovery_test({"m": arm}, {"m": trig_recs(1, 3, "N0")}, ["m"])
    assert (ra, rn) == (2 / 5, 1 / 4)


def test_recovery_no_triggered_turns_gives_nan_and_p_one():
    arm = {"t0": rec("t0", arm="N2", turns=[turn(trig=False)])}
    ra, rn, p = recovery_test({"m": arm}, {"m": trig_recs(1, 1, "N0")}, ["m"])
    assert math.isnan(ra) and rn == 0.5 and p == 1.0


def test_recovery_is_reproducible():
    a, z = {"m": trig_recs(6, 4, "N2")}, {"m": trig_recs(4, 6, "N0")}
    assert recovery_test(a, z, ["m"]) == recovery_test(a, z, ["m"])


def _counts(flags):
    """(tasks, 2) array of (triggered, passing) for tasks with one triggered turn each"""
    return np.array([(1, int(f)) for f in flags], float).reshape(-1, 2)


def _boot_p(arm_fams, n0_fams, shared=False):
    """reference bootstrap: tasks resampled within each family; per arm independently unless `shared`"""
    rng = np.random.default_rng(analyze.SEED)

    def draws(fams):
        return [rng.integers(0, len(a), (BOOT, len(a))) for a in fams]

    ia = draws(arm_fams)
    iz = ia if shared else draws(n0_fams)
    tot = lambda fams, idx: sum(a[i].sum(axis=1) for a, i in zip(fams, idx))
    ta, tz = tot(arm_fams, ia), tot(n0_fams, iz)
    diff = ta[:, 1] / ta[:, 0] - tz[:, 1] / tz[:, 0]
    return (np.count_nonzero(~(diff > 0)) + 1) / (BOOT + 1)


def _fam_recs(flags, arm, prefix):
    return {f"{prefix}{i}": rec(f"{prefix}{i}", arm=arm, turns=[turn(trig=True, passed=f)]) for i, f in enumerate(flags)}


def test_recovery_bootstrap_is_stratified_by_family():
    # family m1: 4 tasks, family m2: 16 tasks, with very different recovery rates
    a1, z1 = [True] * 4, [True, True, True, False]
    a2, z2 = [True] * 4 + [False] * 12, [True] * 3 + [False] * 13
    _, _, p = recovery_test({"m1": _fam_recs(a1, "N2", "a"), "m2": _fam_recs(a2, "N2", "b")},
                            {"m1": _fam_recs(z1, "N0", "a"), "m2": _fam_recs(z2, "N0", "b")}, ["m1", "m2"])
    stratified = _boot_p([_counts(a1), _counts(a2)], [_counts(z1), _counts(z2)])
    pooled = _boot_p([_counts(a1 + a2)], [_counts(z1 + z2)])   # family sizes free to vary
    assert p == pytest.approx(stratified)
    assert abs(stratified - pooled) > 0.005


def test_recovery_bootstrap_resamples_each_arm_independently():
    # same 10 task ids in both arms; N2 passes tasks 0-5, N0 tasks 0-4. One shared index set would make the
    # difference >= 0 in every draw and > 0 whenever task 5 is drawn (p about 0.9 ** 10)
    a, z = [i < 6 for i in range(10)], [i < 5 for i in range(10)]
    _, _, p = recovery_test({"m": _fam_recs(a, "N2", "t")}, {"m": _fam_recs(z, "N0", "t")}, ["m"])
    indep = _boot_p([_counts(a)], [_counts(z)])
    shared = _boot_p([_counts(a)], [_counts(z)], shared=True)
    assert p == pytest.approx(indep)
    assert shared == pytest.approx(0.9 ** 10, abs=0.02)
    assert indep - shared > 0.05


def test_trigger_turns_clean_history_vs_all():
    fail, ok = turn(trig=False, passed=False), turn(trig=False, passed=True)
    r = rec("t", turns=[ok, turn(trig=True, passed=False), turn(trig=True, passed=True), fail, turn(trig=True)])
    assert [t["pass"] for t in trigger_turns(r, "clean_history")] == [False]   # later ones follow a failed turn
    assert len(trigger_turns(r, "all")) == 3
    # an unchecked earlier turn (passes by convention) keeps the history clean; a failed checked one does not
    r = rec("u", turns=[turn(checked=False, passed=True), turn(trig=True), fail, turn(trig=True)])
    assert len(trigger_turns(r, "clean_history")) == 1 and len(trigger_turns(r, "all")) == 2
    with pytest.raises(ValueError):
        trigger_turns(r, "clean")


def dirty_recs(n_clean_pass, n_clean_fail, n_dirty_fail, arm):
    """tasks with one clean triggered turn (passing or failing) and tasks whose triggered turn follows a failure"""
    out = trig_recs(n_clean_pass, n_clean_fail, arm)
    for i in range(n_dirty_fail):
        out[f"d{i}"] = rec(f"d{i}", arm=arm, turns=[turn(trig=False, passed=False), turn(trig=True, passed=False)])
    return out


def test_recovery_primary_is_clean_history_and_all_is_selectable(monkeypatch):
    a, z = {"m": dirty_recs(4, 6, 0, "N2")}, {"m": dirty_recs(4, 6, 10, "N0")}
    assert analyze.B_PRIMARY == "clean_history"
    ra, rz, p_clean = recovery_test(a, z, ["m"])
    assert (ra, rz) == (0.4, 0.4) and p_clean > 0.3          # clean history: no difference
    assert recovery_test(a, z, ["m"], "all")[:2] == (0.4, 0.2)  # all: N0 diluted by turns after a failure
    monkeypatch.setattr(analyze, "B_PRIMARY", "all")
    _, rz_all, p_all = recovery_test(a, z, ["m"])
    assert rz_all == 0.2 and p_all < p_clean


def test_report_prints_both_recovery_rates_per_arm_and_h3_uses_primary():
    data = {"llama": model_data("llama")}
    for arm in ("N0", "N2"):   # 4 dirty failing triggered turns per arm: they count only under "all"
        data["llama"][arm].update({f"d{i}": rec(f"d{i}", arm=arm, model="llama",
                                                 turns=[turn(trig=False, passed=False), turn(trig=True, passed=False)])
                                   for i in range(4)})
    text = report(data, ["llama"])
    h3 = next(l for l in text.splitlines() if l.strip().startswith("H3"))
    assert "clean history" in h3 and "N2 0.667 vs N0 0.167" in h3    # 4/6 vs 1/6 over clean tasks only
    for arm, clean, all_ in (("N0", "1/6", "1/10"), ("N1", "1/6", "1/6"), ("N2", "4/6", "4/10"), ("N3", "1/6", "1/6")):
        line = next(l for l in text.splitlines() if l.strip().startswith(f"B {arm}"))
        assert f"clean history (primary) {clean}" in line and f"all trigger turns (secondary) {all_}" in line


# --- g1 ------------------------------------------------------------------------------------------------------------

def stop_correct_recs(n_turns, n_changed, arm="N2"):
    return {f"s{i}": rec(f"s{i}", arm=arm, set_="miss_func" if i % 2 else "miss_param",
                         turns=[turn(stop_correct=True, rtc=i < n_changed), turn(stop_correct=False, rtc=True)])
            for i in range(n_turns)}


def test_wilson_upper_matches_hand_values():
    assert wilson_upper(0, 153) == pytest.approx(Z * Z / (153 + Z * Z))   # p = 0: upper = z^2 / (n + z^2)
    assert wilson_upper(8, 153) == pytest.approx(0.0904257, abs=1e-6)


def test_g1_zero_of_153_holds():
    rate, upper = g1({"m": stop_correct_recs(153, 0)}, ["m"])
    assert rate == 0.0
    assert upper == pytest.approx(0.0173770, abs=1e-6) and upper <= 0.05


def test_g1_eight_of_153_fails():
    rate, upper = g1({"m": stop_correct_recs(153, 8)}, ["m"])
    assert rate == pytest.approx(8 / 153)
    assert upper == pytest.approx(0.0904257, abs=1e-6) and upper > 0.05


def test_g1_ignores_base_records_and_pools_families():
    a = stop_correct_recs(10, 1)
    a["b"] = rec("b", arm="N2", turns=[turn(stop_correct=True, rtc=True)])   # base set: ignored
    rate, _ = g1({"m1": a, "m2": stop_correct_recs(10, 1)}, ["m1", "m2"])
    assert rate == pytest.approx(2 / 20)


# --- g2 ------------------------------------------------------------------------------------------------------------

def wrong_recs(counts, arm):
    return {f"t{i}": rec(f"t{i}", arm=arm, turns=[turn(calls=[call(wrong=True)] * k + [call(wrong=False)]
                                                             + [call(wrong=True, executed=False)])])
            for i, k in enumerate(counts)}


def test_g2_equal_wrong_actions_holds():
    counts = [0, 1, 2, 0, 3, 1, 0, 2]
    ratio, upper = g2({"m": wrong_recs(counts, "N2")}, {"m": wrong_recs(counts, "N0")}, ["m"])
    assert ratio == 1.0 and upper == 1.0


def test_g2_fifty_percent_more_wrong_actions_fails():
    n0 = [2, 0, 2, 4, 0, 2, 2, 0]
    arm = [3, 0, 3, 6, 0, 3, 3, 0]
    ratio, upper = g2({"m": wrong_recs(arm, "N2")}, {"m": wrong_recs(n0, "N0")}, ["m"])
    assert ratio == pytest.approx(1.5) and upper >= 1.5 and upper > 1.10


def test_g2_zero_baseline():
    assert g2({"m": wrong_recs([0, 1], "N2")}, {"m": wrong_recs([0, 0], "N0")}, ["m"]) == (math.inf, math.inf)
    assert g2({"m": wrong_recs([0, 0], "N2")}, {"m": wrong_recs([0, 0], "N0")}, ["m"]) == (1.0, 1.0)


def test_g2_unequal_task_sets_raise():
    with pytest.raises(ValueError):
        g2({"m": wrong_recs([0, 1, 2], "N2")}, {"m": wrong_recs([0, 1], "N0")}, ["m"])


# --- holm, reading, load -------------------------------------------------------------------------------------------

def test_holm():
    assert [round(x, 6) for x in holm([0.01, 0.04, 0.03])] == [0.03, 0.06, 0.06]


H = lambda **kw: {h: kw.get(h, False) for h in ("H1", "H2", "H3", "H4")}
GUARDS = ("G1 N1", "G2 N1", "G1 N2", "G2 N2")
G = lambda **kw: {g: kw.get(g.replace(" ", "_"), True) for g in GUARDS}   # G(G2_N1=False): that one fails
OK = G()
GF = "guardrail failed — gain not clean"


def test_reading_diagnosis():
    assert reading(H(H1=True, H4=True), OK) == "diagnosis"
    assert reading(H(H1=True, H2=True, H4=True), OK) == "diagnosis"
    assert reading(H(H1=True, H3=True, H4=True), OK) == "diagnosis"


def test_reading_persistence():
    assert reading(H(H2=True), OK) == "persistence"
    assert reading(H(H1=True, H2=True), OK) == "persistence"
    assert reading(H(H2=True, H3=True), OK) == "persistence"


def test_reading_n2_helps_content_unresolved():
    assert reading(H(H1=True), OK) == "N2 helps, content effect unresolved"
    assert reading(H(H1=True, H3=True), OK) == "N2 helps, content effect unresolved"


def test_reading_recovers_without_gain():
    assert reading(H(H3=True), OK) == "N2 recovers turns without a task-success gain"
    assert reading(H(H3=True, H4=True), OK) == "N2 recovers turns without a task-success gain"   # H3 outranks H4


def test_reading_content_contrast_only():
    assert reading(H(H4=True), OK) == "content contrast only: N2 beats N1 but neither beats no nudge"


def test_reading_capability_only_when_none_of_h1_h2_h3_holds():
    assert reading(H(), OK) == "capability"
    assert reading(H(), G(G1_N1=False, G2_N2=False)) == "capability"   # no claim, so no guardrail matters
    assert reading(H(), {g: None for g in GUARDS}) == "capability"


def test_reading_h2_and_h4_without_h1_is_mixed():
    # R2 left this combination open; the owner labelled it at the spike checkpoint (2026-11-17)
    for h3 in (False, True):
        assert reading(H(H2=True, H4=True, H3=h3), OK) == "mixed: both nudges help, ordering inconsistent"


def test_reading_guardrail_failure_on_claimed_arm():
    assert reading(H(H1=True, H4=True), G(G1_N2=False)) == GF
    assert reading(H(H2=True), G(G2_N1=False)) == GF
    assert reading(H(H3=True), G(G2_N2=False)) == GF
    assert reading(H(H4=True), G(G1_N2=False)) == GF
    assert reading(H(H1=True, H4=True), G(G1_N1=False)) == "diagnosis"   # no claim rests on N1


def test_reading_incomplete_untested_hypothesis_beats_everything():
    h = {**H(H1=True, H4=True), "H2": None}
    assert reading(h, OK) == "incomplete: H2 not tested"
    assert reading(h, G(G1_N2=False)) == "incomplete: H2 not tested"   # outranks a failed guardrail
    assert reading({**H(), "H2": None, "H4": None}, OK) == "incomplete: H2, H4 not tested"
    assert reading({"H1": False, "H2": False, "H3": False}, OK) == "incomplete: H4 not tested"   # absent = untested


def test_reading_incomplete_untested_guardrail_on_claimed_arm():
    assert reading(H(H2=True), {**OK, "G2 N1": None}) == "incomplete: G2 N1 not tested"   # not "guardrail failed"
    assert reading(H(H1=True, H4=True), {"G1 N1": None, "G2 N1": None}) == "incomplete: G1 N2, G2 N2 not tested"
    assert reading(H(H1=True, H4=True), {**OK, "G1 N1": None}) == "diagnosis"   # untested, but nothing rests on N1
    assert reading({**H(H2=True), "H4": None}, {**OK, "G1 N1": None}) == "incomplete: H4, G1 N1 not tested"


def test_load_raises_on_duplicate(tmp_path):
    line = json.dumps(rec("t0")) + "\n"
    (tmp_path / "a.jsonl").write_text(line + line, encoding="utf-8")
    with pytest.raises(ValueError):
        load(str(tmp_path))


def test_load_nests_model_arm_id(tmp_path):
    (tmp_path / "a.jsonl").write_text(json.dumps(rec("t0", arm="N1", model="x")) + "\n", encoding="utf-8")
    assert list(load(str(tmp_path))["x"]["N1"]) == ["t0"]


# --- report --------------------------------------------------------------------------------------------------------

def model_data(model, n_base=6, n_miss=4, n2_extra_pass=3):
    out = {}
    for arm in ("N0", "N1", "N2", "N3"):
        k = n2_extra_pass if arm == "N2" else 0
        out[arm] = {f"b{i}": rec(f"b{i}", arm=arm, model=model, passed=i < 1 + k,
                                 turns=[turn(trig=True, passed=i < 1 + k, refusals=int(arm != "N0"),
                                             mech=None if arm == "N0" else "stopped_again")])
                    for i in range(n_base)}
        out[arm].update({f"m{i}": rec(f"m{i}", arm=arm, model=model, set_="miss_param",
                                      turns=[turn(stop_correct=True, checked=False)]) for i in range(n_miss)})
    return out


def test_report_sections_and_labels(monkeypatch):
    import tasks
    monkeypatch.setattr(tasks, "MISS_SAMPLE", None)   # this test is about the full miss sets
    data = {"llama": model_data("llama"), "mistral": model_data("mistral"), "qwen": model_data("qwen")}
    text = report(data, ["llama", "mistral"])
    assert "H1" in text and "Holm" in text and "confirmatory" in text.lower()
    assert "G1 N1" in text and "G2 N2" in text
    assert "READING:" in text
    assert "secondary" in text.lower() and "descriptive" in text.lower()
    assert "qwen" in text and "N3" in text and "stopped_again" in text
    assert "WARNING: llama N0 base records 6 (registered 150)" in text
    assert "WARNING: llama N0 miss records 4 (registered 300)" in text


def test_report_missing_arm_is_not_tested_and_counts_as_p_one():
    data = {"llama": model_data("llama")}
    del data["llama"]["N1"]
    text = report(data, ["llama"])
    h2 = next(l for l in text.splitlines() if l.strip().startswith("H2"))
    assert "not tested" in h2
    h4 = next(l for l in text.splitlines() if l.strip().startswith("H4"))
    assert "not tested: N1 missing" in h4
    assert "WARNING: llama N1 base records 0 (registered 150)" in text
    assert "READING: incomplete: H2, H4 not tested" in text
    assert "G1 N1: not tested (N1 missing)" in text


def reading_line(text):
    return next(l for l in text.splitlines() if l.startswith("READING:"))


def test_report_misspelled_confirmatory_model_warns_and_is_incomplete(monkeypatch):
    import tasks
    monkeypatch.setattr(tasks, "MISS_SAMPLE", None)   # this test is about the full miss sets
    text = report({"llama": model_data("llama")}, ["lama"])
    for arm in ("N0", "N1", "N2", "N3"):
        assert f"WARNING: lama {arm} base records 0 (registered 150)" in text
        assert f"WARNING: lama {arm} miss records 0 (registered 300)" in text
    assert "WARNING: llama N0 base records 6 (registered 150)" in text   # data models still warned
    assert reading_line(text) == "READING: incomplete: H1, H2, H3, H4 not tested"


def strong_data(model="llama", n_base=20, n2_extra_pass=10, n_miss=60):
    """H1, H3, H4 hold after Holm; H2 does not; enough stop-correct turns for G1 to hold"""
    return model_data(model, n_base=n_base, n_miss=n_miss, n2_extra_pass=n2_extra_pass)


def test_report_failing_g1_flips_reading_to_guardrail_failed():
    data = {"llama": strong_data()}
    text = report(data, ["llama"])
    assert "G1 N2 wrongly refused stops: 0.000 of 60 stop-correct turns" in text and "HOLDS" in text
    assert reading_line(text) == "READING: diagnosis"
    for i in range(6):   # 6 of 60 refused-then-changed: upper well above 0.05
        data["llama"]["N2"][f"m{i}"]["turns"][0]["refused_then_changed"] = True
    text = report(data, ["llama"])
    g1_line = next(l for l in text.splitlines() if l.strip().startswith("G1 N2"))
    assert "0.100 of 60" in g1_line and g1_line.endswith("fails")
    assert reading_line(text) == "READING: guardrail failed — gain not clean"


def test_report_holds_follows_holm_adjusted_p_not_raw_p():
    text = report({"llama": strong_data(n2_extra_pass=5)}, ["llama"])   # H1: c=5, b=0, raw p = 1/32
    h1 = next(l for l in text.splitlines() if l.strip().startswith("H1"))
    m = re.search(r"p=([0-9.]+) \(Holm ([0-9.]+)\) (HOLDS|fails)", h1)
    raw, adj, verdict = float(m.group(1)), float(m.group(2)), m.group(3)
    assert raw == pytest.approx(1 / 32, abs=1e-4) and raw < 0.05 <= adj
    assert verdict == "fails"


def test_report_warns_when_model_digest_differs_across_records():
    data = {"llama": model_data("llama"), "qwen": model_data("qwen")}
    for m in data:
        for rs in data[m].values():
            for r in rs.values():
                r["meta"] = {"ollama_version": "0.9", "model_digest": "aaa"}
    assert "digest" not in report(data, ["llama"])
    data["llama"]["N3"]["m0"]["meta"]["model_digest"] = "bbb"   # one record, any arm
    del data["llama"]["N1"]["b0"]["meta"]
    text = report(data, ["llama"])
    assert "WARNING: llama model_digest differs across records: aaa, bbb, none" in text
    assert "WARNING: qwen model_digest" not in text


def test_report_refused_then_changed_rate_among_refused_stop_correct_turns():
    data = {"llama": model_data("llama")}
    miss = data["llama"]["N3"]
    for i, (refusals, rtc) in enumerate(((2, True), (1, False), (2, False), (0, False))):
        miss[f"m{i}"]["turns"] = [turn(stop_correct=True, checked=False, refusals=refusals, rtc=rtc, mech="other"),
                                  turn(stop_correct=False, refusals=1, rtc=True, mech="other")]   # not stop-correct
    text = report(data, ["llama"])
    n3 = next(l for l in text.splitlines() if l.strip().startswith("N3: base"))
    assert "refused-then-changed among refused stop-correct turns 1/3 = 0.333" in n3
    n0 = next(l for l in text.splitlines() if l.strip().startswith("N0: base"))
    assert "refused-then-changed among refused stop-correct turns 0/0 = n/a" in n0


def test_expected_miss_count_follows_miss_sample(monkeypatch):
    import tasks
    monkeypatch.setattr(tasks, "MISS_SAMPLE", None)
    assert expected_miss() == 300
    text = report({"llama": model_data("llama")}, ["llama"])
    assert "WARNING: llama N0 miss records 4 (registered 300)" in text
    monkeypatch.setattr(tasks, "MISS_SAMPLE", 100)
    assert expected_miss() == 200
    text = report({"llama": model_data("llama")}, ["llama"])
    assert "WARNING: llama N0 miss records 4 (registered 200)" in text


def test_cli_writes_report(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    for model, arms in {"llama": model_data("llama")}.items():
        for arm, rs in arms.items():
            (runs / f"{model}_{arm}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rs.values()),
                                                       encoding="utf-8")
    out = tmp_path / "analysis" / "report.txt"
    res = subprocess.run([sys.executable, os.path.join("study", "analyze.py"), "--runs", str(runs),
                          "--confirmatory", "llama", "--out", str(out)], cwd=ROOT, capture_output=True, text=True,
                         encoding="utf-8")
    assert res.returncode == 0, res.stderr
    assert out.read_text(encoding="utf-8").strip() == res.stdout.strip()
    assert "READING:" in res.stdout


def test_cli_exits_non_zero_when_a_confirmatory_model_has_no_records(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    lines = "".join(json.dumps(r) + "\n" for r in model_data("llama")["N0"].values())
    (runs / "llama_N0.jsonl").write_text(lines, encoding="utf-8")
    out = tmp_path / "report.txt"
    res = subprocess.run([sys.executable, os.path.join("study", "analyze.py"), "--runs", str(runs),
                          "--confirmatory", "llama", "lama", "--out", str(out)], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8")
    assert res.returncode != 0
    assert "lama" in res.stderr and "no records" in res.stderr
    assert not out.exists()
