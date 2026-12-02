"""Class construction and route classification for the factorized engine (no inference here).

The class is the one of `learner.model`, rebuilt here row by row with size estimates BEFORE
materialisation, so that an oversized level becomes a declared resource limit instead of an
out-of-memory crash.  Raw table identity is the labelled tuple (s, r, delta, lambda)
(`learner.model.Table`), shared across objects.

Route classification (decided on the declaration and the evidence only, before inference):
  * "factorized"  : no admissible candidate reads H or Z, and every factual reading is known
                    (sensor or action).  History consistency is then a product of per-object
                    predicates.  A class with the shared mode and no reader candidates keeps an
                    *unread* mode factor, which never touches a visible value.
  * otherwise     : the reasons are returned; the engine routes to the exhaustive fallback.
"""

from __future__ import annotations

import itertools

from ..model import KIND_RANK, ResourceLimit, Table, all_tables

DEFAULT_CAPS = {
    "tables_per_shape": 1 << 20,
    "rows_per_object": 1 << 19,
    "factor_tuples": 1 << 20,
    "join_tuples": 1 << 21,
    "library_nodes": 1 << 20,
    "library_sets": 1 << 16,
    "local_checks": 1 << 27,
    "fallback_rows_per_object": 1 << 16,
    "fallback_rows_total": 1 << 18,
}

_TABLE_CACHE = {}


def shared_tables(s, r, cap):
    """All labelled tables of one shape, built once and shared by every object (same objects)."""
    key = (s, r)
    if key not in _TABLE_CACHE:
        _TABLE_CACHE[key] = all_tables(s, r, cap)
    return _TABLE_CACHE[key]


def shapes_of(levels, x2, s, r):
    nonreader = (s, r) in levels
    reader = x2 and r >= 2 and (s, r - 1) in levels
    return nonreader, reader


def object_rows(fx, i, caps, estimate_only=False):
    """List of (Table, binding) admissible for object i, in canonical order."""
    levels = {(int(s), int(k)) for s, k in fx["levels"]}
    x1, x2 = bool(fx["x1"]), bool(fx["x2"])
    B = fx["B"][i]
    ords = [("V", j) for j in B] + ([("H", j) for j in B] if x1 else [])
    fixed = None
    if fx.get("bindings") is not None:
        fixed = [tuple((str(k), int(j)) for k, j in t) for t in fx["bindings"][i]]
    if fx.get("catalogs") is not None:
        tabs = [Table(int(s), int(r), tuple(d), tuple(l)) for s, r, d, l in fx["catalogs"][i]]
        shape_counts = None
    else:
        shapes = set()
        for s, k in levels:
            shapes.add((s, k))
            if x2:
                shapes.add((s, k + 1))
        shape_counts = sorted(shapes)
        tabs = None
    # estimate before materialising
    def nbind(s, r):
        nonreader, reader = shapes_of(levels, x2, s, r)
        if fixed is not None:
            return sum(1 for t in fixed if len(t) == r and
                       ((t[-1][0] == "Z" and reader) or (t[-1][0] != "Z" and nonreader)))
        return (len(ords) ** r if nonreader else 0) + (len(ords) ** (r - 1) if reader else 0)
    if tabs is None:
        est = sum(((2 * s) ** (s * 2 ** r)) * nbind(s, r) for s, r in shape_counts)
    else:
        est = sum(nbind(t.s, t.r) for t in tabs)
    if est > caps["rows_per_object"]:
        raise ResourceLimit("local_row_cap", f"object {i}: {est} local rows > {caps['rows_per_object']}")
    if estimate_only:
        return est
    if tabs is None:
        tabs = []
        for s, r in shape_counts:
            tabs.extend(shared_tables(s, r, caps["tables_per_shape"]))
    out = []
    for t in tabs:
        nonreader, reader = shapes_of(levels, x2, t.s, t.r)
        if fixed is not None:
            for b in fixed:
                if len(b) != t.r:
                    continue
                if b[-1][0] == "Z":
                    if reader:
                        out.append((t, b))
                elif nonreader:
                    out.append((t, b))
        else:
            if nonreader:
                out.extend((t, tuple(b)) for b in itertools.product(ords, repeat=t.r))
            if reader:
                out.extend((t, tuple(b) + (("Z", -1),)) for b in itertools.product(ords, repeat=t.r - 1))
    key = lambda tb: (tb[0].s, tb[0].r, tuple((KIND_RANK[k], j) for k, j in tb[1]), tb[0].delta, tb[0].lam)
    return sorted(set(out), key=key)


def classify(fx, rows):
    """Reasons that invalidate the simple product proof (empty list => factorized route)."""
    why = []
    if any(k == "H" for rs in rows for _, b in rs for k, _ in b):
        why.append("hidden_read_candidate")
    if any(k == "Z" for rs in rows for _, b in rs for k, _ in b):
        why.append("shared_mode_reader_candidate")
    if any(src == "missing" for ep in fx["episodes"] for st in ep["steps"] for src, _ in st["r"]):
        why.append("masked_reading")
    return why


def classify_public(fx):
    """Cheap pre-inference classification from the declaration alone (no row materialisation)."""
    why = []
    has_bind = fx.get("bindings") is not None
    if fx["x1"] and (not has_bind or any(k == "H" for ts in fx["bindings"] for t in ts for k, _ in t)):
        why.append("hidden_read_candidate")
    if fx["x2"]:
        levels = {tuple(l) for l in fx["levels"]}
        readers = False
        if has_bind:
            readers = any(t and t[-1][0] == "Z" for ts in fx["bindings"] for t in ts)
        elif fx.get("catalogs") is not None:
            readers = any(shapes_of(levels, True, s, r)[1] for cat in fx["catalogs"] for s, r, _, _ in cat)
        else:
            readers = True
        if readers:
            why.append("shared_mode_reader_candidate")
    if any(src == "missing" for ep in fx["episodes"] for st in ep["steps"] for src, _ in st["r"]):
        why.append("masked_reading")
    return why
