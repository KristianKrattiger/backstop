"""Seed ranges for the generator. Frozen at registration (hashed in the PREREG); exploratory until then.

- DEV_SEEDS: the generator-dev range. Tasks from these seeds are for building and smoke-testing the generator and
  are never analyzed for the hypotheses.
- Test seeds are drawn after registration: the registration commit's hash seeds `random.Random`, which picks k
  distinct seeds from [TEST_BLOCK, TEST_BLOCK + TEST_SPAN). No test seed can be a dev seed.
"""
import random

DEV_SEEDS = range(0, 100_000)
TEST_BLOCK = 1_000_000
TEST_SPAN = 1_000_000_000


def draw_test_seeds(commit_sha: str, k: int) -> list[int]:
    """k distinct test seeds chosen by the first 16 hex digits of `commit_sha`, in draw order."""
    rng = random.Random(int(commit_sha[:16], 16))
    out = rng.sample(range(TEST_BLOCK, TEST_BLOCK + TEST_SPAN), k)
    clash = [s for s in out if s in DEV_SEEDS or s < TEST_BLOCK]
    if clash:
        raise ValueError(f"{len(clash)} drawn test seeds fall in the dev range, e.g. {clash[:3]}")
    return out
