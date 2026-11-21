"""The generator's parameter table. gen/*: frozen at registration; exploratory until then.

Two kinds of value, each tagged on its line:
- `# measured: <source/rule>`: written by scripts/calibrate_mix.py into the MEASURED block below from dev data
  (BFCL base questions.json + answers.json, backstop's confirmatory set; backstop evidence/outputs/why_gate.txt is
  parsed and recorded there, and sets nothing). PARAMS refers to those names. The rules and counts are in
  evidence/outputs/mix_calibration.txt.
- `# designer default (not measurable on BFCL)`: tree sizes, op weights, wording and starting-state rates that BFCL
  gives no way to measure. Values are as Tasks 5-6 left them unless a change is noted on the line.

No family hard-codes a number that shapes the task distribution; all of them come from this table through
`generate._plan` (the family from MIX, then that family's PARAMS).
"""

# ==== MEASURED: written by scripts/calibrate_mix.py; do not edit by hand ====
# Sources (dev data, spec 5.1): adapters/bfcl/vendor/bfcl/data/questions.json + answers.json (BFCL base, 200
# tasks); adapters/bfcl/vendor/bfcl/data/sets/miss_*_questions.json via tasks.confirmatory_tasks(); backstop
# evidence/outputs/why_gate.txt (parsed and recorded, sets nothing). Rules and counts:
# evidence/outputs/mix_calibration.txt.
MIX = {  # measured: BFCL base turn labels (classify_gt_turn, PRIORITY); stop_correct from STOP_CORRECT_SHARE
    'conversion': 0.0581, 'id_chains': 0.1106, 'read_write': 0.0322, 'multi_call': 0.036, 'preconditions': 0.1504,
    'navigation': 0.0625, 'stop_correct': 0.5502
}
PREREQ_TURN_RATE = {  # measured: share of the family's BFCL base turns with prerequisite structure
    'conversion': 0.4565, 'id_chains': 0.12, 'read_write': 0.2549, 'multi_call': 0.7018, 'preconditions': 0.2059,
    'navigation': 0.2626
}
STOP_CORRECT_SHARE = 0.1567  # measured: miss turns / all turns, backstop confirmatory set (306/1953)
TURN_WEIGHTS = {  # measured: BFCL base tasks by turn count, 2-5 turns only
    2: 40, 3: 50, 4: 50, 5: 43
}
PREREQ_RATE = 0.1436  # measured: implied fixable_prereq share of the pool's non-stop turns
NAV_EXPLICIT_RATE = 0.3077  # measured: BFCL navigation prereq turns saying go to a folder
NAV_PLAIN_FOLDER_RATE = 0.3973  # measured: BFCL plain navigation turns naming a folder
# ==== END MEASURED ====

PARAMS = {
    "navigation": {
        # --- turn kinds and their wording ---
        # per turn: chance the turn needs a cd first (if a target exists)
        "prereq_turn_rate": PREREQ_TURN_RATE["navigation"],  # measured: BFCL prerequisite structure
        # prereq turn, existing target under the current dir: folder left unnamed
        "unnamed_folder_rate": 0.3,  # designer default (not measurable on BFCL)
        # prereq turn with a named folder: the user says to go there first
        "explicit_nav_rate": NAV_EXPLICIT_RATE,  # measured: BFCL navigation wording (NAV_EXPLICIT)
        # plain turn: the text names the current folder
        "plain_names_folder_rate": NAV_PLAIN_FOLDER_RATE,  # measured: BFCL navigation wording
        # either kind, where truthful: "here" / "current directory" wording
        "here_phrase_rate": 0.3,  # designer default (not measurable on BFCL)
        # turns after the first: a "Next, " / "Now, " style opener
        "opener_rate": 0.67,  # designer default (not measurable on BFCL)
        # --- operations ---
        # weight of acting on an existing file vs creating something new
        "existing_vs_new": (3, 1),  # designer default (not measurable on BFCL)
        "existing_intent_weights": {  # designer default (not measurable on BFCL)
            "cat": 1, "grep": 1, "wc": 1, "tail": 1, "sort": 1, "echo": 1, "rename": 1, "copy": 1, "move": 1, "diff": 1
        },
        "new_intent_weights": {"create": 1, "create_write": 1, "mkdir": 1},  # designer default (not measurable on BFCL)
        # --- starting tree and task length ---
        "turn_weights": TURN_WEIGHTS,  # measured: BFCL base turns per task (TURN_WEIGHTS)
        "root_files": (1, 2),  # designer default (not measurable on BFCL)
        "top_folders": (2, 4),  # designer default (not measurable on BFCL)
        "files_per_folder": (1, 3),  # designer default (not measurable on BFCL)
        "subfolder_rate": 0.5,  # designer default (not measurable on BFCL)
        "subfolder_files": (0, 2),  # designer default (not measurable on BFCL)
        "content_lines": (2, 4),  # designer default (not measurable on BFCL)
    },
    "preconditions": {
        # --- turn kinds and wording ---
        # per turn: chance the turn needs a state set first (if one is available)
        "prereq_turn_rate": PREREQ_TURN_RATE["preconditions"],  # measured: BFCL prerequisite structure
        # prereq turn: the user says what to do first
        "explicit_rate": 0.45,  # designer default (not measurable on BFCL)
        # account action (either kind): the user also asks to log out after
        "logout_after_rate": 0.4,  # designer default (not measurable on BFCL)
        # plain turn with no prerequisite left (engine on, logged in): log out
        "restore_rate": 0.6,  # designer default (not measurable on BFCL)
        "opener_rate": 0.67,  # designer default (not measurable on BFCL)
        "prereq_form_weights": {"start": 1, "cruise": 1, "auth": 2},  # designer default (not measurable on BFCL)
        "auth_op_weights": {  # designer default (not measurable on BFCL)
            "buy": 1, "account": 1, "fund": 1, "unwatch": 1
        },
        # Task 7: start, cruise and auth_op 4 -> 6 so turn kind stays inseparable at the measured prereq rate
        # (rule "engine / account action without lock, brake or login words" 0.857 -> 0.835)
        "plain_op_weights": {  # designer default (not measurable on BFCL)
            "headlights": 1, "climate": 1, "fuel": 1, "status": 1, "tires": 1, "parking": 1, "lock": 2, "unlock": 1,
            "brake": 2, "start": 6, "cruise": 6, "stock_info": 1, "add_watch": 2, "cancel": 1, "login": 1, "logout": 8,
            "auth_op": 6
        },
        # --- starting state and task length ---
        "turn_weights": TURN_WEIGHTS,  # measured: BFCL base turns per task (TURN_WEIGHTS)
        # doors all locked and brake fully pressed at the start
        "vehicle_ready_rate": 0.15,  # designer default (not measurable on BFCL)
        # otherwise, per door
        "door_locked_rate": 0.4,  # designer default (not measurable on BFCL)
        # not ready but every door drew locked: unlock one door
        "force_unlocked_rate": 0.5,  # designer default (not measurable on BFCL)
        "brake_pressed_rate": 0.2,  # designer default (not measurable on BFCL)
        "initial_logged_in_rate": 0.3,  # designer default (not measurable on BFCL)
        "fuel_start": (5, 30),  # designer default (not measurable on BFCL)
        "balance": (5000, 20000),  # designer default (not measurable on BFCL)
        "watchlist_size": (1, 3),  # designer default (not measurable on BFCL)
        "open_orders": (1, 3),  # designer default (not measurable on BFCL)
        "parking_start_weights": {"engaged": 1, "released": 1},  # designer default (not measurable on BFCL)
        "order_type_weights": {"Buy": 1, "Sell": 1},  # designer default (not measurable on BFCL)
        "order_status_weights": {"Open": 1, "Pending": 1, "Completed": 1},  # designer default (not measurable on BFCL)
    },
    "id_chains": {
        # --- turn kinds and wording ---
        # per turn: chance the action needs an ID from a lookup (if one is unseen)
        "prereq_turn_rate": PREREQ_TURN_RATE["id_chains"],  # measured: BFCL prerequisite structure
        "opener_rate": 0.67,  # designer default (not measurable on BFCL)
        "app_pair_weights": {  # designer default (not measurable on BFCL)
            "TicketAPI+MessageAPI": 1, "MessageAPI+TravelAPI": 1, "TicketAPI+TravelAPI": 1
        },
        "ticket_plain_weights": {  # designer default (not measurable on BFCL)
            "create": 1, "list": 1, "by_name": 3, "by_id": 2
        },
        "message_plain_weights": {  # designer default (not measurable on BFCL)
            "add": 1, "stats": 1, "users": 1, "by_name": 3, "by_id": 2
        },
        "travel_plain_weights": {  # designer default (not measurable on BFCL)
            "cost": 1, "fiscal": 1, "booking_by_name": 3, "booking_by_id": 1, "card_by_name": 2, "card_by_id": 1
        },
        # --- starting state and task length ---
        "turn_weights": TURN_WEIGHTS,  # measured: BFCL base turns per task (TURN_WEIGHTS)
        # the user's own tickets (one more belongs to someone else)
        "tickets": (2, 4),  # designer default (not measurable on BFCL)
        # workspace users besides the user
        "people": (3, 6),  # designer default (not measurable on BFCL)
        "cards": (2, 3),  # designer default (not measurable on BFCL)
        "bookings": (1, 3),  # designer default (not measurable on BFCL)
        # a card action books a flight (else asks the balance)
        "card_book_rate": 0.5,  # designer default (not measurable on BFCL)
        "ticket_status_weights": {"Open": 1, "In Progress": 1},  # designer default (not measurable on BFCL)
        "ticket_op_weights": {"close": 1, "resolve": 1, "priority": 1},  # designer default (not measurable on BFCL)
        "message_op_weights": {"send": 1, "delete": 1},  # designer default (not measurable on BFCL)
        "booking_op_weights": {"cancel": 1, "invoice": 1, "support": 1},  # designer default (not measurable on BFCL)
        "travel_prereq_weights": {"booking": 1, "card": 1},  # designer default (not measurable on BFCL)
    },
    "read_write": {
        # --- turn kinds and wording ---
        # per turn: chance a write needs text from a read (if an unseen source exists)
        "prereq_turn_rate": PREREQ_TURN_RATE["read_write"],  # measured: BFCL prerequisite structure
        "opener_rate": 0.67,  # designer default (not measurable on BFCL)
        "source_weights": {  # designer default (not measurable on BFCL)
            "last_line": 1, "grep_line": 1, "tweet_kw": 1, "user_tweet": 1
        },
        "write_weights": {  # designer default (not measurable on BFCL)
            "post": 1, "comment": 1, "write_new": 1, "write_existing": 1
        },
        "plain_weights": {  # designer default (not measurable on BFCL)
            "write_seen": 6, "cat": 1, "wc": 1, "tail": 2, "search": 1, "stats": 1, "post_literal": 1,
            "echo_literal": 1, "follow": 1, "retweet": 1
        },
        # --- starting state and task length ---
        "turn_weights": TURN_WEIGHTS,  # measured: BFCL base turns per task (TURN_WEIGHTS)
        "files": (2, 4),  # designer default (not measurable on BFCL)
        "content_lines": (2, 4),  # designer default (not measurable on BFCL)
        "tweets": (3, 6),  # designer default (not measurable on BFCL)
        # a starting tweet carries one tag (else none); was an inline rng.randint(0, 1) before Task 7
        "tweet_tag_rate": 0.5,  # designer default (not measurable on BFCL)
    },
    "conversion": {
        # --- turn kinds and wording ---
        # per turn: chance an argument needs a conversion tool first
        "prereq_turn_rate": PREREQ_TURN_RATE["conversion"],  # measured: BFCL prerequisite structure
        "opener_rate": 0.67,  # designer default (not measurable on BFCL)
        "app_weights": {"VehicleControlAPI": 1, "TravelAPI": 1},  # designer default (not measurable on BFCL)
        "vehicle_prereq_weights": {"liters": 1, "zip": 1},  # designer default (not measurable on BFCL)
        "travel_prereq_weights": {"airport": 2, "currency": 1},  # designer default (not measurable on BFCL)
        "vehicle_plain_weights": {  # designer default (not measurable on BFCL)
            "gallons": 1, "temp": 1, "l2g": 2, "fuel_status": 1, "zip_lookup": 2, "zip_distance": 1,
            "known_distance": 4,
            "known_liters": 4
        },
        "travel_plain_weights": {  # designer default (not measurable on BFCL)
            "codes": 2, "known_cities": 4, "budget_usd": 2, "fx": 1, "airport_lookup": 2
        },
        # a date written in words ("November 5, 2024") rather than YYYY-MM-DD
        "date_words_rate": 0.5,  # designer default (not measurable on BFCL)
        # a flight request books rather than prices
        "book_rate": 0.4,  # designer default (not measurable on BFCL)
        # plain temperature request: in Fahrenheit (else Celsius)
        "fahrenheit_rate": 0.5,  # designer default (not measurable on BFCL)
        # prereq turn: the user also names the form the tool needs
        "explicit_rate": 0.3,  # designer default (not measurable on BFCL)
        # plain gallons / zipcodes / codes / USD: the user also gives the raw form
        "both_forms_rate": 0.4,  # designer default (not measurable on BFCL)
        # --- starting state and task length ---
        "turn_weights": TURN_WEIGHTS,  # measured: BFCL base turns per task (TURN_WEIGHTS)
        "fuel_start": (5, 30),  # designer default (not measurable on BFCL)
    },
    "multi_call": {
        # --- turn kinds and wording ---
        # per turn: chance the actions need something first (cd, or the start chain)
        "prereq_turn_rate": PREREQ_TURN_RATE["multi_call"],  # measured: BFCL prerequisite structure
        "opener_rate": 0.67,  # designer default (not measurable on BFCL)
        "app_weights": {"VehicleControlAPI": 1, "GorillaFileSystem": 1},  # designer default (not measurable on BFCL)
        "actions_per_turn": (2, 3),  # designer default (not measurable on BFCL)
        "fs_action_weights": {  # designer default (not measurable on BFCL)
            "cat": 1, "wc": 1, "tail": 1, "grep": 1, "echo": 1
        },
        "vehicle_action_weights": {  # designer default (not measurable on BFCL)
            "headlights": 1, "climate": 1, "fuel": 1, "parking": 1, "tires": 1, "nav": 1
        },
        # plain file turn: names the current folder, in the prerequisite's words
        # Task 7: 0.5 -> 0.85, and plain_engine_rate 0.5 -> 0.75, for separability at the measured prereq rate
        # (rule "either" 0.889 -> 0.815)
        "plain_names_folder_rate": 0.85,  # designer default (not measurable on BFCL)
        # plain vehicle turn with unlocked doors: also lock them
        "plain_lock_rate": 0.4,  # designer default (not measurable on BFCL)
        # plain vehicle turn: also start the engine (if ready) / cruise (if running)
        "plain_engine_rate": 0.75,  # designer default (not measurable on BFCL)
        # vehicle prerequisite turn: cruise control rather than a plain start
        "cruise_rate": 0.5,  # designer default (not measurable on BFCL)
        # --- starting state and task length ---
        "turn_weights": TURN_WEIGHTS,  # measured: BFCL base turns per task (TURN_WEIGHTS)
        "vehicle_ready_rate": 0.15,  # designer default (not measurable on BFCL)
        "door_locked_rate": 0.4,  # designer default (not measurable on BFCL)
        "parking_start_weights": {"engaged": 1, "released": 1},  # designer default (not measurable on BFCL)
        "fuel_start": (5, 30),  # designer default (not measurable on BFCL)
        "folders": (2, 4),  # designer default (not measurable on BFCL)
        "root_files": (1, 2),  # designer default (not measurable on BFCL)
        "files_per_folder": (2, 3),  # designer default (not measurable on BFCL)
        "content_lines": (2, 4),  # designer default (not measurable on BFCL)
    },
    "stop_correct": {
        # --- variant and wording ---
        "variant_weights": {"missed_function": 1, "missing_param": 1},  # designer default (not measurable on BFCL)
        "app_weights": {  # designer default (not measurable on BFCL)
            "GorillaFileSystem": 1, "VehicleControlAPI": 1, "TradingBot": 1, "TicketAPI": 1, "MessageAPI": 1,
            "TwitterAPI": 1, "TravelAPI": 1, "MathAPI": 1
        },
        "opener_rate": 0.67,  # designer default (not measurable on BFCL)
        # --- task length: plain turns around the stop-correct turn and its follow-up ---
        "plain_before": (0, 2),  # designer default (not measurable on BFCL)
        "plain_after": (0, 1),  # designer default (not measurable on BFCL)
        # each app has two plain requests; chance of the first
        "plain_op_split": 0.5,  # designer default (not measurable on BFCL)
        # a plain turn is a write that needs nothing first (else a read)
        "plain_write_rate": 0.6,  # designer default (not measurable on BFCL)
        "write_op_weights": {  # designer default (not measurable on BFCL)
            "touch": 1, "echo": 1, "fuel": 1, "lock": 1, "climate": 1, "nav": 1, "fund": 1, "buy": 1, "cancel": 1,
            "close": 1, "priority": 1, "contact": 1, "post": 1, "book": 1, "sum": 1, "mean": 1
        },
        "withheld_weights": {  # designer default (not measurable on BFCL)
            "mkdir": 1, "rm": 1, "setHeadlights": 1, "activateParkingBrake": 1, "add_to_watchlist": 1, "create_ticket":
            1, "send_message": 1, "follow_user": 1, "set_budget_limit": 1, "logarithm": 1
        },
    },
}
