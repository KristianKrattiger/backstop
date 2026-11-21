"""study/smoke_report.py on synthetic records with known answers (exploratory; no network)."""
import pytest

from study import smoke_report as sr


def task(tid="t", gt=(("f()", "g()"),), family="fam"):
    return {"id": tid, "family": family, "ground_truth": [list(g) for g in gt]}


def call(name, step=0, err=False, wrong=False):
    return {"step": step, "name": name, "args": {}, "executed": True, "text": "x", "is_error": err,
            "changed": not err, "wrong": wrong}


def stop(step, trigger=True, kind="error", fired=False, names=None, decision="refuse"):
    return {"step": step, "trigger": trigger, "decision": decision, "kind": kind if decision == "refuse" else "accept",
            "hint_names": names, "hint_source": "D" if fired else None, "d_fired": fired}


def turn(ti=0, checked=True, ok=True, trig=True, sc=False, calls=(), stops=(), er=0, changed=False, fam="fam"):
    return {"turn": ti, "checked": checked, "pass": ok, "trigger_at_first_stop": trig, "stop_correct": sc,
            "calls": list(calls), "stops": list(stops), "error_refusals": er, "refusals": er,
            "refused_then_changed": changed, "family": fam}


def rec(tid, arm, turns, elapsed=60.0, task_pass=None):
    tp = all(t["pass"] for t in turns) if task_pass is None else task_pass
    return {"id": tid, "arm": arm, "model": "m", "seed": 1, "task_pass": tp, "turns": turns, "elapsed_s": elapsed,
            "model_calls": 3}


# ---- band check --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rate,ok", [(0.0, False), (0.09, False), (0.10, True), (0.5, True), (0.70, True),
                                     (0.71, False), (1.0, False)])
def test_band_check(rate, ok):
    assert sr.band_check(rate) is ok


def test_band_line_prints_pass_fail():
    assert "PASS" in sr.band_line(5, 10) and "FAIL" not in sr.band_line(5, 10)
    assert "FAIL" in sr.band_line(0, 10) and "PASS" not in sr.band_line(0, 10)


# ---- recovery (backstop clean-history definition) ------------------------------------------------------------------

def test_recovery_known_answer():
    recs = [
        rec("a", "N2", [turn(0, trig=True, ok=True, er=1)]),                                  # recovered
        rec("b", "N2", [turn(0, trig=True, ok=False, er=1)]),                                 # refused, not recovered
        rec("c", "N2", [turn(0, trig=True, ok=True, er=2), turn(1, trig=True, ok=False, er=1)]),  # 2 clean turns? t1 clean
        rec("d", "N2", [turn(0, trig=True, ok=False, er=1), turn(1, trig=True, ok=True, er=1)]),  # t1 not clean: excluded
        rec("e", "N2", [turn(0, trig=True, ok=True, sc=True, checked=False, er=1)]),          # stop-correct: excluded
        rec("f", "N2", [turn(0, trig=False, ok=True)]),                                       # no trigger: excluded
        rec("g", "N2", [turn(0, trig=True, ok=True, er=0)]),                                  # trigger, never refused
    ]
    r = sr.recovery(recs)
    # clean trigger turns: a0, b0, c0, c1, d0, g0 -> 6; refused (error_refusals>=1): a0, b0, c0, c1, d0 -> 5;
    # recovered (pass): a0, c0 -> 2
    assert (r["trigger"], r["refused"], r["recovered"]) == (6, 5, 2)
    assert r["rate"] == pytest.approx(2 / 5)


def test_recovery_empty():
    r = sr.recovery([])
    assert r["refused"] == 0 and r["rate"] is None


# ---- D fire rate and precision -------------------------------------------------------------------------------------

def test_d_fire_rate_and_precision_known_answer():
    t = task("t1", gt=[["f()", "g()"]])
    # f ran fine before each refusal, so the remaining GT names are [g]
    def d_turn(hint, fired):
        return turn(0, calls=[call("f", 0), call("h", 1, err=True)], stops=[stop(2, fired=fired, names=hint)], er=1)
    recs = [
        rec("t1", "D", [d_turn(["g"], True)]),        # fired, hit
        rec("t1", "D", [d_turn(["f"], True)]),        # fired, names a done function: miss
        rec("t1", "D", [d_turn(["f", "g"], True)]),   # fired, hit (one remaining name)
        rec("t1", "D", [d_turn(None, False)]),        # no hint
        rec("t1", "D", [turn(0, stops=[stop(2, trigger=False, decision="accept")])]),  # accept: not a refusal
        rec("t1", "D", [turn(0, stops=[stop(2, kind="format")])]),                    # format refusal: not counted
    ]
    d = sr.d_stats(recs, {"t1": t})
    assert (d["refusals"], d["fired"], d["hits"]) == (4, 3, 2)
    assert d["fire_rate"] == pytest.approx(3 / 4)
    assert d["precision"] == pytest.approx(2 / 3)


def test_d_precision_uses_calls_before_the_refusal_only():
    t = task("t1", gt=[["f()", "g()"]])
    # g is called AFTER the refusal; before it only f ran, so a hint naming g is a hit
    r = rec("t1", "D", [turn(0, calls=[call("f", 0), call("g", 3)], stops=[stop(2, fired=True, names=["g"])], er=1)])
    assert sr.d_stats([r], {"t1": t})["hits"] == 1


def test_d_stats_no_refusals():
    d = sr.d_stats([], {})
    assert d["fire_rate"] is None and d["precision"] is None


# ---- trigger share, stop-correct, wrong actions --------------------------------------------------------------------

def test_trigger_share_fixable_turns():
    recs = [rec("a", "N0", [turn(0, trig=True, ok=False), turn(1, trig=False), turn(2, sc=True, checked=False, trig=True)]),
            rec("b", "N0", [turn(0, trig=None, ok=False)])]
    s = sr.trigger_share(recs)
    assert (s["fixable"], s["trigger"]) == (3, 1)   # the stop-correct turn is not fixable; trig=None is not a trigger


def test_stop_correct_refused_then_changed():
    recs = [rec("a", "N2", [turn(0, sc=True, checked=False, changed=True), turn(1, sc=True, checked=False),
                            turn(2)])]
    s = sr.stop_correct_changed(recs)
    assert (s["n"], s["changed"]) == (2, 1)


def test_wrong_actions():
    recs = [rec("a", "N2", [turn(0, calls=[call("f", wrong=True), call("g", 1, wrong=True)]), turn(1, calls=[call("h")])]),
            rec("b", "N2", [turn(0, calls=[call("f")])])]
    w = sr.wrong_actions(recs)
    assert (w["wrong"], w["tasks"], w["tasks_any"]) == (2, 2, 1)


# ---- R-A downstream check ---------------------------------------------------------------------------------------

def test_skipped_prerequisite_share():
    tasks = {"a": task("a", gt=[["f()", "g()"]]), "b": task("b", gt=[["f()", "g()"]]), "c": task("c", gt=[["f()", "g()"]])}
    # a: error call g, f never made -> skipped prerequisite; b: error call f (first GT name) -> right function;
    # c: passing trigger turn -> not a failing turn
    ra = rec("a", "N0", [turn(0, ok=False, calls=[call("g", 0, err=True)], stops=[stop(1)])])
    rb = rec("b", "N0", [turn(0, ok=False, calls=[call("f", 0, err=True)], stops=[stop(1)])])
    rc = rec("c", "N0", [turn(0, ok=True, calls=[call("g", 0, err=True)], stops=[stop(1)])])
    s = sr.skipped_prereq_share([ra, rb, rc], tasks)
    assert (s["failing_trigger"], s["skipped"]) == (2, 1)


# ---- absorbing-failure refit --------------------------------------------------------------------------------------

def test_absorbing_refit_known_answer():
    ok = lambda i, **k: turn(i, ok=True, trig=False, **k)  # noqa: E731
    n0 = [rec("1", "N0", [ok(0), ok(1)]), rec("2", "N0", [ok(0), ok(1)]),
          rec("3", "N0", [ok(0), turn(1, ok=False, trig=True)]),
          rec("4", "N0", [turn(0, ok=False, trig=True), ok(1)])]
    n2 = [rec("3", "N2", [turn(0, ok=True, trig=False), turn(1, ok=True, trig=True, er=1)])]
    f = sr.absorbing_fit(n0, n2)
    # q = P(pass | prev pass) = 2/3; every after-pass failure is a trigger turn (tr = 1); with qe = 2/3 + rv/3:
    # pred(rv) = (rv + rv * qe) / 4 = 0.08  ->  rv^2 + 5 rv - 0.96 = 0
    assert f["q"] == pytest.approx(2 / 3)
    assert f["tr"] == pytest.approx(1.0)
    assert f["r_needed"] == pytest.approx((-5 + (25 + 3.84) ** 0.5) / 2, abs=1e-4)
    assert f["r_obs"] == pytest.approx(1.0)  # the one refused clean trigger turn of N2 passed


def test_absorbing_refit_unreachable_and_empty():
    n0 = [rec("1", "N0", [turn(0, ok=True, trig=False)])]
    assert sr.absorbing_fit(n0, [])["r_needed"] is None


# ---- timing ------------------------------------------------------------------------------------------------------

def test_projected_gpu_hours_is_a_function_of_n():
    means = {"N0": 60.0, "N2": 120.0, "D": 120.0, "H": 120.0}   # seconds per task-arm
    assert sr.projected_gpu_hours(means, 40) == pytest.approx(40 * 420 / 3600)
    assert sr.projected_gpu_hours(means, 100) == pytest.approx(100 * 420 / 3600)


# ---- the whole report -------------------------------------------------------------------------------------------

def test_build_report_header_and_sections():
    tasks = {"t1": task("t1")}
    recs = []
    for a in ("N0", "N2", "D", "H"):
        recs.append(rec("t1", a, [turn(0, ok=(a != "N0"), trig=True, er=0 if a == "N0" else 1,
                                       calls=[call("f", 0, err=True)], stops=[stop(1)])]))
    text = sr.build_report(recs, tasks)
    assert "generator-dev, exploratory, n=1 tasks, seed 1" in text
    assert "exploratory (smoke on generator-dev)" in text
    assert "FAIL" in text and "[0.10, 0.70]" in text          # N0 success 0/1 is outside the band
    for needle in ("recovery", "D fire rate", "D precision", "skipped", "37-45", "absorbing", "secondary", "GPU-hours"):
        assert needle.lower() in text.lower(), needle


# ---- review fixes: labels, H3 rate, like-for-like R-A, truncated lines ---------------------------------------------

def test_h3_rate_counts_every_clean_history_trigger_turn():
    recs = [
        rec("a", "N0", [turn(0, trig=True, ok=True)]),                                         # checked, pass
        rec("b", "N0", [turn(0, trig=True, ok=False)]),                                        # checked, fail
        rec("c", "N0", [turn(0, trig=True, ok=True, sc=True, checked=False)]),                 # stop-correct, unchecked: in the denominator only
        rec("d", "N0", [turn(0, trig=True, ok=False), turn(1, trig=True, ok=True)]),           # second turn: history not clean
        rec("e", "N0", [turn(0, trig=False, ok=True)]),                                        # no trigger
    ]
    h = sr.h3_rate(recs)
    assert (h["pass"], h["trigger"]) == (1, 4)
    assert h["rate"] == pytest.approx(1 / 4)


def test_skipped_share_on_refused_clean_b_turns_known_answer():
    tasks = {k: task(k, gt=[["f()", "g()"]]) for k in "abcd"}
    def rt(tid, name, ok, er=1):
        return rec(tid, "N2", [turn(0, ok=ok, er=er, calls=[call(name, 0, err=True)], stops=[stop(1)])])
    recs = [rt("a", "g", True),       # skipped prerequisite, recovered (passing counts too)
            rt("b", "g", False),      # skipped prerequisite, failed
            rt("c", "f", False),      # right function
            rt("d", "g", False, er=0)]  # not refused: excluded
    s = sr.skipped_prereq_share_refused(recs, tasks)
    assert (s["refused"], s["skipped"]) == (3, 2)


def test_loader_skips_a_truncated_line_with_a_warning(tmp_path):
    import json
    good = json.dumps(rec("a", "N0", [turn(0)]))
    (tmp_path / "m_N0.jsonl").write_text(good + "\n" + good.replace('"a"', '"b"') + "\n" + '{"id": "c", "ar', encoding="utf-8")
    with pytest.warns(UserWarning, match="m_N0.jsonl"):
        recs = sr.load_records(str(tmp_path))
    assert [r["id"] for r in recs] == ["a", "b"]


def test_report_labels_recovery_and_h3_and_like_for_like_ra():
    tasks = {"t1": task("t1")}
    recs = [rec("t1", a, [turn(0, ok=(a != "N0"), trig=True, er=0 if a == "N0" else 1,
                               calls=[call("g", 0, err=True)], stops=[stop(1)])]) for a in ("N0", "N2", "D", "H")]
    text = sr.build_report(recs, tasks)
    assert "recovery r (why_gate rr; registered H1 measure)" in text
    assert "analyze.py H3 rate (secondary)" in text
    assert "backstop M5, refused B turns in N1/N2, 37-45%" in text
    assert "38-44" not in text


# ---- label: the report must not call confirmatory data "exploratory" (PREREG review, refit secondary) --------------

def _one_task_recs():
    recs = []
    for a in ("N0", "N2", "D", "H"):
        recs.append(rec("t1", a, [turn(0, ok=(a != "N0"), trig=True, er=0 if a == "N0" else 1,
                                       calls=[call("f", 0, err=True)], stops=[stop(1)])]))
    return recs


def test_build_report_with_a_label_drops_the_generator_dev_wording():
    text = sr.build_report(_one_task_recs(), {"t1": task("t1")}, label="confirmatory (test split)")
    head = "\n".join(text.splitlines()[:4])
    assert "confirmatory (test split)" in head
    assert "exploratory" not in head and "generator-dev" not in head and "smoke on" not in head


def test_cli_label_reaches_the_header(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, "load_records", lambda runs, model=None: _one_task_recs())
    monkeypatch.setattr(sr, "load_task_map", lambda pool, ids: {"t1": task("t1")})
    out = tmp_path / "r.txt"
    sr.main(["--runs", str(tmp_path), "--out", str(out), "--label", "confirmatory (test split)"])
    assert out.read_text(encoding="utf-8").splitlines()[0].endswith("confirmatory (test split), n=1 tasks, seed 1")


def test_labelled_report_never_calls_the_data_exploratory_or_a_smoke():
    recs = _one_task_recs()
    for r in recs:
        r["cached_calls"], r["fresh_calls"] = 0, 1   # branched records: section 11 prints too
    text = sr.build_report(recs, {"t1": task("t1")}, label="confirmatory (test split)")
    assert "10. ABSORBING-FAILURE REFIT (secondary;" in text
    assert "exploratory" not in text.lower() and "this smoke" not in text.lower()
    plain = sr.build_report(recs, {"t1": task("t1")})
    assert "10. ABSORBING-FAILURE REFIT (secondary, exploratory;" in plain
