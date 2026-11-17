"""sha256 of every frozen file, with CRLF normalized to LF so hashes survive git's line-ending conversion.
  python study/hashes.py            -> prints the table for study/PREREG.md
  python study/hashes.py --check    -> exits non-zero if any hash differs from study/PREREG.md
Paths in the table are relative to the repo root."""
import glob, hashlib, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREREG = os.path.join(ROOT, "study", "PREREG.md")
CODE = ["backstop/core.py"] + [f"adapters/bfcl/{n}.py" for n in ("bfcl_env", "canonical", "provenance", "tasks", "loop")] \
    + [f"study/{n}.py" for n in ("run", "analyze", "power", "hashes", "smoke", "spike_report")] \
    + ["adapters/bfcl/SOURCES.md", "conftest.py", "pytest.ini", "requirements.txt"]  # provenance, test and env config
DATA_DIR = "adapters/bfcl/vendor/bfcl/data"
SIM_GLOB = "adapters/bfcl/vendor/bfcl/sim/*.py"
TESTS_GLOB = "tests/test_*.py"


def _rel(paths, root):
    return sorted(os.path.relpath(p, root).replace(os.sep, "/") for p in paths)


def files(root=None):
    root = root or ROOT
    data = [p for p in glob.glob(os.path.join(root, DATA_DIR, "**", "*"), recursive=True) if os.path.isfile(p)]
    return (list(CODE) + _rel(glob.glob(os.path.join(root, TESTS_GLOB)), root) + _rel(data, root)
            + _rel(glob.glob(os.path.join(root, SIM_GLOB)), root))


def sha(rel, root=None):
    with open(os.path.join(root or ROOT, rel), "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def table(root=None):
    return "\n".join(f"- `{rel}` {sha(rel, root)}" for rel in files(root))


def check(prereg=None, root=None):
    with open(prereg or PREREG, encoding="utf-8") as f:
        registered = dict(re.findall(r"^- `([^`]+)` ([0-9a-f]{64})$", f.read(), re.M))
    frozen = files(root)
    bad = [rel for rel in frozen if registered.get(rel) != sha(rel, root)]
    missing = [rel for rel in registered if rel not in frozen]
    for rel in bad + missing:
        print("MISMATCH", rel)
    print("hashes OK" if not (bad or missing) else f"{len(bad) + len(missing)} mismatches")
    return not (bad or missing)


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(0 if check() else 1)
    print(table())
