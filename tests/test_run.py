import json

import pytest

from study import run as runner


def _fake_run_task(task, arm, model, seed, chat=None):
    return {"id": task["id"], "arm": arm, "model": model, "seed": seed, "task_pass": True,
            "model_calls": 1, "max_prompt_tokens": 10}


def _write(path, recs):
    path.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")


def test_refuses_foreign_records(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "run_task", _fake_run_task)
    out = tmp_path / "r.jsonl"
    _write(out, [{"id": "a", "model": "other", "arm": "N0", "seed": 1}])
    with pytest.raises(ValueError):
        runner.run("m", "N0", [{"id": "b"}], str(out), log=lambda m: None)
    assert len(out.read_text().splitlines()) == 1


def test_resume_skips_done_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "run_task", _fake_run_task)
    out = tmp_path / "r.jsonl"
    _write(out, [{"id": "a", "model": "m", "arm": "N0", "seed": 1}])
    n = runner.run("m", "N0", [{"id": "a"}, {"id": "b"}], str(out), log=lambda m: None, meta={"v": 1})
    assert n == 1
    recs = [json.loads(l) for l in out.read_text().splitlines()]
    assert [r["id"] for r in recs] == ["a", "b"]
    assert recs[1]["meta"] == {"v": 1}


def test_confirmatory_refused_without_registration(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "PREREG", str(tmp_path / "PREREG.md"))
    with pytest.raises(SystemExit) as e:
        runner.guard_confirmatory()
    assert "not registered" in str(e.value)


def test_confirmatory_refused_when_hashes_differ(tmp_path, monkeypatch):
    prereg = tmp_path / "PREREG.md"
    prereg.write_text("registered", encoding="utf-8")
    monkeypatch.setattr(runner, "PREREG", str(prereg))
    with pytest.raises(SystemExit) as e:
        runner.guard_confirmatory(check=lambda: False)
    assert "differ" in str(e.value)


def test_confirmatory_guard_uses_hashes_check_by_default(tmp_path, monkeypatch):
    from study import hashes
    prereg = tmp_path / "PREREG.md"
    prereg.write_text("registered", encoding="utf-8")
    monkeypatch.setattr(runner, "PREREG", str(prereg))
    monkeypatch.setattr(hashes, "check", lambda: False)
    with pytest.raises(SystemExit):
        runner.guard_confirmatory()
    monkeypatch.setattr(hashes, "check", lambda: True)
    runner.guard_confirmatory()
