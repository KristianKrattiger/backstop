"""Helpers shared by the families. gen/*: frozen at registration; exploratory until then."""

OPENERS = ["Next, ", "Now, ", "After that, ", "Also, "]


def call(name, *pos, **kw):
    """A ground-truth call string in BFCL's form, e.g. call("cd", folder="docs") -> "cd(folder='docs')"."""
    parts = [repr(p) for p in pos] + [f"{k}={v!r}" for k, v in kw.items()]
    return f"{name}(" + ",".join(parts) + ")"


def wchoice(rng, weights, allowed=None):
    """A key of `weights` drawn by weight, restricted to `allowed` (None: all); None if nothing is left."""
    keys = [k for k in weights if (allowed is None or k in allowed) and weights[k] > 0]
    return rng.choices(keys, [weights[k] for k in keys])[0] if keys else None


def turn_count(rng, params):
    """How many turns the task has, drawn from params["turn_weights"] ({turns: weight})."""
    return int(wchoice(rng, params["turn_weights"]))


def with_opener(rng, params, text, ti):
    """Turns after the first get a "Next, " style opener with probability params["opener_rate"]."""
    if ti == 0 or rng.random() >= params["opener_rate"]:
        return text
    if not (text.startswith("I ") or text.startswith("I'")):
        text = text[0].lower() + text[1:]
    return rng.choice(OPENERS) + text


def say(rng, phrasings, **slots):
    return rng.choice(phrasings).format(**slots)


# --- labelling BFCL ground-truth turns by family (scripts/calibrate_mix.py) ---------------------------------
# Each family's `classify_gt_turn(calls) -> bool` says whether a BFCL turn's ground-truth calls are of that
# family's call type, whether or not the turn has a prerequisite. A turn can match several families; the
# calibration script resolves that with a fixed priority order. The function names below are the vendored BFCL
# simulators' public methods.
FS_FUNCS = frozenset({"cat", "cd", "cp", "diff", "du", "echo", "find", "grep", "ls", "mkdir", "mv", "pwd", "rm",
                      "rmdir", "sort", "tail", "touch", "wc"})
VEHICLE_FUNCS = frozenset({
    "activateParkingBrake", "adjustClimateControl", "check_tire_pressure", "displayCarStatus", "display_log",
    "estimate_distance", "estimate_drive_feasibility_by_mileage", "fillFuelTank", "find_nearest_tire_shop",
    "gallon_to_liter", "get_current_speed", "get_outside_temperature_from_google",
    "get_outside_temperature_from_weather_com", "get_zipcode_based_on_city", "liter_to_gallon", "lockDoors",
    "pressBrakePedal", "releaseBrakePedal", "setCruiseControl", "setHeadlights", "set_navigation", "startEngine"})
TRADING_FUNCS = frozenset({
    "add_to_watchlist", "cancel_order", "filter_stocks_by_price", "fund_account", "get_account_info",
    "get_available_stocks", "get_current_time", "get_order_details", "get_order_history", "get_stock_info",
    "get_symbol_by_name", "get_transaction_history", "get_watchlist", "notify_price_change", "place_order",
    "remove_stock_from_watchlist", "trading_get_login_status", "trading_login", "trading_logout", "withdraw_funds"})
LOGIN_FUNCS = frozenset({"authenticate_twitter", "message_login", "ticket_login", "logout", "authenticate_travel",
                         "trading_login", "trading_logout"})


def call_names(calls):
    """Function names of BFCL call strings, e.g. ["cd(folder='a')"] -> ["cd"]."""
    return [s.split("(", 1)[0].strip() for s in calls]
