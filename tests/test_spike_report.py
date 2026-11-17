import json, os, subprocess, sys

from study.spike_report import STOP_THRESHOLD, format_report, main, summarize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def turn(trig=None, checked=True, passed=True, refusals=0, mech=None):
    return {"turn": 0, "checked": checked, "pass": passed, "refusals": refusals,
            "trigger_at_first_stop": trig, "mechanism": mech}


def rec(turns, arm="N2", task_pass=True, id="t"):
    return {"id": id, "arm": arm, "model": "m", "seed": 1, "task_pass": task_pass, "turns": turns}


def n2_records(recovered, triggered):
    """one record whose turns are `triggered` triggered turns, `recovered` of them checked and passing"""
    turns = [turn(trig=True, checked=True, passed=i < recovered) for i in range(triggered)]
    return [rec(turns)]


def test_recovery_counts_each_triggered_turn_once():
    recs = [rec([turn(trig=True, passed=True), turn(trig=True, passed=False),
                 turn(trig=False, passed=True), turn(trig=None, passed=True)]),
            rec([turn(trig=True, passed=True), turn(trig=True, checked=False, passed=True)])]
    s = summarize(recs)
    assert s["triggered_turns"] == 4          # the unchecked triggered turn counts as triggered but not recovered
    assert s["recovered"] == 2
    assert s["recovery_rate"] == 0.5


def test_no_triggered_turns_gives_zero_rate_without_dividing():
    s = summarize([rec([turn(trig=False), turn(trig=None)])])
    assert (s["triggered_turns"], s["recovered"], s["recovery_rate"]) == (0, 0, 0.0)
    assert "no triggered turns" in format_report("f", s)


def test_mechanism_counts_only_refused_turns():
    recs = [rec([turn(refusals=1, mech="recovered"), turn(refusals=2, mech="stopped_again"),
                 turn(refusals=0, mech="recovered"), turn(refusals=1, mech="recovered")])]
    assert summarize(recs)["mechanism_counts"] == {"recovered": 2, "stopped_again": 1}


def test_refusals_per_turn_and_task_success():
    recs = [rec([turn(refusals=2), turn(refusals=0)], task_pass=True),
            rec([turn(refusals=1), turn(refusals=1)], task_pass=False)]
    s = summarize(recs)
    assert s["refusals_per_turn"] == 1.0
    assert s["task_success"] == 0.5


def test_stop_rule_fires_at_009_not_at_010(tmp_path):
    def run(recovered, triggered):
        p = tmp_path / f"n2_{recovered}.jsonl"
        p.write_text("\n".join(json.dumps(r) for r in n2_records(recovered, triggered)), encoding="utf-8")
        out = tmp_path / f"out_{recovered}.txt"
        main([str(p), "--out", str(out)])
        return out.read_text(encoding="utf-8")
    assert STOP_THRESHOLD == 0.10
    assert "SPIKE STOP RULE: TRIGGERED" in run(9, 100)
    text = run(10, 100)
    assert "SPIKE STOP RULE: not triggered" in text and "SPIKE STOP RULE: TRIGGERED" not in text


def test_n2_identified_by_arm_not_filename_and_rule_only_with_n2(tmp_path, capsys):
    n0 = tmp_path / "x_N2.jsonl"           # misleading filename: records say N0
    n0.write_text(json.dumps(rec([turn(trig=True, passed=False)], arm="N0")), encoding="utf-8")
    out = tmp_path / "sub" / "dir" / "r.txt"   # directory is created
    main([str(n0), "--out", str(out)])
    assert "SPIKE STOP RULE" not in out.read_text(encoding="utf-8")
    n2 = tmp_path / "other.jsonl"
    n2.write_text(json.dumps(rec([turn(trig=True, passed=False)], arm="N2")), encoding="utf-8")
    main([str(n0), str(n2), "--out", str(out)])
    text = out.read_text(encoding="utf-8")
    assert "SPIKE STOP RULE: TRIGGERED" in text
    assert "SPIKE STOP RULE" in capsys.readouterr().out
    assert text.count(str(n0)) == 1 and text.count(str(n2)) == 1   # one section per run file


def test_runs_as_script_from_repo_root(tmp_path):
    f = tmp_path / "r.jsonl"
    f.write_text(json.dumps(rec([turn(trig=True, passed=True)])), encoding="utf-8")
    out = tmp_path / "o.txt"
    p = subprocess.run([sys.executable, "study/spike_report.py", str(f), "--out", str(out)],
                       cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert "SPIKE STOP RULE: not triggered" in out.read_text(encoding="utf-8")
