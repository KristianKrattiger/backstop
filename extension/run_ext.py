"""Exploratory Task 12 run supervisor: thin wrapper around `study/run.py` writing to `extension/runs/`.
Reuses the exact same branched `SharedChat` execution, OS runner lock, pause/resume, Ollama provenance,
and hash gate without touching `study/runs/`."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from study import run  # noqa: E402

EXT_RUNS = os.path.join(ROOT, "extension", "runs")


def main(argv=None):
    run.RUNS = EXT_RUNS
    # Patch default `runs` arg on commands by wrapping build_parser handlers
    a = run.build_parser().parse_args(argv)
    if a.cmd in ("run", "launch") and a.arms is None:
        a.arms = list(run.ARMS_D)
    a.fn(a, runs=EXT_RUNS)


if __name__ == "__main__":
    main()
