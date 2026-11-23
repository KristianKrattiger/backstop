"""Exploratory Task 12 run supervisor: thin wrapper around `study/run.py` writing to `extension/runs/`.
Reuses the exact same branched `SharedChat` execution, OS runner lock, pause/resume, Ollama provenance,
and hash gate without touching `study/runs/` or any frozen file.

Adds an exploratory Ollama-parser compatibility wrapper (`ext_ollama_chat`) for models whose Ollama
tool-call parser (e.g. `ministral-3:8b`) returns HTTP 500 when the model emits a call to a withheld or
non-existent tool (`{"error":"tool '<name>' not found"}`) or malformed tool-call JSON
(`"error parsing tool call"`), so the loop records a tool error / turn termination instead of halting
the whole run as `ModelUnavailable`.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from loop import ENDPOINT, NUM_CTX, NUM_PREDICT, TEMP, TIMEOUT  # noqa: E402
from study import run  # noqa: E402

EXT_RUNS = os.path.join(ROOT, "extension", "runs")
TOOL_NOT_FOUND_RE = re.compile(r"tool '([^']+)' not found")


PARSER_ABORT_MARKERS = (
    "token repeat limit reached",
    "error parsing tool call",
    "invalid character ",
    "unexpected end of JSON input",
    "cannot unmarshal ",
)


def ext_ollama_chat(model, messages, tools, seed):
    body = {"model": model, "messages": messages, "tools": tools, "stream": False,
            "options": {"temperature": TEMP, "seed": seed, "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT}}
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 500:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            if any(marker in err_body for marker in PARSER_ABORT_MARKERS):
                return {"message": {"content": ""}, "repeat_aborted": True, "error": err_body[:300]}
            m = TOOL_NOT_FOUND_RE.search(err_body)
            if m:
                return {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {"function": {"name": m.group(1), "arguments": {"_ollama_rejected_not_in_tools": True}}}
                        ],
                    },
                    "ollama_parser_error": err_body[:300],
                }
        raise


def main(argv=None):
    run.RUNS = EXT_RUNS
    a = run.build_parser().parse_args(argv)
    if a.cmd in ("run", "launch") and a.arms is None:
        a.arms = list(run.ARMS_D)
    if a.cmd == "run":
        a.fn(a, runs=EXT_RUNS, chat=ext_ollama_chat)
    else:
        a.fn(a, runs=EXT_RUNS)


if __name__ == "__main__":
    main()
