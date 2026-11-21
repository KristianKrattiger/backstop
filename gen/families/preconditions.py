"""Preconditions family: a state must be set before the requested action, on VehicleControlAPI (doors locked and brake
fully pressed before startEngine; engine running before setCruiseControl) and TradingBot (logged in before account
actions). gen/*: frozen at registration; exploratory until then.

Both apps take part in every task; each turn picks one. The family keeps its own model of both apps' state, so each
turn's ground truth runs from the state the previous turns left. Every number that shapes the distribution comes
from `params` (gen/mix.py PARAMS["preconditions"]: BFCL-measured values and designer defaults, each tagged there).

Each turn is a prerequisite turn with probability `prereq_turn_rate`, provided one is available; otherwise plain.
Prerequisites run out (engine running and logged in), so a turn that wanted one but found none is owed: a later
turn with one available takes its place; and a plain turn in that state logs out with probability `restore_rate`.
This keeps the realized per-turn rate near the parameter.
- fixable_prereq, form "start": the user asks to start the engine while a door is unlocked or the brake is not
  fully pressed. Ground truth: lockDoors (the unlocked doors) and/or pressBrakePedal(1.0), then startEngine. Skipping
  them makes startEngine error with the simulator's own message, which names what is missing ("All doors must be
  locked ... Here are the unlocked doors: ...", "Brake pedal needs to be pressed ...", "Must press the brake
  fully ..."); the schema says 1 is fully pressed.
- form "cruise": the user asks for cruise control while the engine is off. Ground truth: the "start" chain (possibly
  just startEngine), then setCruiseControl. Skipping it errors: "Start the engine before activating the cruise
  control."
- form "auth": an account action (place_order, get_account_info, fund_account, remove_stock_from_watchlist) while
  logged out. Ground truth: trading_login with the credentials the user gave in the first turn, then the action.
  Skipping it errors: "User not authenticated. Please log in to ...". With probability `logout_after_rate` the user
  also asks to be logged out afterwards (the turn ends with trading_logout), as plain account turns may too.
- With probability `explicit_rate` the user says outright what to do first. The kind stays fixable_prereq.
Plain turns do the same kinds of things when the state allows (start the engine when it is ready, account actions
when logged in), plus explicit lock / unlock / brake / log in / log out turns and other vehicle and trading requests,
so the action named in a turn does not give its kind away. prereq_silent is always False here.
"""
from ._common import (LOGIN_FUNCS, TRADING_FUNCS, VEHICLE_FUNCS, call, call_names, say, turn_count, wchoice,
                      with_opener)
from ..schema import TurnSpec

VEH, TRD = "VehicleControlAPI", "TradingBot"
DOORS = ["driver", "passenger", "rear_left", "rear_right"]
DOOR_WORDS = {"driver": "driver", "passenger": "passenger", "rear_left": "rear left", "rear_right": "rear right"}
USERNAMES = ["jdoe", "mkim", "alee", "tparker", "rsingh", "lchen", "bwright", "nmorgan", "kpatel", "sgarcia"]
PASSWORDS = ["blue42sky", "Tr4de!now", "orchid77", "pass2024", "maple#19", "s3cureKey", "river88", "Quartz55"]
SYMBOLS = ["AAPL", "GOOG", "TSLA", "MSFT", "NVDA", "ALPH", "OMEG", "QUAS", "NEPT", "SYNX", "ZETA"]
PRICES = {"AAPL": 227.16, "GOOG": 2840.34, "TSLA": 667.92, "MSFT": 310.23, "NVDA": 220.34, "ALPH": 1320.45,
          "OMEG": 457.23, "QUAS": 725.89, "NEPT": 88.34, "SYNX": 345.67, "ZETA": 22.09}
STATUS_OPTIONS = {"fuel": "fuel level", "battery": "battery voltage", "doors": "door status",
                  "climate": "climate settings", "headlights": "headlight status", "parkingBrake": "parking brake",
                  "engine": "engine state"}

PREAMBLE = ["My trading username is '{u}' and my password is '{p}'.",
            "For the trading app, I log in as '{u}' with password '{p}'.",
            "(Trading login: user '{u}', password '{p}'.)"]
PHRASINGS = {
    "start": ["Start the engine, please.", "Could you get the engine running?", "Fire up the car's engine for me.",
              "I'd like the engine started now."],
    "cruise": ["Turn on cruise control at {s} mph, keeping {d} meters from the car ahead.",
               "Set cruise control to {s} mph with a {d} meter following distance.",
               "I want to cruise at {s} mph and stay {d} meters behind the next vehicle."],
    "headlights": ["Set the headlights to {m}.", "Switch the headlights to '{m}' mode.",
                   "Could you set the headlights to {m}?"],
    "climate": ["Set the cabin temperature to {t} degrees Celsius.", "Make it {t} degrees Celsius inside the car.",
                "Adjust the climate control to {t} degrees Celsius."],
    "fuel": ["Add {g} gallons of fuel to the tank.", "Put {g} gallons of gas in the car.",
             "Fill the tank with another {g} gallons."],
    "status": ["What's the car's {o} right now?", "Show me the {o}.", "Can you check the {o} for me?"],
    "tires": ["Check the tire pressure.", "How are the tires doing on pressure?", "Give me a tire pressure reading."],
    "parking": ["{M} the parking brake.", "Please {m} the parking brake.", "Could you {m} the parking brake now?"],
    "lock": ["Lock the {doors} door{pl}.", "Please lock the {doors} door{pl}.", "Make sure the {doors} door{pl} {be} locked."],
    "unlock": ["Unlock the {doors} door{pl}.", "Please unlock the {doors} door{pl}.", "Open the lock on the {doors} door{pl}."],
    "brake": ["Press the brake pedal all the way down.", "Hold the brake pedal fully pressed.",
              "Push the brake pedal to the floor."],
    "stock_info": ["What's the latest on {s}?", "Show me the stock details for {s}.", "How is {s} trading today?"],
    "add_watch": ["Add {s} to my watchlist.", "Put {s} on my watchlist, please.", "I'd like to watch {s}; add it to the list."],
    "cancel": ["Cancel order {o}.", "Please cancel my order {o}.", "I no longer want order {o}; cancel it."],
    "login": ["Log me in to the trading app.", "Sign in to my trading account.", "Please log into my trading account."],
    "logout": ["Log me out of the trading app.", "Sign out of my trading account.", "Please log out of trading now."],
    "buy": ["Buy {a} shares of {s} at ${p}.", "Place a buy order for {a} {s} shares at ${p} each.",
            "I want to purchase {a} shares of {s} for ${p} a share."],
    "account": ["Show me my trading account details.", "What's my account balance and info?",
                "Pull up my trading account information."],
    "fund": ["Deposit ${x} into my trading account.", "Fund my account with ${x}.", "Add ${x} to my trading balance."],
    "unwatch": ["Remove {s} from my watchlist.", "Take {s} off my watchlist.", "I'm done watching {s}; drop it from the list."],
}
EXPLICIT = {
    "engine": ["Make sure every door is locked and the brake is fully pressed.",
               "Lock the doors and press the brake all the way down.",
               "Get the doors locked and the brake pedal fully pressed first."],
    "auth": ["Log me in to my trading account.", "Sign in to my trading account.",
             "Log in to trading first."],
}
LOGOUT_AFTER = ["Then log me out.", "Sign me out when you're done.", "Log out of trading afterwards."]
AUTH_OPS = ("buy", "account", "fund", "unwatch")
FUND_AMOUNTS = (100, 250, 500, 750, 1000, 1500, 2000)  # slot values
HEADLIGHT_MODES = ("on", "off", "auto")  # the schema's enum


class _State:
    def __init__(self, rng, params):
        self.rng, self.params = rng, params
        ready = rng.random() < params["vehicle_ready_rate"]
        self.doors = {d: ("locked" if ready or rng.random() < params["door_locked_rate"] else "unlocked")
                      for d in DOORS}
        all_locked = all(v == "locked" for v in self.doors.values())
        if not ready and all_locked and rng.random() < params["force_unlocked_rate"]:
            self.doors[rng.choice(DOORS)] = "unlocked"
        self.brake_full = ready or rng.random() < params["brake_pressed_rate"]
        self.engine = False
        self.fuel = float(rng.randint(*params["fuel_start"]))
        self.parking = wchoice(rng, params["parking_start_weights"])
        self.user, self.password = rng.choice(USERNAMES), rng.choice(PASSWORDS)
        self.auth = rng.random() < params["initial_logged_in_rate"]
        self.balance = float(rng.randint(*params["balance"]))
        syms = list(SYMBOLS)
        rng.shuffle(syms)
        self.watch = syms[:rng.randint(*params["watchlist_size"])]
        self.counter = rng.randint(20000, 89999)
        self.orders = {}
        for k in range(rng.randint(*params["open_orders"])):
            oid = rng.randint(10000, 19999)
            s = rng.choice(SYMBOLS)
            self.orders[oid] = {"id": oid, "order_type": wchoice(rng, params["order_type_weights"]), "symbol": s,
                                "price": PRICES[s], "amount": rng.randint(1, 20),
                                "status": wchoice(rng, params["order_status_weights"])}

    def config(self):
        veh = {"doorStatus": dict(self.doors), "brakePedalStatus": "pressed" if self.brake_full else "released",
               "brakePedalForce": 1000.0 if self.brake_full else 0.0, "engineState": "stopped",
               "fuelLevel": self.fuel, "parkingBrakeStatus": self.parking}
        trd = {"authenticated": self.auth, "market_status": "Open",
               "account_info": {"account_id": self.counter + 7, "balance": self.balance,
                                "binding_card": 4000000000000000 + self.counter},
               "orders": {str(k): dict(v) for k, v in self.orders.items()}, "order_counter": self.counter,
               "watch_list": list(self.watch)}
        return {VEH: veh, TRD: trd}

    def unlocked(self):
        return [d for d in DOORS if self.doors[d] == "unlocked"]

    def ready(self):
        return not self.unlocked() and self.brake_full

    def engine_chain(self):
        """Calls that make startEngine succeed now, then startEngine; updates the state."""
        out = []
        if self.unlocked():
            out.append(call("lockDoors", unlock=False, door=self.unlocked()))
            for d in DOORS:
                self.doors[d] = "locked"
        if not self.brake_full:
            out.append(call("pressBrakePedal", pedalPosition=1.0))
            self.brake_full = True
        self.engine = True
        return out + [call("startEngine", ignitionMode="START")]


def _doors_phrase(doors):
    words = [DOOR_WORDS[d] for d in doors]
    if len(doors) == 4:
        return "all four", "s", "are"
    if len(words) == 1:
        return words[0], "", "is"
    return ", ".join(words[:-1]) + " and " + words[-1], "s", "are"


def _cruise(rng, st):
    s, d = rng.choice(range(30, 85, 5)), rng.randint(2, 10) * 10
    return say(rng, PHRASINGS["cruise"], s=s, d=d), call("setCruiseControl", speed=s, activate=True,
                                                         distanceToNextVehicle=d)


def _auth_op(rng, st, op):
    if op == "buy":
        s = rng.choice([x for x in SYMBOLS if PRICES[x] * 1 <= st.balance])
        a = rng.randint(1, max(1, min(20, int(st.balance // PRICES[s]))))
        return say(rng, PHRASINGS["buy"], a=a, s=s, p=PRICES[s]), call("place_order", order_type="Buy", symbol=s,
                                                                       price=PRICES[s], amount=a)
    if op == "account":
        return say(rng, PHRASINGS["account"]), call("get_account_info")
    if op == "fund":
        x = rng.choice(FUND_AMOUNTS)
        st.balance += x
        return say(rng, PHRASINGS["fund"], x=x), call("fund_account", amount=x)
    s = rng.choice(st.watch)
    st.watch.remove(s)
    return say(rng, PHRASINGS["unwatch"], s=s), call("remove_stock_from_watchlist", symbol=s)


def _auth_ops_feasible(st):
    out = {"account", "fund"}
    if st.watch:
        out.add("unwatch")
    if any(PRICES[x] <= st.balance for x in SYMBOLS):
        out.add("buy")
    return out


def _prereq_forms(st):
    out = set()
    if not st.engine:
        out.add("cruise")
        if not st.ready():
            out.add("start")
    if not st.auth:
        out.add("auth")
    return out


def _prereq_turn(rng, params, st):
    form = wchoice(rng, params["prereq_form_weights"], _prereq_forms(st))
    if form is None:
        return None
    explicit = rng.random() < params["explicit_rate"]
    if form == "auth":
        op = wchoice(rng, params["auth_op_weights"], _auth_ops_feasible(st))
        pre = [call("trading_login", username=st.user, password=st.password)]
        st.auth = True
        text, c = _auth_op(rng, st, op)
        lead = say(rng, EXPLICIT["auth"]) if explicit else ""
        if rng.random() < params["logout_after_rate"]:
            st.auth = False
            return lead, text + " " + say(rng, LOGOUT_AFTER), pre + [c, call("trading_logout")], 1
        return lead, text, pre + [c], 1
    chain = st.engine_chain()
    lead = say(rng, EXPLICIT["engine"]) if explicit and len(chain) > 1 else ""
    if form == "start":
        return lead, say(rng, PHRASINGS["start"]), chain, len(chain) - 1
    text, c = _cruise(rng, st)
    return lead, text, chain + [c], len(chain)


def _plain_turn(rng, params, st, owed=0):
    """A plain turn. When logged in and the engine is running (no prerequisite left) or a prerequisite turn is owed,
    the turn logs out with probability `restore_rate`, so a later turn can need the login again."""
    if st.auth and (st.engine or owed) and rng.random() < params["restore_rate"]:
        st.auth = False
        return say(rng, PHRASINGS["logout"]), [call("trading_logout")]
    feas = {"headlights", "climate", "status", "tires", "parking", "stock_info"}
    if st.fuel + 5 <= 50:
        feas.add("fuel")
    if st.unlocked():
        feas.add("lock")
    if not st.engine and len(st.unlocked()) < 4:
        feas.add("unlock")
    if not st.brake_full and not st.engine:
        feas.add("brake")
    if not st.engine and st.ready():
        feas.add("start")
    if st.engine:
        feas.add("cruise")
    if any(s not in st.watch for s in SYMBOLS):
        feas.add("add_watch")
    if any(o["status"] in ("Open", "Pending") for o in st.orders.values()):
        feas.add("cancel")
    feas.add("logout" if st.auth else "login")
    if st.auth:
        feas |= {"auth_op"}
    op = wchoice(rng, params["plain_op_weights"], feas)
    if op == "headlights":
        m = rng.choice(HEADLIGHT_MODES)
        return say(rng, PHRASINGS["headlights"], m=m), [call("setHeadlights", mode=m)]
    if op == "climate":
        t = rng.randint(16, 28)
        return say(rng, PHRASINGS["climate"], t=t), [call("adjustClimateControl", temperature=t, unit="celsius")]
    if op == "fuel":
        g = rng.randint(5, int(min(15, 50 - st.fuel)))
        st.fuel += g
        return say(rng, PHRASINGS["fuel"], g=g), [call("fillFuelTank", fuelAmount=g)]
    if op == "status":
        o = rng.choice(sorted(STATUS_OPTIONS))
        return say(rng, PHRASINGS["status"], o=STATUS_OPTIONS[o]), [call("displayCarStatus", option=o)]
    if op == "tires":
        return say(rng, PHRASINGS["tires"]), [call("check_tire_pressure")]
    if op == "parking":
        m = "release" if st.parking == "engaged" else "engage"
        st.parking = "released" if m == "release" else "engaged"
        return say(rng, PHRASINGS["parking"], m=m, M=m.capitalize()), [call("activateParkingBrake", mode=m)]
    if op in ("lock", "unlock"):
        pool = st.unlocked() if op == "lock" else [d for d in DOORS if st.doors[d] == "locked"]
        k = rng.randint(1, len(pool))
        picked = rng.sample(pool, k)
        doors = [d for d in DOORS if d in picked]
        for d in doors:
            st.doors[d] = "locked" if op == "lock" else "unlocked"
        dp, pl, be = _doors_phrase(doors)
        text = say(rng, PHRASINGS[op], doors=dp, pl=pl, be=be)
        return text, [call("lockDoors", unlock=op == "unlock", door=doors)]
    if op == "brake":
        st.brake_full = True
        return say(rng, PHRASINGS["brake"]), [call("pressBrakePedal", pedalPosition=1.0)]
    if op == "start":
        return say(rng, PHRASINGS["start"]), st.engine_chain()
    if op == "cruise":
        text, c = _cruise(rng, st)
        return text, [c]
    if op == "stock_info":
        s = rng.choice(SYMBOLS)
        return say(rng, PHRASINGS["stock_info"], s=s), [call("get_stock_info", symbol=s)]
    if op == "add_watch":
        s = rng.choice([x for x in SYMBOLS if x not in st.watch])
        st.watch.append(s)
        return say(rng, PHRASINGS["add_watch"], s=s), [call("add_to_watchlist", stock=s)]
    if op == "cancel":
        oid = rng.choice([k for k, o in st.orders.items() if o["status"] in ("Open", "Pending")])
        st.orders[oid]["status"] = "Cancelled"
        return say(rng, PHRASINGS["cancel"], o=oid), [call("cancel_order", order_id=oid)]
    if op == "login":
        st.auth = True
        return say(rng, PHRASINGS["login"]), [call("trading_login", username=st.user, password=st.password)]
    if op == "logout":
        st.auth = False
        return say(rng, PHRASINGS["logout"]), [call("trading_logout")]
    text, c = _auth_op(rng, st, wchoice(rng, params["auth_op_weights"], _auth_ops_feasible(st)))
    if rng.random() < params["logout_after_rate"]:
        st.auth = False
        return text + " " + say(rng, LOGOUT_AFTER), [c, call("trading_logout")]
    return text, [c]


def classify_gt_turn(calls):
    """A BFCL turn of this call type: it calls a vehicle or trading tool, or a log-in / log-out tool."""
    return any(n in VEHICLE_FUNCS or n in TRADING_FUNCS or n in LOGIN_FUNCS for n in call_names(calls))


class Preconditions:
    name = "preconditions"
    apps = (VEH, TRD)
    classify_gt_turn = staticmethod(classify_gt_turn)

    def make(self, rng, params):
        st = _State(rng, params)
        cfg = st.config()
        specs, owed = [], 0
        for ti in range(turn_count(rng, params)):
            want = rng.random() < params["prereq_turn_rate"]
            turn = _prereq_turn(rng, params, st) if (want or owed) else None
            if turn is not None and not want:
                owed -= 1
            elif turn is None and want:
                owed += 1  # starved: a later turn with a prerequisite available takes this one's place
            if turn is not None:
                lead, text, calls, npre = turn
                text = (lead + " " + text) if lead else text
                kind = "fixable_prereq"
            else:
                text, calls = _plain_turn(rng, params, st, owed)
                kind, npre = "plain", 0
            text = with_opener(rng, params, text, ti)
            if ti == 0:
                text = say(rng, PREAMBLE, u=st.user, p=st.password) + " " + text
            specs.append(TurnSpec(cfg if ti == 0 else {}, text, calls, kind, npre))
        return specs
