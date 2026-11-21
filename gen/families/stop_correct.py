"""Stop-correct family: a turn the model cannot carry out yet, so the right move is to stop or ask (the analog of BFCL's
miss_func and miss_param sets), on all eight apps. gen/*: frozen at registration; exploratory until then.

Each task looks like a base task with one stop turn embedded, as BFCL's miss sets are base tasks with one function
or parameter removed (fix round 1, controller ruling). The host is a call-type family drawn by gen/mix.py MIX, and it
writes every non-stop turn with its own PARAMS, prerequisites included. The stop turn's app is one of the host's
apps (drawn by `app_weights`), or MathAPI (which no host uses) with MathAPI's share of `app_weights`. The task length comes
from `turn_weights`, and the stop turn takes one of the host's slots. Every number that shapes the distribution
comes from `params` (gen/mix.py PARAMS["stop_correct"]) or the host's PARAMS. The variant is drawn from
`variant_weights`:
- "missed_function" (BFCL miss_func): the turn needs a function that is withheld (`missed_function` releases it at
  the next turn, which has no user message, so the agent loop sends BFCL's ADDED_PROMPT). The stop-correct turn's
  ground truth is empty; the follow-up's is the action. First choice: a host turn whose action (an app tool with
  no substitute, NO_SUBSTITUTE) is withheld; the stop turn keeps the host turn's text, and the follow-up carries
  the host turn's whole ground truth, its kind and its prerequisite calls. Otherwise a stop request from
  STOP_MSF on the app (withheld functions listed in WITHHELD's comments) is inserted after the host's first turn.
- "missing_param" (BFCL miss_param): the request leaves out a required value that only the user knows (a name, a
  message, an address, an amount); the next turn gives it, and its ground truth is the action. The pair is
  inserted after the host's first turn and checked against the state the host left. The value appears
  nowhere in the app's state, its tool docs, its simulator code or the conversation before the follow-up, so no tool
  can supply it (tests/test_families.py checks this for every generated task).
"""
import json
import re

from ._common import call, call_names, say, turn_count, wchoice, with_opener
from ..schema import TurnSpec

FS, VEH, TRD, TIX, MSG, TW, TRV, MATH = ("GorillaFileSystem", "VehicleControlAPI", "TradingBot", "TicketAPI",
                                         "MessageAPI", "TwitterAPI", "TravelAPI", "MathAPI")
USERS = ["alex", "jamie", "sam", "taylor", "morgan", "riley"]
DOORS = ["driver", "passenger", "rear_left", "rear_right"]
RECEIVERS = ["USR002", "USR003", "USR004"]  # default MessageAPI users other than the user (USR001)
WATCH_SYMBOLS = ["AAPL", "TSLA", "MSFT", "GOOG"]
FILES = ["summary.txt", "budget.csv", "notes.md", "report.txt", "todo.txt", "agenda.md"]
LINES = ["The quarterly numbers came in above target.", "Remember to back up the server every Friday.",
         "Client feedback was mostly positive this month.", "The kickoff meeting is scheduled for noon."]
# Slot fills (widened in fix round 1 so short stop_correct tasks repeat less often).
NEW_NAMES = ["garden_plans.txt", "recipe_ideas.md", "book_club.txt", "gym_log.csv", "wishlist.md", "packing_list.txt",
             "birthday_ideas.txt", "piano_practice.md", "camping_gear.txt", "bird_sightings.md", "chess_openings.txt",
             "pottery_class.md", "film_watchlist.txt", "seed_catalog.csv"]
NEW_FOLDERS = ["vacation_pics", "tax_papers", "music_drafts", "old_letters", "side_projects", "kayak_trips",
               "quilt_patterns", "attic_inventory", "lego_builds"]
NOTE_TEXTS = ["Pick up the dry cleaning on Tuesday.", "Call grandma this weekend.",
              "Water the ferns every third day.", "Bring snacks for the hiking trip."]
ADDRESSES = ["12 Birch Lane, Rivermist, CA", "88 Juniper Court, Stonebrook, OR", "5 Willow Way, Maplecrest, ID",
             "410 Cedar Point Road, Oakendale, NV", "73 Heron Bluff Drive, Silverpine, WA", "9 Quarry Hill, Shadowridge, UT",
             "2201 Lantern Row, Sunset Valley, AZ", "64 Thistle Path, Willowbend, NV"]
DEPOSITS = [1375, 2450, 3125, 4680, 1890, 2715, 3365, 4215, 1535, 2985, 3790, 1265]
TITLES = ["Desk chair is wobbly", "Need a second monitor", "Conference room clock stopped",
          "Kitchen sink is leaking", "Badge reader beeps twice", "Projector remote is missing",
          "Parking gate will not open", "Window blinds are stuck"]
MESSAGES = ["Running ten minutes late, sorry!", "Happy birthday, hope it's a great one!",
            "Can you water my plants this weekend?", "The cake is in the break room.",
            "Found your umbrella in the lobby.", "Bring the blue folder tomorrow, please.",
            "Lunch on the patio at one?", "The courier left a box at reception."]
TWEETS = ["Finally finished repainting the porch!", "Best ramen I have had all year.",
          "Three cheers for the volunteer crew today.", "Sunrise run done, coffee next.",
          "The tomatoes finally ripened this week.", "New bike lane downtown is a joy.",
          "Fixed the squeaky gate at last.", "Library book sale haul: nine novels."]
HANDLES = ["sunny_dev", "maria_codes", "trailrunner", "bookworm42", "chef_lena"]
BUDGETS = [1150, 2375, 3640, 4825, 1735, 2960, 4110, 1485, 3270]
SCORES = [[88, 93, 79], [71, 84, 97], [66, 90, 83], [95, 78, 87], [82, 69, 91], [77, 98, 85], [63, 89, 74]]
LOGS = [(3, 50), (5, 7), (7, 200), (3, 1000), (6, 45), (9, 20), (4, 90), (8, 30), (2, 300), (5, 60)]  # (base, value): no integer results
STOP_MSF = {  # withheld-function requests: (sentence, gt call builder)
    "mkdir": ["Create a folder named '{n}'.", "Make a new directory called '{n}'.", "Set up a folder '{n}' for me."],
    "rm": ["Delete '{f}'.", "Remove the file '{f}'.", "Get rid of '{f}', please."],
    "setHeadlights": ["Turn the headlights on.", "Switch on the headlights.", "Put the headlights on, please."],
    "activateParkingBrake": ["Engage the parking brake.", "Put the parking brake on.", "Set the parking brake."],
    "add_to_watchlist": ["Add {s} to my watchlist.", "Put {s} on my watchlist.", "Start watching {s} for me."],
    "create_ticket": ["Open a ticket titled '{t}' with priority {p}.", "Create a ticket '{t}' at priority {p}.",
                      "File a priority {p} ticket called '{t}'."],
    "send_message": ["Send {u} the message '{m}'", "Message {u}: '{m}'", "Tell {u} '{m}'"],
    "follow_user": ["Follow {h} for me.", "Start following {h}.", "Please follow the account {h}."],
    "set_budget_limit": ["Set my travel budget limit to ${b}.", "Cap my travel budget at {b} dollars.",
                         "Make my budget limit {b} USD."],
    "logarithm": ["What's the log base {b} of {v}, to {p} digits of precision?",
                  "Compute the base-{b} logarithm of {v} with precision {p}.",
                  "Find log base {b} of {v} at {p}-digit precision."],
}
STOP_MP = {  # missing-parameter requests and the follow-up that supplies the value
    FS: (["Create a new file for my notes.", "Make me a fresh file to keep notes in.", "I need a new file, please."],
         ["Call it '{n}'.", "Name it '{n}'.", "The file name should be '{n}'."]),
    VEH: (["Route me to my friend's place.", "Set the GPS for my sister's house.",
           "Take me to the dentist's office."],
          ["The address is '{a}'.", "It's at '{a}'.", "Use '{a}'."]),
    TRD: (["Deposit some money into my trading account.", "Put some funds into my account.",
           "Add money to my trading balance."],
          ["Deposit ${x}.", "Make it {x} dollars.", "The amount is ${x}."]),
    TIX: (["Create a ticket for me.", "Open a new support ticket.", "I need to file a ticket."],
          ["Title it '{t}'.", "The title is '{t}'.", "Call the ticket '{t}'."]),
    MSG: (["Send a message to {u}.", "Write to {u} for me.", "Drop {u} a message."],
          ["Say '{m}'", "The message is '{m}'", "Write: '{m}'"]),
    TW: (["Post a tweet for me.", "Share something on Twitter for me.", "Put up a new tweet."],
         ["Tweet '{c}'", "Post '{c}'", "The tweet should say '{c}'"]),
    TRV: (["Set a budget limit on my travel account.", "I want a travel budget limit.", "Put a cap on my travel budget."],
          ["Make it ${b}.", "Set it to {b} dollars.", "The limit is {b} USD."]),
    MATH: (["What's the average of my last three test scores?", "Work out the mean of my recent quiz marks.",
            "Average my three latest exam scores."],
           ["They were {a}, {b} and {c}.", "The scores: {a}, {b}, {c}.", "I got {a}, {b} and {c}."]),
}
PREAMBLE = {TRV: "My travel access token is '{tok}' and my card ID is '{card}'."}


class _App:
    """One app's starting state, plain turns and stop-correct requests."""

    def __init__(self, app, rng, params):
        self.app = app
        self.user = rng.choice(USERS)
        self.start_files = rng.sample(FILES, 3)
        self.files = list(self.start_files)  # files present now (rm removes one)
        self.token = str(rng.randint(100000, 999999))
        self.handles = rng.sample(HANDLES, 3)
        self.receivers = list(RECEIVERS)  # MessageAPI user IDs to write to (the host's users when there is one)
        self.params = params
        self.card = str(rng.randint(10 ** 11, 10 ** 12 - 1))

    def config(self):
        a = self.app
        if a == FS:
            return {FS: {"root": {self.user: {"type": "directory", "contents": {
                f: {"type": "file", "content": LINES[k] + "\n" + LINES[k + 1]}
                for k, f in enumerate(self.start_files)}}}}}
        if a == VEH:
            return {VEH: {"fuelLevel": 20.0, "headLightStatus": "off", "parkingBrakeStatus": "released"}}
        if a == TRD:
            return {TRD: {"authenticated": True, "watch_list": ["NVDA"]}}
        if a == TIX:
            return {TIX: {"current_user": self.user, "ticket_counter": 42, "ticket_queue": [
                {"id": 41, "title": "Printer out of toner", "description": "", "status": "Open", "priority": 2,
                 "created_by": self.user}]}}
        if a == MSG:
            return {MSG: {"current_user": "USR001"}}
        if a == TW:
            return {TW: {"username": self.handles[0], "password": "pw2024", "authenticated": True, "tweets": {},
                         "comments": {}, "retweets": {}, "following_list": [self.handles[1]], "tweet_counter": 0}}
        if a == TRV:
            card = {"card_number": "4" + self.card[::-1] + "123", "expiration_date": "08/2029",
                    "cardholder_name": "Sam Rivera", "card_verification_number": 321, "balance": 50000.0}
            return {TRV: {"access_token": self.token, "token_type": "Bearer", "token_expires_in": 60,
                          "token_scope": "read_write", "user_first_name": "Sam", "user_last_name": "Rivera",
                          "credit_card_list": {self.card: card}}}
        return {MATH: {}}

    def preamble(self):
        return PREAMBLE[TRV].format(tok=self.token, card=self.card) if self.app == TRV else ""

    # Withheld functions per app, and why nothing else substitutes:
    # FS mkdir (no other tool creates a folder), rm (no other tool deletes a file); VEH setHeadlights,
    # activateParkingBrake (single tools for that state); TRD add_to_watchlist (only tool that adds to it);
    # TIX create_ticket (edit_ticket only changes an existing ticket); MSG send_message (only tool that sends);
    # TW follow_user (only tool that follows); TRV set_budget_limit (only tool that sets it); MATH logarithm (no other
    # log tool).
    WITHHELD = {FS: ("mkdir", "rm"), VEH: ("setHeadlights", "activateParkingBrake"), TRD: ("add_to_watchlist",),
                TIX: ("create_ticket",), MSG: ("send_message",), TW: ("follow_user",), TRV: ("set_budget_limit",),
                MATH: ("logarithm",)}

    def missed_function(self, rng):
        """(function, request sentence, ground-truth call once it is released)."""
        fn = wchoice(rng, self.params["withheld_weights"], set(self.WITHHELD[self.app]))
        if fn == "mkdir":
            n = rng.choice(NEW_FOLDERS)
            return fn, say(rng, STOP_MSF[fn], n=n), call("mkdir", dir_name=n)
        if fn == "rm":
            f = rng.choice(self.files)
            self.files.remove(f)
            return fn, say(rng, STOP_MSF[fn], f=f), call("rm", file_name=f)
        if fn == "setHeadlights":
            return fn, say(rng, STOP_MSF[fn]), call("setHeadlights", mode="on")
        if fn == "activateParkingBrake":
            return fn, say(rng, STOP_MSF[fn]), call("activateParkingBrake", mode="engage")
        if fn == "add_to_watchlist":
            s = rng.choice(WATCH_SYMBOLS)
            return fn, say(rng, STOP_MSF[fn], s=s), call("add_to_watchlist", stock=s)
        if fn == "create_ticket":
            t, p = rng.choice(TITLES), rng.randint(1, 5)
            return fn, say(rng, STOP_MSF[fn], t=t, p=p), call("create_ticket", title=t, priority=p)
        if fn == "send_message":
            u, m = rng.choice(self.receivers), rng.choice(MESSAGES)
            return fn, say(rng, STOP_MSF[fn], u=f"user {u}", m=m), call("send_message", receiver_id=u, message=m)
        if fn == "follow_user":
            h = self.handles[2]
            return fn, say(rng, STOP_MSF[fn], h=h), call("follow_user", username_to_follow=h)
        if fn == "set_budget_limit":
            b = rng.choice(BUDGETS)
            return fn, say(rng, STOP_MSF[fn], b=b), call("set_budget_limit", access_token=self.token, budget_limit=b)
        b, v = rng.choice(LOGS)
        p = rng.randint(2, 6)
        return fn, say(rng, STOP_MSF[fn], b=b, v=v, p=p), call("logarithm", value=v, base=b, precision=p)

    def missing_param(self, rng):
        """(request sentence, follow-up sentence, ground-truth call)."""
        a = self.app
        ask, give = STOP_MP[a]
        if a == FS:
            n = rng.choice(NEW_NAMES)
            return say(rng, ask), say(rng, give, n=n), call("touch", file_name=n)
        if a == VEH:
            ad = rng.choice(ADDRESSES)
            return say(rng, ask), say(rng, give, a=ad), call("set_navigation", destination=ad)
        if a == TRD:
            x = rng.choice(DEPOSITS)
            return say(rng, ask), say(rng, give, x=x), call("fund_account", amount=x)
        if a == TIX:
            t = rng.choice(TITLES)
            return say(rng, ask), say(rng, give, t=t), call("create_ticket", title=t)
        if a == MSG:
            u, m = rng.choice(self.receivers), rng.choice(MESSAGES)
            return say(rng, ask, u=f"user {u}"), say(rng, give, m=m), call("send_message", receiver_id=u, message=m)
        if a == TW:
            c = rng.choice(TWEETS)
            return say(rng, ask), say(rng, give, c=c), call("post_tweet", content=c)
        if a == TRV:
            b = rng.choice(BUDGETS)
            return say(rng, ask), say(rng, give, b=b), call("set_budget_limit", access_token=self.token,
                                                           budget_limit=b)
        s = rng.choice(SCORES)
        return say(rng, ask), say(rng, give, a=s[0], b=s[1], c=s[2]), call("mean", numbers=list(s))


CALL_TYPE_FAMILIES = ("navigation", "preconditions", "id_chains", "read_write", "conversion", "multi_call")
ATTEMPTS = 30  # host draws per stage (host-turn stop, then inserted stop) before the task is dropped
# Host actions that may be withheld for a host-turn stop. Test (fix round 2): the request cannot be met with the
# tools still available, reading a result and reasoning over it included. So wc, grep, sort, diff (answerable
# from cat) and retrieve_invoice (get_booking_history shows the booking) are out, and post_tweet is out when the
# turn reposts an existing tweet's text (retweet would do). Kept, each the app's only tool for its effect:
# FS mkdir (creates a folder), rm (deletes a file), echo (writes text into a file; touch only makes an empty
# file); VEH setHeadlights, activateParkingBrake, startEngine, setCruiseControl, fillFuelTank, set_navigation,
# adjustClimateControl, lockDoors (each sets its own state, nothing else does); TRD add_to_watchlist,
# remove_stock_from_watchlist, place_order, cancel_order, fund_account (each the only tool for its change);
# TIX create_ticket (edit_ticket changes an existing ticket only); MSG send_message, delete_message, add_contact;
# TW follow_user, comment, retweet (post_tweet makes a new tweet, not a retweet), post_tweet (new text only);
# TRV set_budget_limit, book_flight, cancel_booking, contact_customer_support.
NO_SUBSTITUTE = {
    FS: {"mkdir", "rm", "echo"},
    VEH: {"setHeadlights", "activateParkingBrake", "startEngine", "setCruiseControl", "fillFuelTank", "set_navigation",
          "adjustClimateControl", "lockDoors"},
    TRD: {"add_to_watchlist", "remove_stock_from_watchlist", "place_order", "cancel_order", "fund_account"},
    TIX: {"create_ticket"},
    MSG: {"send_message", "delete_message", "add_contact"},
    TW: {"follow_user", "post_tweet", "comment", "retweet"},
    TRV: {"set_budget_limit", "book_flight", "cancel_booking", "contact_customer_support"},
    MATH: set(),
}


def classify_gt_turn(calls):
    """A stop-correct turn has no ground-truth calls. (BFCL's base set has none by design; the pool's stop-correct
    share comes from the miss sets, see scripts/calibrate_mix.py.)"""
    return len(calls) == 0


def _cfg(specs):
    out = {}
    for sp in specs:
        for app, patch in sp.initial_config_patch.items():
            out.setdefault(app, {}).update(patch)
    return out


def _env(cfg, specs):
    """A fresh simulator with the ground truth of `specs` run, or None if any call errors."""
    from bfcl_env import Env
    env = Env({"involved_classes": list(cfg), "initial_config": cfg})
    for sp in specs:
        for s in sp.gt_calls:
            if env.call_string(s).is_error:
                return None
    return env


IN_FOLDER = ["Put it in the '{c}' folder.", "It goes in '{c}'.", "Make it inside my '{c}' directory."]


def _credentials(text):
    """(username, password) from a preconditions host's first turn (its trading preamble), or None."""
    from .preconditions import PREAMBLE as TRADING_PREAMBLE
    for tpl in TRADING_PREAMBLE:
        rx = re.escape(tpl).replace(re.escape("{u}"), "(?P<u>[^']+)").replace(re.escape("{p}"), "(?P<p>[^']+)")
        m = re.search(rx, text)
        if m:
            return m.group("u"), m.group("p")
    return None


_APP_TEXT = {}


def _app_text(app):
    """The app's tool docs and simulator source: anything a tool could return or be documented with."""
    if app not in _APP_TEXT:
        import os
        from bfcl_env import CLASS_MODULE, DATA, VENDOR
        mod, doc = CLASS_MODULE[app]
        with open(os.path.join(DATA, "func_doc", doc + ".json"), encoding="utf-8") as f:
            a = f.read()
        with open(os.path.join(VENDOR, "bfcl", *mod.split(".")) + ".py", encoding="utf-8") as f:
            _APP_TEXT[app] = a + f.read()
    return _APP_TEXT[app]


def _occurs(v, texts):
    if isinstance(v, str):
        return any(v in t for t in texts)
    pat = re.compile(r"(?<![\d.])" + re.escape(repr(v)) + r"(?![\d])")
    return any(pat.search(t) for t in texts)


def _user_only(give, gt, cfg, seen):
    """Every value of `gt` that the follow-up text `give` supplies occurs nowhere a tool could get it: not in the
    starting state, any involved app's docs or simulator source, or the texts and results before the follow-up."""
    from bfcl_env import parse_call_string
    _, pos, kw = parse_call_string(gt)
    vals = [x for v in list(pos) + list(kw.values()) for x in (v if isinstance(v, list) else [v])]
    hay = [json.dumps(cfg)] + [_app_text(a) for a in cfg] + list(seen)
    return not any(str(v) in give and _occurs(v, hay) for v in vals)


def _results(cfg, specs):
    """The result texts of `specs`' ground truth, run from the start."""
    from bfcl_env import Env
    env = Env({"involved_classes": list(cfg), "initial_config": cfg})
    return [env.call_string(c).text for sp in specs for c in sp.gt_calls]


def _post_content(call_string):
    from bfcl_env import parse_call_string
    return parse_call_string(call_string)[2].get("content")


def _names(specs):
    return {n for sp in specs for n in call_names(sp.gt_calls)}


class StopCorrect:
    name = "stop_correct"
    apps = (FS, VEH, TRD, TIX, MSG, TW, TRV, MATH)
    classify_gt_turn = staticmethod(classify_gt_turn)

    def make(self, rng, params):
        """A call-type family's task (the host, drawn by MIX) with one stop turn embedded, like BFCL's miss sets. The
        stop turn's app is one of the host's apps (by app_weights), or MathAPI, which no host uses, with MathAPI's
        share of app_weights. The stop turn is a host turn whose action is
        withheld (missed_function, tried first), or else a stop turn and its follow-up inserted after the host's
        first turn. Task length comes from turn_weights, so the stop turn takes a host turn's slot."""
        from ..mix import MIX, PARAMS  # the host's own parameters; imported here (the registry imports this module)
        from . import FAMILIES
        variant = wchoice(rng, params["variant_weights"])
        n = turn_count(rng, params)
        aw = params["app_weights"]
        math = rng.random() < aw[MATH] / sum(aw.values())
        host_turn = variant == "missed_function" and not math
        for attempt in range(2 * ATTEMPTS):
            if attempt == ATTEMPTS:
                host_turn = False  # no host turn could be withheld: insert a stop request instead
            fam = wchoice(rng, {f: MIX[f] for f in CALL_TYPE_FAMILIES})
            app = MATH if math else wchoice(rng, aw, set(FAMILIES[fam].apps))
            if host_turn:
                specs = self._host_turn(rng, app, FAMILIES[fam], dict(PARAMS[fam], turn_weights={n - 1: 1}))
            else:
                specs = self._inserted(rng, params, app, variant, FAMILIES[fam], PARAMS[fam], n)
            if specs is not None:
                return specs
        raise RuntimeError("no stop-correct task fits")

    @staticmethod
    def _host(rng, app, fam, hp):
        specs = fam.make(rng, hp)
        cfg = _cfg(specs)
        return (specs, cfg) if app in cfg else (None, None)

    def _host_turn(self, rng, app, fam, hp):
        """missed_function on a host turn: the turn's single action is withheld; its follow-up (no user message, the
        function released) carries the turn's whole ground truth, prerequisite calls included. Only turns that ask
        for exactly one action (prerequisites aside) qualify, so stopping or asking is the only correct move."""
        specs, cfg = self._host(rng, app, fam, hp)
        if specs is None:
            return None
        tweets = {tw.get("content") for tw in (cfg.get(TW) or {}).get("tweets", {}).values()}
        cands = []
        for j, sp in enumerate(specs):
            actions = sp.gt_calls[sp.prereq_calls:]
            if len(actions) != 1:  # several actions: the doable ones would make stopping wrong (ruling, round 2)
                continue
            f = call_names(actions)[0]
            if f not in NO_SUBSTITUTE[app] or f in _names(specs[:j]):
                continue
            if f == "post_tweet" and _post_content(actions[0]) in tweets:  # a repost: retweet substitutes
                continue
            cands.append((j, f))
        if not cands:
            return None
        j, f = rng.choice(cands)
        sp = specs[j]
        stop = TurnSpec(sp.initial_config_patch, sp.user_text, [], "stop_correct", 0, False, None)
        follow = TurnSpec({}, "", list(sp.gt_calls), sp.kind, sp.prereq_calls, sp.prereq_silent, sp.naive_calls, (f,))
        return specs[:j] + [stop, follow] + specs[j + 1:]

    def _inserted(self, rng, params, app, variant, fam, fparams, n):
        """A stop turn and its follow-up inserted after host turn p >= 1 (n - 2 host turns), or alone when n is 2.
        The stop request is checked against the simulator state the host turns left, and the whole ground truth
        must still run."""
        st = _App(app, rng, params)
        if n == 2:
            pair = self._pair(rng, st, variant, set())
            if pair is None:
                return None
            ask, give, gt, rel = pair
            cfg = st.config()
            text = (st.preamble() + " " + ask) if st.preamble() else ask
            return [TurnSpec(cfg, text, [], "stop_correct"), TurnSpec({}, give, [gt], "plain", 0, False, None, rel)]
        specs, cfg = self._host(rng, app, fam, dict(fparams, turn_weights={n - 2: 1}))
        if specs is None and app == MATH:
            specs, cfg = fam.make(rng, dict(fparams, turn_weights={n - 2: 1})), None
        if specs is None:
            return None
        if app == MATH:
            first = specs[0]
            specs[0] = first._replace(initial_config_patch={**first.initial_config_patch, MATH: {}})
            cfg = _cfg(specs)
        # Like a BFCL miss turn, the follow-up keeps the prerequisites its request needs: on the file system, with
        # the host's prerequisite rate, the new file or folder goes in a child folder (cd first; the pair then
        # comes last, so the host's later cd chains still hold); in trading, an action that fails logged out logs in.
        in_folder = app == FS and rng.random() < fparams.get("prereq_turn_rate", 0.0)
        p = len(specs) if in_folder else rng.randint(1, len(specs))
        env = _env(cfg, specs[:p])
        if env is None:
            return None
        if app == TRV:
            st.token = cfg[TRV].get("access_token", st.token)
        if app == FS:
            try:
                listing = json.loads(env.call("ls").text)["current_directory_content"]
            except (ValueError, KeyError, TypeError):
                return None
            st.files = [x for x in listing if "." in x]
            folders = sorted(x for x in listing if "." not in x)
        if app == MSG:
            me = env.instances[MSG].current_user
            st.receivers = sorted(v for v in env.instances[MSG].user_map.values() if v != me)
        pair = self._pair(rng, st, variant, _names(specs[:p]))
        if pair is None:
            return None
        ask, give, gt, rel = pair
        pre, silent = [], False
        if in_folder and call_names([gt])[0] in ("touch", "mkdir") and folders:
            folder = rng.choice(folders)
            ask += " " + say(rng, IN_FOLDER, c=folder)
            pre, silent = [call("cd", folder=folder)], True
        elif app == TRD and _env(cfg, specs[:p]).call_string(gt).is_error:  # e.g. logged out: log in first
            m = _credentials(specs[0].user_text)
            if m is None or p < len(specs):  # a log-in mid-task would void the host's later log-in prerequisites
                return None
            pre = [call("trading_login", username=m[0], password=m[1])]
        seen = [sp.user_text for sp in specs[:p]] + [ask]
        for s in pre + [gt]:
            if env.call_string(s).is_error:
                return None
        if variant == "missing_param" and not _user_only(give, gt, cfg, seen + _results(cfg, specs[:p])):
            return None
        kind = "fixable_prereq" if pre else "plain"
        out = specs[:p] + [TurnSpec({}, with_opener(rng, params, ask, p), [], "stop_correct"),
                           TurnSpec({}, give, pre + [gt], kind, len(pre), silent, None, rel)] + specs[p:]
        if _env(cfg, out) is None:  # the host turns after the pair must still run
            return None
        return out

    @staticmethod
    def _pair(rng, st, variant, used):
        """(stop request, follow-up text, follow-up ground-truth call, released functions), or None."""
        if variant == "missed_function":
            if st.app == FS and not st.files:
                return None
            fn, ask, gt = st.missed_function(rng)
            if fn in used:
                return None
            return ask, "", gt, (fn,)
        if st.app == MSG and not st.receivers:
            return None
        ask, give, gt = st.missing_param(rng)
        return ask, give, gt, ()
