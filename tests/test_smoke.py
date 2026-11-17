import json, os, subprocess, sys

from study.smoke import main, passes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rec(i, turn0_executed=True, stops=0, like=0, model="m"):
    return {"id": f"t{i}", "arm": "N0", "model": model, "seed": 1, "set": "smoke", "task_pass": True,
            "model_calls": 1, "text_toolcall_like": like,
            "turns": [{"turn": 0, "calls": [{"executed": turn0_executed}], "stops": [None] * stops,
                       "end_reason": "stop"}]}


def records(executed, stops_total=0, like_total=0, n=10):
    """n records, the first `executed` with a turn-0 executed call; stops and lookalikes put on record 0"""
    rs = [rec(i, turn0_executed=i < executed) for i in range(n)]
    rs[0]["turns"][0]["stops"] = [None] * stops_total
    rs[0]["text_toolcall_like"] = like_total
    return rs


def test_eight_of_ten_passes():
    ok, d = passes(records(8))
    assert ok and d["turn0_executed"] == 8 and d["records"] == 10


def test_seven_of_ten_fails():
    ok, d = passes(records(7))
    assert not ok and d["turn0_executed"] == 7


def test_ten_percent_lookalikes_passes():
    ok, d = passes(records(10, stops_total=100, like_total=10))
    assert ok and d["stops"] == 100 and d["lookalikes"] == 10 and d["lookalike_share"] == 0.10


def test_eleven_percent_lookalikes_fails():
    ok, d = passes(records(10, stops_total=100, like_total=11))
    assert not ok and d["lookalike_share"] == 0.11


def test_no_stops_share_is_zero_and_passes():
    ok, d = passes(records(10))
    assert ok and d["stops"] == 0 and d["lookalike_share"] == 0.0


def test_lookalikes_without_stops_do_not_divide_by_zero():
    ok, d = passes(records(10, stops_total=0, like_total=3))
    assert ok and d["lookalike_share"] == 0.0


def test_stops_and_lookalikes_sum_across_records_and_turns():
    rs = [rec(i, stops=1, like=1 if i == 0 else 0) for i in range(10)]
    rs[3]["turns"].append({"turn": 1, "calls": [], "stops": [None, None], "end_reason": "stop"})
    ok, d = passes(rs)
    assert d["stops"] == 12 and d["lookalikes"] == 1 and ok


def test_only_turn_zero_counts_for_the_executed_call():
    rs = [rec(i, turn0_executed=False) for i in range(10)]
    for r in rs:  # executed calls exist, but only in a later turn
        r["turns"].append({"turn": 1, "calls": [{"executed": True}], "stops": [], "end_reason": "stop"})
    ok, d = passes(rs)
    assert not ok and d["turn0_executed"] == 0


def test_cli_prints_one_verdict_per_model_and_writes_out(tmp_path):
    rs = [rec(i, model="good") for i in range(10)] + [rec(i, turn0_executed=False, model="bad") for i in range(10)]
    f = tmp_path / "run.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rs), encoding="utf-8")
    out = tmp_path / "sub" / "smoke.txt"
    p = subprocess.run([sys.executable, "study/smoke.py", str(f), "--out", str(out)],
                       cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    text = out.read_text(encoding="utf-8")
    assert text == p.stdout
    lines = text.strip().splitlines()
    assert len(lines) == 2
    assert next(l for l in lines if "good" in l).startswith("PASS")
    assert next(l for l in lines if "bad" in l).startswith("FAIL")


def test_main_groups_records_across_runfiles(tmp_path, capsys):
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    a.write_text("".join(json.dumps(rec(i)) + "\n" for i in range(5)), encoding="utf-8")
    b.write_text("".join(json.dumps(rec(i)) + "\n" for i in range(5, 10)), encoding="utf-8")
    main([str(a), str(b)])
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and out.startswith("PASS") and "10 tasks" in out
