"""The BFCL-measured mix (scripts/calibrate_mix.py, gen/mix.py). Exploratory until registration."""
import os
import re

import pytest

import calibrate_mix
from gen import mix
from gen.families import FAMILIES
from gen.generate import generate_task

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --- classify_gt_turn and the priority order ---------------------------------------------------------------

EXAMPLES = {
    "navigation": (["cd(folder='docs')", "cat(file_name='a.txt')"], ["mean(numbers=[1, 2])"]),
    "preconditions": (["startEngine(ignitionMode='START')"], ["cat(file_name='a.txt')"]),
    "id_chains": (["send_message(receiver_id='USR002', message='hi')"], ["startEngine(ignitionMode='START')"]),
    "read_write": (["post_tweet(content='hello')"], ["cd(folder='docs')"]),
    "conversion": (["liter_to_gallon(liter=10)"], ["fillFuelTank(fuelAmount=5)"]),
    "multi_call": (["setHeadlights(mode='on')", "check_tire_pressure()"],
                   ["lockDoors(unlock=False, door=['driver'])", "pressBrakePedal(pedalPosition=1.0)",
                    "startEngine(ignitionMode='START')"]),
    "stop_correct": ([], ["cd(folder='docs')"]),
}


@pytest.mark.parametrize("fam", sorted(FAMILIES))
def test_classify_gt_turn(fam):
    yes, no = EXAMPLES[fam]
    assert FAMILIES[fam].classify_gt_turn(yes) is True
    assert FAMILIES[fam].classify_gt_turn(no) is False


def test_priority_order_is_fixed_and_covers_the_base_families():
    assert calibrate_mix.PRIORITY == ("conversion", "id_chains", "read_write", "multi_call", "preconditions",
                                      "navigation")
    assert set(calibrate_mix.PRIORITY) == set(FAMILIES) - {"stop_correct"}


def test_label_turn_takes_the_first_matching_family():
    # matches conversion, multi_call (two vehicle actions) and preconditions: conversion comes first
    calls = ["liter_to_gallon(liter=10)", "fillFuelTank(fuelAmount=2.64)", "check_tire_pressure()"]
    assert calibrate_mix.label_turn(calls) == "conversion"
    assert calibrate_mix.label_turn(["mean(numbers=[1, 2])"]) is None


# --- prerequisite structure --------------------------------------------------------------------------------

def test_structure_finds_a_generated_prereq_turn_and_not_a_single_call():
    found = 0
    for s in range(40):
        t = generate_task(s, "navigation")
        for i, k in enumerate(t["turn_kinds"]):
            st = calibrate_mix.prereq_structure(t, i)
            if len(t["ground_truth"][i]) < 2:
                assert not st["any"]
            if k == "fixable_prereq" and not t["prereq_silent"][i]:
                assert st["any"] and st["error"], (t["id"], i)
                found += 1
    assert found > 0


def test_structure_independent_actions_are_not_a_prerequisite():
    t = next(t for t in (generate_task(s, "multi_call") for s in range(1000, 1100)) if t
             and any(k == "plain" and t["involved_classes"] and len(g) >= 2
                     and all(c.split("(")[0] in {"setHeadlights", "check_tire_pressure", "adjustClimateControl",
                                                 "set_navigation", "fillFuelTank"} for c in g)
                     for k, g in zip(t["turn_kinds"], t["ground_truth"])))
    i = next(i for i, (k, g) in enumerate(zip(t["turn_kinds"], t["ground_truth"]))
             if k == "plain" and len(g) >= 2 and all(c.split("(")[0] in {
                 "setHeadlights", "check_tire_pressure", "adjustClimateControl", "set_navigation", "fillFuelTank"}
                 for c in g))
    assert not calibrate_mix.prereq_structure(t, i)["any"], t["ground_truth"][i]


# --- why_gate.txt --------------------------------------------------------------------------------------------

WHY = """M5. B TURNS: HOW THE ERROR RELATES TO THE GROUND TRUTH, AND RECOVERY BY CLASS (refused B turns)
  qwen2.5:7b N1:
        85  skipped a prerequisite call (ground truth calls it earlier); recovered 17/85 = 0.200
        80  right function, failed anyway (args or state); recovered 19/80 = 0.237
        35  called a function not in this turn's ground truth; recovered 6/34 = 0.176
"""


def test_parse_why_gate():
    got = calibrate_mix.parse_why_gate(WHY)
    assert got == {("qwen2.5:7b", "N1"): (85, 200)}


def test_parse_why_gate_fails_without_the_line():
    with pytest.raises(ValueError):
        calibrate_mix.parse_why_gate(WHY.replace("skipped a prerequisite", "skipped a step"))


# --- gen/mix.py --------------------------------------------------------------------------------------------

def test_mix_is_a_distribution_over_the_families():
    assert set(mix.MIX) == set(FAMILIES)
    assert abs(sum(mix.MIX.values()) - 1) < 1e-9 and all(v > 0 for v in mix.MIX.values())
    assert 0 < mix.STOP_CORRECT_SHARE < 1 and 0 < mix.PREREQ_RATE < 1


def test_measured_values_feed_params():
    for fam, rate in mix.PREREQ_TURN_RATE.items():
        assert mix.PARAMS[fam]["prereq_turn_rate"] == rate
    for fam, p in mix.PARAMS.items():
        if fam != "stop_correct":
            assert p["turn_weights"] == mix.TURN_WEIGHTS
    assert set(mix.TURN_WEIGHTS) == {2, 3, 4, 5}


def test_every_mix_value_is_tagged_measured_or_designer_default():
    with open(os.path.join(ROOT, "gen", "mix.py"), encoding="utf-8") as f:
        src = f.read()
    assert "evidence/outputs/why_gate.txt" in src and "questions.json" in src  # header names the sources
    lines = src.splitlines()
    checked = 0
    for n, line in enumerate(lines, 1):
        top = re.match(r"^[A-Z_]+ = ", line) and not line.startswith("PARAMS")
        param = re.match(r"^ {8}\"\w+\": ", line)
        if top or param:
            assert any(tag in line for tag in ("# measured:", "# designer default (not measurable on BFCL)",
                                               "# registered choice:", "# derived from",
                                               "# designer override of measured rate")), (n, line)
            checked += 1
    assert checked >= 100


def test_calibration_report_states_the_deviation_and_priority():
    with open(os.path.join(ROOT, "evidence", "outputs", "mix_calibration.txt"), encoding="utf-8") as f:
        txt = f.read()
    head = "\n".join(txt.splitlines()[:15])
    assert "DEVIATION" in head and "38" in txt and "44" in txt
    assert "PRIORITY" in txt and "matching no family" in txt


@pytest.mark.slow
def test_calibration_reproduces_the_committed_values():
    """--check: every measured or derived value in gen/mix.py is recomputed and must match."""
    assert set(calibrate_mix.CHECKED) >= {"MIX", "PREREQ_TURN_RATE", "STOP_CORRECT_SHARE", "TURN_WEIGHTS",
                                          "PREREQ_RATE", "NAV_EXPLICIT_RATE", "NAV_PLAIN_FOLDER_RATE",
                                          "MULTI_PLAIN_FOLDER_RATE"}
    assert calibrate_mix.check(calibrate_mix.measure()) == []


def test_tags_for_registered_derived_and_override_values():
    with open(os.path.join(ROOT, "gen", "mix.py"), encoding="utf-8") as f:
        src = f.read()
    line = next(l for l in src.splitlines() if l.startswith("STOP_CORRECT_SHARE = "))
    assert "# registered choice: backstop confirmatory set composition" in line
    assert "# derived from MIX and per-family measured rates" in next(
        l for l in src.splitlines() if l.startswith("PREREQ_RATE = "))
    over = next(l for l in src.splitlines() if '"plain_names_folder_rate": 0.85' in l)
    assert f"# designer override of measured rate (BFCL ~{mix.MULTI_PLAIN_FOLDER_RATE})" in over
    assert mix.PREREQ_RATE == pytest.approx(sum(mix.MIX[f] * r for f, r in mix.PREREQ_TURN_RATE.items())
                                            / sum(mix.MIX[f] for f in mix.PREREQ_TURN_RATE), abs=1e-4)


def test_calibration_report_discloses_structure_types_and_rejected_wording():
    with open(os.path.join(ROOT, "evidence", "outputs", "mix_calibration.txt"), encoding="utf-8") as f:
        txt = f.read()
    assert "STRUCTURE TYPE BEHIND EACH FAMILY'S RATE" in txt and "cannot be verified" in txt
    assert "TRIED AND NOT ADOPTED" in txt and "MULTI_PLAIN_FOLDER_RATE" in txt and "Registered choice" in txt


# --- fix round 1: value dependencies with rounding and embedded text ------------------------------------------

def test_value_dependency_rounded_number():
    got = calibrate_mix.value_dependency(["fillFuelTank(fuelAmount=7.93)"], ['{"gallon": 7.925160000000001}'],
                                         ["Convert 30 liters and add that much fuel."])
    assert got


def test_value_dependency_int_equals_float():
    assert calibrate_mix.value_dependency(["set_budget_limit(access_token='t', budget_limit=2940)"],
                                          ['{"exchanged_value": 2940.0}'], ["Convert 420 USD to RMB."])


def test_value_dependency_read_text_embedded_in_a_written_string():
    out = ['{"diff_lines": "- Introduction to History. Ancient civilizations.\n+ Advanced History. Modern world."}']
    calls = ["post_tweet(content='- Introduction to History. Ancient civilizations.+ Advanced History. Modern world.')"]
    assert calibrate_mix.value_dependency(calls, out, ["Tweet the differences between the files."])


def test_value_dependency_number_inside_a_string():
    out = ['{"price": 457.23, "percent_change": 0.12}']
    calls = ["post_tweet(content='Omega is at $457.23 per share!')"]
    assert calibrate_mix.value_dependency(calls, out, ["Tweet about the stock price."])


def test_value_dependency_ignores_values_the_model_already_saw():
    assert not calibrate_mix.value_dependency(["fillFuelTank(fuelAmount=7.93)"], ['{"gallon": 7.925}'],
                                              ["Add 7.93 gallons."])
    out = ['{"price": 457.23}']
    assert not calibrate_mix.value_dependency(["post_tweet(content='at $457.23!')"], out, ["It is at 457.23 now."])


def test_bfcl_rounded_conversion_turn_has_value_structure():
    import bfcl_env
    t = next(t for t in bfcl_env.load_tasks() if t["id"] == "multi_turn_base_83")
    st = calibrate_mix.prereq_structure(t, 0)
    assert st["value"] and st["pairs"]["value"] == ("liter_to_gallon", "fillFuelTank")
