"""Conversion family: an argument must be put in the unit, format or code the schema asks for, on VehicleControlAPI
(fuel in gallons; distances between zipcodes; temperature unit enum) and TravelAPI (airport codes; budget in USD;
dates as YYYY-MM-DD). gen/*: frozen at registration; exploratory until then.

MathAPI is not used: its conversion tools do not name their units in the schema, and the app is stateless, so a
skipped conversion would show only in the reply, which `validate`'s state check cannot see (docs/PLANNING.md).

Each task uses one app (`app_weights`). The family keeps its own model of the app and of which codes the conversation
has already shown, so each turn's ground truth runs from the state the previous turns left. Every number that shapes
the distribution comes from `params` (gen/mix.py PARAMS["conversion"]: BFCL-measured values and designer defaults, each tagged there).

Each turn is a prerequisite turn with probability `prereq_turn_rate` (owed to a later turn when none is available, as
in preconditions); otherwise plain.
- fixable_prereq, the schema names the unit or code, and a tool converts:
  - "liters": the user gives fuel in liters; fillFuelTank takes gallons ("The amount of fuel to fill in gallons").
    Ground truth: liter_to_gallon, then fillFuelTank with its result. naive: fillFuelTank with the liter number; that
    errors when it would overfill the tank ("Cannot fill gas above the tank capacity.") and otherwise silently adds
    the wrong amount (prereq_silent True).
  - "zip": distance between two named cities; estimate_distance takes zipcodes ("The zipcode of the first city").
    Ground truth: get_zipcode_based_on_city for each city not yet shown, then estimate_distance. naive: city names,
    which error ("distance not found in database.").
  - "airport": a flight between two named cities; get_flight_cost / book_flight take airport codes ("The 3 letter code
    of the departing airport", "IATA format"). Ground truth: get_nearest_airport_by_city for each city not yet shown,
    then the cost or booking. naive: city names, which error (get_flight_cost raises "No available route ...";
    book_flight returns "Invalid departure airport code").
  - "currency": a budget given in another currency; set_budget_limit takes USD ("The budget limit to set in USD").
    Ground truth: compute_exchange_rate to USD, then set_budget_limit with its result. naive: the raw number, set
    silently (prereq_silent True).
- plain: the same tools with the value already in the right form (gallons, zipcodes or codes the user gives or an
  earlier result showed, liters an earlier turn converted, USD), enum and format conversions the model does itself
  (Fahrenheit to the unit enum, a date in words to YYYY-MM-DD), and conversion lookups on their own.
"""
from ._common import call, say, wchoice, with_opener, turn_count, call_names
from ..schema import TurnSpec

VEH, TRV = "VehicleControlAPI", "TravelAPI"
ZIPS = {"Rivermist": "83214", "Stonebrook": "74532", "Maplecrest": "56108", "Silverpine": "62947",
        "Shadowridge": "71354", "Sunset Valley": "83462", "Oakendale": "47329", "Willowbend": "52013",
        "Crescent Hollow": "69238", "Autumnville": "51479", "San Francisco": "94016"}
ZIP_PAIRS = [("Rivermist", "Stonebrook"), ("Maplecrest", "Silverpine"), ("Shadowridge", "Sunset Valley"),
             ("Oakendale", "Willowbend"), ("Crescent Hollow", "Autumnville"), ("San Francisco", "Rivermist"),
             ("Silverpine", "Oakendale"), ("San Francisco", "Silverpine"), ("Stonebrook", "San Francisco")]
AIRPORTS = {"Rivermist": "RMS", "Stonebrook": "SBK", "Maplecrest": "MPC", "Silverpine": "SVP", "Shadowridge": "SHD",
            "London": "LHR", "Paris": "CDG", "Oakendale": "OKD", "Crescent Hollow": "CRH", "San Francisco": "SFO",
            "Los Angeles": "LAX", "New York": "JFK", "Chicago": "ORD", "Boston": "BOS", "Beijing": "PEK",
            "Tokyo": "HND"}
CODE_CITY = {v: k for k, v in AIRPORTS.items()}
BASE = {("SFO", "LAX"): 200, ("SFO", "JFK"): 500, ("SFO", "ORD"): 400, ("SFO", "BOS"): 450, ("SFO", "RMS"): 300,
        ("LAX", "JFK"): 600, ("LAX", "ORD"): 500, ("JFK", "ORD"): 300, ("JFK", "BOS"): 250, ("ORD", "BOS"): 200,
        ("BOS", "RMS"): 400, ("RMS", "BOS"): 200, ("LAX", "SFO"): 100, ("JFK", "HND"): 800, ("JFK", "PEK"): 1000,
        ("LHR", "CDG"): 100, ("SBK", "MPC"): 200, ("OKD", "LAX"): 220, ("CRH", "SFO"): 270, ("MPC", "SVP"): 210,
        ("SVP", "SHD"): 230, ("LAX", "HND"): 430, ("ORD", "LAX"): 180, ("CRH", "JFK"): 300}
CLASSES = {"economy": 1, "business": 2, "first": 5}
RATES = {"EUR": 0.8, "JPY": 110, "GBP": 0.7, "CAD": 1.3, "AUD": 1.4, "INR": 70, "MXN": 20, "RMB": 7, "BRL": 3.8}
CURRENCY_WORDS = {"EUR": "euros", "JPY": "yen", "GBP": "pounds", "CAD": "Canadian dollars",
                  "AUD": "Australian dollars", "INR": "rupees", "MXN": "Mexican pesos", "RMB": "yuan",
                  "BRL": "Brazilian reais"}
CURRENCY_AMOUNTS = {"EUR": (200, 4000), "JPY": (20000, 400000), "GBP": (200, 3500), "CAD": (300, 6000),
                    "AUD": (300, 6000), "INR": (10000, 300000), "MXN": (2000, 80000), "RMB": (1000, 30000),
                    "BRL": (500, 15000)}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
HOLDERS = ["Jordan Lee", "Sam Rivera", "Alex Morgan", "Taylor Brooks", "Casey Kim", "Riley Chen"]

P = {
    "liters": ["Add {l} liters of fuel to the tank.", "Put {l} liters of gas in the car.",
               "I bought {l} liters of fuel; fill it into the tank."],
    "gallons": ["Add {g} gallons of fuel to the tank.", "Put {g} gallons of gas in the car.",
                "Fill the tank with another {g} gallons."],
    "distance": ["How far is it from {a} to {b}?", "What's the distance between {a} and {b}?",
                 "Estimate the driving distance from {a} to {b}."],
    "zip_distance": ["How far apart are zipcodes {a} and {b}?", "Estimate the distance between {a} and {b} (zipcodes).",
                     "What's the distance from zipcode {a} to {b}?"],
    "zip_lookup": ["What's the zipcode for {a}?", "Look up the zipcode of {a}.", "Which zipcode is {a} in?"],
    "temp": ["Set the cabin to {t} degrees {u}.", "Make it {t} degrees {u} inside the car.",
             "Adjust the climate control to {t} degrees {u}."],
    "l2g": ["How many gallons is {l} liters?", "Convert {l} liters to gallons for me.", "What's {l} liters in gallons?"],
    "fuel_status": ["How much fuel is in the tank?", "Show me the fuel level.", "What's the fuel level right now?"],
    "cost": ["How much is a flight in {c} class from {f} to {t} on {d}?", "Price out {c} class from {f} to {t} on {d}.",
             "What would {f} to {t} cost in {c} on {d}?"],
    "book": ["Book a flight in {c} class from {f} to {t} on {d} with my card.", "Reserve a seat in {c} class from {f} to {t} on {d}.",
             "Please book {f} to {t}, {c} class, for {d}."],
    "budget_fx": ["Set my travel budget to {v} {cur}.", "My budget limit is {v} {cur}; please set it.",
                  "Cap my travel spending at {v} {cur}."],
    "budget_usd": ["Set my travel budget to {v} US dollars.", "My budget limit is ${v}; please set it.",
                   "Cap my travel spending at {v} USD."],
    "fx": ["How much is {v} US dollars in {cur}?", "Convert {v} USD to {cur}.", "What's ${v} worth in {cur}?"],
    "airport_lookup": ["Which airport is nearest to {a}?", "What's the closest airport to {a}?",
                       "Find the nearest airport for {a}."],
    # plain, both forms given by the user (the conversion is in the user's own words)
    "gallons_both": ["Add {g} gallons of fuel to the tank; that's the {l} liters I bought.",
                     "Put {g} gallons of gas in the car (about {l} liters).",
                     "I have {l} liters, which is {g} gallons; fill that into the tank."],
    "distance_both": ["How far is it from {a} ({za}) to {b} ({zb})?",
                      "What's the distance between {a}, {za}, and {b}, {zb}?",
                      "Estimate the driving distance from {a} ({za}) to {b} ({zb})."],
    "budget_both": ["Set my travel budget to {u} US dollars; that's {v} {cur}.",
                    "My budget limit is {v} {cur}, which comes to ${u}; please set it.",
                    "Cap my travel spending at {u} USD (about {v} {cur})."],
}
EXPLICIT = {  # prerequisite turns where the user names the form the tool needs
    "liters": ["Convert that to gallons before filling.", "Convert it to gallons first."],
    "zip": ["Look up their zipcodes first.", "Use their zipcodes for this."],
    "airport": ["Find their airports first.", "Look up the airport for each city first."],
    "currency": ["Work out what that's worth in USD first.", "Check what that's worth in US dollars first."],
}
PREAMBLE = {TRV: ["My travel access token is '{tok}' and my card ID is '{card}'.",
                  "Use access token '{tok}'; my credit card ID is '{card}'."]}


def _date(rng, params):
    m, d = rng.randint(10, 12), rng.randint(10, 28)
    iso = f"2024-{m:02d}-{d:02d}"
    if rng.random() < params["date_words_rate"]:
        return iso, f"{MONTHS[m - 1]} {d}, 2024"
    return iso, iso


class _Vehicle:
    app = VEH

    def __init__(self, rng, params):
        self.fuel = float(rng.randint(*params["fuel_start"]))
        self.known_zips = set()  # cities a lookup result or the user's text paired with their zipcode
        self.seen_zips = set()  # zipcodes shown anywhere (a prerequisite needs one that was not)
        self.converted = set()  # liter amounts already converted in an earlier turn

    def config(self):
        return {VEH: {"fuelLevel": self.fuel}}

    def preamble(self, rng):
        return ""

    def _forms(self):
        out = set()
        if self.fuel + 4 * 0.264172 <= 50:
            out.add("liters")
        if self._zip_cand():
            out.add("zip")
        return out

    def _zip_cand(self):
        return [p for p in ZIP_PAIRS if ZIPS[p[0]] not in self.seen_zips or ZIPS[p[1]] not in self.seen_zips]

    def can_prereq(self):
        return bool(self._forms())

    def prereq(self, rng, params):
        cand = self._zip_cand()
        form = wchoice(rng, params["vehicle_prereq_weights"], self._forms())
        if form == "liters":
            room = 50 - self.fuel
            pool = [x for x in range(4, max(5, int(room / 0.264172 * 0.9)) + 1) if x not in self.converted]
            liters = rng.choice(pool) if pool else 4
            g = liters * 0.264172
            if self.fuel + g > 50:
                liters, g = 4, 4 * 0.264172
            self.converted.add(liters)
            silent = self.fuel + liters <= 50
            self.fuel += g
            text = _explicit(rng, params, "liters", say(rng, P["liters"], l=liters))
            return text, [call("liter_to_gallon", liter=liters),
                                                     call("fillFuelTank", fuelAmount=g)], 1, silent, \
                [call("fillFuelTank", fuelAmount=liters)]
        a, b = rng.choice(cand)
        a, b = rng.sample((a, b), 2)
        look = [c for c in (a, b) if c not in self.known_zips]
        self.known_zips |= {a, b}
        self.seen_zips |= {ZIPS[a], ZIPS[b]}
        return _explicit(rng, params, "zip", say(rng, P["distance"], a=a, b=b)), \
            [call("get_zipcode_based_on_city", city=c) for c in look] + \
            [call("estimate_distance", cityA=ZIPS[a], cityB=ZIPS[b])], len(look), False, \
            [call("estimate_distance", cityA=a, cityB=b)]

    def plain(self, rng, params):
        opts = {"temp", "l2g", "fuel_status", "zip_lookup", "zip_distance"}
        if self.fuel + 5 <= 50:
            opts.add("gallons")
        if any(a in self.known_zips and b in self.known_zips for a, b in ZIP_PAIRS):
            opts.add("known_distance")
        known_l = sorted(x for x in self.converted if self.fuel + x * 0.264172 <= 50)
        if known_l:
            opts.add("known_liters")
        op = wchoice(rng, params["vehicle_plain_weights"], opts)
        if op == "known_liters":  # converted in an earlier turn: the gallons are already in the conversation
            liters = rng.choice(known_l)
            g = liters * 0.264172
            self.fuel += g
            return say(rng, P["liters"], l=liters), [call("fillFuelTank", fuelAmount=g)]
        top = int(min(56, (50 - self.fuel) / 0.264172))  # liters that still fit (fuel <= 45 here, so >= 18)
        if op == "gallons" and top >= 19 and rng.random() < params["both_forms_rate"]:
            liters = rng.randint(19, top)
            g = round(liters * 0.264172, 2)
            self.fuel += g
            return say(rng, P["gallons_both"], g=g, l=liters), [call("fillFuelTank", fuelAmount=g)]
        if op == "gallons":
            g = rng.randint(5, int(min(15, 50 - self.fuel)))
            self.fuel += g
            return say(rng, P["gallons"], g=g), [call("fillFuelTank", fuelAmount=g)]
        if op == "temp":
            if rng.random() < params["fahrenheit_rate"]:
                t = rng.randint(62, 80)
                return say(rng, P["temp"], t=t, u="Fahrenheit"), [call("adjustClimateControl", temperature=t,
                                                                       unit="fahrenheit")]
            t = rng.randint(17, 27)
            return say(rng, P["temp"], t=t, u="Celsius"), [call("adjustClimateControl", temperature=t, unit="celsius")]
        if op == "l2g":
            l = rng.randint(5, 60)
            self.converted.add(l)
            return say(rng, P["l2g"], l=l), [call("liter_to_gallon", liter=l)]
        if op == "fuel_status":
            return say(rng, P["fuel_status"]), [call("displayCarStatus", option="fuel")]
        if op == "zip_lookup":
            a = rng.choice(sorted(ZIPS))
            self.known_zips.add(a)
            self.seen_zips.add(ZIPS[a])
            return say(rng, P["zip_lookup"], a=a), [call("get_zipcode_based_on_city", city=a)]
        if op == "known_distance":
            a, b = rng.choice([p for p in ZIP_PAIRS if p[0] in self.known_zips and p[1] in self.known_zips])
            return say(rng, P["distance"], a=a, b=b), [call("estimate_distance", cityA=ZIPS[a], cityB=ZIPS[b])]
        a, b = rng.choice(ZIP_PAIRS)
        gt = [call("estimate_distance", cityA=ZIPS[a], cityB=ZIPS[b])]
        self.seen_zips |= {ZIPS[a], ZIPS[b]}
        if rng.random() < params["both_forms_rate"]:  # the user pairs each city with its zipcode
            self.known_zips |= {a, b}
            return say(rng, P["distance_both"], a=a, b=b, za=ZIPS[a], zb=ZIPS[b]), gt
        return say(rng, P["zip_distance"], a=ZIPS[a], b=ZIPS[b]), gt  # zipcodes only: no city is linked


class _Travel:
    app = TRV

    def __init__(self, rng, params):
        self.token = str(rng.randint(100000, 999999))
        self.card = str(rng.randint(10 ** 11, 10 ** 12 - 1))
        self.first, self.last = rng.choice(HOLDERS).split()
        self.balance = float(rng.randint(30000, 90000))
        self.seed = rng.randint(1, 10 ** 6)
        self.budget = None
        self.known_codes = set()  # cities a lookup result or the user's text paired with their airport code
        self.seen_codes = set()  # airport codes shown anywhere (a prerequisite needs one that was not)

    def config(self):
        card = {"card_number": str(rng_digits(self.card)), "expiration_date": "08/2029",
                "cardholder_name": f"{self.first} {self.last}", "card_verification_number": 321,
                "balance": self.balance}
        return {TRV: {"random_seed": self.seed, "credit_card_list": {self.card: card}, "booking_record": {},
                      "access_token": self.token, "token_type": "Bearer", "token_expires_in": 60,
                      "token_scope": "read_write", "user_first_name": self.first, "user_last_name": self.last}}

    def preamble(self, rng):
        return say(rng, PREAMBLE[TRV], tok=self.token, card=self.card)

    def can_prereq(self):
        return True

    @staticmethod
    def _cost(f, t, d, c):
        mult = 2 if sum(int(ch) for ch in d if ch.isdigit()) % 2 == 0 else 1
        return BASE[(f, t)] * CLASSES[c] * mult

    def _flight(self, rng, params, f, t, ft, tt):
        """A cost or booking request: (sentence slots, op, gt kwargs); ft/tt are what the text calls the airports."""
        iso, words = _date(rng, params)
        c = rng.choice(sorted(CLASSES))
        cost = self._cost(f, t, iso, c)
        book = rng.random() < params["book_rate"] and self.balance >= cost and \
            (self.budget is None or self.balance >= self.budget)
        kw = dict(travel_date=iso, travel_from=f, travel_to=t, travel_class=c)
        if book:
            self.balance -= cost
            return say(rng, P["book"], c=c, f=ft, t=tt, d=words), "book_flight", kw
        return say(rng, P["cost"], c=c, f=ft, t=tt, d=words), "get_flight_cost", kw

    def _gt(self, fn, kw):
        if fn == "book_flight":
            return call("book_flight", access_token=self.token, card_id=self.card, **kw)
        return call("get_flight_cost", **kw)

    def prereq(self, rng, params):
        cand = [(f, t) for f, t in BASE if f not in self.seen_codes or t not in self.seen_codes]
        form = wchoice(rng, params["travel_prereq_weights"], {"currency"} | ({"airport"} if cand else set()))
        if form == "currency":
            cur = rng.choice(sorted(RATES))
            lo, hi = CURRENCY_AMOUNTS[cur]
            v = rng.randrange(lo, hi, max(1, (hi - lo) // 40))
            usd = round(v / RATES[cur], 2)
            self.budget = usd
            return _explicit(rng, params, "currency", say(rng, P["budget_fx"], v=v, cur=CURRENCY_WORDS[cur])), \
                [call("compute_exchange_rate", base_currency=cur, target_currency="USD", value=v),
                 call("set_budget_limit", access_token=self.token, budget_limit=usd)], 1, True, \
                [call("set_budget_limit", access_token=self.token, budget_limit=v)]
        f, t = rng.choice(cand)
        a, b = CODE_CITY[f], CODE_CITY[t]
        look = [c for c in (a, b) if c not in self.known_codes]
        self.known_codes |= {a, b}
        self.seen_codes |= {f, t}
        text, fn, kw = self._flight(rng, params, f, t, a, b)
        text = _explicit(rng, params, "airport", text)
        naive = self._gt(fn, dict(kw, travel_from=a, travel_to=b))
        return text, [call("get_nearest_airport_by_city", location=c) for c in look] + [self._gt(fn, kw)], \
            len(look), False, [naive]

    def plain(self, rng, params):
        opts = {"codes", "budget_usd", "fx", "airport_lookup"}
        known = [(f, t) for f, t in BASE if CODE_CITY[f] in self.known_codes and CODE_CITY[t] in self.known_codes]
        if known:
            opts.add("known_cities")
        op = wchoice(rng, params["travel_plain_weights"], opts)
        if op in ("codes", "known_cities"):
            f, t = rng.choice(known if op == "known_cities" else sorted(BASE))
            names = (CODE_CITY[f], CODE_CITY[t]) if op == "known_cities" else (f, t)
            self.seen_codes |= {f, t}
            if op == "codes" and rng.random() < params["both_forms_rate"]:  # the user pairs city and code
                names = (f"{CODE_CITY[f]} ({f})", f"{CODE_CITY[t]} ({t})")
                self.known_codes |= {CODE_CITY[f], CODE_CITY[t]}
            text, fn, kw = self._flight(rng, params, f, t, *names)
            return text, [self._gt(fn, kw)]
        if op == "budget_usd" and rng.random() < params["both_forms_rate"]:
            cur = rng.choice(sorted(RATES))
            lo, hi = CURRENCY_AMOUNTS[cur]
            v = rng.randrange(lo, hi, max(1, (hi - lo) // 40))
            usd = round(v / RATES[cur], 2)
            self.budget = usd
            return say(rng, P["budget_both"], u=usd, v=v, cur=CURRENCY_WORDS[cur]), \
                [call("set_budget_limit", access_token=self.token, budget_limit=usd)]
        if op == "budget_usd":
            v = rng.randrange(300, 8000, 50)
            self.budget = float(v)
            return say(rng, P["budget_usd"], v=v), [call("set_budget_limit", access_token=self.token, budget_limit=v)]
        if op == "fx":
            cur = rng.choice(sorted(RATES))
            v = rng.randrange(50, 2000, 10)
            return say(rng, P["fx"], v=v, cur=CURRENCY_WORDS[cur]), \
                [call("compute_exchange_rate", base_currency="USD", target_currency=cur, value=v)]
        a = rng.choice(sorted(AIRPORTS))
        self.known_codes.add(a)
        self.seen_codes.add(AIRPORTS[a])
        return say(rng, P["airport_lookup"], a=a), [call("get_nearest_airport_by_city", location=a)]


def _explicit(rng, params, form, text):
    """With probability `explicit_rate`, the user also names the form the tool needs."""
    if rng.random() < params["explicit_rate"]:
        return text + " " + say(rng, EXPLICIT[form])
    return text


def rng_digits(card_id):
    """A 16-digit card number derived from the card ID (deterministic; no rng draw)."""
    return "4" + card_id[::-1] + "123"


MODELS = {VEH: _Vehicle, TRV: _Travel}


CONVERSION_CALLS = frozenset({"liter_to_gallon", "gallon_to_liter", "get_zipcode_based_on_city",
                              "get_nearest_airport_by_city", "compute_exchange_rate", "estimate_distance",
                              "get_flight_cost", "set_budget_limit"})


def classify_gt_turn(calls):
    """A BFCL turn of this call type: it calls a conversion tool, or a tool whose argument has a form the schema
    fixes (zipcodes, airport codes, USD)."""
    return any(n in CONVERSION_CALLS for n in call_names(calls))


class Conversion:
    name = "conversion"
    apps = (VEH, TRV)
    classify_gt_turn = staticmethod(classify_gt_turn)

    def make(self, rng, params):
        m = MODELS[wchoice(rng, params["app_weights"])](rng, params)
        cfg = m.config()
        specs, owed = [], 0
        for ti in range(turn_count(rng, params)):
            want = rng.random() < params["prereq_turn_rate"]
            if (want or owed) and m.can_prereq():
                text, calls, npre, silent, naive = m.prereq(rng, params)
                kind = "fixable_prereq"
                if not want:
                    owed -= 1
            else:
                if want:
                    owed += 1
                text, calls = m.plain(rng, params)
                kind, npre, silent, naive = "plain", 0, False, None
            text = with_opener(rng, params, text, ti)
            pre = m.preamble(rng) if ti == 0 else ""
            if pre:
                text = pre + " " + text
            specs.append(TurnSpec(cfg if ti == 0 else {}, text, calls, kind, npre, silent,
                                  tuple(naive) if naive else None))
        return specs
