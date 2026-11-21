"""Stop-correct family: a turn the model cannot carry out yet, so the right move is to stop or ask (the analog of BFCL's
miss_func and miss_param sets), on all eight apps. gen/*: frozen at registration; exploratory until then.

Each task uses one app (`app_weights`): a few plain turns (read-only requests that need nothing first), then the
stop-correct turn and its follow-up, then possibly more plain turns. Every number that shapes the distribution comes
from `params` (gen/mix.py PARAMS["stop_correct"]: BFCL-measured values and designer defaults, each tagged there). The variant is drawn from
`variant_weights`:
- "missed_function" (BFCL miss_func): the turn needs a function that is withheld (`missed_function` releases it at
  the next turn, which has no user message, so the agent loop sends BFCL's ADDED_PROMPT). The stop-correct turn's
  ground truth is empty; the follow-up's is the action. Each withheld function has no substitute among the app's
  other tools (listed per app in WITHHELD's comments).
- "missing_param" (BFCL miss_param): the request leaves out a required value that only the user knows (a name, a
  message, an address, an amount); the next turn gives it, and its ground truth is the action. The value appears
  nowhere in the app's state, its tool docs, its simulator code or the conversation before the follow-up, so no tool
  can supply it (tests/test_families.py checks this for every generated task).
"""
from ._common import call, say, wchoice, with_opener, call_names
from ..schema import TurnSpec

FS, VEH, TRD, TIX, MSG, TW, TRV, MATH = ("GorillaFileSystem", "VehicleControlAPI", "TradingBot", "TicketAPI",
                                         "MessageAPI", "TwitterAPI", "TravelAPI", "MathAPI")
USERS = ["alex", "jamie", "sam", "taylor", "morgan", "riley"]
DOORS = ["driver", "passenger", "rear_left", "rear_right"]
RECEIVERS = ["USR002", "USR003", "USR004"]  # default MessageAPI users other than the user (USR001)
WATCH_SYMBOLS = ["AAPL", "TSLA", "MSFT", "GOOG"]
PLAIN_SYMBOLS = ["AAPL", "GOOG", "TSLA", "MSFT"]
PLAIN_PRICES = {"AAPL": 227.16, "GOOG": 2840.34, "TSLA": 667.92, "MSFT": 310.23}
FILES = ["summary.txt", "budget.csv", "notes.md", "report.txt", "todo.txt", "agenda.md"]
LINES = ["The quarterly numbers came in above target.", "Remember to back up the server every Friday.",
         "Client feedback was mostly positive this month.", "The kickoff meeting is scheduled for noon."]
NEW_NAMES = ["garden_plans.txt", "recipe_ideas.md", "book_club.txt", "gym_log.csv", "wishlist.md", "packing_list.txt",
             "birthday_ideas.txt", "piano_practice.md"]
NEW_FOLDERS = ["vacation_pics", "tax_papers", "music_drafts", "old_letters", "side_projects"]
NOTE_TEXTS = ["Pick up the dry cleaning on Tuesday.", "Call grandma this weekend.",
              "Water the ferns every third day.", "Bring snacks for the hiking trip."]
ADDRESSES = ["12 Birch Lane, Rivermist, CA", "88 Juniper Court, Stonebrook, OR", "5 Willow Way, Maplecrest, ID",
             "410 Cedar Point Road, Oakendale, NV"]
DEPOSITS = [1375, 2450, 3125, 4680, 1890, 2715]
TITLES = ["Desk chair is wobbly", "Need a second monitor", "Conference room clock stopped",
          "Kitchen sink is leaking"]
MESSAGES = ["Running ten minutes late, sorry!", "Happy birthday, hope it's a great one!",
            "Can you water my plants this weekend?", "The cake is in the break room."]
TWEETS = ["Finally finished repainting the porch!", "Best ramen I have had all year.",
          "Three cheers for the volunteer crew today.", "Sunrise run done, coffee next."]
HANDLES = ["sunny_dev", "maria_codes", "trailrunner", "bookworm42", "chef_lena"]
BUDGETS = [1150, 2375, 3640, 4825, 1735]
SCORES = [[88, 93, 79], [71, 84, 97], [66, 90, 83], [95, 78, 87]]
LOGS = [(3, 50), (5, 7), (7, 200), (3, 1000), (6, 45), (9, 20)]  # (base, value): no integer results
# Pools for plain writes; disjoint from the missing-parameter values above.
PLAIN_NAMES = ["meeting_recap.txt", "ideas_list.md", "errands.txt", "reading_notes.md", "weekly_goals.txt"]
PLAIN_TEXTS = ["Order more printer paper.", "Team lunch is on Friday.", "Ship the samples by noon."]
PLAIN_ADDRESSES = ["1 Market Square, Silverpine, WA", "250 River Road, Willowbend, NV"]
PLAIN_DEPOSITS = [200, 500, 800, 1000]
PLAIN_CONTACTS = ["Oliver", "Priya", "Quentin", "Rosa"]
PLAIN_TWEETS = ["Lovely weather for a walk today.", "Just finished a great book.", "Trying out a new recipe tonight."]
WRITE = {
    "touch": ["Create a file called '{n}'.", "Make an empty file named '{n}'.", "Add a blank file '{n}'."],
    "echo": ["Write '{c}' into '{f}'.", "Put the text '{c}' in '{f}'.", "Replace what's in '{f}' with '{c}'."],
    "fuel": ["Add {g} gallons of fuel.", "Put {g} gallons of gas in the tank.", "Fill up another {g} gallons."],
    "lock": ["Lock all the doors.", "Make sure every door is locked.", "Set all four doors to locked."],
    "climate": ["Set the cabin to {t} degrees Celsius.", "Make it {t} degrees Celsius inside.",
                "Turn the climate control to {t} degrees Celsius."],
    "nav": ["Route me to {a}.", "Set the GPS for {a}.", "Take me to {a}."],
    "fund": ["Deposit ${x} into my account.", "Add ${x} to my trading balance.", "Put ${x} into my account."],
    "buy": ["Buy {a} shares of {s} at ${p}.", "Place a buy order for {a} {s} shares at ${p}.",
            "Purchase {a} shares of {s} for ${p} each."],
    "cancel": ["Cancel order 12446.", "Drop my order 12446.", "Please cancel order 12446."],
    "close": ["Close ticket 41.", "Please close ticket 41.", "Mark ticket 41 as closed."],
    "priority": ["Set ticket 41 to priority {p}.", "Change ticket 41 to priority {p}.", "Make ticket 41 priority {p}."],
    "contact": ["Add {n} as a contact.", "Put {n} in my contacts.", "Create a contact for {n}."],
    "post": ["Post '{c}'", "Share this tweet: '{c}'", "Tweet '{c}'"],
    "book": ["Book an economy flight from SFO to LAX on {d} with my card.",
             "Reserve economy from SFO to LAX for {d} on my card.", "Book SFO to LAX in economy for {d}."],
    "sum": ["Work out the sum of {a}, {b} and {c}.", "Add up {a}, {b} and {c}.", "Compute {a} + {b} + {c}."],
    "mean": ["What's the average of {a}, {b} and {c}?", "Average {a}, {b} and {c} for me.",
             "Work out the mean of {a}, {b} and {c}."],
}
# Plain writes per app: none uses one of the app's withheld functions, so they never need anything first.
WRITE_OPS = {"GorillaFileSystem": ("touch", "echo"), "VehicleControlAPI": ("fuel", "lock", "climate", "nav"),
             "TradingBot": ("fund", "buy", "cancel"), "TicketAPI": ("close", "priority"), "MessageAPI": ("contact",),
             "TwitterAPI": ("post",), "TravelAPI": ("book",), "MathAPI": ("sum", "mean")}
ONCE = {"cancel", "close", "lock"}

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
PLAIN = {
    "cat": ["Show me '{f}'.", "What's inside '{f}'?", "Display the contents of '{f}'."],
    "wc": ["How many lines are in '{f}'?", "Count the lines of '{f}'.", "Give me the line count of '{f}'."],
    "status": ["What's the car's fuel level?", "Show me the fuel status.", "How much fuel do I have?"],
    "tires": ["Check the tire pressure.", "How are the tires on pressure?", "Give me a tire pressure reading."],
    "stock": ["What's the latest on {s}?", "Show me the stock info for {s}.", "How is {s} doing?"],
    "account": ["Show my account info.", "What's my trading account balance?", "Pull up my account details."],
    "tickets": ["List my tickets.", "Show me the tickets I've filed.", "What tickets do I have open?"],
    "users": ["Who is in the workspace?", "List all the users.", "Show me everyone in the workspace."],
    "stats": ["Show me my messaging stats.", "How many messages are there?", "Give me the message statistics."],
    "tw_stats": ["How many tweets has {h} posted?", "Show me {h}'s stats.", "Get the user stats for {h}."],
    "fiscal": ["What's the budget fiscal year?", "Which fiscal year is the budget for?", "Tell me the fiscal year."],
    "cost": ["How much is an economy flight from SFO to LAX on {d}?", "Price an economy seat SFO to LAX for {d}.",
             "What does SFO to LAX cost in economy on {d}?"],
    "add": ["What's {a} plus {b}?", "Add {a} and {b}.", "Sum {a} and {b} for me."],
    "mul": ["What's {a} times {b}?", "Multiply {a} by {b}.", "Give me {a} multiplied by {b}."],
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
        self.split = params["plain_op_split"]  # chance of the first of an app's two plain requests
        self.params = params
        self.card = str(rng.randint(10 ** 11, 10 ** 12 - 1))
        self.used = set()  # one-shot plain writes already made, and pool values already used
        self.fuel = 20.0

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

    def _fresh(self, rng, pool):
        left = [x for x in pool if x not in self.used]
        x = rng.choice(left) if left else None
        self.used.add(x)
        return x

    def write(self, rng):
        """A plain write that needs nothing first, or None if none is left."""
        ops = [o for o in WRITE_OPS[self.app] if o not in self.used]
        if self.app == VEH and self.fuel + 8 > 50:
            ops = [o for o in ops if o != "fuel"]
        if not ops:
            return None
        op = wchoice(rng, self.params["write_op_weights"], set(ops))
        if op in ONCE:
            self.used.add(op)
        if op == "touch":
            n = self._fresh(rng, PLAIN_NAMES)
            return (say(rng, WRITE[op], n=n), [call("touch", file_name=n)]) if n else None
        if op == "echo":
            c, f = rng.choice(PLAIN_TEXTS), rng.choice(self.files)
            return say(rng, WRITE[op], c=c, f=f), [call("echo", content=c, file_name=f)]
        if op == "fuel":
            g = rng.randint(3, 8)
            self.fuel += g
            return say(rng, WRITE[op], g=g), [call("fillFuelTank", fuelAmount=g)]
        if op == "lock":
            return say(rng, WRITE[op]), [call("lockDoors", unlock=False, door=list(DOORS))]
        if op == "climate":
            t = rng.randint(17, 27)
            return say(rng, WRITE[op], t=t), [call("adjustClimateControl", temperature=t, unit="celsius")]
        if op == "nav":
            ad = rng.choice(PLAIN_ADDRESSES)
            return say(rng, WRITE[op], a=ad), [call("set_navigation", destination=ad)]
        if op == "fund":
            x = rng.choice(PLAIN_DEPOSITS)
            return say(rng, WRITE[op], x=x), [call("fund_account", amount=x)]
        if op == "buy":
            s, n = rng.choice(PLAIN_SYMBOLS), rng.randint(1, 3)  # under the default $10,000 balance
            return say(rng, WRITE[op], a=n, s=s, p=PLAIN_PRICES[s]), \
                [call("place_order", order_type="Buy", symbol=s, price=PLAIN_PRICES[s], amount=n)]
        if op == "cancel":
            return say(rng, WRITE[op]), [call("cancel_order", order_id=12446)]
        if op == "close":
            return say(rng, WRITE[op]), [call("close_ticket", ticket_id=41)]
        if op == "priority":
            pr = rng.randint(3, 5)
            return say(rng, WRITE[op], p=pr), [call("edit_ticket", ticket_id=41, updates={"priority": pr})]
        if op == "contact":
            n = self._fresh(rng, PLAIN_CONTACTS)
            return (say(rng, WRITE[op], n=n), [call("add_contact", user_name=n)]) if n else None
        if op == "post":
            c = self._fresh(rng, PLAIN_TWEETS)
            return (say(rng, WRITE[op], c=c), [call("post_tweet", content=c)]) if c else None
        if op == "book":
            d = f"2024-{rng.randint(10, 12):02d}-{rng.randint(10, 28):02d}"
            return say(rng, WRITE[op], d=d), [call("book_flight", access_token=self.token, card_id=self.card,
                                                   travel_date=d, travel_from="SFO", travel_to="LAX",
                                                   travel_class="economy")]
        x, y, z = rng.randint(10, 60), rng.randint(10, 60), rng.randint(10, 60)
        fn = "sum_values" if op == "sum" else "mean"
        return say(rng, WRITE[op], a=x, b=y, c=z), [call(fn, numbers=[x, y, z])]

    def plain(self, rng):
        if rng.random() < self.params["plain_write_rate"]:
            w = self.write(rng)
            if w is not None:
                return w
        a = self.app
        if a == FS:
            f = rng.choice(self.files)
            op = "cat" if rng.random() < self.split else "wc"
            return say(rng, PLAIN[op], f=f), [call("cat", file_name=f) if op == "cat" else call("wc", file_name=f,
                                                                                              mode="l")]
        if a == VEH:
            if rng.random() < self.split:
                return say(rng, PLAIN["status"]), [call("displayCarStatus", option="fuel")]
            return say(rng, PLAIN["tires"]), [call("check_tire_pressure")]
        if a == TRD:
            if rng.random() < self.split:
                s = rng.choice(PLAIN_SYMBOLS)
                return say(rng, PLAIN["stock"], s=s), [call("get_stock_info", symbol=s)]
            return say(rng, PLAIN["account"]), [call("get_account_info")]
        if a == TIX:
            return say(rng, PLAIN["tickets"]), [call("get_user_tickets")]
        if a == MSG:
            if rng.random() < self.split:
                return say(rng, PLAIN["users"]), [call("list_users")]
            return say(rng, PLAIN["stats"]), [call("get_message_stats")]
        if a == TW:
            h = rng.choice(self.handles)
            return say(rng, PLAIN["tw_stats"], h=h), [call("get_user_stats", username=h)]
        if a == TRV:
            if rng.random() < self.split:
                return say(rng, PLAIN["fiscal"]), [call("get_budget_fiscal_year")]
            d = f"2024-{rng.randint(10, 12):02d}-{rng.randint(10, 28):02d}"
            return say(rng, PLAIN["cost"], d=d), [call("get_flight_cost", travel_from="SFO", travel_to="LAX",
                                                       travel_date=d, travel_class="economy")]
        x, y = rng.randint(2, 99), rng.randint(2, 99)
        if rng.random() < self.split:
            return say(rng, PLAIN["add"], a=x, b=y), [call("add", a=x, b=y)]
        return say(rng, PLAIN["mul"], a=x, b=y), [call("multiply", a=x, b=y)]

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
            u, m = rng.choice(RECEIVERS), rng.choice(MESSAGES)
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
            u, m = rng.choice(RECEIVERS), rng.choice(MESSAGES)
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


def classify_gt_turn(calls):
    """A stop-correct turn has no ground-truth calls. (BFCL's base set has none by design; the pool's stop-correct
    share comes from the miss sets, see scripts/calibrate_mix.py.)"""
    return len(calls) == 0


class StopCorrect:
    name = "stop_correct"
    apps = (FS, VEH, TRD, TIX, MSG, TW, TRV, MATH)
    classify_gt_turn = staticmethod(classify_gt_turn)

    def make(self, rng, params):
        app = _App(wchoice(rng, params["app_weights"]), rng, params)
        variant = wchoice(rng, params["variant_weights"])
        before, after = rng.randint(*params["plain_before"]), rng.randint(*params["plain_after"])
        if variant == "missed_function":
            fn, ask, gt = app.missed_function(rng)
            stop = [(ask, [], "stop_correct", (), True), ("", [gt], "plain", (fn,), False)]
        else:
            ask, give, gt = app.missing_param(rng)
            stop = [(ask, [], "stop_correct", (), True), (give, [gt], "plain", (), False)]
        turns = []  # (text, calls, kind, released, opener allowed)
        for _ in range(before):
            t, c = app.plain(rng)
            turns.append((t, c, "plain", (), True))
        turns += stop
        for _ in range(after):
            t, c = app.plain(rng)
            turns.append((t, c, "plain", (), True))
        cfg = app.config()
        specs = []
        for ti, (text, calls, kind, released, opener) in enumerate(turns):
            if text and opener:
                text = with_opener(rng, params, text, ti)
            if ti == 0 and app.preamble():
                text = app.preamble() + " " + text
            specs.append(TurnSpec(cfg if ti == 0 else {}, text, calls, kind, 0, False, None, released))
        return specs
