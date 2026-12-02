"""Declared resource caps of the second factorized engine."""

from ..model import ResourceLimit  # noqa: F401  (one exception class for every engine)
from ..factorized.klass import DEFAULT_CAPS as V1_CAPS

CAPS = dict(V1_CAPS)
CAPS.update({
    "typed_entries": 1 << 22,        # (pattern, raw type) entries per typed factor
    "cover_states": 1 << 20,         # memo states per cover DP call
    "assignment_nodes": 1 << 20,     # partial visible assignments per polarity search
    "minimization_nodes": 1 << 20,   # diagnostic exact-minimum search (not used for answers)
})
