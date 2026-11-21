"""ID chains family: an ID the action needs comes from a lookup call, on TicketAPI (ticket ID from get_user_tickets),
MessageAPI (user ID from get_user_id) and TravelAPI (booking ID from get_booking_history, card ID from
get_all_credit_cards). gen/*: frozen at registration; exploratory until then.

Each task involves two of the three apps (`app_pair_weights`); each turn picks one. The family keeps its own model of
each app and of which IDs the conversation has already shown (in user text or in an earlier ground-truth result), so
each turn's ground truth runs from the state the previous turns left. Every number that shapes the distribution comes
from `params` (gen/mix.py PARAMS["id_chains"]: BFCL-measured values and designer defaults, each tagged there).

Each turn is a prerequisite turn with probability `prereq_turn_rate`, provided an unseen ID is available; a turn that
wanted one but found none is owed to a later turn (as in preconditions). Otherwise it is plain.
- fixable_prereq: the user names the thing (a ticket by its title, a person by name, a booking by route and date, a
  card by its last four digits) and the action needs its ID, which neither the user nor any earlier result has shown.
  Ground truth: the lookup, then the action. The lookup is fixable from the tools: the schema says the action takes
  an ID, and the lookup is the tool that lists them. `naive_calls` is the action with the name in place of the ID;
  the simulator rejects it ("Ticket with ID ... not found.", "Receiver ID 'Bob' not found.", "Booking not found",
  "Card not registered ..."), so prereq_silent is False.
- plain: the same actions where the ID is given in the text or was already shown (after a lookup, a create, a send
  or a booking), plus creates, listings and other reads. Plain turns refer to things by name as often as prerequisite
  turns do, so the wording does not give the kind away.
"""
from ._common import call, say, wchoice, with_opener, turn_count, call_names
from ..schema import TurnSpec

TIX, MSG, TRV = "TicketAPI", "MessageAPI", "TravelAPI"
USERNAMES = ["jdoe", "mkim", "alee", "tparker", "rsingh", "lchen", "bwright", "nmorgan", "kpatel", "sgarcia"]
TITLES = ["Printer jam on the third floor", "VPN keeps disconnecting", "Laptop battery drains fast",
          "Cannot access shared drive", "Email sync failing on phone", "Monitor flickering",
          "Request for new keyboard", "Software license expired", "Wifi slow in meeting room",
          "Password reset not working", "Projector bulb burnt out", "Calendar invites missing",
          "Badge reader not responding", "Slow login on workstation", "Headset microphone muted",
          "Spreadsheet macro crashes"]
DESCRIPTIONS = ["Started this morning.", "Happens every afternoon.", "Affects the whole team.",
                "Restarting did not help.", "Urgent before the client visit.", "Noticed after the update."]
RESOLUTIONS = ["Replaced the faulty part.", "Reinstalled the driver.", "Reset the user profile.",
               "Updated the firmware.", "Cleared the cache and restarted.", "Issued a new license key."]
PEOPLE = ["Alice", "Bob", "Catherine", "Daniel", "Eve", "Frank", "Grace", "Henry", "Irene", "Jack", "Karen",
          "Liam", "Mona", "Nate"]
MESSAGES = ["Can we move our meeting to 3pm?", "The report is ready for review.", "Thanks for the quick help!",
            "Please send me the latest slides.", "Lunch tomorrow at noon?", "I pushed the fix to staging.",
            "Reminder: the deadline is Friday.", "Could you check the budget numbers?",
            "Welcome aboard, glad to have you.", "The client approved the design."]
ROUTES = [("SFO", "LAX"), ("SFO", "JFK"), ("SFO", "ORD"), ("SFO", "BOS"), ("LAX", "JFK"), ("LAX", "ORD"),
          ("JFK", "ORD"), ("JFK", "BOS"), ("ORD", "LAX"), ("ORD", "BOS"), ("BOS", "RMS"), ("RMS", "JFK"),
          ("LAX", "SFO"), ("JFK", "LAX"), ("SBK", "MPC"), ("OKD", "LAX"), ("CRH", "SFO")]
BASE = {("SFO", "LAX"): 200, ("SFO", "JFK"): 500, ("SFO", "ORD"): 400, ("SFO", "BOS"): 450, ("LAX", "JFK"): 600,
        ("LAX", "ORD"): 500, ("JFK", "ORD"): 300, ("JFK", "BOS"): 250, ("ORD", "LAX"): 180, ("ORD", "BOS"): 200,
        ("BOS", "RMS"): 400, ("RMS", "JFK"): 210, ("LAX", "SFO"): 100, ("JFK", "LAX"): 570, ("SBK", "MPC"): 200,
        ("OKD", "LAX"): 220, ("CRH", "SFO"): 270}
CLASSES = {"economy": 1, "business": 2, "first": 5}
HOLDERS = ["Jordan Lee", "Sam Rivera", "Alex Morgan", "Taylor Brooks", "Casey Kim", "Riley Chen"]
SUPPORT = ["Can I get a window seat?", "I need to add a checked bag.", "Please confirm my seat assignment.",
           "Is there a vegetarian meal option?"]

P = {
    # ticket
    "t_close": ["Close {ref}.", "Please close {ref}; it's sorted.", "{Ref} can be closed now."],
    "t_resolve": ["Resolve {ref} with the note '{r}'", "Mark {ref} resolved: '{r}'", "Please resolve {ref}, resolution '{r}'"],
    "t_priority": ["Set the priority of {ref} to {p}.", "Change {ref} to priority {p}.", "Bump {ref} to priority level {p}."],
    "t_create": ["Open a new ticket titled '{t}' with the description '{d}' at priority {p}.",
                 "Create a ticket called '{t}', description '{d}', priority {p}.",
                 "File a ticket: title '{t}', description '{d}', priority {p}."],
    "t_list": ["List all my tickets.", "Show me every ticket I've filed.", "What tickets do I have?"],
    # message
    "m_send": ["Send {ref} the message '{m}'", "Message {ref}: '{m}'", "Tell {ref} '{m}'"],
    "m_delete": ["Delete my latest message to {ref}.", "Remove the last message I sent {ref}.",
                 "Take back my most recent message to {ref}."],
    "m_add": ["Add {n} as a new contact.", "Please add a contact named {n}.", "Put {n} in my contacts."],
    "m_stats": ["How many messages are there in my workspace?", "Show me my messaging stats.",
                "Give me the message statistics."],
    "m_users": ["Who are the users in the workspace?", "List everyone in the workspace.", "Show me all the users."],
    # travel
    "v_cancel": ["Cancel {ref}.", "Please cancel {ref}.", "I need {ref} cancelled."],
    "v_invoice": ["Get me the invoice for {ref}.", "Pull up the invoice for {ref}.", "I need the invoice for {ref}."],
    "v_support": ["Contact customer support about {ref}: '{m}'", "Ask support about {ref}, saying '{m}'",
                  "Send support a note about {ref}: '{m}'"],
    "v_balance": ["What's the balance on {cref}?", "How much is left on {cref}?", "Check the balance of {cref}."],
    "v_book": ["Book a flight in {c} class from {f} to {t} on {d} with {cref}.",
               "Use {cref} to book {c} class from {f} to {t} on {d}.",
               "Reserve a seat in {c} class, {f} to {t}, for {d}, paid with {cref}."],
    "v_cost": ["How much is a flight in {c} class from {f} to {t} on {d}?", "Price out {c} class {f} to {t} on {d}.",
               "What would {f} to {t} cost in {c} on {d}?"],
    "v_fiscal": ["What's the budget fiscal year?", "Which fiscal year is the travel budget for?",
                 "Tell me the current budget fiscal year."],
}
REF_TICKET_NAME = ["the ticket titled '{t}'", "my '{t}' ticket", "the '{t}' ticket"]
REF_TICKET_ID = ["ticket {i}", "ticket #{i}", "ticket number {i}"]
REF_PERSON_ID = ["user {i}", "the user with ID {i}"]
REF_BOOKING = ["my {f} to {t} booking on {d}", "the {f}-{t} flight I booked for {d}", "my {d} booking from {f} to {t}"]
REF_BOOKING_ID = ["booking {i}", "booking ID {i}"]
REF_CARD = ["my card ending in {l}", "the card ending {l}", "my card that ends in {l}"]
REF_CARD_ID = ["card {i}", "card ID {i}"]
PREAMBLE = {TIX: ["I'm logged in to the ticket system as {u}.", "The ticket system has me signed in as {u}."],
            MSG: ["I'm {me} in the messaging workspace.", "My messaging name is {me}."],
            TRV: ["My travel access token is '{tok}'.", "Use my travel access token '{tok}'."]}


def _cap(s):
    return s[0].upper() + s[1:]


class _Ticket:
    app = TIX

    def __init__(self, rng, params):
        self.rng, self.params = rng, params
        self.user = rng.choice(USERNAMES)
        titles = list(TITLES)
        rng.shuffle(titles)
        self.free_titles = titles
        ids = rng.sample(range(100, 9000), 8)
        self.tickets = []  # dicts as in the simulator
        n = rng.randint(*params["tickets"])
        for k in range(n + 1):
            owner = self.user if k < n else rng.choice([u for u in USERNAMES if u != self.user])
            self.tickets.append({"id": ids[k], "title": self.free_titles.pop(), "description": rng.choice(DESCRIPTIONS),
                                 "status": wchoice(rng, params["ticket_status_weights"]),
                                 "priority": rng.randint(1, 5),
                                 "created_by": owner})
        self.counter = max(t["id"] for t in self.tickets) + rng.randint(1, 50)
        self.known = set()  # ids the conversation has shown (membership only)

    def config(self):
        return {TIX: {"ticket_queue": [dict(t) for t in self.tickets], "ticket_counter": self.counter,
                      "current_user": self.user}}

    def preamble(self, rng):
        return say(rng, PREAMBLE[TIX], u=self.user)

    def _mine(self, status_ok=("Open", "In Progress")):
        return [t for t in self.tickets if t["created_by"] == self.user and t["status"] in status_ok]

    def can_prereq(self):
        return any(t["id"] not in self.known for t in self._mine())

    def _op(self, rng, t, ref):
        op = wchoice(rng, self.params["ticket_op_weights"])
        if op == "close":
            t["status"] = "Closed"
            return say(rng, P["t_close"], ref=ref, Ref=_cap(ref)), "close_ticket", {}
        if op == "resolve":
            r = rng.choice(RESOLUTIONS)
            t["status"] = "Resolved"
            return say(rng, P["t_resolve"], ref=ref, r=r), "resolve_ticket", {"resolution": r}
        p = rng.choice([x for x in range(1, 6) if x != t["priority"]])
        t["priority"] = p
        return say(rng, P["t_priority"], ref=ref, p=p), "edit_ticket", {"updates": {"priority": p}}

    def prereq(self, rng, params):
        t = rng.choice([t for t in self._mine() if t["id"] not in self.known])
        ref = say(rng, REF_TICKET_NAME, t=t["title"])
        text, fn, extra = self._op(rng, t, ref)
        self.known |= {x["id"] for x in self._mine(("Open", "In Progress", "Closed", "Resolved"))}
        return text, [call("get_user_tickets"), call(fn, ticket_id=t["id"], **extra)], \
            [call(fn, ticket_id=t["title"], **extra)]

    def plain(self, rng, params):
        known = [t for t in self._mine() if t["id"] in self.known]
        unknown = [t for t in self._mine() if t["id"] not in self.known]
        opts = {"create", "list"}
        if known:
            opts.add("by_name")
        if known or unknown:
            opts.add("by_id")
        op = wchoice(rng, params["ticket_plain_weights"], opts)
        if op == "create" and self.free_titles:
            ti, d, p = self.free_titles.pop(), rng.choice(DESCRIPTIONS), rng.randint(1, 5)
            tid = self.counter
            self.counter += 1
            self.tickets.append({"id": tid, "title": ti, "description": d, "status": "Open", "priority": p,
                                 "created_by": self.user})
            self.known.add(tid)
            return say(rng, P["t_create"], t=ti, d=d, p=p), [call("create_ticket", title=ti, description=d, priority=p)]
        if op in ("by_name", "by_id"):
            t = rng.choice(known if op == "by_name" else known + unknown)
            ref = say(rng, REF_TICKET_NAME, t=t["title"]) if op == "by_name" else say(rng, REF_TICKET_ID, i=t["id"])
            text, fn, extra = self._op(rng, t, ref)
            self.known.add(t["id"])
            return text, [call(fn, ticket_id=t["id"], **extra)]
        self.known |= {x["id"] for x in self._mine(("Open", "In Progress", "Closed", "Resolved"))}
        return say(rng, P["t_list"]), [call("get_user_tickets")]


class _Message:
    app = MSG

    def __init__(self, rng, params):
        self.params = params
        people = rng.sample(PEOPLE, rng.randint(*params["people"]) + 1)
        self.me, self.others = people[0], people[1:]
        rng.shuffle(people)
        self.ids = {p: f"USR{k + 1:03d}" for k, p in enumerate(people)}
        self.spare = [p for p in PEOPLE if p not in self.ids]
        self.inbox = [{self.ids[p]: rng.choice(MESSAGES)} for p in rng.sample(self.others, min(2, len(self.others)))]
        self.seed = rng.randint(1, 10 ** 6)
        self.known = set()  # names whose ID the conversation has shown

    def config(self):
        return {MSG: {"user_count": len(self.ids), "user_map": dict(self.ids), "inbox": [dict(m) for m in self.inbox],
                      "message_count": len(self.inbox), "current_user": self.ids[self.me], "random_seed": self.seed}}

    def preamble(self, rng):
        return say(rng, PREAMBLE[MSG], me=self.me)

    def _receivers(self):
        return {list(m)[0] for m in self.inbox}

    def can_prereq(self):
        return any(p not in self.known for p in self.others)

    def _op(self, rng, p, ref, by_id):
        ops = {"send"}
        if self.ids[p] in self._receivers():
            ops.add("delete")
        op = wchoice(rng, self.params["message_op_weights"], ops)
        if op == "send":
            m = rng.choice(MESSAGES)
            self.inbox.append({self.ids[p]: m})
            return say(rng, P["m_send"], ref=ref, m=m), "send_message", {"message": m}
        for k in range(len(self.inbox) - 1, -1, -1):
            if list(self.inbox[k])[0] == self.ids[p]:
                del self.inbox[k]
                break
        return say(rng, P["m_delete"], ref=ref), "delete_message", {}

    def prereq(self, rng, params):
        p = rng.choice([p for p in self.others if p not in self.known])
        text, fn, extra = self._op(rng, p, p, False)
        self.known.add(p)
        return text, [call("get_user_id", user=p), call(fn, receiver_id=self.ids[p], **extra)], \
            [call(fn, receiver_id=p, **extra)]

    def plain(self, rng, params):
        known = [p for p in self.others if p in self.known]
        opts = {"stats", "users", "by_id"}
        if known:
            opts.add("by_name")
        if self.spare:
            opts.add("add")
        op = wchoice(rng, params["message_plain_weights"], opts)
        if op == "add":
            n = rng.choice(self.spare)
            self.spare.remove(n)
            self.ids[n] = f"USR{len(self.ids) + 1:03d}"
            self.others.append(n)
            self.known.add(n)
            return say(rng, P["m_add"], n=n), [call("add_contact", user_name=n)]
        if op in ("by_name", "by_id"):
            p = rng.choice(known if op == "by_name" else self.others)
            ref = p if op == "by_name" else say(rng, REF_PERSON_ID, i=self.ids[p])
            text, fn, extra = self._op(rng, p, ref, op == "by_id")
            self.known.add(p)
            return text, [call(fn, receiver_id=self.ids[p], **extra)]
        if op == "stats":
            return say(rng, P["m_stats"]), [call("get_message_stats")]
        return say(rng, P["m_users"]), [call("list_users")]


class _Travel:
    app = TRV

    def __init__(self, rng, params):
        self.params = params
        self.token = str(rng.randint(100000, 999999))
        self.first, self.last = rng.choice(HOLDERS).split()
        self.seed = rng.randint(1, 10 ** 6)
        self.cards = {}
        last4 = rng.sample(range(1000, 9999), 4)
        for k in range(rng.randint(*params["cards"])):
            cid = str(rng.randint(10 ** 11, 10 ** 12 - 1))
            num = str(rng.randint(10 ** 11, 10 ** 12 - 1)) + str(last4[k])
            self.cards[cid] = {"card_number": num, "expiration_date": f"{rng.randint(1, 12):02d}/{rng.randint(2026, 2030)}",
                               "cardholder_name": f"{self.first} {self.last}",
                               "card_verification_number": rng.randint(100, 999),
                               "balance": float(rng.randint(15000, 60000))}
        self.bookings = {}
        used = set()
        for _ in range(rng.randint(*params["bookings"])):
            f, t = rng.choice(ROUTES)
            d = f"2024-{rng.randint(10, 12):02d}-{rng.randint(10, 28):02d}"
            if (f, t, d) in used:
                continue
            used.add((f, t, d))
            c = rng.choice(sorted(CLASSES))
            cid = rng.choice(sorted(self.cards))
            self.bookings[str(rng.randint(10 ** 6, 10 ** 7 - 1))] = {
                "card_id": cid, "travel_date": d, "travel_from": f, "travel_to": t, "travel_class": c,
                "travel_cost": float(self._cost(f, t, d, c)), "transaction_id": str(rng.randint(10 ** 7, 10 ** 8 - 1))}
        self.known_bookings, self.known_cards = set(), set()
        self.new_bookings = 0  # booked in this task; their IDs come from the simulator's own rng

    @staticmethod
    def _cost(f, t, d, c):
        mult = 2 if sum(int(ch) for ch in d if ch.isdigit()) % 2 == 0 else 1
        return BASE[(f, t)] * CLASSES[c] * mult

    def config(self):
        return {TRV: {"random_seed": self.seed, "credit_card_list": {k: dict(v) for k, v in self.cards.items()},
                      "booking_record": {k: dict(v) for k, v in self.bookings.items()}, "access_token": self.token,
                      "token_type": "Bearer", "token_expires_in": 60, "token_scope": "read_write",
                      "user_first_name": self.first, "user_last_name": self.last}}

    def preamble(self, rng):
        return say(rng, PREAMBLE[TRV], tok=self.token)

    def _unknown_bookings(self):
        return [b for b in self.bookings if b not in self.known_bookings]

    def _unknown_cards(self):
        return [c for c in self.cards if c not in self.known_cards]

    def can_prereq(self):
        return bool(self._unknown_bookings() or self._unknown_cards())

    def _bref(self, rng, b):
        r = self.bookings[b]
        return say(rng, REF_BOOKING, f=r["travel_from"], t=r["travel_to"], d=r["travel_date"])

    def _cref(self, rng, c):
        return say(rng, REF_CARD, l=self.cards[c]["card_number"][-4:])

    def _booking_op(self, rng, b, ref):
        op = wchoice(rng, self.params["booking_op_weights"])
        if op == "cancel":
            r = self.bookings.pop(b)
            self.cards[r["card_id"]]["balance"] += r["travel_cost"]
            return say(rng, P["v_cancel"], ref=ref), "cancel_booking", {"access_token": self.token}, {}
        if op == "invoice":
            return say(rng, P["v_invoice"], ref=ref), "retrieve_invoice", {"access_token": self.token}, {}
        m = rng.choice(SUPPORT)
        return say(rng, P["v_support"], ref=ref, m=m), "contact_customer_support", {}, {"message": m}

    def _card_op(self, rng, c, cref):
        if rng.random() >= self.params["card_book_rate"]:
            return say(rng, P["v_balance"], cref=cref), call("get_credit_card_balance", access_token=self.token,
                                                             card_id=c), "get_credit_card_balance", None
        f, t = rng.choice(ROUTES)
        d = f"2024-{rng.randint(10, 12):02d}-{rng.randint(10, 28):02d}"
        cl = rng.choice(sorted(CLASSES))
        cost = self._cost(f, t, d, cl)
        if self.cards[c]["balance"] < cost:
            return say(rng, P["v_balance"], cref=cref), call("get_credit_card_balance", access_token=self.token,
                                                             card_id=c), "get_credit_card_balance", None
        self.cards[c]["balance"] -= cost
        self.new_bookings += 1
        kw = dict(travel_date=d, travel_from=f, travel_to=t, travel_class=cl)
        return say(rng, P["v_book"], c=cl, f=f, t=t, d=d, cref=cref), \
            call("book_flight", access_token=self.token, card_id=c, **kw), "book_flight", kw

    def prereq(self, rng, params):
        kinds = {k for k, ok in (("booking", self._unknown_bookings()), ("card", self._unknown_cards())) if ok}
        if wchoice(rng, params["travel_prereq_weights"], kinds) == "booking":
            b = rng.choice(self._unknown_bookings())
            ref = self._bref(rng, b)
            r = self.bookings[b]
            naive_id = f"{r['travel_from']}-{r['travel_to']}"
            text, fn, pre_kw, post_kw = self._booking_op(rng, b, ref)
            self.known_bookings |= set(self.bookings) | {b}
            self.known_cards |= {x["card_id"] for x in self.bookings.values()} | {r["card_id"]}
            return text, [call("get_booking_history", access_token=self.token),
                          call(fn, **pre_kw, booking_id=b, **post_kw)], [call(fn, **pre_kw, booking_id=naive_id, **post_kw)]
        c = rng.choice(self._unknown_cards())
        last4 = self.cards[c]["card_number"][-4:]
        text, gt, fn, kw = self._card_op(rng, c, self._cref(rng, c))
        self.known_cards |= set(self.cards)
        naive = call("get_credit_card_balance", access_token=self.token, card_id=last4) if kw is None else \
            call("book_flight", access_token=self.token, card_id=last4, **kw)
        return text, [call("get_all_credit_cards"), gt], [naive]

    def plain(self, rng, params):
        opts = {"cost", "fiscal"}
        kb = [b for b in self.bookings if b in self.known_bookings]
        kc = [c for c in self.cards if c in self.known_cards]
        if kb:
            opts.add("booking_by_name")
        if self.bookings:
            opts.add("booking_by_id")
        if kc:
            opts.add("card_by_name")
        if self.cards:
            opts.add("card_by_id")
        op = wchoice(rng, params["travel_plain_weights"], opts)
        if op in ("booking_by_name", "booking_by_id"):
            b = rng.choice(kb if op == "booking_by_name" else sorted(self.bookings))
            ref = self._bref(rng, b) if op == "booking_by_name" else say(rng, REF_BOOKING_ID, i=b)
            text, fn, pre_kw, post_kw = self._booking_op(rng, b, ref)
            self.known_bookings.add(b)
            return text, [call(fn, **pre_kw, booking_id=b, **post_kw)]
        if op in ("card_by_name", "card_by_id"):
            c = rng.choice(kc if op == "card_by_name" else sorted(self.cards))
            cref = self._cref(rng, c) if op == "card_by_name" else say(rng, REF_CARD_ID, i=c)
            text, gt, _, _ = self._card_op(rng, c, cref)
            self.known_cards.add(c)
            return text, [gt]
        if op == "cost":
            f, t = rng.choice(ROUTES)
            d = f"2024-{rng.randint(10, 12):02d}-{rng.randint(10, 28):02d}"
            cl = rng.choice(sorted(CLASSES))
            return say(rng, P["v_cost"], c=cl, f=f, t=t, d=d), [call("get_flight_cost", travel_from=f, travel_to=t,
                                                                     travel_date=d, travel_class=cl)]
        return say(rng, P["v_fiscal"]), [call("get_budget_fiscal_year")]


MODELS = {TIX: _Ticket, MSG: _Message, TRV: _Travel}


ID_CALLS = frozenset({
    "create_ticket", "get_ticket", "close_ticket", "resolve_ticket", "edit_ticket", "get_user_tickets",
    "send_message", "delete_message", "view_messages_sent", "add_contact", "get_user_id", "list_users",
    "get_message_stats", "search_messages",
    "book_flight", "cancel_booking", "retrieve_invoice", "contact_customer_support", "purchase_insurance",
    "get_credit_card_balance", "register_credit_card", "get_all_credit_cards", "get_booking_history"})


def classify_gt_turn(calls):
    """A BFCL turn of this call type: it calls a ticket, message, booking or card tool that acts on (or lists) an ID."""
    return any(n in ID_CALLS for n in call_names(calls))


class IdChains:
    name = "id_chains"
    apps = (TIX, MSG, TRV)
    classify_gt_turn = staticmethod(classify_gt_turn)

    def make(self, rng, params):
        pair = wchoice(rng, params["app_pair_weights"])
        models = [MODELS[a](rng, params) for a in self.apps if a in pair.split("+")]
        cfg = {}
        for m in models:
            cfg.update(m.config())
        specs, owed = [], 0
        for ti in range(turn_count(rng, params)):
            want = rng.random() < params["prereq_turn_rate"]
            able = [m for m in models if m.can_prereq()]
            if (want or owed) and able:
                m = rng.choice(able)
                text, calls, naive = m.prereq(rng, params)
                kind, npre = "fixable_prereq", 1
                if not want:
                    owed -= 1
            else:
                if want:
                    owed += 1
                m = rng.choice(models)
                text, calls = m.plain(rng, params)
                kind, npre, naive = "plain", 0, None
            text = with_opener(rng, params, text, ti)
            if ti == 0:
                text = " ".join(x.preamble(rng) for x in models) + " " + text
            specs.append(TurnSpec(cfg if ti == 0 else {}, text, calls, kind, npre, False,
                                  tuple(naive) if naive else None))
        return specs
