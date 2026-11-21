"""Diagnosis rule D: frozen at registration; developed on dev data only.

`diagnose(error_text, failed_call, schemas, conversation)` returns a `Hint` naming one to three functions the model
should call next, plus a reason from a fixed template, or None. It reads only what a deployed system would see: the
error text, the failed call, the tool schemas visible to the model at that step and the conversation. Everything
app-specific comes from the schemas at call time; this file names no function, class or app.

Mechanisms, tried in order (the error class decides which one runs; one that finds no candidate returns None):
  1. Error-pattern classes, as compiled regexes: unknown function, invalid argument, auth/login, precondition,
     not found (path-like or other). Invalid argument and unmatched errors never hint (the fix is the same call with
     other arguments, or unknown).
  2. Auth: the login/authenticate function of the failed call's app (one name). Login names are recognised on split
     words (signIn, sign_in, logOn, login_user, authenticate). Without app grouping: the only login function, or the
     one closest to the failed call by shared tokens; None on a tie.
  3. Precondition-to-function matching: the stated precondition ("doors must be locked", the clause before
     "before"/"when") is tokenized (camelCase and snake_case split, light stemming) and every schema is scored by
     token overlap with its name (weight NAME_WEIGHT) and its own description (weight DESC_WEIGHT); scores at or above
     MIN_PRECONDITION_SCORE and within KEEP_RATIO of the best are kept.
  4. Locate the missing thing (path-like not found): the schemas of the failed call's app whose own description says
     they change directory, list contents or find files. Only when the missing name appears in a user message, the
     failed call is not itself one of them, and no navigation function has succeeded in the current request.
  5. Provide the missing input (other not found): when the thing not found is not what any parameter of the failed
     call names or describes, the getter of the same app whose name best matches the failed call's parameter
     descriptions.
"App" means schemas sharing a description prefix of at least MIN_SHARED_PREFIX characters; an app's blurb is cut
off before matching descriptions. The conversation is read only for user messages (excluding this gate's own
refusals) and for tool results in the current request.

Never raises: any internal exception returns None. Never returns an empty name list, the failed call's name alone,
more than MAX_NAMES names, or a name outside the schemas. Ties break by name, so schema order does not matter.
"""
import difflib
import json
import re

from backstop_core.core import TARGETED
from diag.gate import Hint

MAX_NAMES = 3
REFUSAL_PREFIX = TARGETED.split("{", 1)[0]  # this gate's own refusal feedback starts with it
CLASSES = ("unknown_function", "invalid_argument", "auth", "precondition", "not_found_path", "not_found_other")
MAX_ERROR_CHARS = 2000
MIN_SHARED_PREFIX = 30  # characters of description shared with another schema that count as an app blurb
NAME_WEIGHT = 2.0
DESC_WEIGHT = 1.0
MIN_PRECONDITION_SCORE = 3.0
KEEP_RATIO = 0.8

RE_UNKNOWN_FUNCTION = re.compile(
    r"no such (function|tool|method)|unknown (function|tool|method)|not a valid (function|tool)"
    r"|has no attribute '(?P<attr>\w+)'", re.I)
RE_INVALID_ARGUMENT = re.compile(
    r"unexpected keyword argument|missing \d+ required|required positional argument|invalid (value|option|argument|type)"
    r"|not supported between|must be one of|convert|unsupported operand|positive value|must be (a |an )?(number|integer"
    r"|string|list|float)|elements in the list"
    r"|must be (between|positive|negative|non-negative|at least|at most|greater|less|more than|fewer|a valid|valid"
    r"|one of|within|in the range)|out of range", re.I)
RE_AUTH = re.compile(
    r"not authenticated|authenticat\w* (required|failed|first)|please (log ?in|authenticate|sign ?in)"
    r"|not logged in|no user is (currently )?logged in|unauthori[sz]ed|not authori[sz]ed", re.I)
RE_PRECONDITION = re.compile(
    r"\bmust\b|\bneeds? to\b|\bbefore\b|\brequire[sd]?\b|\bhas to be\b|\bnot (yet )?(started|running|enabled|active)",
    re.I)
RE_PRECONDITION_SPLIT = re.compile(r"\b(before|when|prior to|in order to|until)\b", re.I)
RE_NOT_FOUND = re.compile(r"no such file|no such directory|not found|does not exist|doesn't exist|cannot find"
                          r"|could not find", re.I)
RE_NOT_FOUND_SUBJECT = re.compile(r"^(?P<subject>.*?)(not found|does not exist|doesn't exist)", re.I | re.S)
RE_PATHLIKE = re.compile(r"\b(file|directory|folder|path)\b", re.I)

GETTER_TOKENS = frozenset({"get", "list", "find", "search", "retriev", "lookup", "fetch", "view", "show", "query"})
GENERIC_PARAM_TOKENS = frozenset({"id", "name", "valu", "typ", "number", "string", "list", "given", "specifi"})
MIN_PROVIDER_OVERLAP = 1
AUTH_NAME_TOKENS = frozenset({"login", "authenticat", "auth", "signin", "logon"})
AUTH_NAME_PAIRS = frozenset({("sign", "in"), ("log", "in"), ("log", "on")})
SIGN_OUT_PAIRS = frozenset({("sign", "out"), ("log", "out"), ("log", "off")})
NOT_AUTH_NAME_TOKENS = frozenset({"status", "get"})
RE_SIGN_OUT = re.compile(r"log_?out|sign_?out", re.I)
# (pattern over a schema's own description, rank): navigation first, then listing, then search
LOCATE_PATTERNS = (
    (re.compile(r"\bchange\b.*\bdirectory\b", re.I), 0),
    (re.compile(r"\blist\b.*\b(contents?|files?|director(y|ies))\b", re.I), 1),
    (re.compile(r"\bfind\b.*\b(files?|director(y|ies))\b", re.I), 2),
)
STOPWORDS = frozenset(
    "a an the of to for in on at by be is are was were been being it its this that these those all any and or not no"
    " must need needs should has have had with from as please first then must also only can cannot will would"
    " tool description error".split())

REASONS = {
    "unknown_function": "the function called does not exist; a function with a similar name does",
    "auth": "the error says you must log in or authenticate first",
    "precondition": "the error states a condition that must hold first, and the named function matches it",
    "provide": "what you passed was not the kind of value this function expects; this function looks it up",
    "locate": "the file or directory was not found where you looked; navigate to it or locate it first",
}


def diagnose(error_text, failed_call, schemas, conversation):
    try:
        return _diagnose(error_text, failed_call, schemas, conversation)
    except Exception:
        return None


def error_class(error_text):
    """The error-pattern class D assigns (mechanism 1): one of CLASSES, or "other". For reporting; never raises."""
    try:
        text = _error_message(str(error_text)[:MAX_ERROR_CHARS])
        if RE_UNKNOWN_FUNCTION.search(text):
            return "unknown_function"
        if RE_INVALID_ARGUMENT.search(text):
            return "invalid_argument"
        if RE_AUTH.search(text):
            return "auth"
        if RE_PRECONDITION.search(text):
            return "precondition"
        if RE_NOT_FOUND.search(text):
            return "not_found_path" if RE_PATHLIKE.search(text) else "not_found_other"
    except Exception:
        pass
    return "other"


def _diagnose(error_text, failed_call, schemas, conversation):
    text = _error_message(str(error_text)[:MAX_ERROR_CHARS])
    failed = str(getattr(failed_call, "name", "") or "")
    docs = _docs(schemas)
    if not docs or not text:
        return None
    cls = error_class(text)
    if cls == "unknown_function":
        return _unknown_function(RE_UNKNOWN_FUNCTION.search(text).group("attr") or failed, failed, docs)
    if cls == "auth":
        return _auth(failed, docs)
    if cls == "precondition":
        return _precondition(text, failed, docs)
    if cls == "not_found_path":
        return _locate(text, failed, docs, conversation)
    if cls == "not_found_other":
        return _provide(text, failed, docs, _params(schemas))
    return None  # invalid_argument, other


# ---- inputs ---------------------------------------------------------------------------------------------------

def _error_message(text):
    """The "error" field when the text is a JSON object with one; otherwise the text itself."""
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and isinstance(obj.get("error"), str):
            return obj["error"]
    except (ValueError, TypeError):
        pass
    return text


def _docs(schemas):
    """{name: (own description, app blurb)} for well-formed schemas. The blurb is the description prefix this schema
    shares with every schema it shares at least MIN_SHARED_PREFIX characters with; it marks schemas of the same app."""
    raw = {}
    for s in schemas or []:
        try:
            fn = s["function"]
            name, desc = fn["name"], fn.get("description") or ""
        except (KeyError, TypeError):
            continue
        if isinstance(name, str) and name and isinstance(desc, str):
            raw[name] = desc
    out = {}
    for name, desc in raw.items():
        peers = [k for k in (_common_prefix(desc, d) for n, d in raw.items() if n != name) if k >= MIN_SHARED_PREFIX]
        cut = min(peers, default=0)
        out[name] = (desc[cut:], desc[:cut])
    return out


def _params(schemas):
    """{function name: {parameter name: parameter description}} for well-formed schemas."""
    out = {}
    for s in schemas or []:
        try:
            props = s["function"]["parameters"].get("properties") or {}
            out[s["function"]["name"]] = {str(k): str((v or {}).get("description") or "") for k, v in props.items()}
        except (KeyError, TypeError, AttributeError):
            continue
    return out


def _common_prefix(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _current_request(conversation):
    """Messages after the latest user message that is not this gate's own refusal (the current request)."""
    msgs = [m for m in (conversation or []) if isinstance(m, dict)]
    start = 0
    for i, m in enumerate(msgs):
        if m.get("role") == "user" and not str(m.get("content") or "").startswith(REFUSAL_PREFIX):
            start = i + 1
    return msgs[start:]


def _succeeded(messages):
    """Names of tools whose result in `messages` is not an error object."""
    out = set()
    for m in messages:
        if m.get("role") == "tool" and m.get("tool_name"):
            if _is_success(m):
                out |= {m["tool_name"]}
    return out


def _is_success(message):
    content = str(message.get("content") or "")
    return _error_message(content) == content and '"error"' not in content


def _missing_names(text):
    """File-like names in the error: quoted strings and dotted names, reduced to their last path part."""
    found = re.findall(r"'([^']+)'", text) + re.findall(r"[\w.*-]+\.\w+", text)
    return {f.replace("\\", "/").rstrip("/").split("/")[-1] for f in found} - {""}


def _named_by_user(text, conversation):
    """True when a missing name appears in a user message (not this gate's refusal): the user referred to something
    that exists somewhere, so locating it is the likely fix. A name only the model used may simply be wrong."""
    names = _missing_names(text)
    user = " ".join(str(m.get("content") or "") for m in (conversation or []) if isinstance(m, dict)
                    and m.get("role") == "user" and not str(m.get("content") or "").startswith(REFUSAL_PREFIX))
    return any(n in user for n in names)


def _stem(w):
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("ing") and len(w) > 5:
        w = w[:-3]
    elif w.endswith("ed") and len(w) > 4:
        w = w[:-2]
    elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        w = w[:-1]
    if w.endswith("e") and len(w) > 4:
        w = w[:-1]
    return w


def _words(text):
    """Lower-case words in order, camelCase and snake_case split; no stemming, no stopwords."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text))
    return re.findall(r"[a-z]+", spaced.lower().replace("_", " "))


def _tokens(text):
    """Lower-case stemmed word tokens, camelCase and snake_case split, stopwords dropped."""
    return {_stem(w) for w in _words(text) if len(w) >= 2 and w not in STOPWORDS}


def _same_app(failed, docs):
    blurb = docs.get(failed, ("", ""))[1]
    if not blurb:
        return set(docs)
    return {n for n, (_, b) in docs.items() if b == blurb}


def _hint(names, failed, reason_key):
    names = tuple(n for n in names if n != failed)[:MAX_NAMES]
    return Hint(names, REASONS[reason_key]) if names else None


# ---- mechanisms -------------------------------------------------------------------------------------------------

def _unknown_function(target, failed, docs):
    close = difflib.get_close_matches(target, sorted(docs), n=MAX_NAMES, cutoff=0.6)
    return _hint(close, failed, "unknown_function")


def _auth(failed, docs):
    """The login function of the failed call's app. Without app grouping (no shared description opening), the only
    login function, or the one sharing most name/description tokens with the failed call; None on a tie."""
    cands = sorted(n for n in docs if _is_login(n))
    if docs.get(failed, ("", ""))[1]:
        app = _same_app(failed, docs)
        return _hint([n for n in cands if n in app][:1], failed, "auth")
    if len(cands) <= 1:
        return _hint(cands, failed, "auth")
    mine = _tokens(failed) | _tokens(docs.get(failed, ("", ""))[0])
    scored = sorted((-len(mine & (_tokens(n) | _tokens(docs[n][0]))), n) for n in cands)
    if scored[0][0] == 0 or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None
    return _hint([scored[0][1]], failed, "auth")


def _is_login(name):
    """A login/authenticate function name: a login token, or the word pair sign+in, log+in or log+on (camelCase or
    snake_case split), and not a status, getter or log-out/sign-out function."""
    words = _words(name)
    pairs = set(zip(words, words[1:]))
    if set(words) & NOT_AUTH_NAME_TOKENS or pairs & SIGN_OUT_PAIRS or RE_SIGN_OUT.search(name):
        return False
    return bool({_stem(w) for w in words} & AUTH_NAME_TOKENS or pairs & AUTH_NAME_PAIRS)


def _precondition(text, failed, docs):
    clause = RE_PRECONDITION_SPLIT.split(text, maxsplit=1)[0]
    want = _tokens(clause) or _tokens(text)
    scored = []
    for name, (own, _) in docs.items():
        if name == failed:
            continue
        score = NAME_WEIGHT * len(want & _tokens(name)) + DESC_WEIGHT * len(want & _tokens(own))
        if score >= MIN_PRECONDITION_SCORE:
            scored.append((-score, name))
    if not scored:
        return None
    scored = sorted(scored)
    best = -scored[0][0]
    return _hint([n for s, n in scored if -s >= KEEP_RATIO * best], failed, "precondition")


def _locate(text, failed, docs, conversation):
    """Skipped when the failed call is itself a locate function, or a navigation function already succeeded in this
    request (then the name, not the place, is likely wrong)."""
    app = _same_app(failed, docs)
    ranked = []
    for name in app:
        own = docs[name][0]
        ranks = [r for pat, r in LOCATE_PATTERNS if pat.search(own)]
        if ranks:
            ranked.append((min(ranks), name))
    ranked = sorted(ranked)
    locators = {n for _, n in ranked}
    navigators = {n for r, n in ranked if r == 0}
    if failed in locators or navigators & _succeeded(_current_request(conversation)):
        return None
    if not _named_by_user(text, conversation):
        return None
    return _hint([n for _, n in ranked], failed, "locate")


def _provide(text, failed, docs, params):
    """Argument provider. When the thing not found is not what any of the failed call's parameters names or describes
    (the call ran but found nothing, so an argument was of the wrong kind), name the getter of the same app whose
    name best matches what the failed call's parameter descriptions ask for. When the missing thing is what a
    parameter refers to (a wrong id or name), return None: the value, not a missing step, is the problem."""
    m = RE_NOT_FOUND_SUBJECT.search(text)
    subject = _tokens(m.group("subject")) if m else set()
    mine = params.get(failed) or {}
    if not subject or not mine:
        return None
    if subject & set().union(*(_tokens(p) | _tokens(d) for p, d in mine.items())):
        return None
    want = set().union(*(_tokens(d) for d in mine.values())) - _tokens(failed) - subject - GENERIC_PARAM_TOKENS
    scored = []
    for name in _same_app(failed, docs):
        toks = _tokens(name)
        if name == failed or not toks & GETTER_TOKENS:
            continue
        score = len(want & toks)
        if score >= MIN_PROVIDER_OVERLAP:
            scored.append((-score, name))
    if not scored:
        return None
    scored = sorted(scored)
    return _hint([n for s, n in scored if s == scored[0][0]], failed, "provide")
