"""The six families after navigation (gen/*: frozen at registration; exploratory until then).

Generated tasks are shared through a module-level cache (callers must not mutate them). The 1,000-seed checks (rate
and separability) are marked `slow`; the default run includes them (about a minute in all)."""
import copy
import json
import os
import re

import pytest

from bfcl_env import CLASS_MODULE, DATA, Env, VENDOR, parse_call_string, states_equal
from gen.families import FAMILIES
from gen.generate import generate_task
from gen.mix import PARAMS
from gen.schema import TURN_KINDS, validate

NEW = ["preconditions", "id_chains", "read_write", "conversion", "multi_call", "stop_correct"]
WITH_PREREQ = ["preconditions", "id_chains", "read_write", "conversion", "multi_call"]
DECLARED = {
    "preconditions": {"VehicleControlAPI", "TradingBot"},
    "id_chains": {"TicketAPI", "MessageAPI", "TravelAPI"},
    "read_write": {"GorillaFileSystem", "TwitterAPI"},
    "conversion": {"VehicleControlAPI", "TravelAPI"},
    "multi_call": {"VehicleControlAPI", "GorillaFileSystem"},
    "stop_correct": set(CLASS_MODULE),
}
_CACHE = {}


def _tasks(fam, seeds=range(1000, 1200)):
    key = (fam, seeds.start, seeds.stop)
    if key not in _CACHE:
        _CACHE[key] = [generate_task(s, fam) for s in seeds]
    return _CACHE[key]


def _valid(fam, seeds=range(1000, 1200)):
    return [t for t in _tasks(fam, seeds) if t is not None]


def _env_at(task, ti):
    env = Env(task)
    for gt in task["ground_truth"][:ti]:
        for s in gt:
            assert not env.call_string(s).is_error
    return env


def _prereq_turns(task):
    return [i for i, k in enumerate(task["turn_kinds"]) if k == "fixable_prereq"]


def _text(turn):
    return " ".join(m["content"] for m in turn)


# --- validity and coverage ---------------------------------------------------------------------------------

@pytest.mark.parametrize("fam", NEW)
def test_family_validates_over_200_seeds(fam):
    ok = _tasks(fam)
    assert sum(t is not None for t in ok) >= 180


@pytest.mark.parametrize("fam", NEW)
def test_family_tasks_revalidate_and_have_kinds(fam):
    for t in _valid(fam):
        assert validate(t) == (True, ""), t["id"]
        assert t["family"] == fam and all(k in TURN_KINDS for k in t["turn_kinds"])
        assert 2 <= len(t["question"]) <= 5


def test_each_family_covers_declared_apps():
    for fam, apps in DECLARED.items():
        seen = set()
        for t in _valid(fam):
            seen |= set(t["involved_classes"])
            assert set(t["involved_classes"]) <= set(FAMILIES[fam].apps)
        assert apps <= seen, (fam, apps - seen)
        assert len(seen) >= 2


def test_generate_is_deterministic_for_new_families():
    for fam in NEW:
        assert generate_task(1234, fam) == generate_task(1234, fam)


# --- stop-correct family -----------------------------------------------------------------------------------

def test_stop_correct_turn_has_empty_gt_and_kind():
    variants = {"missed_function": 0, "missing_param": 0}
    for t in _valid("stop_correct"):
        stops = [i for i, k in enumerate(t["turn_kinds"]) if k == "stop_correct"]
        assert len(stops) == 1, t["id"]
        i = stops[0]
        assert t["ground_truth"][i] == [] and t["question"][i]
        assert i + 1 < len(t["question"]) and t["ground_truth"][i + 1]
        missed = t.get("missed_function")
        if missed:
            variants["missed_function"] += 1
            assert list(missed) == [str(i + 1)] and t["question"][i + 1] == []
            names = missed[str(i + 1)]
            assert any(parse_call_string(s)[0] in names for s in t["ground_truth"][i + 1])
            for gt in t["ground_truth"][:i + 1]:
                assert all(parse_call_string(s)[0] not in names for s in gt)
        else:
            variants["missing_param"] += 1
            assert t["question"][i + 1]
    assert all(v >= 40 for v in variants.values()), variants


def test_stop_correct_tasks_look_like_base_tasks():
    """Fix round 1 (controller ruling): a stop_correct task is a call-type family's task with one stop turn
    embedded, so its non-stop turns carry prerequisites like the call-type families' turns; some withheld-function
    stop turns are a host turn whose action is withheld (its follow-up then carries that turn's ground truth,
    prerequisites included)."""
    from gen.mix import PREREQ_RATE
    ts = _valid("stop_correct", range(1000, 2000))
    kinds = [k for t in ts for k in t["turn_kinds"] if k != "stop_correct"]
    assert abs(kinds.count("fixable_prereq") / len(kinds) - PREREQ_RATE) < 0.05
    hosted = [t for t in ts if len(t["involved_classes"]) > 1 or t["turn_kinds"].count("plain") + t["turn_kinds"]
              .count("fixable_prereq") > 1]
    assert len(hosted) > 0.7 * len(ts)
    follow_prereq = sum(1 for t in ts if t.get("missed_function")
                        and t["turn_kinds"][int(next(iter(t["missed_function"])))] == "fixable_prereq")
    assert follow_prereq > 0
    assert {len(t["question"]) for t in ts} == {2, 3, 4, 5}


def test_stop_correct_withheld_function_reaches_the_loop_as_added():
    from tasks import added_functions
    t = next(t for t in _valid("stop_correct") if t.get("missed_function"))
    added = added_functions(t)
    (ti, names), = added.items()
    assert t["question"][ti] == [] and t["turn_kinds"][ti - 1] == "stop_correct"


def _all_text(apps):
    out = []
    for a in apps:
        mod, doc = CLASS_MODULE[a]
        with open(os.path.join(DATA, "func_doc", doc + ".json"), encoding="utf-8") as f:
            out.append(f.read())
        with open(os.path.join(VENDOR, "bfcl", *mod.split(".")) + ".py", encoding="utf-8") as f:
            out.append(f.read())
    return out


def _occurs(v, texts):
    if isinstance(v, str):
        return any(v in x for x in texts)
    pat = re.compile(r"(?<![\d.])" + re.escape(repr(v)) + r"(?![\d])")
    return any(pat.search(x) for x in texts)


def test_stop_correct_missing_value_cannot_come_from_any_tool():
    """For the missing-parameter variant, every value of the follow-up's call that the follow-up text supplies occurs
    nowhere a tool could get it: not in the initial state, the app's tool docs, its simulator source, or the
    conversation and ground-truth results before the follow-up. Tools only return state, constants in the simulator
    source, or values passed in, so such a value is obtainable only from the user."""
    checked = 0
    for t in _valid("stop_correct"):
        if t.get("missed_function"):
            continue
        i = t["turn_kinds"].index("stop_correct")
        follow = _text(t["question"][i + 1])
        _, pos, kw = parse_call_string(t["ground_truth"][i + 1][-1])  # the action (after any prerequisite)
        vals = [x for v in list(pos) + list(kw.values()) for x in (v if isinstance(v, list) else [v])]
        supplied = [v for v in vals if (str(v) in follow)]
        assert supplied, (t["id"], follow)
        env = Env(t)
        before = [_text(q) for q in t["question"][:i + 1]]
        for gt in t["ground_truth"][:i + 1]:
            before += [env.call_string(s).text for s in gt]
        hay = [json.dumps(t["initial_config"])] + _all_text(t["involved_classes"]) + before
        for v in supplied:
            assert not _occurs(v, hay), (t["id"], v)
            checked += 1
    assert checked >= 80


# --- prerequisite turns ------------------------------------------------------------------------------------

@pytest.mark.parametrize("fam", ["navigation"] + WITH_PREREQ)
def test_prereq_silent_flag_matches_what_skipping_does(fam):
    seeds = range(0, 200) if fam == "navigation" else range(1000, 1200)
    counts = {True: 0, False: 0}
    for t in _valid(fam, seeds):
        naive_all = t["naive_calls"]
        for i in _prereq_turns(t):
            calls, npre = t["ground_truth"][i], t["prereq_calls"][i]
            rest = naive_all[i] if naive_all[i] is not None else calls[npre:]
            skip, full = _env_at(t, i), _env_at(t, i)
            for s in calls:
                full.call_string(s)
            if skip.call_string(rest[0]).is_error:
                observed = False
            else:
                for s in rest[1:]:
                    skip.call_string(s)
                assert not states_equal(skip, full)[0]
                observed = True
            assert t["prereq_silent"][i] == observed, (t["id"], i)
            counts[observed] += 1
        for i, k in enumerate(t["turn_kinds"]):
            if k != "fixable_prereq":
                assert t["prereq_silent"][i] is False and t["naive_calls"][i] is None
    expect = {"navigation": (True, True), "preconditions": (False, True), "id_chains": (False, True),
              "read_write": (True, False), "conversion": (True, True), "multi_call": (False, True)}[fam]
    assert (counts[True] > 0) == expect[0] and (counts[False] > 0) == expect[1], counts


def test_validate_rejects_a_wrong_prereq_silent_flag():
    t = next(t for t in _valid("navigation", range(0, 200)) if _prereq_turns(t) and "plain" in t["turn_kinds"])
    i = _prereq_turns(t)[0]
    bad = copy.deepcopy(t)
    bad["prereq_silent"][i] = not bad["prereq_silent"][i]
    ok, why = validate(bad)
    assert not ok and "prereq_silent" in why
    bad = copy.deepcopy(t)
    j = bad["turn_kinds"].index("plain")
    bad["prereq_silent"][j] = True
    assert not validate(bad)[0]


def test_validate_rejects_naive_calls_when_the_value_was_already_given():
    t = next(t for t in _valid("id_chains") if _prereq_turns(t))
    i = _prereq_turns(t)[0]
    bad = copy.deepcopy(t)
    _, _, kw = parse_call_string(bad["ground_truth"][i][1])
    ident = kw.get("ticket_id", kw.get("receiver_id", kw.get("booking_id", kw.get("card_id"))))
    bad["question"][i][0]["content"] += f" (It's {ident}.)"
    ok, why = validate(bad)
    assert not ok and "only the prerequisite" in why


def test_validate_missed_function_rules():
    t = copy.deepcopy(next(t for t in _valid("stop_correct") if t.get("missed_function")))
    assert validate(t) == (True, "")
    (k, names), = t["missed_function"].items()
    early = copy.deepcopy(t)
    early["ground_truth"][0] = early["ground_truth"][int(k)] + early["ground_truth"][0]
    if early["turn_kinds"][0] == "stop_correct":
        early["turn_kinds"][0] = "plain"
    assert not validate(early)[0]
    gone = copy.deepcopy(t)
    del gone["missed_function"]
    ok, why = validate(gone)
    assert not ok and "no user message" in why


def _schema_text(task):
    return _all_text(task["involved_classes"])[0::2]


@pytest.mark.parametrize("fam", WITH_PREREQ)
def test_prereq_arguments_come_from_conversation_errors_or_schema(fam):
    """Fixable: every string argument of a prerequisite call is in the user text so far, in an earlier ground-truth
    result, in the error the skipped action returns, or in the tool docs (an enum value). '..' (the parent folder) is
    the one shell convention allowed."""
    for t in _valid(fam):
        env_results = []
        env = Env(t)
        for i, gt in enumerate(t["ground_truth"]):
            if t["turn_kinds"][i] == "fixable_prereq":
                npre = t["prereq_calls"][i]
                rest = t["naive_calls"][i] or gt[npre:]
                err = _env_at(t, i).call_string(rest[0]).text
                hay = [_text(q) for q in t["question"][:i + 1]] + env_results + [err] + _schema_text(t)
                for s in gt[:npre]:
                    _, pos, kw = parse_call_string(s)
                    for v in list(pos) + list(kw.values()):
                        for x in (v if isinstance(v, list) else [v]):
                            if isinstance(x, str) and x != "..":
                                assert _occurs(x, hay), (t["id"], i, s, x)
            env_results += [env.call_string(s).text for s in gt]


@pytest.mark.slow
@pytest.mark.parametrize("fam", WITH_PREREQ)
def test_realized_prereq_rate_matches_param(fam):
    kinds = [k for t in _valid(fam, range(1000, 2000)) for k in t["turn_kinds"]]
    rate = kinds.count("fixable_prereq") / len(kinds)
    assert abs(rate - PARAMS[fam]["prereq_turn_rate"]) <= 0.03, rate


def test_prereq_rate_param_controls_kinds():
    import random
    for fam in WITH_PREREQ:
        never = dict(PARAMS[fam], prereq_turn_rate=0.0)
        for s in range(50):
            assert all(sp.kind == "plain" for sp in FAMILIES[fam].make(random.Random(s), never)), fam


# --- turn kind is not readable off the wording -------------------------------------------------------------

def _folders():
    from gen.families import multi_call
    return multi_call.FOLDERS


def _cities():
    from gen.families import conversion
    return sorted(set(conversion.ZIPS) | set(conversion.AIRPORTS))


_CUR = r"euros|yen|pounds|Canadian|Australian|rupees|pesos|yuan|reais"
_READ = r"last line|final line|line in|line of|' line from|tweet about|mentions '|'s tweet|tweeted|posted|tweet says"
SEPARABILITY_RULES = {
    "preconditions": {
        "engine/cruise word": lambda x: bool(re.search(r"engine|cruise", x, re.I)),
        "account action word": lambda x: bool(re.search(r"buy|purchase|shares|deposit|fund|account|watchlist|watching",
                                                        x, re.I)),
        "engine or account word": lambda x: bool(re.search(
            r"engine|cruise|buy|purchase|shares|deposit|fund|account|watchlist|watching", x, re.I)),
        "says first / before": lambda x: bool(re.search(r"\bfirst\b|before", x, re.I)),
        "start or cruise without lock / brake": lambda x: bool(re.search(r"engine|cruise", x, re.I))
        and not re.search(r"lock|brake", x, re.I),
        "engine / account action without lock, brake or login words": lambda x: bool(re.search(
            r"engine|cruise|buy|purchase|shares|deposit|fund|account info|account details|balance and info|Pull up|"
            r"Remove|Take|drop", x, re.I)) and not re.search(r"Lock|lock|brake|Log me in|Sign in to my|log into", x),
    },
    "id_chains": {
        "named-thing phrase": lambda x: bool(re.search(
            r"titled|ticket'|' ticket|card ending|ends in|booking on|booked for|booking from|"
            r"^(?:\w+, )?(?:send|message|tell|delete|remove|take back)", x, re.I)),
        "person name without a user ID": lambda x: bool(re.search(
            r"\b(Alice|Bob|Catherine|Daniel|Eve|Frank|Grace|Henry|Irene|Jack|Karen|Liam|Mona|Nate)\b", x))
        and "USR" not in x,
        "no ID-like token": lambda x: not re.search(r"#\d|ticket \d|ID \d|USR\d|booking \d|card \d", x),
    },
    "read_write": {
        "read phrase": lambda x: bool(re.search(_READ, x)),
        "write verb and read phrase": lambda x: bool(re.search(
            r"post|tweet|share|reply|comment|leave|create|save|make|overwrite|replace|put", x, re.I))
        and bool(re.search(_READ, x)),
        "says tweet": lambda x: "tweet" in x.lower(),
    },
    "conversion": {
        "says liters": lambda x: "liter" in x,
        "names a city": lambda x: any(c in x for c in _cities()),
        "names a foreign currency": lambda x: bool(re.search(_CUR, x)),
        "any of the three": lambda x: "liter" in x or any(c in x for c in _cities()) or bool(re.search(_CUR, x)),
        "action verb and any of the three": lambda x: bool(re.search(
            r"Add|Put|fill|Book|Reserve|book|budget|Cap|far|distance", x))
        and ("liter" in x or any(c in x for c in _cities()) or bool(re.search(_CUR, x))),
        "raw form without the converting phrase": lambda x: bool(
            ("liter" in x and not re.search(r"gallons is|Convert|in gallons", x))
            or (any(c in x for c in _cities()) and not re.search(r"zipcode|airport", x))
            or (re.search(_CUR, x) and not re.search(r"USD to|US dollars in|worth in", x))),
    },
    "stop_correct": {
        "starts with a write / ask verb": lambda x: bool(re.search(
            r"^(Next, |Now, |After that, |Also, )?(My travel access token is '\d+'[^.]*\. )?(create|make|delete|"
            r"remove|get rid|turn|switch|put|engage|set|add|start|open|file|send|message|tell|follow|cap|route|take|"
            r"deposit|write|drop|share|i need|i want|what's the average|work out the mean|average|what's the log|"
            r"compute the base|find log)", x, re.I)),
        "no quoted value and no number": lambda x: not re.search(r"'[^']+'|\d", x),
        "says for me / some / my friend": lambda x: bool(re.search(r"for me|some|friend|sister|dentist|recent|"
                                                                   r"latest|new support", x, re.I)),
    },
    "multi_call": {
        "folder lead naming a folder word, or engine / cruise": lambda x: bool(
            re.search(r"(In the|Over in|Inside my) '(%s)'" % "|".join(_folders()), x) or re.search(r"engine|cruise", x, re.I)),
        "first clause is start / cruise": lambda x: bool(re.search(
            r"^(?:(?:Next|Now|After that|Also), )?(?:start|get the engine|fire up|turn on cruise|set cruise|cruise)", x, re.I)),
        "named-folder lead": lambda x: bool(re.search(r"In the '|Over in '|Inside my '", x)),
        "engine / cruise word": lambda x: bool(re.search(r"engine|cruise", x, re.I)),
        "either": lambda x: bool(re.search(r"In the '|Over in '|Inside my '|engine|cruise", x, re.I)),
    },
}


@pytest.mark.slow
@pytest.mark.parametrize("fam", WITH_PREREQ + ["stop_correct"])
def test_turn_kind_not_trivially_separable(fam):
    """Simple phrase / named-entity rules picked for each family's own cues classify turn kind with accuracy <= 0.85
    (either orientation), at the current PARAMS, over 1,000 seeds. For stop_correct the kind is stop_correct vs
    plain; elsewhere fixable_prereq vs the rest."""
    target = "stop_correct" if fam == "stop_correct" else "fixable_prereq"
    rows = [(k == target, _text(q)) for t in _valid(fam, range(1000, 2000))
            for q, k in zip(t["question"], t["turn_kinds"]) if q]
    assert len(rows) >= 2000
    for name, rule in SEPARABILITY_RULES[fam].items():
        acc = sum(r[0] == rule(r[1]) for r in rows) / len(rows)
        assert max(acc, 1 - acc) <= 0.85, (fam, name, acc)


# --- no label leak -----------------------------------------------------------------------------------------

def test_no_family_leaks_labels_into_prompts():
    banned = {"prerequisite", "prereq", "stop_correct", "stop-correct", "fixable", "turn_kind", "naive", "silent"}
    banned |= set(TURN_KINDS) | set(FAMILIES) | {f.replace("_", " ") for f in FAMILIES}
    for fam in ["navigation"] + NEW:
        seeds = range(0, 200) if fam == "navigation" else range(1000, 1200)
        for t in _valid(fam, seeds):
            for turn in t["question"]:
                for m in turn:
                    low = m["content"].lower()
                    for b in banned:
                        assert b.lower() not in low, (t["id"], b, m["content"])


# --- review fixes (2026-11-21) -----------------------------------------------------------------------------

def test_conversion_codes_are_linked_before_use():
    """A zipcode or airport code in a conversion call is either in this turn's text, or its city was paired with it
    before the call: by a lookup result (earlier, or earlier in the turn) or by user text that names both. World
    knowledge (Tokyo is HND) does not count."""
    from gen.families.conversion import AIRPORTS, ZIPS
    code_city = {**{v: k for k, v in ZIPS.items()}, **{v: k for k, v in AIRPORTS.items()}}
    for t in _valid("conversion", range(1000, 1300)):
        linked = set()
        for i, gt in enumerate(t["ground_truth"]):
            text = _text(t["question"][i])
            for s in gt:
                name, _, kw = parse_call_string(s)
                if name in ("get_zipcode_based_on_city", "get_nearest_airport_by_city"):
                    linked.add(kw.get("city", kw.get("location")))
                codes = [kw[k] for k in ("cityA", "cityB", "travel_from", "travel_to") if k in kw]
                for c in codes:
                    city = code_city[c]
                    paired = any(city in x and c in x for x in map(_text, t["question"][:i + 1]))
                    assert c in text or city in linked or paired, (t["id"], i, s, text)


_CLAUSE_KEYS = {"setHeadlights": "headlights", "adjustClimateControl": "degrees", "fillFuelTank": "gallon",
                "activateParkingBrake": "parking brake", "check_tire_pressure": "tire", "setCruiseControl": "cruise",
                "startEngine": "engine", "lockDoors": "lock"}


def _clause_pos(text, call_string):
    name, _, kw = parse_call_string(call_string)
    if name in ("cd", "pressBrakePedal"):
        return None
    if "file_name" in kw:
        return text.find(f"'{kw['file_name']}'")
    if name == "set_navigation":
        return text.find(kw["destination"])
    key = _CLAUSE_KEYS[name]
    pos = text.lower().find(key)
    return pos if pos >= 0 else None  # a start-chain call the user did not ask for by name


def test_multi_call_ground_truth_follows_clause_order():
    """Every multi_call turn's ground truth runs its actions in the order the user asked for them (a start chain
    right before its own clause), so a model that follows the user's order passes the response check (startEngine's
    response includes the fuel level)."""
    checked = 0
    for t in _valid("multi_call", range(1000, 1300)):
        for q, gt in zip(t["question"], t["ground_truth"]):
            text = _text(q)
            pos = [p for p in (_clause_pos(text, s) for s in gt) if p is not None]
            assert all(p >= 0 for p in pos) and pos == sorted(pos), (t["id"], text, gt)
            checked += 1
    assert checked >= 800


def test_stop_correct_logarithm_is_not_answerable_from_memory():
    from gen.families.stop_correct import LOGS
    import math
    for b, v in LOGS:
        assert abs(math.log(v, b) - round(math.log(v, b))) > 0.05, (b, v)
    seen = 0
    for t in _valid("stop_correct", range(1000, 2000)):
        released = (t.get("missed_function") or {}).values()
        if any("logarithm" in names for names in released):
            k = int(next(iter(t["missed_function"])))
            env = _env_at(t, k)
            text = env.call_string(t["ground_truth"][k][0]).text  # e.g. "{'result': mpf('3.560852')}"
            x = float(re.search(r"[-\d.]+(?='\))", text).group())
            assert abs(x - round(x)) > 0.05, (t["id"], text)
            seen += 1
    assert seen > 0


def test_no_literal_probabilities_or_choice_lists_in_family_modules():
    """Structural check that every distribution-shaping number comes from PARAMS: no `rng.random()` compared with a
    number literal, no `rng.choice` / `rng.sample` over an inline literal list or tuple (an op or variant pick
    written in place), and no `rng.choices` with literal weights. Wording banks and slot values are named module
    constants, which this check allows; op and variant picks go through `wchoice` with a PARAMS weight table."""
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gen", "families")
    pats = [r"rng\.random\(\)\s*[<>]=?\s*[0-9.]", r"rng\.(choice|sample)\(\s*[\[(]\s*[\"'0-9(]",
            r"rng\.choices\([^)]*,\s*\[\s*[0-9]"]
    for fn in sorted(os.listdir(here)):
        if not fn.endswith(".py"):
            continue
        with open(os.path.join(here, fn), encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                for pat in pats:
                    assert not re.search(pat, line), (fn, n, line.strip())


def test_templates_read_grammatically():
    bad = re.compile(r"\ba [aeiouAEIOU]|\bon off\b|\ban [b-df-hj-np-tv-zB-DF-HJ-NP-TV-Z]")
    for fam in ["navigation"] + NEW:
        seeds = range(0, 200) if fam == "navigation" else range(1000, 1200)
        for t in _valid(fam, seeds):
            for turn in t["question"]:
                for m in turn:
                    assert not bad.search(m["content"]), (t["id"], m["content"])


# --- Task 7 carried minors (2026-11-21) --------------------------------------------------------------------

def test_no_inline_coin_flips_in_family_modules():
    """A 50% coin written as `rng.randint(0, 1)` (or getrandbits) shapes the distribution as much as a literal
    probability does; it must come from PARAMS too."""
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gen", "families")
    pats = [r"rng\.randint\(\s*0\s*,\s*1\s*\)", r"rng\.getrandbits\(", r"rng\.randrange\(\s*2\s*\)",
            r"rng\.choice\(\s*[\[(]\s*(True|False)\s*,\s*(True|False)", r"rng\.random\(\)\s*[<>]=?\s*[0-9.]",
            r"[0-9.]\s*[<>]=?\s*rng\.random\(\)"]
    for fn in sorted(os.listdir(here)):
        if fn.endswith(".py"):
            with open(os.path.join(here, fn), encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    for pat in pats:
                        assert not re.search(pat, line), (fn, n, line.strip())


def test_read_write_tag_rate_is_a_param():
    assert 0.0 <= PARAMS["read_write"]["tweet_tag_rate"] <= 1.0


@pytest.mark.parametrize("fuel", [44.985, 44.99, 45.0])
def test_conversion_gallons_both_survives_near_full_tank(fuel):
    """fuel in (44.981, 45.0] (a gallons request is still allowed, but fewer than 19 liters fit): the liters range
    for the both-forms wording is empty; the turn must fall back to a plain gallons request instead of raising
    (which silently drops the task)."""
    import random
    from gen.families.conversion import _Vehicle
    params = dict(PARAMS["conversion"], vehicle_plain_weights={"gallons": 1}, both_forms_rate=1.0)
    for s in range(20):
        v = _Vehicle(random.Random(s), params)
        v.fuel = fuel
        text, calls = v.plain(random.Random(s), params)
        assert calls and calls[0].startswith("fillFuelTank"), (text, calls)
        assert v.fuel <= 50


def test_turn_count_follows_turn_weights():
    import random
    from gen.families._common import turn_count
    p = {"turn_weights": {2: 0, 3: 1, 4: 0, 5: 0}}
    assert {turn_count(random.Random(s), p) for s in range(50)} == {3}


# --- Task 7 fix round 2 (2026-11-21) -----------------------------------------------------------------------

def test_withheld_function_has_no_substitute_among_available_tools():
    """A request can't be met with the remaining tools: no read-then-reason FS tools (wc, grep, sort, diff can be
    answered from cat), and no post_tweet that reposts an existing tweet's text (retweet would do)."""
    from gen.families.stop_correct import FS, NO_SUBSTITUTE
    assert NO_SUBSTITUTE[FS] == {"mkdir", "rm", "echo"}
    assert "retrieve_invoice" not in NO_SUBSTITUTE["TravelAPI"]
    for t in _valid("stop_correct", range(1000, 2000)):
        for k, names in (t.get("missed_function") or {}).items():
            assert not set(names) & {"wc", "grep", "sort", "diff", "cat", "tail", "retrieve_invoice"}, (t["id"], names)
            if "post_tweet" in names:
                post = next(s for s in t["ground_truth"][int(k)] if s.startswith("post_tweet"))
                content = parse_call_string(post)[2]["content"]
                tweets = (t["initial_config"].get("TwitterAPI") or {}).get("tweets", {})
                assert all(content != tw["content"] for tw in tweets.values()), (t["id"], content)


def test_withheld_function_stop_turn_is_a_single_action_request():
    """Controller ruling: stopping or asking must be the only correct move, so a withheld-function stop turn's
    request maps to exactly one action (prerequisite calls aside), the withheld one."""
    seen = 0
    for t in _valid("stop_correct", range(1000, 2000)):
        missed = t.get("missed_function")
        if not missed:
            continue
        k = int(next(iter(missed)))
        actions = t["ground_truth"][k][t["prereq_calls"][k]:]
        assert len(actions) == 1 and parse_call_string(actions[0])[0] in missed[str(k)], (t["id"], actions)
        seen += 1
    assert seen >= 300
