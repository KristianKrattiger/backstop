import hashlib
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BFCL = os.path.join(ROOT, "adapters", "bfcl")
SOURCES = os.path.join(BFCL, "SOURCES.md")
SETS = os.path.join(BFCL, "vendor", "bfcl", "data", "sets")
# Files authored for backstop (not vendored copies); SOURCES.md lists only copies.
AUTHORED = {"tasks.py", "loop.py"}
ROW = re.compile(r"^\| `([^`]+)` \| `([^`]+)` \| ([0-9a-f]{7,40}) \| ([0-9a-f]{64}) \|$", re.M)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def rows():
    with open(SOURCES, encoding="utf-8") as f:
        return ROW.findall(f.read())


def test_copies_match_sources():
    r = rows()
    assert len(r) > 100
    for rel, _src, commit, digest in r:
        assert commit == "558f2e0", rel
        assert sha(os.path.join(BFCL, rel)) == digest, rel


def test_sources_lists_every_file():
    listed = {rel for rel, *_ in rows()}
    on_disk = set()
    for d, dirs, files in os.walk(BFCL):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        for fn in files:
            rel = os.path.relpath(os.path.join(d, fn), BFCL).replace(os.sep, "/")
            if rel != "SOURCES.md" and rel not in AUTHORED:
                on_disk.add(rel)
    assert on_disk == listed


def replay(task, env_cls, states_equal, responses_contained):
    """Study 3 rule: oracle replays GT; a turn passes on states_equal and responses_contained; empty-GT turns skipped."""
    model, gt = env_cls(task), env_cls(task)
    model_results = []
    for gt_turn in task["ground_truth"]:
        model_results += [model.call_string(s).text for s in gt_turn]
        gt_results = [gt.call_string(s).text for s in gt_turn]
        if not gt_turn:
            continue
        if not (states_equal(model, gt)[0] and responses_contained(gt_results, model_results)[0]):
            return False
    return True


def test_oracle_passes_all_base():
    from bfcl_env import Env, load_tasks, responses_contained, states_equal
    tasks = load_tasks()
    assert len(tasks) == 200
    assert sum(replay(t, Env, states_equal, responses_contained) for t in tasks) == 200


def test_miss_sets_present():
    for kind in ("miss_func", "miss_param"):
        for part, key in (("questions", "id"), ("answers", "id")):
            with open(os.path.join(SETS, f"{kind}_{part}.json"), encoding="utf-8") as f:
                lines = [json.loads(l) for l in f if l.strip()]
            assert len(lines) == 200, (kind, part)
            assert all(key in x for x in lines)
