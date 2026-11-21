"""Navigation family: file operations on GorillaFileSystem where the target may sit outside the current directory, so
`cd` must come first (BFCL's commonest prerequisite). gen/*: frozen at registration; exploratory until then.

The family builds a directory tree from the rng (at most two folder levels under the user's root, as BFCL's
scenario docs ask), then writes the turns. It keeps its own model of the tree and the current directory, so each
turn's ground truth runs from the state the previous turns left. Every number that shapes the distribution comes
from `params` (gen/mix.py PARAMS["navigation"]: BFCL-measured values and designer defaults, each tagged there).

Each turn is a prerequisite turn with probability `prereq_turn_rate`, provided a target exists; otherwise it is
plain.
- plain turn: acts on a file in the current directory or creates something there; no `cd`. Sometimes it names the
  current folder (`plain_names_folder_rate`); copy/move name the folder beside the file; "here" wording is allowed.
- fixable_prereq turn: the target is in another folder, reached by single-level `cd` calls (prereq_calls = their
  number). It either acts on an existing file there (skipping the cds makes that call error), or creates something
  there (skipping the cds puts it in the wrong place: no error, wrong state; `prereq_silent`). The text names the
  folder, and when the chain climbs with '..', every folder below the climb, so the path can be inferred. Or, only for an existing
  file under the current directory, it says the file is somewhere below (`unnamed_folder_rate`), and `find` from
  the current directory shows the path. With a named folder, the user may say outright to go there first
  (`explicit_nav_rate`). "Here" wording is used only where it is true (the target is under the current directory).

User text is in BFCL's register: a natural request that quotes file and folder names. Each intent has at least
three phrasings; the rng picks one, along with every slot fill.
"""
from ._common import turn_count, FS_FUNCS, call_names
from ..schema import TurnSpec

APP = "GorillaFileSystem"

USERS = ["alex", "jamie", "sam", "taylor", "morgan", "riley", "jordan", "casey", "drew", "avery", "quinn", "parker"]
FOLDERS = ["documents", "projects", "reports", "archive", "notes", "research", "drafts", "data", "backup",
           "presentations", "invoices", "photos", "logs", "shared", "personal", "work", "assets", "scripts",
           "meetings", "clients", "finance", "travel", "recipes", "school"]
STEMS = ["summary", "budget", "meeting_notes", "report", "todo", "inventory", "schedule", "proposal", "results",
         "feedback", "agenda", "readme", "changelog", "expenses", "contacts", "plan", "survey", "draft", "outline",
         "log", "minutes", "checklist", "itinerary", "notes"]
SUFFIXES = ["", "_2023", "_2024", "_q1", "_q3", "_final", "_v2", "_old", "_new"]
EXTS = [".txt", ".md", ".csv", ".log"]
SENTENCES = [
    "The quarterly numbers came in above target.", "Remember to back up the server every Friday.",
    "Client feedback was mostly positive this month.", "The new intern starts on Monday morning.",
    "Shipping costs increased by four percent.", "Review the contract before the next meeting.",
    "Inventory count finished with two missing items.", "The kickoff meeting is scheduled for noon.",
    "Budget approval is still pending from finance.", "All tests passed after the latest update.",
    "Travel expenses must be filed within thirty days.", "The design team requested more time.",
    "Error rates dropped after the patch was applied.", "Marketing wants a draft by Thursday.",
    "Coffee machine on the third floor needs repair.", "Server maintenance window starts at midnight.",
    "Sales in the northern region grew steadily.", "The survey closed with ninety responses.",
    "Please update the contact list before Friday.", "Warning: disk usage is above eighty percent.",
    "Project timeline was extended by two weeks.", "Lunch order goes out at eleven sharp.",
    "Training materials are ready for review.", "The backup completed without any errors.",
]
WRITE_TEXTS = [
    "Meeting moved to Thursday at ten.", "Final figures confirmed by the finance team.",
    "Action items: send invoices and book the venue.", "Status: complete, awaiting sign off.",
    "Total attendees: 42", "Next review scheduled for March.", "Remember to renew the domain name.",
    "Draft approved with minor edits.", "Deadline extended to the end of the month.",
    "Order 1187 shipped on time.", "Call the supplier about the delayed parts.", "Version 2 released to staging.",
]

# One entry per intent; slots: f (file), loc (where it is), p (pattern), unit, n, c (content), g (new name),
# s (folder beside the file), f2 (second file), new (a new name).
PHRASINGS = {
    "cat": ["Could you show me what's inside '{f}'{loc}?", "I'd like to read the contents of '{f}'{loc}.",
            "Please display '{f}'{loc} so I can look it over."],
    "grep": ["Search '{f}'{loc} for any lines containing '{p}'.",
             "Can you find every line in '{f}'{loc} that mentions '{p}'?",
             "I need the lines of '{f}'{loc} where the word '{p}' shows up."],
    "wc": ["How many {unit} are in '{f}'{loc}?", "Count the {unit} in '{f}'{loc} for me.",
           "Give me the number of {unit} that '{f}'{loc} contains."],
    "tail": ["Show me the last {n} lines of '{f}'{loc}.", "What are the final {n} lines in '{f}'{loc}?",
             "Print the closing {n} lines of '{f}'{loc}, please."],
    "sort": ["Sort the lines of '{f}'{loc} alphabetically.",
             "Could you put the contents of '{f}'{loc} in sorted order?",
             "I want to see '{f}'{loc} with its lines arranged alphabetically."],
    "echo": ["Write '{c}' into '{f}'{loc}.", "Replace what's in '{f}'{loc} with the text '{c}'.",
             "Please put '{c}' in '{f}'{loc}, overwriting what's there."],
    "rename": ["Rename '{f}'{loc} to '{g}'.", "Could you change the name of '{f}'{loc} to '{g}'?",
               "I'd like '{f}'{loc} to be called '{g}' from now on."],
    "copy": ["Copy '{f}'{loc} into the '{s}' folder beside it.",
             "Duplicate '{f}'{loc} into the '{s}' directory alongside it.",
             "Put a copy of '{f}'{loc} into '{s}', which sits in the same place."],
    "move": ["Move '{f}'{loc} into the '{s}' folder beside it.",
             "Could you shift '{f}'{loc} into the '{s}' directory next to it?",
             "Tuck '{f}'{loc} away inside '{s}', which sits in the same place."],
    "diff": ["Compare '{f}' and '{f2}'{loc} line by line.",
             "What are the differences between '{f}' and '{f2}'{loc}?",
             "Show me how '{f}' differs from '{f2}'{loc}."],
    "create": ["Create a new file called '{new}'{loc}.", "Please make an empty file named '{new}'{loc}.",
               "I need a fresh file '{new}'{loc}."],
    "create_write": ["Create '{new}'{loc} and write '{c}' into it.",
                     "Make a new file '{new}'{loc} containing the text '{c}'.",
                     "Start a file named '{new}'{loc} and put '{c}' in it."],
    "mkdir": ["Create a new folder called '{new}'{loc}.", "Make a directory named '{new}'{loc}.",
              "Set up a folder '{new}'{loc}."],
}
NEW_INTENTS = ("create", "create_write", "mkdir")
EXISTING = ("cat", "grep", "wc", "tail", "sort", "echo", "rename", "copy", "move", "diff")
# Where a thing is. {D} is a folder phrase from _folder_phrase.
LOC_NAMED = [" in {D}", " inside {D}", " that lives in {D}", " over in {D}"]
LOC_NEW = [" in {D}", " inside {D}", " over in {D}"]
LOC_FOUND = [" somewhere under the current directory", " in one of the folders below this one",
             " tucked away in a subfolder of where we are"]
LOC_HERE = [" in the current directory", " here"]
FOLDER_FORMS = ["the '{a}' folder", "my '{a}' directory", "'{a}'"]
PARENT_FORMS = [" inside '{b}'", " within '{b}'"]
HERE_BELOW = [" under the current directory", " below here"]
HERE_AT = [" where we are now", ", the current directory,"]
NAV = ["Go to {D}.", "Head over to {D} first.", "Please change into {D}.", "Switch to {D}."]
OPENERS = ["Next, ", "Now, ", "After that, ", "Also, "]
UNITS = {"l": "lines", "w": "words", "c": "characters"}


def _call(name, **kw):
    return f"{name}(" + ",".join(f"{k}={v!r}" for k, v in kw.items()) + ")"


def _wchoice(rng, weights, allowed):
    keys = [k for k in weights if k in allowed and weights[k] > 0]
    return rng.choices(keys, [weights[k] for k in keys])[0] if keys else None


class _Tree:
    """The family's own model of the file tree: a dir is a dict (name -> node), a file is its content string.
    Paths are tuples of folder names below the root."""

    def __init__(self, rng, params):
        self.rng, self.params = rng, params
        self.user = rng.choice(USERS)
        self.root = {}
        self.names = set()  # membership only (never iterated): every name used, so new names never collide
        self.cwd = ()
        free = list(FOLDERS)
        rng.shuffle(free)
        self.free_folders = free
        for _ in range(rng.randint(*params["root_files"])):
            self._new_file(self.root)
        for _ in range(rng.randint(*params["top_folders"])):
            top = self._new_dir(self.root)
            for _ in range(rng.randint(*params["files_per_folder"])):
                self._new_file(top)
            if rng.random() < params["subfolder_rate"]:
                sub = self._new_dir(top)
                for _ in range(rng.randint(*params["subfolder_files"])):
                    self._new_file(sub)

    def fresh_file_name(self):
        while True:
            n = self.rng.choice(STEMS) + self.rng.choice(SUFFIXES) + self.rng.choice(EXTS)
            if n not in self.names:
                self.names.add(n)
                return n

    def fresh_folder_name(self):
        while self.free_folders:
            n = self.free_folders.pop()
            if n not in self.names:
                self.names.add(n)
                return n
        n = f"folder_{len(self.names)}"
        self.names.add(n)
        return n

    def _new_file(self, d):
        n = self.fresh_file_name()
        d[n] = "\n".join(self.rng.sample(SENTENCES, self.rng.randint(*self.params["content_lines"])))
        return n

    def _new_dir(self, d):
        n = self.fresh_folder_name()
        d[n] = {}
        return d[n]

    def dir(self, path):
        d = self.root
        for p in path:
            d = d[p]
        return d

    def cwd_name(self):
        return self.cwd[-1] if self.cwd else self.user

    def folders(self, d=None, path=()):
        """Every folder path, depth first in insertion order (deterministic)."""
        d = self.root if d is None else d
        out = [path]
        for k, v in d.items():
            if isinstance(v, dict):
                out += self.folders(v, path + (k,))
        return out

    def name_count(self, name):
        return sum(name in self.dir(p) for p in self.folders())

    def config(self):
        def conv(d):
            return {k: ({"type": "directory", "contents": conv(v)} if isinstance(v, dict)
                        else {"type": "file", "content": v}) for k, v in d.items()}
        return {APP: {"root": {self.user: {"type": "directory", "contents": conv(self.root)}}}}


def _files(d):
    return [k for k, v in d.items() if isinstance(v, str)]


def _subdirs(d):
    return [k for k, v in d.items() if isinstance(v, dict)]


def _words(content):
    return sorted({w.strip(".,:") for w in content.split() if len(w.strip(".,:")) >= 4 and w.strip(".,:").isalpha()})


def _feasible(tree, d, f):
    """Intents that can act on existing file f in dir d. A second file for diff must occur once in the tree."""
    out = {"cat", "wc", "sort", "echo", "rename"}
    if _words(d[f]):
        out.add("grep")
    if len(d[f].splitlines()) >= 2:
        out.add("tail")
    if any(f not in d[s] for s in _subdirs(d)):
        out |= {"copy", "move"}
    if any(g != f and tree.name_count(g) == 1 for g in _files(d)):
        out.add("diff")
    return out


def _existing_op(tree, rng, d, f, intent, loc):
    """Text slots and ground-truth calls for an intent on existing file f in dir d; updates the tree."""
    slots = {"f": f, "loc": loc}
    if intent == "cat":
        calls = [_call("cat", file_name=f)]
    elif intent == "grep":
        p = rng.choice(_words(d[f]))
        slots["p"] = p
        calls = [_call("grep", file_name=f, pattern=p)]
    elif intent == "wc":
        mode = rng.choice(sorted(UNITS))
        slots["unit"] = UNITS[mode]
        calls = [_call("wc", file_name=f, mode=mode)]
    elif intent == "tail":
        n = rng.randint(2, len(d[f].splitlines()))
        slots["n"] = n
        calls = [_call("tail", file_name=f, lines=n)]
    elif intent == "sort":
        calls = [_call("sort", file_name=f)]
    elif intent == "echo":
        c = rng.choice(WRITE_TEXTS)
        slots["c"] = c
        d[f] = c
        calls = [_call("echo", content=c, file_name=f)]
    elif intent == "rename":
        g = tree.fresh_file_name()
        slots["g"] = g
        d[g] = d.pop(f)
        calls = [_call("mv", source=f, destination=g)]
    elif intent in ("copy", "move"):
        s = rng.choice([s for s in _subdirs(d) if f not in d[s]])
        slots["s"] = s
        d[s][f] = d[f]
        if intent == "move":
            del d[f]
        calls = [_call("cp" if intent == "copy" else "mv", source=f, destination=s)]
    elif intent == "diff":
        f2 = rng.choice([g for g in _files(d) if g != f and tree.name_count(g) == 1])
        slots["f2"] = f2
        calls = [_call("diff", file_name1=f, file_name2=f2)]
    else:
        raise ValueError(intent)
    return slots, calls


def _new_op(tree, rng, d, intent, loc):
    """Text slots and ground-truth calls for creating something in dir d; updates the tree."""
    if intent == "mkdir":
        new = tree.fresh_folder_name()
        d[new] = {}
        return {"new": new, "loc": loc}, [_call("mkdir", dir_name=new)]
    new = tree.fresh_file_name()
    if intent == "create":
        d[new] = ""
        return {"new": new, "loc": loc}, [_call("touch", file_name=new)]
    c = rng.choice(WRITE_TEXTS)
    d[new] = c
    return {"new": new, "loc": loc, "c": c}, [_call("touch", file_name=new), _call("echo", content=c, file_name=new)]


def _sentence(rng, intent, slots):
    return rng.choice(PHRASINGS[intent]).format(**slots)


def _with_opener(rng, params, text, ti):
    if ti == 0 or rng.random() >= params["opener_rate"]:
        return text
    if not (text.startswith("I ") or text.startswith("I'")):
        text = text[0].lower() + text[1:]
    return rng.choice(OPENERS) + text


def _folder_phrase(rng, names):
    """A noun phrase naming the innermost folder of `names` (outermost first) and each parent above it."""
    out = rng.choice(FOLDER_FORMS).format(a=names[-1])
    for b in reversed(names[:-1]):
        out += rng.choice(PARENT_FORMS).format(b=b)
    return out


def _cd_chain(src, dst):
    c = 0
    while c < min(len(src), len(dst)) and src[c] == dst[c]:
        c += 1
    return [".."] * (len(src) - c) + list(dst[c:])


def _plain_turn(tree, rng, params, ti):
    d = tree.dir(tree.cwd)
    files = _files(d)
    use_existing = bool(files) and _wchoice(rng, dict(zip(("existing", "new"), params["existing_vs_new"])),
                                            {"existing", "new"}) == "existing"
    if rng.random() < params["plain_names_folder_rate"]:
        D = _folder_phrase(rng, [tree.cwd_name()])
        if rng.random() < params["here_phrase_rate"]:
            D += rng.choice(HERE_AT)
        loc = rng.choice(LOC_NAMED if use_existing else LOC_NEW).format(D=D)
    elif rng.random() < params["here_phrase_rate"]:
        loc = rng.choice(LOC_HERE)
    else:
        loc = ""
    if use_existing:
        f = rng.choice(files)
        intent = _wchoice(rng, params["existing_intent_weights"], _feasible(tree, d, f))
        slots, calls = _existing_op(tree, rng, d, f, intent, loc)
    else:
        intent = _wchoice(rng, params["new_intent_weights"], set(NEW_INTENTS))
        slots, calls = _new_op(tree, rng, d, intent, loc)
    return _with_opener(rng, params, _sentence(rng, intent, slots), ti), calls


def _existing_targets(tree):
    here = tree.dir(tree.cwd)
    out = []
    for path in tree.folders():
        if path == tree.cwd or not path:  # files at the root are only used by turns run from the root
            continue
        for f in _files(tree.dir(path)):
            if f not in here and tree.name_count(f) == 1:
                out.append((path, f))
    return out


def _prereq_turn(tree, rng, params, ti):
    """A prerequisite turn, or None if no target exists. Returns (text, calls, number of cd calls, silent): silent is
    True when the turn creates something (skipping the cds creates it in the wrong folder, with no error)."""
    existing = _existing_targets(tree)
    new_dirs = [p for p in tree.folders() if p and p != tree.cwd]
    pick = _wchoice(rng, dict(zip(("existing", "new"), params["existing_vs_new"])), {"existing", "new"})
    if pick == "existing" and not existing:
        pick = "new"
    if pick == "new" and not new_dirs:
        return None
    if pick == "existing":
        path, f = rng.choice(existing)
    else:
        path, f = rng.choice(new_dirs), None
    chain = _cd_chain(tree.cwd, path)
    climbs = ".." in chain
    named = ([x for x in chain if x != ".."] or [path[-1]]) if climbs else [path[-1]]
    d = tree.dir(path)
    explicit = False
    if pick == "existing" and not climbs and rng.random() < params["unnamed_folder_rate"]:
        loc = rng.choice(LOC_FOUND)
    else:
        D = _folder_phrase(rng, named)
        if not climbs and rng.random() < params["here_phrase_rate"]:
            D += rng.choice(HERE_BELOW)
        explicit = rng.random() < params["explicit_nav_rate"]
        loc = "" if explicit else rng.choice(LOC_NAMED if pick == "existing" else LOC_NEW).format(D=D)
    if pick == "existing":
        intent = _wchoice(rng, params["existing_intent_weights"], _feasible(tree, d, f))
        slots, calls = _existing_op(tree, rng, d, f, intent, loc)
    else:
        intent = _wchoice(rng, params["new_intent_weights"], set(NEW_INTENTS))
        slots, calls = _new_op(tree, rng, d, intent, loc)
    text = _sentence(rng, intent, slots)
    if explicit:
        text = rng.choice(NAV).format(D=D) + " " + text
    tree.cwd = path
    return (_with_opener(rng, params, text, ti), [_call("cd", folder=x) for x in chain] + calls, len(chain),
            pick == "new")


def classify_gt_turn(calls):
    """A BFCL turn of this call type: it calls a file-system tool."""
    return any(n in FS_FUNCS for n in call_names(calls))


class Navigation:
    name = "navigation"
    apps = (APP,)
    classify_gt_turn = staticmethod(classify_gt_turn)

    def make(self, rng, params):
        tree = _Tree(rng, params)
        cfg = tree.config()
        specs = []
        for ti in range(turn_count(rng, params)):
            turn = _prereq_turn(tree, rng, params, ti) if rng.random() < params["prereq_turn_rate"] else None
            patch = cfg if ti == 0 else {}
            if turn is not None:
                text, calls, n_pre, silent = turn
                specs.append(TurnSpec(patch, text, calls, "fixable_prereq", n_pre, silent))
            else:
                text, calls = _plain_turn(tree, rng, params, ti)
                specs.append(TurnSpec(patch, text, calls, "plain", 0))
        return specs
