"""Family registry. gen/*: frozen at registration; exploratory until then."""
from .navigation import Navigation

FAMILIES = {f.name: f for f in (Navigation(),)}
