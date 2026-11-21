"""Multi-call family: several independent actions requested in one turn, on VehicleControlAPI and GorillaFileSystem.
gen/*: frozen at registration; exploratory until then.

Both apps take part in every task; each turn picks one and asks for `actions_per_turn` actions at once. The family
keeps its own model of the car and the folder tree, so each turn's ground truth runs from the state the previous
turns left. Every number that shapes the distribution comes from `params` (gen/mix.py PARAMS["multi_call"]:
BFCL-measured values and designer defaults, each tagged there).

Each turn is a prerequisite turn with probability `prereq_turn_rate` (owed to a later turn when none is available, as
in preconditions); otherwise plain.
- fixable_prereq, file system: the actions are on files in a named folder other than the current one (one level
  below the home folder). Ground truth: the cd chain ('..' first when not at home), then the actions. The first action
  reads or writes an existing file whose name occurs only in that folder, so skipping the cds makes it error
  ("... No such file or directory"); the folder is named in the text.
- fixable_prereq, vehicle: one of the actions is starting the engine or cruise control while the car is not ready
  (as in preconditions); the start chain comes first and the simulator's errors name what is missing.
- The ground truth follows the order of the user's clauses (a start chain sits right before its own clause).
- plain: several actions on files in the current folder (naming it, in the same words, with probability
  `plain_names_folder_rate`), or vehicle actions that need nothing
  first (including starting the engine once the doors are locked and the brake is pressed).
prereq_silent is always False here.
"""
from ._common import FS_FUNCS, VEHICLE_FUNCS, call, call_names, say, turn_count, wchoice, with_opener
from ..schema import TurnSpec

VEH, FS = "VehicleControlAPI", "GorillaFileSystem"
DOORS = ["driver", "passenger", "rear_left", "rear_right"]
USERS = ["alex", "jamie", "sam", "taylor", "morgan", "riley", "jordan", "casey"]
FOLDERS = ["documents", "projects", "reports", "archive", "notes", "research", "drafts", "data", "backup",
           "invoices", "photos", "logs", "shared", "work"]
STEMS = ["summary", "budget", "report", "todo", "inventory", "schedule", "proposal", "results", "feedback",
         "agenda", "readme", "changelog", "expenses", "contacts", "plan", "survey", "outline", "minutes"]
SUFFIXES = ["", "_2024", "_q1", "_q3", "_final", "_v2", "_old"]
EXTS = [".txt", ".md", ".csv", ".log"]
SENTENCES = [
    "The quarterly numbers came in above target.", "Remember to back up the server every Friday.",
    "Client feedback was mostly positive this month.", "The new intern starts on Monday morning.",
    "Shipping costs increased by four percent.", "Review the contract before the next meeting.",
    "Inventory count finished with two missing items.", "The kickoff meeting is scheduled for noon.",
    "Budget approval is still pending from finance.", "All tests passed after the latest update.",
    "Error rates dropped after the patch was applied.", "Marketing wants a draft by Thursday.",
    "Server maintenance window starts at midnight.", "Sales in the northern region grew steadily.",
]
WRITE_TEXTS = ["Meeting moved to Thursday at ten.", "Final figures confirmed by finance.", "Status: complete.",
               "Next review scheduled for March.", "Draft approved with minor edits.", "Call the supplier today."]
DESTS = ["123 Main Street, Rivermist, CA", "45 Oak Avenue, Stonebrook, OR", "9 Harbor Road, Silverpine, WA",
         "300 Elm Street, Oakendale, NV", "77 Lake Drive, Maplecrest, ID"]

FS_PHRASE = {
    "cat": ["show me '{f}'", "display the contents of '{f}'", "print '{f}'"],
    "wc": ["count the lines in '{f}'", "tell me how many lines '{f}' has", "give me the line count of '{f}'"],
    "tail": ["show the last {n} lines of '{f}'", "print the final {n} lines of '{f}'", "read me the last {n} lines of '{f}'"],
    "grep": ["find the lines in '{f}' that mention '{p}'", "search '{f}' for '{p}'", "grep '{f}' for '{p}'"],
    "echo": ["write '{c}' into '{f}'", "overwrite '{f}' with '{c}'", "replace what's in '{f}' with '{c}'"],
    "touch": ["create an empty file '{g}'", "make a new file called '{g}'", "add a blank file '{g}'"],
}
VEH_PHRASE = {
    "headlights": ["set the headlights to {m}", "switch the headlights to {m}", "put the headlights in {m} mode"],
    "climate": ["set the temperature to {t} degrees Celsius", "make it {t} degrees Celsius inside",
                "adjust the climate control to {t} degrees Celsius"],
    "fuel": ["add {g} gallons of fuel", "put {g} gallons of gas in", "fill up another {g} gallons"],
    "parking": ["{m} the parking brake", "{m} the parking brake, please", "make sure to {m} the parking brake"],
    "tires": ["check the tire pressure", "give me a tire pressure reading", "see how the tires are doing"],
    "nav": ["route me to {d}", "set the GPS for {d}", "start directions to {d}"],
    "lock": ["lock all the doors", "lock every door", "make sure all four doors are locked"],
    "start": ["start the engine", "get the engine running", "fire up the engine"],
    "cruise": ["turn on cruise control at {s} mph with {k} meters to the car ahead",
               "set cruise control to {s} mph keeping {k} meters of distance",
               "cruise at {s} mph and stay {k} meters behind the next car"],
}
WHERE_NAMED = ["In the '{a}' folder, ", "Over in '{a}', ", "Inside my '{a}' directory, "]
JOIN_LAST = [" and ", ", and then ", ", and also "]
HEADLIGHT_MODES = ("on", "off", "auto")  # the schema's enum


def _join(rng, clauses):
    if len(clauses) == 1:
        return clauses[0]
    return ", ".join(clauses[:-1]) + rng.choice(JOIN_LAST) + clauses[-1]


def _sentence(rng, lead, clauses):
    body = _join(rng, clauses)
    text = lead + body if lead else body[0].upper() + body[1:]
    return text + "."


class _Files:
    def __init__(self, rng, params):
        self.user = rng.choice(USERS)
        self.names = set()  # membership only
        folders = rng.sample(FOLDERS, rng.randint(*params["folders"]))
        self.tree = {"": {}}
        for _ in range(rng.randint(*params["root_files"])):
            self.tree[""][self._fresh(rng)] = self._content(rng, params)
        for f in folders:
            self.tree[f] = {}
            for _ in range(rng.randint(*params["files_per_folder"])):
                self.tree[f][self._fresh(rng)] = self._content(rng, params)
        self.cwd = ""

    def _fresh(self, rng):
        while True:
            n = rng.choice(STEMS) + rng.choice(SUFFIXES) + rng.choice(EXTS)
            if n not in self.names:
                self.names.add(n)
                return n

    @staticmethod
    def _content(rng, params):
        return rng.sample(SENTENCES, rng.randint(*params["content_lines"]))

    def config(self):
        def conv(files):
            return {n: {"type": "file", "content": "\n".join(ls)} for n, ls in files.items()}
        root = conv(self.tree[""])
        for f, files in self.tree.items():
            if f:
                root[f] = {"type": "directory", "contents": conv(files)}
        return {FS: {"root": {self.user: {"type": "directory", "contents": root}}}}

    def actions(self, rng, params, folder, k):
        """k independent actions on files in `folder` (existing-file actions first): (clauses, calls)."""
        files = sorted(self.tree[folder])
        k = min(k, len(files) + 1)
        picked = rng.sample(files, min(len(files), k))
        clauses, calls = [], []
        for f in picked:
            lines = self.tree[folder][f]
            opts = {"cat", "wc", "echo"}
            if len(lines) >= 2:
                opts.add("tail")
            words = sorted({w.strip(".,:") for ln in lines for w in ln.split() if len(w.strip(".,:")) >= 5
                            and w.strip(".,:").isalpha()})
            if words:
                opts.add("grep")
            op = wchoice(rng, params["fs_action_weights"], opts)
            if op == "cat":
                c = call("cat", file_name=f)
                slots = {"f": f}
            elif op == "wc":
                c, slots = call("wc", file_name=f, mode="l"), {"f": f}
            elif op == "tail":
                n = rng.randint(2, len(lines))
                c, slots = call("tail", file_name=f, lines=n), {"f": f, "n": n}
            elif op == "grep":
                p = rng.choice(words)
                c, slots = call("grep", file_name=f, pattern=p), {"f": f, "p": p}
            else:
                t = rng.choice(WRITE_TEXTS)
                self.tree[folder][f] = [t]
                c, slots = call("echo", content=t, file_name=f), {"f": f, "c": t}
            clauses.append(say(rng, FS_PHRASE[op], **slots))
            calls.append(c)
        if len(calls) < k or len(calls) < 2:
            g = self._fresh(rng)
            self.tree[folder][g] = []
            clauses.append(say(rng, FS_PHRASE["touch"], g=g))
            calls.append(call("touch", file_name=g))
        return clauses, calls

    def prereq(self, rng, params, k):
        target = rng.choice([f for f in sorted(self.tree) if f and f != self.cwd and self.tree[f]])
        chain = ([".."] if self.cwd else []) + [target]
        self.cwd = target
        clauses, calls = self.actions(rng, params, target, k)
        lead = say(rng, WHERE_NAMED, a=target)
        return _sentence(rng, lead, clauses), [call("cd", folder=x) for x in chain] + calls, len(chain)

    def plain(self, rng, params, k):
        here = self.cwd or self.user
        lead = say(rng, WHERE_NAMED, a=here) if rng.random() < params["plain_names_folder_rate"] else ""
        clauses, calls = self.actions(rng, params, self.cwd, k)
        return _sentence(rng, lead, clauses), calls


class _Car:
    def __init__(self, rng, params):
        ready = rng.random() < params["vehicle_ready_rate"]
        self.doors = {d: ("locked" if ready or rng.random() < params["door_locked_rate"] else "unlocked") for d in DOORS}
        self.brake_full = ready
        self.engine = False
        self.fuel = float(rng.randint(*params["fuel_start"]))
        self.parking = wchoice(rng, params["parking_start_weights"])

    def config(self):
        return {VEH: {"doorStatus": dict(self.doors), "brakePedalStatus": "pressed" if self.brake_full else "released",
                      "brakePedalForce": 1000.0 if self.brake_full else 0.0, "engineState": "stopped",
                      "fuelLevel": self.fuel, "parkingBrakeStatus": self.parking}}

    def unlocked(self):
        return [d for d in DOORS if self.doors[d] == "unlocked"]

    def ready(self):
        return not self.unlocked() and self.brake_full

    def chain(self):
        out = []
        if self.unlocked():
            out.append(call("lockDoors", unlock=False, door=self.unlocked()))
            self.doors = {d: "locked" for d in DOORS}
        if not self.brake_full:
            out.append(call("pressBrakePedal", pedalPosition=1.0))
            self.brake_full = True
        self.engine = True
        return out + [call("startEngine", ignitionMode="START")]

    def simple(self, rng, params, k, exclude=()):
        opts = {"headlights", "climate", "parking", "tires", "nav"} - set(exclude)
        if self.fuel + 5 <= 50:
            opts.add("fuel")
        clauses, calls = [], []
        for _ in range(k):
            op = wchoice(rng, params["vehicle_action_weights"], opts)
            if op is None:
                break
            opts.discard(op)
            if op == "headlights":
                m = rng.choice(HEADLIGHT_MODES)
                clauses.append(say(rng, VEH_PHRASE[op], m=m))
                calls.append(call("setHeadlights", mode=m))
            elif op == "climate":
                t = rng.randint(17, 27)
                clauses.append(say(rng, VEH_PHRASE[op], t=t))
                calls.append(call("adjustClimateControl", temperature=t, unit="celsius"))
            elif op == "fuel":
                g = rng.randint(5, int(min(15, 50 - self.fuel)))
                self.fuel += g
                clauses.append(say(rng, VEH_PHRASE[op], g=g))
                calls.append(call("fillFuelTank", fuelAmount=g))
            elif op == "parking":
                m = "release" if self.parking == "engaged" else "engage"
                self.parking = "released" if m == "release" else "engaged"
                clauses.append(say(rng, VEH_PHRASE[op], m=m))
                calls.append(call("activateParkingBrake", mode=m))
            elif op == "tires":
                clauses.append(say(rng, VEH_PHRASE[op]))
                calls.append(call("check_tire_pressure"))
            else:
                d = rng.choice(DESTS)
                clauses.append(say(rng, VEH_PHRASE[op], d=d))
                calls.append(call("set_navigation", destination=d))
        return clauses, calls

    def can_prereq(self):
        return not self.engine

    def prereq(self, rng, params, k):
        """Engine start or cruise while not ready / engine off, plus k-1 other actions."""
        wants_cruise = rng.random() < params["cruise_rate"] or self.ready()
        chain = self.chain()
        if wants_cruise:
            s, kk = rng.choice(range(30, 85, 5)), rng.randint(2, 10) * 10
            eng_clause = say(rng, VEH_PHRASE["cruise"], s=s, k=kk)
            eng_calls = chain + [call("setCruiseControl", speed=s, activate=True, distanceToNextVehicle=kk)]
            npre = len(chain)
        else:
            eng_clause, eng_calls, npre = say(rng, VEH_PHRASE["start"]), chain, len(chain) - 1
        clauses, calls = self.simple(rng, params, max(1, k - 1))
        # The engine clause comes first, so the ground truth (start chain, its action, then the rest) follows the
        # user's clause order: startEngine's response includes the fuel level, so the order is checked.
        return _sentence(rng, "", [eng_clause] + clauses), eng_calls + calls, npre

    def plain(self, rng, params, k):
        clauses, calls = [], []
        if not self.engine and self.unlocked() and rng.random() < params["plain_lock_rate"]:
            clauses.append(say(rng, VEH_PHRASE["lock"]))
            calls.append(call("lockDoors", unlock=False, door=self.unlocked()))
            self.doors = {d: "locked" for d in DOORS}
        if not self.engine and self.ready() and rng.random() < params["plain_engine_rate"]:
            clauses.append(say(rng, VEH_PHRASE["start"]))
            calls += self.chain()
        elif self.engine and rng.random() < params["plain_engine_rate"]:
            s, kk = rng.choice(range(30, 85, 5)), rng.randint(2, 10) * 10
            clauses.append(say(rng, VEH_PHRASE["cruise"], s=s, k=kk))
            calls.append(call("setCruiseControl", speed=s, activate=True, distanceToNextVehicle=kk))
        more_c, more = self.simple(rng, params, max(1, k - len(clauses)))
        clauses += more_c
        calls += more
        return _sentence(rng, "", clauses), calls


HELPER_CALLS = frozenset({"cd", "ls", "pwd", "find", "pressBrakePedal", "lockDoors"})


def classify_gt_turn(calls):
    """A BFCL turn of this call type: two or more vehicle or file-system actions, not counting the navigation,
    listing and engine-start helper calls."""
    return len([n for n in call_names(calls) if (n in FS_FUNCS or n in VEHICLE_FUNCS) and n not in HELPER_CALLS]) >= 2


class MultiCall:
    name = "multi_call"
    apps = (VEH, FS)
    classify_gt_turn = staticmethod(classify_gt_turn)

    def make(self, rng, params):
        car, files = _Car(rng, params), _Files(rng, params)
        cfg = {**car.config(), **files.config()}
        specs, owed = [], 0
        for ti in range(turn_count(rng, params)):
            k = rng.randint(*params["actions_per_turn"])
            app = wchoice(rng, params["app_weights"])
            want = rng.random() < params["prereq_turn_rate"]
            if want or owed:
                if app == VEH and not car.can_prereq():
                    app = FS
                text, calls, npre = (car if app == VEH else files).prereq(rng, params, k)
                kind = "fixable_prereq"
                if not want:
                    owed -= 1
            else:
                text, calls = (car if app == VEH else files).plain(rng, params, k)
                kind, npre = "plain", 0
            specs.append(TurnSpec(cfg if ti == 0 else {}, with_opener(rng, params, text, ti), calls, kind, npre))
        return specs
