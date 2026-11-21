"""Generate one task from a seed. gen/*: frozen at registration; exploratory until then.

Everything is drawn from `random.Random(seed)`: no global random, no clock, no set iteration, so a seed gives the
same task in any process.
"""
import collections
import copy
import random

from .families import FAMILIES
from .mix import PARAMS
from .schema import content_hash, validate

DROPPED = collections.Counter()  # family name -> tasks dropped for failing validation (or failing to build)


def _plan(rng, family):
    """Which family, and its parameters from gen/mix.py PARAMS. The family pick is uniform over the registered
    families for now; Task 7 rewrites the PARAMS values and adds the MIX family shares here."""
    name = family if family is not None else rng.choice(sorted(FAMILIES))
    return name, PARAMS.get(name, {})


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
    name, params = _plan(rng, family)
    fam = FAMILIES[name]
    try:
        specs = fam.make(rng, params)
    except Exception:
        DROPPED[name] += 1
        return None
    cfg = {}  # an app takes part iff some patch names it (a stateless app such as MathAPI is named with {})
    for sp in specs:
        _merge(cfg, sp.initial_config_patch)
    task = {
        "id": f"gen_{seed}",
        "involved_classes": [a for a in fam.apps if a in cfg],
        "initial_config": cfg,
        "question": [[{"role": "user", "content": sp.user_text}] if sp.user_text else [] for sp in specs],
        "ground_truth": [list(sp.gt_calls) for sp in specs],
        "set": "gen",
        "family": name,
        "turn_kinds": [sp.kind for sp in specs],
        "prereq_calls": [sp.prereq_calls for sp in specs],
        "prereq_silent": [bool(sp.prereq_silent) for sp in specs],
        "naive_calls": [list(sp.naive_calls) if sp.naive_calls is not None else None for sp in specs],
        "gen_seed": seed,
    }
    released = {str(i): list(sp.released) for i, sp in enumerate(specs) if sp.released}
    if released:
        task["missed_function"] = released
    task["content_hash"] = content_hash(task)
    ok, _ = validate(task)
    if not ok:
        DROPPED[name] += 1
        return None
    return task
