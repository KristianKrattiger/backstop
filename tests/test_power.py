import json, os, subprocess, sys

from study.power import simulate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = [{"id": f"t{i}", "task_pass": i < 33} for i in range(150)]   # base rate 0.22, as qwen 7b A0


def test_no_effect_rejects_at_most_alpha():
    # Under the registered generative model the arm differs from N0 only by failing tasks turned into passes, so at
    # effect 0 there are no discordant pairs, every p is 1 and power is 0 (at most alpha, never above it).
    assert simulate(BASE, effect=0.0, sims=2000) <= 0.0125


def test_power_grows_with_effect():
    small, large = simulate(BASE, effect=0.01, sims=2000), simulate(BASE, effect=0.04, sims=2000)
    assert 0.0 < small < large <= 1.0


def test_simulate_is_reproducible():
    assert simulate(BASE, effect=0.02, sims=500) == simulate(BASE, effect=0.02, sims=500)


def test_fewer_tasks_lower_power():
    assert simulate(BASE, effect=0.02, n_tasks=30, sims=2000) < simulate(BASE, effect=0.02, n_tasks=150, sims=2000)


def test_cli_writes_power_report(tmp_path):
    base = tmp_path / "a0.jsonl"
    base.write_text("".join(json.dumps(r) + "\n" for r in BASE), encoding="utf-8")
    out = tmp_path / "analysis" / "power.txt"
    res = subprocess.run([sys.executable, os.path.join("study", "power.py"), "--base", str(base), "--out", str(out)],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr
    text = out.read_text(encoding="utf-8")
    assert text.strip() == res.stdout.strip()
    assert "base rate 0.220" in text and "effect 0.08" in text and "80% power" in text
