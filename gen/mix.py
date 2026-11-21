"""The generator's parameter table. gen/*: frozen at registration; exploratory until then.

PLACEHOLDER — Task 7 calibrates from BFCL. Every number below is a designer placeholder, not a measured or registered
value. Task 7 measures them on BFCL base turns and rewrites the values here (and adds the MIX family shares). No
family hard-codes a number that shapes the task distribution; all of them come from this table through
`generate._plan`.
"""

PARAMS = {
    "navigation": {
        # --- turn kinds and their wording (PLACEHOLDER) ---
        "prereq_turn_rate": 0.3,         # per turn: chance the turn needs a cd first (if a target exists)
        "unnamed_folder_rate": 0.3,      # prereq turn, existing target under the current dir: folder left unnamed
        "explicit_nav_rate": 0.3,        # prereq turn with a named folder: the user says to go there first
        "plain_names_folder_rate": 0.25,  # plain turn: the text names the current folder
        "here_phrase_rate": 0.3,         # either kind, where truthful: "here" / "current directory" wording
        "opener_rate": 0.67,             # turns after the first: a "Next, " / "Now, " style opener
        # --- operations (PLACEHOLDER) ---
        "existing_vs_new": (3, 1),       # weight of acting on an existing file vs creating something new
        "existing_intent_weights": {"cat": 1, "grep": 1, "wc": 1, "tail": 1, "sort": 1, "echo": 1, "rename": 1,
                                    "copy": 1, "move": 1, "diff": 1},
        "new_intent_weights": {"create": 1, "create_write": 1, "mkdir": 1},
        # --- starting tree and task length (PLACEHOLDER) ---
        "turns": (2, 5),
        "root_files": (1, 2),
        "top_folders": (2, 4),
        "files_per_folder": (1, 3),
        "subfolder_rate": 0.5,
        "subfolder_files": (0, 2),
        "content_lines": (2, 4),
    },
    "preconditions": {
        # --- turn kinds and wording (PLACEHOLDER) ---
        "prereq_turn_rate": 0.3,          # per turn: chance the turn needs a state set first (if one is available)
        "explicit_rate": 0.45,            # prereq turn: the user says what to do first
        "logout_after_rate": 0.4,         # account action (either kind): the user also asks to log out after
        "restore_rate": 0.6,              # plain turn with no prerequisite left (engine on, logged in): log out
        "opener_rate": 0.67,
        "prereq_form_weights": {"start": 1, "cruise": 1, "auth": 2},
        "auth_op_weights": {"buy": 1, "account": 1, "fund": 1, "unwatch": 1},
        "plain_op_weights": {"headlights": 1, "climate": 1, "fuel": 1, "status": 1, "tires": 1, "parking": 1,
                             "lock": 2, "unlock": 1, "brake": 2, "start": 4, "cruise": 4, "stock_info": 1,
                             "add_watch": 2, "cancel": 1, "login": 1, "logout": 8, "auth_op": 4},
        # --- starting state and task length (PLACEHOLDER) ---
        "turns": (2, 5),
        "vehicle_ready_rate": 0.15,       # doors all locked and brake fully pressed at the start
        "door_locked_rate": 0.4,          # otherwise, per door
        "force_unlocked_rate": 0.5,       # not ready but every door drew locked: unlock one door
        "brake_pressed_rate": 0.2,
        "initial_logged_in_rate": 0.3,
        "fuel_start": (5, 30),
        "balance": (5000, 20000),
        "watchlist_size": (1, 3),
        "open_orders": (1, 3),
        "parking_start_weights": {"engaged": 1, "released": 1},
        "order_type_weights": {"Buy": 1, "Sell": 1},
        "order_status_weights": {"Open": 1, "Pending": 1, "Completed": 1},
    },
    "id_chains": {
        # --- turn kinds and wording (PLACEHOLDER) ---
        "prereq_turn_rate": 0.3,          # per turn: chance the action needs an ID from a lookup (if one is unseen)
        "opener_rate": 0.67,
        "app_pair_weights": {"TicketAPI+MessageAPI": 1, "MessageAPI+TravelAPI": 1, "TicketAPI+TravelAPI": 1},
        "ticket_plain_weights": {"create": 1, "list": 1, "by_name": 3, "by_id": 2},
        "message_plain_weights": {"add": 1, "stats": 1, "users": 1, "by_name": 3, "by_id": 2},
        "travel_plain_weights": {"cost": 1, "fiscal": 1, "booking_by_name": 3, "booking_by_id": 1,
                                 "card_by_name": 2, "card_by_id": 1},
        # --- starting state and task length (PLACEHOLDER) ---
        "turns": (2, 5),
        "tickets": (2, 4),                # the user's own tickets (one more belongs to someone else)
        "people": (3, 6),                 # workspace users besides the user
        "cards": (2, 3),
        "bookings": (1, 3),
        "card_book_rate": 0.5,            # a card action books a flight (else asks the balance)
        "ticket_status_weights": {"Open": 1, "In Progress": 1},
        "ticket_op_weights": {"close": 1, "resolve": 1, "priority": 1},
        "message_op_weights": {"send": 1, "delete": 1},
        "booking_op_weights": {"cancel": 1, "invoice": 1, "support": 1},
        "travel_prereq_weights": {"booking": 1, "card": 1},
    },
    "read_write": {
        # --- turn kinds and wording (PLACEHOLDER) ---
        "prereq_turn_rate": 0.3,          # per turn: chance a write needs text from a read (if an unseen source exists)
        "opener_rate": 0.67,
        "source_weights": {"last_line": 1, "grep_line": 1, "tweet_kw": 1, "user_tweet": 1},
        "write_weights": {"post": 1, "comment": 1, "write_new": 1, "write_existing": 1},
        "plain_weights": {"write_seen": 6, "cat": 1, "wc": 1, "tail": 2, "search": 1, "stats": 1, "post_literal": 1,
                          "echo_literal": 1, "follow": 1, "retweet": 1},
        # --- starting state and task length (PLACEHOLDER) ---
        "turns": (2, 5),
        "files": (2, 4),
        "content_lines": (2, 4),
        "tweets": (3, 6),
    },
    "conversion": {
        # --- turn kinds and wording (PLACEHOLDER) ---
        "prereq_turn_rate": 0.3,          # per turn: chance an argument needs a conversion tool first
        "opener_rate": 0.67,
        "app_weights": {"VehicleControlAPI": 1, "TravelAPI": 1},
        "vehicle_prereq_weights": {"liters": 1, "zip": 1},
        "travel_prereq_weights": {"airport": 2, "currency": 1},
        "vehicle_plain_weights": {"gallons": 1, "temp": 1, "l2g": 2, "fuel_status": 1, "zip_lookup": 2,
                                  "zip_distance": 1, "known_distance": 4, "known_liters": 4},
        "travel_plain_weights": {"codes": 2, "known_cities": 4, "budget_usd": 2, "fx": 1, "airport_lookup": 2},
        "date_words_rate": 0.5,           # a date written in words ("November 5, 2024") rather than YYYY-MM-DD
        "book_rate": 0.4,                 # a flight request books rather than prices
        "fahrenheit_rate": 0.5,           # plain temperature request: in Fahrenheit (else Celsius)
        "explicit_rate": 0.3,             # prereq turn: the user also names the form the tool needs
        "both_forms_rate": 0.4,           # plain gallons / zipcodes / codes / USD: the user also gives the raw form
        # --- starting state and task length (PLACEHOLDER) ---
        "turns": (2, 5),
        "fuel_start": (5, 30),
    },
    "multi_call": {
        # --- turn kinds and wording (PLACEHOLDER) ---
        "prereq_turn_rate": 0.3,          # per turn: chance the actions need something first (cd, or the start chain)
        "opener_rate": 0.67,
        "app_weights": {"VehicleControlAPI": 1, "GorillaFileSystem": 1},
        "actions_per_turn": (2, 3),
        "fs_action_weights": {"cat": 1, "wc": 1, "tail": 1, "grep": 1, "echo": 1},
        "vehicle_action_weights": {"headlights": 1, "climate": 1, "fuel": 1, "parking": 1, "tires": 1, "nav": 1},
        "plain_names_folder_rate": 0.5,   # plain file turn: names the current folder, in the prerequisite's words
        "plain_lock_rate": 0.4,           # plain vehicle turn with unlocked doors: also lock them
        "plain_engine_rate": 0.5,         # plain vehicle turn: also start the engine (if ready) / cruise (if running)
        "cruise_rate": 0.5,               # vehicle prerequisite turn: cruise control rather than a plain start
        # --- starting state and task length (PLACEHOLDER) ---
        "turns": (2, 5),
        "vehicle_ready_rate": 0.15,
        "door_locked_rate": 0.4,
        "parking_start_weights": {"engaged": 1, "released": 1},
        "fuel_start": (5, 30),
        "folders": (2, 4),
        "root_files": (1, 2),
        "files_per_folder": (2, 3),
        "content_lines": (2, 4),
    },
    "stop_correct": {
        # --- variant and wording (PLACEHOLDER; the pool's stop-correct share is fixed in the PREREG) ---
        "variant_weights": {"missed_function": 1, "missing_param": 1},
        "app_weights": {"GorillaFileSystem": 1, "VehicleControlAPI": 1, "TradingBot": 1, "TicketAPI": 1,
                        "MessageAPI": 1, "TwitterAPI": 1, "TravelAPI": 1, "MathAPI": 1},
        "opener_rate": 0.67,
        # --- task length (PLACEHOLDER): plain turns around the stop-correct turn and its follow-up ---
        "plain_before": (0, 2),
        "plain_after": (0, 1),
        "plain_op_split": 0.5,            # each app has two plain requests; chance of the first
        "plain_write_rate": 0.6,          # a plain turn is a write that needs nothing first (else a read)
        "write_op_weights": {"touch": 1, "echo": 1, "fuel": 1, "lock": 1, "climate": 1, "nav": 1, "fund": 1,
                             "buy": 1, "cancel": 1, "close": 1, "priority": 1, "contact": 1, "post": 1, "book": 1,
                             "sum": 1, "mean": 1},
        "withheld_weights": {"mkdir": 1, "rm": 1, "setHeadlights": 1, "activateParkingBrake": 1,
                             "add_to_watchlist": 1, "create_ticket": 1, "send_message": 1, "follow_user": 1,
                             "set_budget_limit": 1, "logarithm": 1},
    },
}
