"""Exploratory infrastructure; no confirmatory content."""
import os
import re

import backstop_core.core
import backstop_core.gate2
import bfcl_env
import vendor_backstop

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_sources_match_files():
    assert vendor_backstop.check(ROOT) == []


def test_check_detects_a_modified_file():
    path = os.path.join(ROOT, "backstop_core", "core.py")
    with open(path, "rb") as f:
        original = f.read()
    try:
        with open(path, "wb") as f:
            f.write(original + b"# tampered\n")
        assert vendor_backstop.check(ROOT) == ["backstop_core/core.py"]
    finally:
        with open(path, "wb") as f:
            f.write(original)
    assert vendor_backstop.check(ROOT) == []


def test_env_runs_a_bfcl_call():
    task = bfcl_env.load_tasks()[0]
    env = bfcl_env.Env(task)
    r = env.call_string(task["ground_truth"][0][0])
    assert isinstance(r.is_error, bool)


def test_targeted_wording_is_backstop_verbatim():
    assert backstop_core.core.TARGETED.startswith("The call {name} returned an error: {error} ")


def test_no_import_names_the_old_package():
    for rel in ("adapters/bfcl/loop.py", "backstop_core/gate2.py"):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            assert not re.search(r"^\s*(from|import)\s+backstop\.", f.read(), re.M), rel


def test_loop_and_gate2_import():
    import loop
    assert loop.decide is backstop_core.core.decide
    assert backstop_core.gate2.CallView is backstop_core.core.CallView


def test_wheel_is_referenced_not_copied():
    assert not os.path.exists(os.path.join(ROOT, "adapters", "bfcl", "vendor", "_dl"))
    rows = vendor_backstop.read_sources(ROOT)
    wheel = [r for r in rows if r["file"].startswith("adapters/bfcl/vendor/_dl/")]
    assert len(wheel) == 1 and wheel[0]["status"] == "referenced-not-copied"


def test_loop_p_is_vendored_whole():
    import loop_p
    assert loop_p.HINT_NONE.startswith(" Every function this request needs")
    rows = {r["file"]: r for r in vendor_backstop.read_sources(ROOT)}
    assert rows["adapters/bfcl/loop_p.py"]["source"] == "probe/loop_p.py"
    assert rows["adapters/bfcl/loop_p.py"]["status"] == "copied-imports-rewritten"


def test_derived_row_records_source_sha_and_is_not_copy_checked():
    rows = {r["file"]: r for r in vendor_backstop.read_sources(ROOT)}
    row = rows["diag/loop.py"]
    assert row["status"] == "derived" and row["source"] == "stage2/loop2.py"
    assert re.fullmatch(r"[0-9a-f]{64}", row["source_sha256"]) and re.fullmatch(r"[0-9a-f]{7}", row["commit"])
    assert "diag/loop.py" not in vendor_backstop.check(ROOT)


def test_check_skips_copy_sha_for_derived_but_requires_source_sha(tmp_path):
    (tmp_path / "d.py").write_text("edited after derivation\n")
    row = {"file": "d.py", "source": "x/y.py", "commit": "abc1234", "sha256": "-",
           "source_sha256": "a" * 64, "status": "derived"}
    vendor_backstop.write_sources(str(tmp_path), [row], "abc1234" + "0" * 33)
    assert vendor_backstop.check(str(tmp_path)) == []
    vendor_backstop.write_sources(str(tmp_path), [dict(row, source_sha256="-")], "abc1234" + "0" * 33)
    assert vendor_backstop.check(str(tmp_path)) == ["d.py"]
    (tmp_path / "d.py").unlink()
    vendor_backstop.write_sources(str(tmp_path), [row], "abc1234" + "0" * 33)
    assert vendor_backstop.check(str(tmp_path)) == ["d.py"]


def test_derived_change_note_is_written_under_the_table(tmp_path):
    (tmp_path / "d.py").write_text("x\n")
    row = {"file": "d.py", "source": "x/y.py", "commit": "abc1234", "sha256": "-",
           "source_sha256": "b" * 64, "status": "derived", "note": "swapped the gate; added hint fields."}
    vendor_backstop.write_sources(str(tmp_path), [row], "abc1234" + "0" * 33)
    text = (tmp_path / "SOURCES.md").read_text(encoding="utf-8")
    assert "- `d.py`: swapped the gate; added hint fields." in text.split("\n| `d.py`")[1]
    assert [r["file"] for r in vendor_backstop.read_sources(str(tmp_path))] == ["d.py"]
    assert vendor_backstop.check(str(tmp_path)) == []


def test_real_sources_md_describes_the_derived_change():
    with open(os.path.join(ROOT, "SOURCES.md"), encoding="utf-8") as f:
        text = f.read()
    assert "- `diag/loop.py`: " in text.split("| `diag/loop.py`")[1]


def test_why_gate_copies_are_recorded_as_derived_rows():
    rows = {r["file"]: r for r in vendor_backstop.read_sources(ROOT)}
    for f in ("study/smoke_report.py", "scripts/dev_eval_d.py"):
        row = rows[f]
        assert row["status"] == "derived" and row["source"] == "evidence/scripts/why_gate.py"
        assert re.fullmatch(r"[0-9a-f]{64}", row["source_sha256"])
        assert f not in vendor_backstop.check(ROOT)
    with open(os.path.join(ROOT, "SOURCES.md"), encoding="utf-8") as f:
        text = f.read()
    assert "- `study/smoke_report.py`: " in text and "- `scripts/dev_eval_d.py`: " in text


def test_env_call_handles_huge_int_value_error_and_preserves_ordinary_results():
    env = bfcl_env.Env({"involved_classes": ["MathAPI"], "initial_config": {}})
    # Real math power call that caused the confirmatory crash at task 844 (int > 4300 digits)
    huge = env.call("power", {"base": 8, "exponent": 1000000})
    assert huge == bfcl_env.CallResult("Error during execution: result too large to return", True, False)

    # Stub methods exercising str(r) directly and TypeError -> str(r) -> ValueError
    env.methods["_bare_huge"] = lambda: 8 ** 20000
    env.methods["_nonjson_huge"] = lambda: {"obj": object(), "big": 8 ** 20000}
    env.methods["_str_ok"] = lambda: "plain text"
    env.methods["_err_dict"] = lambda: {"error": "bad input"}
    env.methods["_nonjson_ok"] = lambda: {"val": {1}}
    env.methods["_bare_int"] = lambda: 42
    assert env.call("_bare_huge") == bfcl_env.CallResult("Error during execution: result too large to return", True, False)
    assert env.call("_nonjson_huge") == bfcl_env.CallResult("Error during execution: result too large to return", True, False)

    # Ordinary results stay byte-identical
    assert env.call("power", {"base": 2, "exponent": 10}) == bfcl_env.CallResult('{"result": 1024}', False, False)
    assert env.call("_str_ok") == bfcl_env.CallResult("plain text", False, False)
    assert env.call("_err_dict") == bfcl_env.CallResult('{"error": "bad input"}', True, False)
    assert env.call("_nonjson_ok") == bfcl_env.CallResult("{'val': {1}}", False, False)
    assert env.call("_bare_int") == bfcl_env.CallResult("42", False, False)


def test_bfcl_env_recorded_as_derived_in_sources():
    rows = {r["file"]: r for r in vendor_backstop.read_sources(ROOT)}
    row = rows["adapters/bfcl/bfcl_env.py"]
    assert row["status"] == "derived" and row["source"] == "adapters/bfcl/bfcl_env.py"
    assert re.fullmatch(r"[0-9a-f]{64}", row["source_sha256"])
    with open(os.path.join(ROOT, "SOURCES.md"), encoding="utf-8") as f:
        assert "- `adapters/bfcl/bfcl_env.py`: " in f.read()
