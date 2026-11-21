"""Generate one task from a seed. gen/*: frozen at registration; exploratory until then.

Everything is drawn from `random.Random(seed)`: no global random, no clock, no set iteration, so a seed gives the
same task in any process.
"""
import collections
import copy
import random
import re

from .families import FAMILIES
from .families._common import wchoice
from .mix import MIX, PARAMS
from .schema import content_hash, validate

DROPPED = collections.Counter()  # family name -> tasks dropped for failing validation (or failing to build)


def _plan(rng, family):
    """Which family (drawn by gen/mix.py MIX when not given), and its parameters from gen/mix.py PARAMS. Each family
    draws its own turns' prerequisite kinds from its `prereq_turn_rate`."""
    name = family if family is not None else wchoice(rng, {f: MIX[f] for f in sorted(MIX)})
    return name, PARAMS.get(name, {})


def _merge(dst, patch):
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)


def generate_task(seed: int, family: str | None = None):
    """A validated task dict for this seed, or None if it fails validation (counted in DROPPED)."""
    return _build(seed, family)[0]


def _build(seed, family):
    """(task, "") for a valid task; (None, reason) otherwise, counted in DROPPED under the family."""
    if family is not None and family not in FAMILIES:
        raise KeyError(family)
    rng = random.Random(seed)
    name, params = _plan(rng, family)
    fam = FAMILIES[name]
    try:
        specs = fam.make(rng, params)
    except Exception as e:
        DROPPED[name] += 1
        return None, f"{name}: build raised {type(e).__name__}"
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
    ok, why = validate(task)
    if not ok:
        DROPPED[name] += 1
        return None, f"{name}: {_reason(why)}"
    return task, ""


_REASONS = [("returned an error", "ground-truth call errors"), ("replay state differs", "replay state differs"),
            ("replay responses missing", "replay responses missing"),
            ("neither errors nor changes", "skipping the prerequisite changes nothing"),
            ("prereq_silent is", "prereq_silent mismatch"), ("only the prerequisite", "no prerequisite-only value"),
            ("exception", "validation exception")]


def _reason(why):
    """A validate() reason without its task-specific values, for counting."""
    for key, label in _REASONS:
        if key in why:
            return label
    return "structure: " + re.sub(r"turn \d+: ", "", why).split(":")[0][:60]


def _prereq_rates(tasks):
    rates = {}
    for fam in sorted({t["family"] for t in tasks}):
        kinds = [k for t in tasks if t["family"] == fam for k in t["turn_kinds"]]
        if fam in PARAMS and "prereq_turn_rate" in PARAMS[fam]:
            rates[fam] = round(kinds.count("fixable_prereq") / len(kinds), 4)
    return rates


def build_pool(seeds, want=None, exclude=()):
    """Tasks for `seeds` (family drawn from MIX per seed), deduplicated by content_hash, and a report. With `want`,
    stops once that many valid unique tasks are in hand (so `seeds` should be able to run past `want`). Tasks whose
    content_hash is in `exclude` (e.g. the dev pool, when building a test pool) are skipped and counted.

    Report: seeds used, valid, dropped by reason, duplicates removed (and by family), per-family counts, realized prerequisite rate
    per family (fixable_prereq share of the family's turns), and the pool's stop-correct share of turns."""
    pool, hashes, exclude = [], set(), set(exclude)
    excluded = 0
    dropped, dups, used = collections.Counter(), collections.Counter(), 0
    for seed in seeds:
        if want is not None and len(pool) >= want:
            break
        used += 1
        task, why = _build(seed, None)
        if task is None:
            dropped[why] += 1
        elif task["content_hash"] in exclude:
            excluded += 1
        elif task["content_hash"] in hashes:
            dups[task["family"]] += 1
        else:
            hashes.add(task["content_hash"])
            pool.append(task)
    kinds = [k for t in pool for k in t["turn_kinds"]]
    nonstop = [k for k in kinds if k != "stop_correct"]
    report = {
        "seeds": used,
        "valid": len(pool),
        "dropped_by_reason": dict(sorted(dropped.items())),
        "duplicates_removed": sum(dups.values()),
        "duplicates_by_family": dict(sorted(dups.items())),
        "excluded": excluded,
        "per_family": dict(sorted(collections.Counter(t["family"] for t in pool).items())),
        "realized_prereq_rate": _prereq_rates(pool),
        "prereq_rate_nonstop_turns": round(nonstop.count("fixable_prereq") / len(nonstop), 4) if nonstop else 0.0,
        "stop_correct_turn_share": round(kinds.count("stop_correct") / len(kinds), 4) if kinds else 0.0,
        "fixable_turns_per_task": round(kinds.count("fixable_prereq") / len(pool), 4) if pool else 0.0,
        "stop_correct_duplicates_per_1000": round(1000 * dups["stop_correct"] / max(
            1, dups["stop_correct"] + sum(t["family"] == "stop_correct" for t in pool)), 2),
        "turns": len(kinds),
    }
    return pool, report
