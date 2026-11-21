"""Generate one task from a seed. gen/*: frozen at registration; exploratory until then.

Everything is drawn from `random.Random(seed)`: no global random, no clock, no set iteration, so a seed gives the
same task in any process.
"""
import collections
import copy
import random

from .families import FAMILIES
from .schema import content_hash, validate

DROPPED = collections.Counter()  # family name -> tasks dropped for failing validation (or failing to build)
PLACEHOLDER_PREREQ_P = 0.5  # placeholder; Task 7 replaces _plan with the calibrated MIX


def _plan(rng, family):
    """The single point Task 7 replaces with the calibrated mix: which family, and whether to want a prerequisite.
    For now a uniform pick over the registered families and a coin flip."""
    name = family if family is not None else rng.choice(sorted(FAMILIES))
    return name, rng.random() < PLACEHOLDER_PREREQ_P


def _merge(dst, patch):
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)


def generate_task(seed: int, family: str | None = None):
    """A validated task dict for this seed, or None if it fails validation (counted in DROPPED)."""
    if family is not None and family not in FAMILIES:
        raise KeyError(family)
    rng = random.Random(seed)
    name, want_prereq = _plan(rng, family)
    fam = FAMILIES[name]
    try:
        specs = fam.make(rng, want_prereq)
    except Exception:
        DROPPED[name] += 1
        return None
    cfg = {}
    for sp in specs:
        _merge(cfg, sp.initial_config_patch)
    task = {
        "id": f"gen_{seed}",
        "involved_classes": list(fam.apps),
        "initial_config": cfg,
        "question": [[{"role": "user", "content": sp.user_text}] for sp in specs],
        "ground_truth": [list(sp.gt_calls) for sp in specs],
        "set": "gen",
        "family": name,
        "turn_kinds": [sp.kind for sp in specs],
        "gen_seed": seed,
    }
    task["content_hash"] = content_hash(task)
    ok, _ = validate(task)
    if not ok:
        DROPPED[name] += 1
        return None
    return task
