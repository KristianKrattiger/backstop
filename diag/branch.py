"""Branched execution for the diagnosis arms (Amendment 1, P1; exploratory infrastructure, no confirmatory content).

`SharedChat` is a response cache shared by all arms of ONE task, keyed by the exact model input (model, seed, tools,
messages). Two arms that present the identical input get the identical response. Arms have identical histories until
their gate decisions first differ (N0 vs the others at the first refusal; D vs N2 where D's hint fires; H where the
oracle hint is non-empty), so wrapping the chat is fork-at-the-decision-point with no change to
`diag/loop.py::run_task_d`. Same signature and return shape as `adapters/bfcl/loop.py::ollama_chat`.

Failed calls (exceptions) are never cached. Responses are stored and returned as deep copies, so a caller can not
change what the next hit returns. The cache is per task: `start_task` clears it and resets the counters. With a
`store_path`, every miss is appended as one JSON line `{"key", "task_id", "response"}` and flushed, and `load`
reads a task's lines back (used on resume).
"""
import copy
import hashlib
import json
import os


def prompt_key(model, messages, tools, seed):
    """sha256 hex of the exact model input."""
    blob = json.dumps({"model": model, "seed": seed, "tools": tools, "messages": messages},
                      sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class SharedChat:
    def __init__(self, chat, store_path=None):
        self.chat, self.store_path = chat, store_path
        self.task_id = None
        self.cache = {}
        self.hits = self.misses = 0

    def start_task(self, task_id):
        self.task_id = task_id
        self.cache = {}
        self.hits = self.misses = 0

    def load(self, store_path, task_id):
        """Reload the stored responses of `task_id` (a resume). Returns how many were loaded. A last line cut short
        by a crash is skipped."""
        if not os.path.exists(store_path):
            return 0
        n = 0
        with open(store_path, encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("task_id") == task_id:
                    self.cache[row["key"]] = row["response"]
                    n += 1
        return n

    def __call__(self, model, messages, tools, seed):
        key = prompt_key(model, messages, tools, seed)
        if key in self.cache:
            self.hits += 1
            return copy.deepcopy(self.cache[key])
        resp = self.chat(model, messages, tools, seed)  # an exception propagates and nothing is stored
        self.misses += 1
        self.cache[key] = copy.deepcopy(resp)
        if self.store_path:
            with open(self.store_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "task_id": self.task_id, "response": resp}, default=str) + "\n")
                f.flush()
        return resp
