"""Family registry. gen/*: frozen at registration; exploratory until then."""
from .conversion import Conversion
from .id_chains import IdChains
from .multi_call import MultiCall
from .navigation import Navigation
from .preconditions import Preconditions
from .read_write import ReadWrite
from .stop_correct import StopCorrect

FAMILIES = {f.name: f for f in (Navigation(), Preconditions(), IdChains(), ReadWrite(), Conversion(), MultiCall(),
                                StopCorrect())}
