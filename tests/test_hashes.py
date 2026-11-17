import os

from study import hashes


def _tree(root):
    """a minimal frozen tree under root: one of each kind of frozen file"""
    for rel, body in {**{rel: b"x = 0\n" for rel in hashes.CODE}, "backstop/core.py": b"a = 1\r\n",
                      "tests/test_x.py": b"def test(): pass\n",
                      "adapters/bfcl/vendor/bfcl/data/q.json": b"[]",
                      "adapters/bfcl/vendor/bfcl/data/sets/s.json": b"{}",
                      "adapters/bfcl/vendor/bfcl/data/func_doc/f.json": b"{}",
                      "adapters/bfcl/vendor/bfcl/sim/m.py": b"c = 3\n",
                      "adapters/bfcl/vendor/bfcl/sim/notes.txt": b"not frozen"}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)


def _register(root, text=None):
    prereg = root / "PREREG.md"
    prereg.write_text("# reg\n\n" + (hashes.table(str(root)) if text is None else text) + "\n", encoding="utf-8")
    return str(prereg)


def test_files_expand_globs_recursively_and_sorted(tmp_path):
    _tree(tmp_path)
    got = hashes.files(str(tmp_path))
    assert "adapters/bfcl/vendor/bfcl/data/sets/s.json" in got
    assert "adapters/bfcl/vendor/bfcl/data/func_doc/f.json" in got
    assert "adapters/bfcl/vendor/bfcl/sim/m.py" in got
    assert "adapters/bfcl/vendor/bfcl/sim/notes.txt" not in got
    assert "tests/test_x.py" in got
    data = [f for f in got if "/data/" in f]
    assert data == sorted(data)


def test_frozen_list_names_every_registered_code_file():
    # the real list (names only, no hashing): fixed code files are present
    want = ["backstop/core.py", "study/hashes.py", "study/run.py", "study/analyze.py", "study/power.py",
            "study/smoke.py", "study/spike_report.py"] + [f"adapters/bfcl/{n}.py" for n in
                                                          ("bfcl_env", "canonical", "provenance", "tasks", "loop")]
    got = hashes.files()
    for rel in want:
        assert rel in got
        assert os.path.exists(os.path.join(hashes.ROOT, rel))


def test_frozen_list_names_provenance_and_test_config():
    got = hashes.files()
    for rel in ("adapters/bfcl/SOURCES.md", "conftest.py", "pytest.ini", "requirements.txt"):
        assert rel in got
        assert os.path.exists(os.path.join(hashes.ROOT, rel))


def test_real_tree_glob_groups_are_non_empty():
    got = hashes.files()
    data = [f for f in got if f.startswith(hashes.DATA_DIR + "/")]
    sim = [f for f in got if f.startswith("adapters/bfcl/vendor/bfcl/sim/")]
    tests = [f for f in got if f.startswith("tests/test_")]
    assert len(data) >= 18 and len(sim) >= 10 and tests
    assert "tests/test_hashes.py" in tests


def test_check_true_on_matching_table(tmp_path, capsys):
    _tree(tmp_path)
    assert hashes.check(prereg=_register(tmp_path), root=str(tmp_path)) is True
    assert "hashes OK" in capsys.readouterr().out


def test_crlf_normalized(tmp_path):
    _tree(tmp_path)
    before = hashes.sha("backstop/core.py", str(tmp_path))
    (tmp_path / "backstop/core.py").write_bytes(b"a = 1\n")
    assert hashes.sha("backstop/core.py", str(tmp_path)) == before


def test_check_false_after_one_byte_changes(tmp_path, capsys):
    _tree(tmp_path)
    prereg = _register(tmp_path)
    (tmp_path / "adapters/bfcl/vendor/bfcl/data/sets/s.json").write_bytes(b"{ }")
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
    out = capsys.readouterr().out
    assert "MISMATCH adapters/bfcl/vendor/bfcl/data/sets/s.json" in out
    assert "1 mismatches" in out


def test_check_false_when_registered_path_not_in_frozen_list(tmp_path, capsys):
    _tree(tmp_path)
    extra = "\n- `study/unlisted.py` " + "0" * 64
    prereg = _register(tmp_path, hashes.table(str(tmp_path)) + extra)
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
    assert "MISMATCH study/unlisted.py" in capsys.readouterr().out


def test_check_false_when_listed_file_not_registered(tmp_path):
    _tree(tmp_path)
    lines = hashes.table(str(tmp_path)).splitlines()
    prereg = _register(tmp_path, "\n".join(lines[1:]))
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
