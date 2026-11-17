import json, os, subprocess, sys

import pytest

from study.power import estimate_disc, simulate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = [{"id": f"t{i}", "task_pass": i < 33} for i in range(150)]   # base rate 0.22, as qwen 7b A0
D = 0.05


def recs(flags):
    return [{"id": f"t{i}", "task_pass": p} for i, p in enumerate(flags)]


def test_no_effect_with_background_discordance_rejects_near_alpha():
    # fixed seed 20262, 5,000 sims: the exact sign test is conservative, so the null rate sits just under alpha
    pw = simulate(BASE, effect=0.0, disc=D, sims=5000)
    assert 0.0 < pw <= 0.0125 + 0.01


def test_power_grows_with_effect():
    small, large = simulate(BASE, effect=0.02, disc=D, sims=2000), simulate(BASE, effect=0.10, disc=D, sims=2000)
    assert small < large <= 1.0


def test_background_discordance_lowers_power():
    assert simulate(BASE, effect=0.04, disc=D, sims=2000) < simulate(BASE, effect=0.04, disc=0.0, sims=2000)


def test_simulate_is_reproducible():
    assert simulate(BASE, effect=0.02, disc=D, sims=500) == simulate(BASE, effect=0.02, disc=D, sims=500)


def test_probabilities_outside_unit_interval_raise():
    with pytest.raises(ValueError):
        simulate(BASE, effect=0.0, disc=0.3, sims=10)    # 0.3 / 0.22 > 1
    with pytest.raises(ValueError):
        simulate(BASE, effect=0.9, disc=0.0, sims=10)    # 0.9 / 0.78 > 1
    with pytest.raises(ValueError):
        simulate(BASE, effect=-0.1, disc=0.0, sims=10)   # negative pass probability


def test_estimate_disc_is_mean_of_b_plus_c_over_2n():
    a1, b1 = recs([True, True, False, False]), recs([True, False, True, True])        # b=1, c=2, n=4: 3/8
    a2, b2 = recs([False] * 10), recs([True] + [False] * 9)                              # b=0, c=1, n=10: 1/20
    rows, d = estimate_disc([(a1, b1), (a2, b2)])
    assert rows == [(1, 2, 4, 3 / 8), (0, 1, 10, 1 / 20)]
    assert d == pytest.approx((3 / 8 + 1 / 20) / 2)


def test_estimate_disc_pairs_by_id_and_rejects_unequal_sets():
    a, b = recs([True, False]), list(reversed(recs([True, True])))   # order differs, ids pair: b=0, c=1
    assert estimate_disc([(a, b)])[0] == [(0, 1, 2, 0.25)]
    with pytest.raises(ValueError):
        estimate_disc([(a, recs([True]))])


def test_cli_writes_power_report(tmp_path):
    def write(name, flags):
        p = tmp_path / name
        p.write_text("".join(json.dumps(r) + "\n" for r in recs(flags)), encoding="utf-8")
        return str(p)
    base = write("a0.jsonl", [r["task_pass"] for r in BASE])
    other = write("a1.jsonl", [i < 33 if i >= 10 else not (i < 33) for i in range(150)])   # flips t0..t9: b=10
    out = tmp_path / "analysis" / "power.txt"
    res = subprocess.run([sys.executable, os.path.join("study", "power.py"), "--base", base, "--pair", base, other,
                          "--out", str(out)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr
    text = out.read_text(encoding="utf-8")
    assert text.strip() == res.stdout.strip()
    assert "b=10 c=0 n=150 d=0.0333" in text and "d used 0.0333" in text
    assert "base rate 0.220" in text and "effect 0.08" in text and "80% power" in text and "Assumptions" in text
