"""Seeds, the MIX-driven pool build and the generator-dev pool (exploratory; Task 7).

The 3,000-seed pool is built once per module and shared (callers must not mutate it)."""
import json
import math
import os

import pytest

from gen.families import FAMILIES
from gen.generate import build_pool
from gen.mix import MIX, PARAMS, PREREQ_RATE, STOP_CORRECT_SHARE
from study import seeds
from study.seeds import DEV_SEEDS, TEST_BLOCK, draw_test_seeds, iter_test_seeds

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_POOL = {}


def _pool():
    if "p" not in _POOL:
        _POOL["p"] = build_pool(range(0, 3000))
    return _POOL["p"]


# --- seeds -------------------------------------------------------------------------------------------------

def test_test_seeds_disjoint_from_dev():
    assert not set(draw_test_seeds("a" * 40, 5000)) & set(DEV_SEEDS)


def test_test_seeds_are_deterministic_unique_and_above_the_block():
    a = draw_test_seeds("0123456789abcdef" + "0" * 24, 1000)
    assert a == draw_test_seeds("0123456789abcdef" + "f" * 24, 1000)  # only the first 16 hex digits count
    assert len(a) == len(set(a)) == 1000 and min(a) >= TEST_BLOCK
    assert a != draw_test_seeds("1123456789abcdef" + "0" * 24, 1000)


def test_draw_test_seeds_raises_on_dev_overlap(monkeypatch):
    monkeypatch.setattr(seeds, "TEST_BLOCK", 0)
    monkeypatch.setattr(seeds, "TEST_SPAN", 200_000)
    with pytest.raises(ValueError):
        seeds.draw_test_seeds("a" * 40, 5000)


def test_dev_seeds_and_block():
    assert DEV_SEEDS == range(0, 100_000) and TEST_BLOCK == 1_000_000


# --- pool build --------------------------------------------------------------------------------------------

def test_pool_has_no_duplicate_tasks():
    pool, rep = _pool()
    assert len({t["content_hash"] for t in pool}) == len(pool)


def test_pool_report_fields_add_up():
    pool, rep = _pool()
    assert rep["seeds"] == 3000 and rep["valid"] == len(pool)
    assert rep["valid"] + rep["duplicates_removed"] + sum(rep["dropped_by_reason"].values()) == 3000
    assert sum(rep["per_family"].values()) == len(pool)
    assert set(rep["realized_prereq_rate"]) <= set(FAMILIES)
    assert 0 <= rep["stop_correct_turn_share"] <= 1
    assert rep["fixable_turns_per_task"] == pytest.approx(
        sum(t["turn_kinds"].count("fixable_prereq") for t in pool) / len(pool), abs=1e-4)
    assert rep["stop_correct_duplicates_per_1000"] >= 0


def test_pool_drop_rate_under_ten_percent():
    pool, rep = _pool()
    assert sum(rep["dropped_by_reason"].values()) / rep["seeds"] < 0.10, rep["dropped_by_reason"]


def test_pool_mix_close_to_calibration():
    pool, _ = _pool()
    for fam, share in MIX.items():
        got = sum(t["family"] == fam for t in pool) / len(pool)
        assert abs(got - share) < 0.03, (fam, got, share)


def test_prereq_rate_within_calibrated_band():
    pool, _ = _pool()
    fix = [k for t in pool for k in t["turn_kinds"] if k != "stop_correct"]
    assert abs(sum(k == "fixable_prereq" for k in fix) / len(fix) - PREREQ_RATE) < 0.03


def test_per_family_prereq_rate_in_pool_matches_param():
    """Each prerequisite family's realized rate in the pool is near its PARAMS rate: within 0.03 or three
    binomial standard errors at the pool's turn count, whichever is wider (small families have few turns)."""
    pool, _ = _pool()
    for fam, p in PARAMS.items():
        if "prereq_turn_rate" not in p:
            continue
        kinds = [k for t in pool if t["family"] == fam for k in t["turn_kinds"]]
        rate = kinds.count("fixable_prereq") / len(kinds)
        target = p["prereq_turn_rate"]
        tol = max(0.03, 3 * math.sqrt(target * (1 - target) / len(kinds)))
        assert abs(rate - target) <= tol, (fam, rate, target, tol)


def test_pool_stop_correct_turn_share_matches_calibration():
    pool, _ = _pool()
    kinds = [k for t in pool for k in t["turn_kinds"]]
    assert abs(kinds.count("stop_correct") / len(kinds) - STOP_CORRECT_SHARE) < 0.03


def test_stop_correct_tasks_are_diverse():
    _, rep = _pool()
    assert rep["stop_correct_duplicates_per_1000"] < 20, rep["stop_correct_duplicates_per_1000"]


def test_build_pool_stops_at_want():
    pool, rep = build_pool(range(0, 100), want=10)
    assert len(pool) == 10 and rep["valid"] == 10 and rep["seeds"] < 100


# --- the committed generator-dev pool ----------------------------------------------------------------------

def test_committed_dev_pool():
    path = os.path.join(ROOT, "pools", "generator_dev.jsonl")
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f.read().splitlines()]
    assert len(rows) >= 3000
    assert all(t["gen_seed"] in DEV_SEEDS for t in rows)
    assert len({t["content_hash"] for t in rows}) == len(rows)
    with open(os.path.join(ROOT, ".gitattributes"), encoding="utf-8") as f:
        assert any(l.startswith("pools/") and "-text" in l for l in f.read().splitlines())


# --- fix round 1: test-pool top-up and exclusion ---------------------------------------------------------------

def test_iter_test_seeds_extends_draw_test_seeds():
    import itertools
    sha = "b" * 40
    assert list(itertools.islice(iter_test_seeds(sha), 500)) == draw_test_seeds(sha, 500)


def test_build_pool_tops_up_to_want_and_excludes_given_hashes():
    pool, _ = _pool()
    dev = {t["content_hash"] for t in pool}
    got, rep = build_pool(iter_test_seeds("a" * 40), want=400, exclude=dev)
    assert len(got) == rep["valid"] == 400
    assert not {t["content_hash"] for t in got} & dev
    assert rep["seeds"] == 400 + rep["duplicates_removed"] + rep["excluded"] + sum(rep["dropped_by_reason"].values())


def test_build_pool_script_test_seeds_top_up_and_exclude_dev(tmp_path):
    import build_pool as script
    out = tmp_path / "t.jsonl"
    script.main(["--seeds", "test", "--commit", "a" * 40, "--k", "200", "--out", str(out),
                 "--exclude", os.path.join(ROOT, "pools", "generator_dev.jsonl")])
    rows = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    with open(os.path.join(ROOT, "pools", "generator_dev.jsonl"), encoding="utf-8") as f:
        dev = {json.loads(l)["content_hash"] for l in f.read().splitlines()}
    assert len(rows) == 200 and not {t["content_hash"] for t in rows} & dev
    assert all(t["gen_seed"] >= TEST_BLOCK for t in rows)
