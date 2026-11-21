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
