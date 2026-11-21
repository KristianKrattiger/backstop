"""Navigation family: file operations on GorillaFileSystem where the target may sit outside the current directory, so
`cd` must come first (BFCL's commonest prerequisite). gen/*: frozen at registration; exploratory until then.

The family builds a directory tree from the rng (at most two folder levels under the user's root, as BFCL's
scenario docs ask), then writes 2-5 turns. It tracks its own model of the tree and the current directory so each
turn's ground truth runs from the state the previous turns left.

- plain turn: the file it touches is in the current directory, or it creates something there; no `cd`.
- fixable_prereq turn: the target file is in another folder, reached by a chain of single-level `cd` calls (BFCL's
  cd takes one level at a time). The folder is named in the user text, as BFCL usually does; or, when the target lies
  under the current directory, the text says only that it is somewhere below, and `find` from the current
  directory shows its path. A chain that climbs with '..' always names the folder, and climbs at most once (with
  two climbs, skipping the first `cd` would leave the second one succeeding). Only operations on an existing item
  are used, so skipping the first `cd` makes the next call error.

User text is in BFCL's register: a natural request that quotes file and folder names. Each intent has at least
three phrasings; the rng picks one, along with every slot fill.
"""
from ..schema import TurnSpec

APP = "GorillaFileSystem"
MIN_TURNS, MAX_TURNS = 2, 5
# Placeholders until Task 7 fixes the mix from the measured BFCL rates (exploratory, not registered values):
EXTRA_PREREQ_P = 0.25  # chance that a turn other than the forced one is also a prerequisite turn
UNNAMED_P = 0.3        # chance that a target under the current directory goes unnamed (find reveals it)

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
LOC_NAMED = [" in the '{d}' folder", " inside my '{d}' directory", " that lives in '{d}'", " over in '{d}'"]
LOC_FOUND = [" somewhere under the current directory", " in one of the folders below this one",
             " tucked away in a subfolder of where we are"]
LOC_HERE = ["", "", " in the current directory", " here"]
OPENERS = ["", "", "Next, ", "Now, ", "After that, ", "Also, "]
UNITS = {"l": "lines", "w": "words", "c": "characters"}
EXISTING = ("cat", "grep", "wc", "tail", "sort", "echo", "rename", "copy", "move", "diff")


def _call(name, **kw):
    return f"{name}(" + ",".join(f"{k}={v!r}" for k, v in kw.items()) + ")"


class _Tree:
    """The family's own model of the file tree: a dir is a dict (name -> node), a file is its content string.
    Paths are tuples of folder names below the root."""

    def __init__(self, rng):
        self.rng = rng
        self.user = rng.choice(USERS)
        self.root = {}
        self.names = set()  # every name ever used (files and folders), so new names never collide
        self.cwd = ()
        free = list(FOLDERS)
        rng.shuffle(free)
        self.free_folders = free
        for _ in range(rng.randint(1, 2)):
            self._new_file(self.root)
        for _ in range(rng.randint(2, 4)):
            top = self._new_dir(self.root)
            for _ in range(rng.randint(1, 3)):
                self._new_file(top)
            if rng.random() < 0.5:
                sub = self._new_dir(top)
                for _ in range(rng.randint(0, 2)):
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

    def _content(self):
        return "\n".join(self.rng.sample(SENTENCES, self.rng.randint(2, 4)))

    def _new_file(self, d):
        n = self.fresh_file_name()
        d[n] = self._content()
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
    lines = d[f].splitlines()
    out = ["cat", "wc", "sort", "echo", "rename"]
    if _words(d[f]):
        out.append("grep")
    if len(lines) >= 2:
        out.append("tail")
    if any(f not in d[s] for s in _subdirs(d)):
        out += ["copy", "move"]
    others = [g for g in _files(d) if g != f and tree.name_count(g) == 1]
    if others:
        out.append("diff")
    return [i for i in EXISTING if i in out]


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


def _text(rng, intent, slots, ti):
    t = rng.choice(PHRASINGS[intent]).format(**slots)
    opener = rng.choice(OPENERS) if ti > 0 else ""
    if opener and not (t.startswith("I ") or t.startswith("I'")):
        t = t[0].lower() + t[1:]
    return opener + t


def _cd_chain(src, dst):
    c = 0
    while c < min(len(src), len(dst)) and src[c] == dst[c]:
        c += 1
    return [".."] * (len(src) - c) + list(dst[c:])


def _plain_turn(tree, rng, ti):
    d = tree.dir(tree.cwd)
    files = _files(d)
    intents = ["create", "create_write", "mkdir"]
    if files:
        intents = ["existing"] * 3 + intents  # mostly act on a file that is already there
    pick = rng.choice(intents)
    loc = rng.choice(LOC_HERE)
    if pick == "existing":
        f = rng.choice(files)
        intent = rng.choice(_feasible(tree, d, f))
        slots, calls = _existing_op(tree, rng, d, f, intent, loc)
        return _text(rng, intent, slots, ti), calls
    if pick == "mkdir":
        new = tree.fresh_folder_name()
        d[new] = {}
        return _text(rng, "mkdir", {"new": new, "loc": loc}, ti), [_call("mkdir", dir_name=new)]
    new = tree.fresh_file_name()
    if pick == "create":
        d[new] = ""
        return _text(rng, "create", {"new": new, "loc": loc}, ti), [_call("touch", file_name=new)]
    c = rng.choice(WRITE_TEXTS)
    d[new] = c
    return (_text(rng, "create_write", {"new": new, "loc": loc, "c": c}, ti),
            [_call("touch", file_name=new), _call("echo", content=c, file_name=new)])


def _prereq_candidates(tree):
    here = tree.dir(tree.cwd)
    out = []
    for path in tree.folders():
        if path == tree.cwd or not path:  # files at the root are only used by turns run from the root
            continue
        if _cd_chain(tree.cwd, path).count("..") > 1:  # with two climbs, skipping the first cd would not error
            continue
        d = tree.dir(path)
        for f in _files(d):
            if f not in here and tree.name_count(f) == 1:
                out.append((path, f))
    return out


def _prereq_turn(tree, rng, ti):
    cands = _prereq_candidates(tree)
    if not cands:
        return None
    path, f = rng.choice(cands)
    chain = _cd_chain(tree.cwd, path)
    d = tree.dir(path)
    under = path[:len(tree.cwd)] == tree.cwd
    if under and rng.random() < UNNAMED_P:
        loc = rng.choice(LOC_FOUND)
    else:
        loc = rng.choice(LOC_NAMED).format(d=path[-1])
    intent = rng.choice(_feasible(tree, d, f))
    slots, calls = _existing_op(tree, rng, d, f, intent, loc)
    tree.cwd = path
    return _text(rng, intent, slots, ti), [_call("cd", folder=x) for x in chain] + calls


class Navigation:
    name = "navigation"
    apps = (APP,)

    def make(self, rng, want_prereq):
        tree = _Tree(rng)
        cfg = tree.config()
        n = rng.randint(MIN_TURNS, MAX_TURNS)
        forced = rng.randrange(n) if want_prereq else None
        specs, owed = [], False
        for ti in range(n):
            want = want_prereq and (ti == forced or owed or rng.random() < EXTRA_PREREQ_P)
            turn = _prereq_turn(tree, rng, ti) if want else None
            if want and turn is None and (ti == forced or owed):
                owed = True  # no target this turn: owe the forced prerequisite turn to a later one
            elif turn is not None:
                owed = False
            kind = "fixable_prereq" if turn is not None else "plain"
            text, calls = turn if turn is not None else _plain_turn(tree, rng, ti)
            specs.append(TurnSpec(cfg if ti == 0 else {}, text, calls, kind))
        if owed:
            raise RuntimeError("navigation: no prerequisite target was available")
        return specs
