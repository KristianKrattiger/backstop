"""study/hashes.py: the frozen-file table in study/PREREG.md and the --check gate (adapted from backstop)."""
import os
import subprocess
import sys

import pytest

from study import hashes

# one file of every frozen kind, plus files that must NOT be frozen
TREE = {
    **{rel: b"x = 0\n" for rel in hashes.CODE},
    "diag/gate.py": b"a = 1\r\n",
    "gen/mix.py": b"MIX = {}\n",
    "gen/families/navigation.py": b"n = 1\n",
    "adapters/bfcl/loop.py": b"l = 1\n",
    "backstop_core/core.py": b"c = 1\n",
    "adapters/bfcl/vendor/bfcl/sim/m.py": b"s = 3\n",
    "adapters/bfcl/vendor/bfcl/sim/notes.txt": b"not frozen",
    "tests/test_x.py": b"def test(): pass\n",
    "adapters/bfcl/vendor/bfcl/data/q.json": b"[]",
    "adapters/bfcl/vendor/bfcl/data/sets/s.json": b"{}",
    "adapters/bfcl/vendor/bfcl/data/func_doc/f.json": b"{}",
    "gen/__pycache__/mix.cpython-312.pyc": b"\x00",
    "study/smoke_followup_notes.py": b"not frozen\n",
    "scripts/smoke_followup.py": b"not frozen\n",
}


def _tree(root):
    for rel, body in TREE.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)


def _register(root, table=None, name="PREREG.md"):
    prereg = root / name
    body = hashes.table(str(root)) if table is None else table
    prereg.write_text(f"# reg\n\n{hashes.BEGIN}\n{body}\n{hashes.END}\n\nafter\n", encoding="utf-8")
    return str(prereg)


# ---- what is frozen -------------------------------------------------------------------------------------------------

def test_files_cover_every_frozen_group_and_skip_the_rest(tmp_path):
    _tree(tmp_path)
    got = hashes.files(str(tmp_path))
    for rel in ("diag/gate.py", "gen/mix.py", "gen/families/navigation.py", "adapters/bfcl/loop.py",
                "backstop_core/core.py", "adapters/bfcl/vendor/bfcl/sim/m.py", "tests/test_x.py",
                "adapters/bfcl/vendor/bfcl/data/q.json", "adapters/bfcl/vendor/bfcl/data/sets/s.json",
                "adapters/bfcl/vendor/bfcl/data/func_doc/f.json"):
        assert rel in got, rel
    for rel in ("adapters/bfcl/vendor/bfcl/sim/notes.txt", "gen/__pycache__/mix.cpython-312.pyc",
                "study/smoke_followup_notes.py", "scripts/smoke_followup.py"):
        assert rel not in got, rel
    assert len(got) == len(set(got))
    assert got == sorted(got)


def test_code_list_names_the_study_files_the_brief_requires():
    want = {f"study/{n}.py" for n in ("analyze", "power", "margins", "seeds", "run", "runlib", "smoke_report",
                                      "hashes")}
    assert want <= set(hashes.CODE)


def test_real_tree_covers_the_registered_code():
    got = set(hashes.files())
    want = ["diag/diagnose.py", "diag/gate.py", "diag/loop.py", "diag/branch.py", "gen/mix.py", "gen/generate.py",
            "gen/schema.py", "gen/families/stop_correct.py", "adapters/bfcl/bfcl_env.py", "adapters/bfcl/loop.py",
            "adapters/bfcl/loop_p.py", "backstop_core/core.py", "backstop_core/gate2.py", "study/analyze.py",
            "study/power.py", "study/margins.py", "study/seeds.py", "study/run.py", "study/runlib.py",
            "study/smoke_report.py", "study/stattests.py", "study/smoke.py", "study/hashes.py",
            "scripts/build_pool.py", "tests/test_hashes.py", "tests/test_run.py",
            "adapters/bfcl/vendor/bfcl/data/questions.json", "adapters/bfcl/vendor/bfcl/sim/vehicle_control.py",
            "SOURCES.md", "requirements.txt", "conftest.py", "pytest.ini"]
    for rel in want:
        assert rel in got, rel
        assert os.path.exists(os.path.join(hashes.ROOT, rel)), rel
    data = [f for f in got if f.startswith(hashes.DATA_DIR + "/")]
    assert len(data) >= 18
    assert not [f for f in got if "__pycache__" in f]


# ---- hashing --------------------------------------------------------------------------------------------------------

def test_crlf_normalized(tmp_path):
    _tree(tmp_path)
    before = hashes.sha("diag/gate.py", str(tmp_path))
    (tmp_path / "diag/gate.py").write_bytes(b"a = 1\n")
    assert hashes.sha("diag/gate.py", str(tmp_path)) == before


def test_table_lines_have_the_registered_format(tmp_path):
    _tree(tmp_path)
    lines = hashes.table(str(tmp_path)).splitlines()
    assert len(lines) == len(hashes.files(str(tmp_path)))
    assert all(l.startswith("- `") and len(l.rsplit(" ", 1)[1]) == 64 for l in lines)


# ---- check ----------------------------------------------------------------------------------------------------------

def test_check_true_on_matching_table(tmp_path, capsys):
    _tree(tmp_path)
    assert hashes.check(prereg=_register(tmp_path), root=str(tmp_path)) is True
    assert "hashes OK" in capsys.readouterr().out


def test_check_false_after_one_byte_changes_in_code(tmp_path, capsys):
    _tree(tmp_path)
    prereg = _register(tmp_path)
    (tmp_path / "gen/families/navigation.py").write_bytes(b"n = 2\n")
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
    out = capsys.readouterr().out
    assert "MISMATCH gen/families/navigation.py" in out
    assert "1 mismatches" in out


def test_check_false_after_data_changes(tmp_path, capsys):
    _tree(tmp_path)
    prereg = _register(tmp_path)
    (tmp_path / "adapters/bfcl/vendor/bfcl/data/sets/s.json").write_bytes(b"{ }")
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
    assert "MISMATCH adapters/bfcl/vendor/bfcl/data/sets/s.json" in capsys.readouterr().out


def test_check_false_when_a_new_frozen_file_appears(tmp_path, capsys):
    _tree(tmp_path)
    prereg = _register(tmp_path)
    (tmp_path / "diag/extra.py").write_bytes(b"e = 1\n")
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
    assert "MISMATCH diag/extra.py" in capsys.readouterr().out


def test_check_false_when_a_registered_file_is_gone(tmp_path, capsys):
    _tree(tmp_path)
    prereg = _register(tmp_path)
    os.remove(tmp_path / "tests/test_x.py")
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
    assert "MISMATCH tests/test_x.py" in capsys.readouterr().out


def test_check_false_when_registered_path_not_in_frozen_list(tmp_path, capsys):
    _tree(tmp_path)
    prereg = _register(tmp_path, hashes.table(str(tmp_path)) + "\n- `study/unlisted.py` " + "0" * 64)
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
    assert "MISMATCH study/unlisted.py" in capsys.readouterr().out


def test_check_false_without_prereg(tmp_path, capsys):
    _tree(tmp_path)
    assert hashes.check(prereg=str(tmp_path / "PREREG.md"), root=str(tmp_path)) is False
    assert "PREREG" in capsys.readouterr().out


def test_check_false_on_empty_table(tmp_path):
    _tree(tmp_path)
    assert hashes.check(prereg=_register(tmp_path, ""), root=str(tmp_path)) is False


# ---- write (the table in the PREREG is generated, never typed) -------------------------------------------------------

def test_write_replaces_only_the_marked_table(tmp_path):
    _tree(tmp_path)
    prereg = _register(tmp_path, "- `old` " + "0" * 64)
    hashes.write(prereg=prereg, root=str(tmp_path))
    text = open(prereg, encoding="utf-8").read()
    assert text.startswith("# reg\n\n" + hashes.BEGIN + "\n")
    assert text.endswith(hashes.END + "\n\nafter\n")
    assert "`old`" not in text
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is True


def test_write_refuses_without_markers(tmp_path):
    _tree(tmp_path)
    p = tmp_path / "PREREG.md"
    p.write_text("# reg\nno markers\n", encoding="utf-8")
    with pytest.raises(ValueError):
        hashes.write(prereg=str(p), root=str(tmp_path))


def test_cli_check_exit_code_is_nonzero_on_mismatch(tmp_path):
    _tree(tmp_path)
    prereg = _register(tmp_path, "- `diag/gate.py` " + "0" * 64)
    cmd = [sys.executable, "-X", "utf8", os.path.join(hashes.ROOT, "study", "hashes.py"), "--check",
           "--prereg", prereg, "--root", str(tmp_path)]
    bad = subprocess.run(cmd, capture_output=True, text=True)
    assert bad.returncode != 0
    _register(tmp_path)
    good = subprocess.run(cmd, capture_output=True, text=True)
    assert good.returncode == 0, good.stdout + good.stderr


# ---- import closure: every project module run.py and analyze.py can import is frozen (PREREG review) --------------

import ast  # noqa: E402

SEARCH = [os.path.join(hashes.ROOT, p) for p in ("scripts", os.path.join("adapters", "bfcl"), "",
                                                  os.path.join("adapters", "bfcl", "vendor", "bfcl"),
                                                  os.path.join("adapters", "bfcl", "vendor", "pylib"))]


def _module_file(name):
    parts = name.split(".")
    for base in SEARCH:
        for cand in (os.path.join(base, *parts) + ".py", os.path.join(base, *parts, "__init__.py")):
            if os.path.isfile(cand):
                return cand
    return None


def _package_of(path):
    """dotted package name of a file's directory, by walking up through __init__.py files"""
    d, parts = os.path.dirname(path), []
    while os.path.isfile(os.path.join(d, "__init__.py")):
        parts.insert(0, os.path.basename(d))
        d = os.path.dirname(d)
    return parts


def _imports(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    pkg = _package_of(path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg[:len(pkg) - (node.level - 1)] if node.level > 1 else pkg
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module
            if mod:
                yield mod
                for a in node.names:
                    yield f"{mod}.{a.name}"   # `from pkg import submodule`


def _closure(start):
    seen, todo = set(), [os.path.join(hashes.ROOT, s) for s in start]
    while todo:
        p = os.path.normpath(todo.pop())
        if p in seen:
            continue
        seen.add(p)
        for name in _imports(p):
            parts = name.split(".")
            for i in range(1, len(parts) + 1):   # every package on the way, then the module
                f = _module_file(".".join(parts[:i]))
                if f and os.path.normpath(f) not in seen:
                    todo.append(f)
    return {os.path.relpath(p, hashes.ROOT).replace(os.sep, "/") for p in seen}


def test_every_project_module_imported_by_run_and_analyze_is_frozen():
    closure = _closure(["study/run.py", "study/analyze.py"])
    frozen = set(hashes.files())
    missing = sorted(closure - frozen)
    assert not missing, missing
    for rel in ("scripts/dev_eval_d.py", "study/__init__.py", "study/smoke_report.py", "diag/diagnose.py"):
        assert rel in closure, rel


def test_vendored_mpmath_and_the_dev_pool_are_frozen():
    got = set(hashes.files())
    assert "pools/generator_dev.jsonl" in got
    assert "adapters/bfcl/vendor/pylib/mpmath/__init__.py" in got
    assert "scripts/dev_eval_d.py" in got and "study/__init__.py" in got


# ---- post-registration deviations (Deviation 1) -------------------------------------------------------------------

def _deviations(root, blocks=((1, ""),)):
    path = root / "study" / "DEVIATIONS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    parts = ["# Deviations\n"]
    for num, body in blocks:
        parts.append(f"\n## Deviation {num}\n\n"
                     f"<!-- deviation:{num}:begin (generated by python study/hashes.py --write-deviation; do not edit) -->\n"
                     f"{body}\n"
                     f"<!-- deviation:{num}:end -->\n")
    path.write_text("".join(parts), encoding="utf-8")
    return str(path)


def test_check_reports_registered_and_falls_back_to_latest_deviation(tmp_path, capsys):
    _tree(tmp_path)
    prereg = _register(tmp_path)
    assert hashes.match_table(prereg=prereg, root=str(tmp_path)) == "registered"
    assert "hashes OK (registered)" in capsys.readouterr().out

    # Modify a frozen file: fails without DEVIATIONS.md
    (tmp_path / "diag/gate.py").write_bytes(b"a = 2\r\n")
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is False
    capsys.readouterr()

    # Create DEVIATIONS.md and populate deviation 1 table
    dev_path = _deviations(tmp_path)
    assert hashes.write_deviation(deviations=dev_path, root=str(tmp_path)) == "deviation 1"
    assert hashes.match_table(prereg=prereg, root=str(tmp_path)) == "deviation 1"
    assert "hashes OK (deviation 1)" in capsys.readouterr().out
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is True
    assert "hashes OK (deviation 1)" in capsys.readouterr().out

    # registered_only never accepts a deviation table
    assert hashes.match_table(prereg=prereg, root=str(tmp_path), registered_only=True) is None
    assert hashes.check(prereg=prereg, root=str(tmp_path), registered_only=True) is False
    assert "MISMATCH diag/gate.py" in capsys.readouterr().out

    # A second deviation block becomes the active latest table; deviation 1 is superseded
    dev1_body = hashes.table(str(tmp_path))
    (tmp_path / "diag/gate.py").write_bytes(b"a = 3\r\n")
    _deviations(tmp_path, blocks=((1, dev1_body), (2, "")))
    assert hashes.write_deviation(deviations=dev_path, root=str(tmp_path)) == "deviation 2"
    assert hashes.match_table(prereg=prereg, root=str(tmp_path)) == "deviation 2"
    assert "hashes OK (deviation 2)" in capsys.readouterr().out
    assert dev1_body in open(dev_path, encoding="utf-8").read()  # earlier block preserved untouched


def test_write_refuses_after_registration_and_write_deviation_leaves_prereg_untouched(tmp_path):
    _tree(tmp_path)
    prereg = _register(tmp_path)
    prereg_before = open(prereg, "rb").read()
    reg = tmp_path / "study" / "REGISTRATION.md"
    reg.parent.mkdir(parents=True, exist_ok=True)
    reg.write_text("# registered\n", encoding="utf-8")

    (tmp_path / "diag/gate.py").write_bytes(b"a = 9\n")
    with pytest.raises(RuntimeError, match="registered"):
        hashes.write(prereg=prereg, root=str(tmp_path))
    assert open(prereg, "rb").read() == prereg_before

    dev_path = _deviations(tmp_path)
    hashes.write_deviation(deviations=dev_path, root=str(tmp_path))
    assert open(prereg, "rb").read() == prereg_before
    assert hashes.check(prereg=prereg, root=str(tmp_path)) is True


def test_cli_deviation_flags(tmp_path):
    _tree(tmp_path)
    prereg = _register(tmp_path)
    reg = tmp_path / "study" / "REGISTRATION.md"
    reg.parent.mkdir(parents=True, exist_ok=True)
    reg.write_text("# registered\n", encoding="utf-8")
    dev_path = _deviations(tmp_path)
    (tmp_path / "diag/gate.py").write_bytes(b"a = 7\n")

    script = os.path.join(hashes.ROOT, "study", "hashes.py")
    base = [sys.executable, "-X", "utf8", script, "--prereg", prereg, "--deviations", dev_path, "--root", str(tmp_path)]
    refused = subprocess.run(base + ["--write"], capture_output=True, text=True)
    assert refused.returncode != 0
    wrote = subprocess.run(base + ["--write-deviation"], capture_output=True, text=True)
    assert wrote.returncode == 0, wrote.stdout + wrote.stderr
    assert "deviation 1" in wrote.stdout
    ok = subprocess.run(base + ["--check"], capture_output=True, text=True)
    assert ok.returncode == 0 and "hashes OK (deviation 1)" in ok.stdout
    strict = subprocess.run(base + ["--check", "--registered-only"], capture_output=True, text=True)
    assert strict.returncode != 0
