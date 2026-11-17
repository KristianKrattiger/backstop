"""Is each tool-call argument value visible earlier (user text, prior tool outputs, tool docs)?
Accepts light transformations: dates in any common format vs ISO, case/spacing/#/@ differences,
numbers that are a visible number, a percentage of one, or a sum/difference of two."""
import ast, datetime, re

WORDNUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
FREE_TEXT_WORDS = 8
FREE_TEXT_PARAMS = {"content", "message", "messages", "text", "description", "body", "note", "comment", "comment_content", "reason", "title", "new_text", "resolution"}
TRIVIAL_STR = {"", ".", "..", "/", "~", "*"}
MONTHS = {m: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})


def _norm(s):
    return re.sub(r"\s+", " ", str(s).lower()).strip()


def _squash(s):
    return re.sub(r"[\s_#@\-]", "", str(s).lower())


def iso_dates(text):
    out = set()
    t = text.lower()
    for y, m, d in re.findall(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t):
        out.add((int(y), int(m), int(d)))
    for m, d, y in re.findall(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", t):
        out.add((int(y), int(m), int(d)))
    mon = "|".join(sorted(MONTHS, key=len, reverse=True))
    for m, d, y in re.findall(rf"\b({mon})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", t):
        out.add((int(y), MONTHS[m], int(d)))
    for d, m, y in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({mon})\.?,?\s+(\d{{4}})", t):
        out.add((int(y), MONTHS[m], int(d)))
    good = set()
    for y, m, d in out:
        try:
            good.add(datetime.date(y, m, d).isoformat())
        except ValueError:
            pass
    return good


def numbers_in(text):
    out = set()
    for m in re.findall(r"-?\d[\d,]*\.?\d*", text):
        try:
            out.add(round(float(m.replace(",", "")), 6))
        except ValueError:
            pass
    for w in re.findall(r"[a-z]+", text.lower()):
        if w in WORDNUM:
            out.add(float(WORDNUM[w]))
    return out


class Visible:
    def __init__(self, doc_text=""):
        self.doc = doc_text
        self.parts = []
        self._cache = None

    def add(self, text):
        self.parts.append(str(text)); self._cache = None

    def _built(self):
        if self._cache is None:
            raw = "\n".join(self.parts)
            t = _norm(self.doc + "\n" + raw)
            nums = numbers_in(raw)
            derived = {round(v / 100, 6) for v in nums} | {round(a + b, 6) for a in nums for b in nums} | {round(abs(a - b), 6) for a in nums for b in nums}
            toks = [x for x in re.split(r"[^a-z0-9.]+", t) if x]
            grams = {"".join(toks[i:i + k]) for k in range(1, 5) for i in range(len(toks) - k + 1)}
            self._cache = (t, grams, nums | numbers_in(self.doc), derived, iso_dates(raw))
        return self._cache

    @staticmethod
    def _in_text(n, text):
        return re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", text) is not None

    def unsourced(self, args):
        """-> (unsourced [(path, value)], free_text [(path, value)])"""
        text, grams, nums, derived, dates = self._built()
        bad, free = [], []

        def num_ok(v):
            r = round(float(v), 6)
            return r in nums or r in derived or v in (0, 1)

        def go(path, v, top):
            if v is None or isinstance(v, bool):
                return
            if isinstance(v, (int, float)):
                if not num_ok(v):
                    bad.append((path, v))
                return
            if isinstance(v, str):
                n = _norm(v)
                if n in TRIVIAL_STR:
                    return
                if top in FREE_TEXT_PARAMS or len(n.split()) > FREE_TEXT_WORDS:
                    free.append((path, v)); return
                if self._in_text(n, text) or _squash(n) in grams or n in dates:
                    return
                try:
                    if num_ok(float(n.replace(",", ""))):
                        return
                except ValueError:
                    pass
                bad.append((path, v)); return
            if isinstance(v, (list, tuple)):
                for i, x in enumerate(v):
                    go(f"{path}[{i}]", x, top)
                return
            if isinstance(v, dict):
                for k, x in v.items():
                    go(f"{path}.{k}", x, top)
                return
            bad.append((path, v))

        for k, v in (args or {}).items():
            go(k, v, k)
        return bad, free


def gt_values(task):
    vals = set()
    def add(v):
        if isinstance(v, (list, tuple)):
            for x in v: add(x)
        elif isinstance(v, dict):
            for x in v.values(): add(x)
        elif v is not None and not isinstance(v, bool):
            vals.add(_norm(v) if isinstance(v, str) else round(float(v), 4))
    for turn in task["ground_truth"]:
        for s in turn:
            node = ast.parse(s, mode="eval").body
            for a in list(node.args) + [k.value for k in node.keywords]:
                add(ast.literal_eval(a))
    return vals


def in_gt(v, gvals):
    return (_norm(v) if isinstance(v, str) else round(float(v), 4)) in gvals
