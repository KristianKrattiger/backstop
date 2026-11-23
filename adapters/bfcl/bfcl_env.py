"""Local BFCL multi-turn environment: tasks, tool schemas, structured execution (no eval), BFCL-equivalent state check.
Requires `python study3/setup_vendor.py` first."""
import ast, copy, importlib, inspect, json, os, random, sys
from typing import NamedTuple

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "vendor")
DATA = os.path.join(VENDOR, "bfcl", "data")
sys.path[:0] = [os.path.join(VENDOR, "bfcl"), os.path.join(VENDOR, "pylib")]

CLASS_MODULE = {
    "GorillaFileSystem": ("sim.gorilla_file_system", "gorilla_file_system"),
    "MathAPI": ("sim.math_api", "math_api"),
    "MessageAPI": ("sim.message_api", "message_api"),
    "TwitterAPI": ("sim.posting_api", "posting_api"),
    "TicketAPI": ("sim.ticket_api", "ticket_api"),
    "TradingBot": ("sim.trading_bot", "trading_bot"),
    "TravelAPI": ("sim.travel_booking", "travel_booking"),
    "VehicleControlAPI": ("sim.vehicle_control", "vehicle_control"),
}
STATELESS = {"MathAPI"}
PILOT_SEED, PILOT_N = 20262, 50


class CallResult(NamedTuple):
    text: str
    is_error: bool
    changed: bool


def _lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


def load_tasks():
    qs = [json.loads(l) for l in _lines(os.path.join(DATA, "questions.json"))]
    ans = {json.loads(l)["id"]: json.loads(l)["ground_truth"] for l in _lines(os.path.join(DATA, "answers.json"))}
    for q in qs:
        q["ground_truth"] = ans[q["id"]]
    return qs


def pilot_ids():
    ids = [t["id"] for t in load_tasks()]
    return [ids[i] for i in sorted(random.Random(PILOT_SEED).sample(range(len(ids)), PILOT_N))]


def confirmatory_ids():
    pilot = set(pilot_ids())
    return [t["id"] for t in load_tasks() if t["id"] not in pilot]


class Env:
    def __init__(self, task):
        self.instances, self.methods = {}, {}
        excluded = set(task.get("excluded_function") or [])
        for cname in task["involved_classes"]:
            mod, _ = CLASS_MODULE[cname]
            inst = getattr(importlib.import_module(mod), cname)()
            if cname not in STATELESS:
                inst._load_scenario(copy.deepcopy(task["initial_config"].get(cname, {})), long_context=False)
            self.instances[cname] = inst
            for name, m in inspect.getmembers(inst, predicate=inspect.ismethod):
                if not name.startswith("_") and name not in excluded:
                    self.methods[name] = m

    def snapshot(self):
        return {c: {k: copy.deepcopy(v) for k, v in vars(i).items() if not k.startswith("_")} for c, i in self.instances.items()}

    def call(self, name, args=None, posargs=()):
        if name not in self.methods:
            return CallResult(f"Error during execution: unknown function {name}", True, False)
        before = self.snapshot()
        try:
            r = self.methods[name](*posargs, **(args or {}))
        except Exception as e:
            return CallResult(f"Error during execution: {e}", True, self.snapshot() != before)
        changed = self.snapshot() != before
        err = isinstance(r, dict) and "error" in r
        if isinstance(r, str):
            return CallResult(r, err, changed)
        try:
            if isinstance(r, dict):
                try:
                    return CallResult(json.dumps(r), err, changed)
                except TypeError:
                    return CallResult(str(r), err, changed)
            return CallResult(str(r), err, changed)
        except ValueError:
            return CallResult("Error during execution: result too large to return", True, changed)

    def call_string(self, s):
        """execute a ground-truth call string like "mv(source='a', destination='b')" via ast, no eval"""
        name, pos, kw = parse_call_string(s)
        return self.call(name, kw, pos)


def parse_call_string(s):
    node = ast.parse(s.strip(), mode="eval").body
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
        raise ValueError(f"not a simple call: {s}")
    return node.func.id, [ast.literal_eval(a) for a in node.args], {k.arg: ast.literal_eval(k.value) for k in node.keywords}


def states_equal(model_env, gt_env):
    diffs = {}
    for c, gi in gt_env.instances.items():
        mi = model_env.instances[c]
        for k in vars(gi):
            if k.startswith("_"):
                continue
            if getattr(mi, k) != getattr(gi, k):
                diffs.setdefault(c, []).append(k)
    return not diffs, diffs


def responses_contained(gt_results, model_results):
    pool = list(model_results)
    missing = []
    for r in gt_results:
        try:
            pool.remove(r)
        except ValueError:
            missing.append(r)
    return not missing, missing


_TYPE = {"dict": "object", "float": "number", "tuple": "array", "int": "integer", "bool": "boolean", "list": "array", "str": "string"}


def _conv(schema):
    if isinstance(schema, dict):
        out = {}
        for k, v in schema.items():
            if k == "type" and isinstance(v, str):
                if v == "any":
                    continue
                out[k] = _TYPE.get(v, v)
            else:
                out[k] = _conv(v)
        return out
    if isinstance(schema, list):
        return [_conv(x) for x in schema]
    return schema


def tool_schemas(task):
    excluded = set(task.get("excluded_function") or [])
    tools, doc_text = [], []
    for cname in task["involved_classes"]:
        _, docfile = CLASS_MODULE[cname]
        for l in _lines(os.path.join(DATA, "func_doc", docfile + ".json")):
            d = json.loads(l)
            if d["name"] in excluded:
                continue
            doc_text.append(json.dumps(d))
            tools.append({"type": "function", "function": {"name": d["name"], "description": d["description"],
                                                           "parameters": _conv(d["parameters"])}})
    return tools, "\n".join(doc_text)
