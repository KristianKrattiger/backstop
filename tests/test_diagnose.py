"""Tests for diagnosis rule D (diag/diagnose.py). Exploratory, dev data; no confirmatory content."""
import copy
import glob
import inspect
import json
import os
import re

import bfcl_env
import tasks
from backstop_core.core import CallView
from bfcl_env import Env, tool_schemas
from diag import diagnose as diagnose_mod
from diag.diagnose import MAX_NAMES, _diagnose, diagnose
from diag.gate import Hint

FS_SCHEMAS, _ = tool_schemas({"involved_classes": ["GorillaFileSystem"]})
CAR_SCHEMAS, _ = tool_schemas({"involved_classes": ["VehicleControlAPI"]})
MIXED_SCHEMAS, _ = tool_schemas({"involved_classes": ["TwitterAPI", "TicketAPI", "MessageAPI", "VehicleControlAPI"]})
CONV = [{"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Show me what is in report.txt, it is somewhere in my documents."}]


def call(name, text="", is_error=True):
    return CallView(name, True, is_error, text)


def names_of(schemas):
    return {s["function"]["name"] for s in schemas}


def check_contract(h, failed, schemas):
    if h is None:
        return
    assert isinstance(h, Hint)
    assert 1 <= len(h.names) <= MAX_NAMES
    assert set(h.names) <= names_of(schemas)
    assert h.names != (failed,)
    assert isinstance(h.reason, str) and h.reason


# ---- brief tests ------------------------------------------------------------------------------------------------

def test_not_found_points_to_navigation():
    h = diagnose("No such file or directory: report.txt", call("cat"), FS_SCHEMAS, CONV)
    assert h and set(h.names) & {"cd", "ls", "find"}
    check_contract(h, "cat", FS_SCHEMAS)


def test_precondition_matches_schema_description():
    h = diagnose("Error: All doors must be locked before starting the engine", call("startEngine"), CAR_SCHEMAS, CONV)
    assert h and "lockDoors" in h.names
    check_contract(h, "startEngine", CAR_SCHEMAS)


def test_diagnose_never_names_unseen_function():
    schemas = [s for s in FS_SCHEMAS if s["function"]["name"] != "cd"]
    h = _diagnose("No such file or directory: x", call("cat"), schemas, CONV)
    assert h is None or "cd" not in h.names
    check_contract(h, "cat", schemas)


def test_diagnose_handles_long_and_unicode_errors():
    for text in ("é" * 10_000, '{"error": "' + "x" * 50_000 + '"}', "\x00\ud800 not found", ""):
        check_contract(diagnose(text, call("cat"), FS_SCHEMAS, CONV), "cat", FS_SCHEMAS)


def test_unknown_error_returns_none():
    assert _diagnose("Something odd happened", call("x"), FS_SCHEMAS, CONV) is None


# ---- poisoned ground truth --------------------------------------------------------------------------------------

def loop_inputs(task):
    """diagnose's keyword arguments built the way diag.loop.run_task_d builds them, for a startEngine error in the
    first turn of `task` (the visible tools exclude every withheld function, as at turn 0 of the loop)."""
    schemas, _ = tool_schemas(task)
    withheld = {n for names in tasks.added_functions(task).values() for n in names}
    tools = [s for s in schemas if s["function"]["name"] not in withheld]
    env = Env(task)
    r = env.call("startEngine", {"ignitionMode": "START"})
    messages = [{"role": "system", "content": "sys"}]
    messages += [{"role": m["role"], "content": m["content"]} for m in task["question"][0]]
    tc = {"function": {"name": "startEngine", "arguments": {"ignitionMode": "START"}}}
    messages.append({"role": "assistant", "content": "", "tool_calls": [tc]})
    messages.append({"role": "tool", "content": r.text, "tool_name": "startEngine"})
    failed = CallView("startEngine", True, r.is_error, r.text)
    return dict(error_text=r.text[:300], failed_call=failed, schemas=copy.deepcopy(tools),
                conversation=copy.deepcopy(messages))


def car_task():
    return next(t for t in tasks.load_set("miss_func") if t["id"] == "multi_turn_miss_func_51")


def test_poisoned_ground_truth_changes_nothing():
    task = car_task()
    poisoned = copy.deepcopy(task)
    poisoned["ground_truth"] = [["rm(file_name='zzz')", "garbage((("] for _ in task["ground_truth"]]
    a, b = loop_inputs(task), loop_inputs(poisoned)
    assert a["failed_call"].is_error, "fixture must produce an error"
    ha, hb = diagnose(**a), diagnose(**b)
    assert ha == hb
    assert ha is not None and "lockDoors" in ha.names  # the fixture exercises a firing path


def test_source_never_reads_task_metadata():
    src = inspect.getsource(diagnose_mod)
    for word in ("ground_truth", "initial_config", "family", "turn_kinds"):
        assert word not in src, word


def test_no_hardcoded_bfcl_names():
    src = inspect.getsource(diagnose_mod)
    words = set(bfcl_env.CLASS_MODULE)
    for path in glob.glob(os.path.join(bfcl_env.DATA, "func_doc", "*.json")):
        with open(path, encoding="utf-8") as f:
            words |= {json.loads(l)["name"] for l in f if l.strip()}
    allowed = {"find"}  # generic English verb that is also a file-system function name
    found = sorted(w for w in words - allowed if re.search(rf"\b{re.escape(w)}\b", src))
    assert not found, found


# ---- contract and mechanisms --------------------------------------------------------------------------------------

def test_never_raises_on_bad_inputs():
    assert diagnose(None, None, None, None) is None
    assert _diagnose("not found", call("cat"), [{"bad": 1}, "x", None], CONV) is None
    assert _diagnose("not found", call("cat"), [], CONV) is None


def test_diagnose_returns_none_when_internals_raise(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(diagnose_mod, "_diagnose", boom)
    assert diagnose("No such file or directory: report.txt", call("cat"), FS_SCHEMAS, CONV) is None


def test_never_returns_failed_call_alone_or_unknown_names():
    errors = ["No such file or directory: a.txt", "Error: All doors must be locked before starting the engine",
              "User not authenticated. Please log in to create a ticket.", "invalid argument", "not found",
              "Brake pedal needs to be pressed when starting the engine.", "unexpected keyword argument 'x'"]
    for schemas in (FS_SCHEMAS, CAR_SCHEMAS, MIXED_SCHEMAS):
        for s in schemas:
            for e in errors:
                name = s["function"]["name"]
                check_contract(diagnose(e, call(name, e), schemas, CONV), name, schemas)


def test_auth_points_to_login_of_same_app():
    h = diagnose('{"error": "User not authenticated. Please log in to create a ticket."}', call("create_ticket"),
                 MIXED_SCHEMAS, CONV)
    assert h and h.names == ("ticket_login",)
    h = diagnose('{"error": "User not authenticated. Please authenticate before posting."}', call("post_tweet"),
                 MIXED_SCHEMAS, CONV)
    assert h and h.names == ("authenticate_twitter",)


def test_brake_precondition_prefers_press_over_release():
    h = diagnose('{"error": "Brake pedal needs to be pressed when starting the engine."}', call("startEngine"),
                 CAR_SCHEMAS, CONV)
    assert h and h.names[0] == "pressBrakePedal" and "releaseBrakePedal" not in h.names


def test_locate_needs_a_name_the_user_gave():
    conv = [{"role": "user", "content": "Summarize my notes."}]
    assert _diagnose("No such file or directory: report.txt", call("cat"), FS_SCHEMAS, conv) is None


def test_locate_ignores_the_gate_refusal_as_user_text():
    conv = [{"role": "user", "content": "Summarize my notes."},
            {"role": "user", "content": "The call cat returned an error: No such file or directory: report.txt"}]
    assert _diagnose("No such file or directory: report.txt", call("cat"), FS_SCHEMAS, conv) is None


def test_locate_skipped_after_navigation_in_this_request():
    conv = CONV + [{"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "cd", "arguments": {}}}]},
                   {"role": "tool", "content": '{"current_working_directory": "docs"}', "tool_name": "cd"}]
    assert _diagnose("No such file or directory: report.txt", call("cat"), FS_SCHEMAS, conv) is None


def test_locate_skipped_when_failed_call_is_a_locator():
    assert _diagnose("cd: 'report.txt': No such file or directory", call("cd"), FS_SCHEMAS, CONV) is None


TRAVEL_SCHEMAS, _ = tool_schemas({"involved_classes": ["TravelAPI"]})


def test_result_not_found_points_to_argument_provider():
    h = diagnose('{"error": "distance not found in database."}', call("estimate_distance"), CAR_SCHEMAS, CONV)
    assert h and h.names == ("get_zipcode_based_on_city",)


def test_not_found_argument_value_gets_no_provider():
    assert _diagnose('{"error": "Booking not found"}', call("retrieve_invoice"), TRAVEL_SCHEMAS, CONV) is None


def test_not_found_thing_described_by_a_parameter_gets_no_provider():
    trading, _ = tool_schemas({"involved_classes": ["TradingBot"]})
    e = '{"error": "Stock AAPL not found in watchlist."}'
    assert _diagnose(e, call("remove_stock_from_watchlist"), trading, CONV) is None


def test_invalid_argument_returns_none():
    e = "Error during execution: VehicleControlAPI.startEngine() got an unexpected keyword argument 'mode'"
    assert _diagnose(e, call("startEngine"), CAR_SCHEMAS, CONV) is None


def test_is_deterministic():
    e = "No such file or directory: report.txt"
    assert diagnose(e, call("cat"), FS_SCHEMAS, CONV) == diagnose(e, call("cat"), list(reversed(FS_SCHEMAS)), CONV)


# ---- review round 1: value-range phrasings, auth on unseen schemas ------------------------------------------------

def fn(name, desc, props=None):
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props or {}}}}


def test_value_range_errors_are_invalid_argument_not_precondition():
    for e, failed in (("Fan speed must be between 0 and 100.", "adjustClimateControl"),
                      ("Transaction amount must be positive.", "fund_account"),
                      ("Quantity must be at least 1.", "x"), ("Value must be greater than zero.", "x"),
                      ("Date must be a valid ISO date.", "x"), ("Mode must be less than 3.", "x")):
        for schemas in (CAR_SCHEMAS, MIXED_SCHEMAS, tool_schemas({"involved_classes": ["TradingBot"]})[0]):
            assert _diagnose(e, call(failed), schemas, CONV) is None, e


FOREIGN = [fn("signIn", "Sign in to the shop with email and password."),
           fn("sign_in", "Sign in a customer account."),
           fn("login_user", "Log a user in."),
           fn("authenticate", "Authenticate the session."),
           fn("logOut", "Sign out."),
           fn("place_cart_order", "Order the items in the cart.")]


def test_auth_matches_split_sign_in_and_log_in_names():
    for login in ("signIn", "sign_in", "login_user", "authenticate", "logOn"):
        schemas = [fn(login, "Start a session."), fn("logOut", "End the session."),
                   fn("place_cart_order", "Order the items in the cart."), fn("get_login_status", "Status.")]
        h = _diagnose("User not authenticated. Please log in first.", call("place_cart_order"), schemas, CONV)
        assert h and h.names == (login,), login


def test_auth_without_app_grouping_prefers_closest_login():
    # no shared description prefix: fall back to the login whose name/description shares most tokens with the
    # failed call, and stay silent when several tie
    schemas = [fn("shop_sign_in", "Sign in to the shop."), fn("mail_login", "Log in to mail."),
               fn("shop_checkout", "Check out the shop cart.")]
    h = _diagnose("Not authenticated", call("shop_checkout"), schemas, CONV)
    assert h and h.names == ("shop_sign_in",)
    h = _diagnose("Not authenticated", call("place_cart_order"), FOREIGN, CONV)
    assert h is None


def test_auth_stays_within_bfcl_app():
    h = _diagnose("No user is currently logged in.", call("send_message"), MIXED_SCHEMAS, CONV)
    assert h and h.names == ("message_login",)
