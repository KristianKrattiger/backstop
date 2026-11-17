"""Put the repo root and adapters/bfcl on sys.path so the vendored flat modules
(`bfcl_env`, `canonical`, `provenance`) import as they did in Study 3."""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)
