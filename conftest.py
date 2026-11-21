"""Put the repo root, scripts/ and adapters/bfcl on sys.path so the vendored flat modules
(`bfcl_env`, `canonical`, `loop`, `tasks`, `provenance`) import as they did in backstop.
Exploratory infrastructure; no confirmatory content."""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)
