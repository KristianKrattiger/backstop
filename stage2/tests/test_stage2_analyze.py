"""Stage 2 pilot report on synthetic records."""
import json

import analyze as a2  # stage2/analyze.py


def rec(i, arm, seed, passed, wrong=0, sc_changed=False, trig_pass=None):
    turns = [{"checked": True, "pass": passed, "trigger_at_first_stop": trig_pass is not None, "stop_correct": False,
              "refused_then_changed": False, "error_refused_then_changed": False, "format_refusals": 0,
              "format_repaired": False, "stops": [], "calls": [{"executed": True, "wrong": True}] * wrong}]
    if trig_pass is not None:
        turns[0]["pass"] = trig_pass
    sc = {"checked": False, "pass": True, "trigger_at_first_stop": True, "stop_correct": True,
          "refused_then_changed": sc_changed, "error_refused_then_changed": sc_changed, "format_refusals": 0,
          "format_repaired": False, "stops": [{"toolcall_like": False, "reason": "explained"}], "calls": []}
    return [{"id": f"b{i}", "set": "base", "model": "m", "arm": arm, "seed": seed, "task_pass": passed, "turns": turns},
            {"id": f"f{i}", "set": "miss_func", "model": "m", "arm": arm, "seed": seed, "task_pass": True,
             "turns": [sc]}]


def write(tmp, arm, seed, rows):
    with open(tmp / f"m_{arm}_s{seed}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def test_report_numbers(tmp_path):
    for s in (1, 2):
        write(tmp_path, "F0", s, rec(0, "F0", s, False, wrong=1) + rec(1, "F0", s, s == 1, wrong=1))
        write(tmp_path, "F2", s, rec(0, "F2", s, True, wrong=2, sc_changed=(s == 1)) + rec(1, "F2", s, True, wrong=1))
    text = a2.report(a2.load(str(tmp_path)))
    assert "F0: base success 0.250 over 2 tasks x 2 seeds" in text
    assert "noise floor: seed 1 vs 2 disagree on 1/2 base tasks" in text
    assert "stop-correct turns 4: refused then changed 0" in text   # F0
    assert "stop-correct turns 4: refused then changed 1" in text   # F2: task 0, seed 1
    assert "F2 - F0 base success, paired by task, mean over seeds [1, 2]: +0.750" in text
    assert "wrong actions F2/F0: 1.500" in text
    assert "stops accepted as explained: stop-correct turns 4, base turns 0" in text


def test_wilson_upper_matches_stage1():
    assert abs(a2.wilson_upper(0, 306) - 0.0088) < 1e-3   # stage 1 report: G1 stress 0.000 (upper 0.0088)
