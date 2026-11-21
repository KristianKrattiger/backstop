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


def with_opener(rng, params, text, ti):
    """Turns after the first get a "Next, " style opener with probability params["opener_rate"]."""
    if ti == 0 or rng.random() >= params["opener_rate"]:
        return text
    if not (text.startswith("I ") or text.startswith("I'")):
        text = text[0].lower() + text[1:]
    return rng.choice(OPENERS) + text


def say(rng, phrasings, **slots):
    return rng.choice(phrasings).format(**slots)
