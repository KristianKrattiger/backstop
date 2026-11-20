"""Probe tests live outside tests/ (frozen by hash) and are run with: python -m pytest probe -q"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (os.path.join(ROOT, "tools"), os.path.join(ROOT, "probe"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)
