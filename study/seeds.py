"""Seed ranges for the generator. Frozen at registration (hashed in the PREREG); exploratory until then.

- DEV_SEEDS: the generator-dev range. Tasks from these seeds are for building and smoke-testing the generator and
  are never analyzed for the hypotheses.
- Test seeds are drawn after registration: the registration commit's hash seeds `random.Random`, which picks
  distinct seeds from [TEST_BLOCK, TEST_BLOCK + TEST_SPAN). No test seed can be a dev seed. `iter_test_seeds`
  yields the same sequence without end, so a pool build can draw past k to replace dropped or duplicate tasks;
  `draw_test_seeds(sha, k)` is its first k.
"""
import random

DEV_SEEDS = range(0, 100_000)
TEST_BLOCK = 1_000_000
TEST_SPAN = 1_000_000_000


def iter_test_seeds(commit_sha: str):
    """Distinct test seeds chosen by the first 16 hex digits of `commit_sha`, in draw order, without end. Raises
    ValueError on a seed in the dev range."""
    rng = random.Random(int(commit_sha[:16], 16))
    seen = set()
    while True:
        s = TEST_BLOCK + rng.randrange(TEST_SPAN)
        if s in seen:
            continue
        if s in DEV_SEEDS or s < TEST_BLOCK:
            raise ValueError(f"drawn test seed {s} falls in the dev range")
        seen.add(s)
        yield s


def draw_test_seeds(commit_sha: str, k: int) -> list[int]:
    """The first k seeds of `iter_test_seeds(commit_sha)`."""
    it = iter_test_seeds(commit_sha)
    return [next(it) for _ in range(k)]
