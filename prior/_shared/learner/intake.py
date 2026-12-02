"""Input validator, applied before any engine sees an input.

  * an explicit ``bindings[i]`` list is an exhaustive whitelist of complete ordered tuples; every
    ordinary source must lie in B_i, use an enabled kind, and Z (sentinel -1) may appear once and
    only last.  A contradiction is a configuration error at intake (``invalid_input``), never a
    silently filtered choice and never a refutation;
  * ``A`` is the set of objects that can be clamped; optional ``A_collection`` (default A) is the
    subset used while collecting evidence.  A factual clamp outside A_collection is a tape error
    (``invalid_input``); a query clamp in A is legal even outside A_collection; a query clamp
    outside A, or over the per-action budget b, is ``invalid_query``.

Input-level errors raise IntakeError (status ``invalid_input``).  ``query_error`` returns a
reason string for an illegal query (status ``invalid_query``) or None.
"""

from __future__ import annotations

CONTRACT = "intake-v1"
KNOWN_KEYS = {"id", "levels", "B", "A", "A_collection", "b", "reset", "x1", "x2", "episodes",
              "queries", "catalogs", "bindings"}


class IntakeError(ValueError):
    def __init__(self, code, detail):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def _bit(x):
    return isinstance(x, int) and not isinstance(x, bool) and x in (0, 1)


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def validate_fixture(f: dict) -> dict:
    """Validate and return a normalized summary; raise IntakeError on a malformed declaration."""
    bad = set(f) - KNOWN_KEYS
    if bad:
        raise IntakeError("unknown_field", sorted(bad))
    for k in ("id", "levels", "B", "A", "b", "reset", "x1", "x2", "episodes", "queries"):
        if k not in f:
            raise IntakeError("missing_field", k)
    for k in ("reset", "x1", "x2"):
        if not isinstance(f[k], bool):
            raise IntakeError("bad_flag", k)
    B = f["B"]
    n = len(B)
    if n < 1:
        raise IntakeError("no_objects", n)
    levels = set()
    for lv in f["levels"]:
        if len(lv) != 2 or not all(_int(x) and x >= 1 for x in lv):
            raise IntakeError("bad_level", lv)
        levels.add(tuple(lv))
    if not levels:
        raise IntakeError("empty_profile", f["levels"])
    for i, bi in enumerate(B):
        if len(set(bi)) != len(bi) or any(not _int(j) or not 0 <= j < n or j == i for j in bi):
            raise IntakeError("bad_candidate_set", (i, bi))
    A = f["A"]
    if len(set(A)) != len(A) or any(not _int(j) or not 0 <= j < n for j in A):
        raise IntakeError("bad_actuable_set", A)
    Ac = f.get("A_collection", A)
    if len(set(Ac)) != len(Ac) or not set(Ac) <= set(A):
        raise IntakeError("collection_set_not_subset_of_A", Ac)
    if not _int(f["b"]) or f["b"] < 0:
        raise IntakeError("bad_budget", f["b"])
    x1, x2 = f["x1"], f["x2"]

    def shapes_for(s, r):
        nonreader = (s, r) in levels
        reader = x2 and r >= 2 and (s, r - 1) in levels
        return nonreader, reader

    tables = None
    if "catalogs" in f:
        if len(f["catalogs"]) != n:
            raise IntakeError("catalog_length", len(f["catalogs"]))
        tables = []
        for i, cat in enumerate(f["catalogs"]):
            if not cat:
                raise IntakeError("empty_catalog", i)
            seen = set()
            ts = []
            for ent in cat:
                if len(ent) != 4:
                    raise IntakeError("bad_catalog_entry", (i, ent))
                s, r, d, l = ent
                if not (_int(s) and _int(r) and s >= 1 and r >= 1):
                    raise IntakeError("bad_catalog_shape", (i, s, r))
                rows = s * 2 ** r
                if len(d) != rows or len(l) != rows or any(not _int(x) or not 0 <= x < s for x in d) \
                        or any(not _bit(x) for x in l):
                    raise IntakeError("bad_catalog_rows", (i, s, r))
                if not any(shapes_for(s, r)):
                    raise IntakeError("catalog_shape_outside_profile", (i, s, r))
                key = (s, r, tuple(d), tuple(l))
                if key in seen:
                    raise IntakeError("duplicate_catalog_entry", (i, s, r))
                seen.add(key)
                ts.append((s, r))
            tables.append(ts)
    if "bindings" in f:
        if len(f["bindings"]) != n:
            raise IntakeError("bindings_length", len(f["bindings"]))
        for i, tups in enumerate(f["bindings"]):
            if not tups:
                raise IntakeError("empty_binding_list", i)
            seen = set()
            for tup in tups:
                key = tuple(tuple(x) for x in tup)
                if key in seen:
                    raise IntakeError("duplicate_binding_tuple", (i, tup))
                seen.add(key)
                if not tup:
                    raise IntakeError("empty_binding_tuple", i)
                for p, src in enumerate(tup):
                    if len(src) != 2:
                        raise IntakeError("bad_source", (i, src))
                    kind, j = src
                    if kind == "Z":
                        if not x2:
                            raise IntakeError("Z_source_without_X2", (i, tup))
                        if j != -1:
                            raise IntakeError("Z_source_sentinel", (i, tup))
                        if p != len(tup) - 1:
                            raise IntakeError("Z_source_not_last", (i, tup))
                    elif kind in ("V", "H"):
                        if kind == "H" and not x1:
                            raise IntakeError("H_source_without_X1", (i, tup))
                        if j not in B[i]:
                            raise IntakeError("binding_source_outside_B", (i, tup, B[i]))
                    else:
                        raise IntakeError("unknown_source_kind", (i, kind))
                k_ord = sum(1 for kind, _ in tup if kind != "Z")
                reads_z = tup[-1][0] == "Z"
                if not any(k == k_ord for _, k in levels) or (reads_z and k_ord < 1):
                    raise IntakeError("binding_shape_outside_profile", (i, tup))
    # nonempty declared local class for every object
    for i in range(n):
        if tables is not None:
            shapes = tables[i]
        else:
            shapes = [(s, k) for s, k in levels] + ([(s, k + 1) for s, k in levels] if x2 else [])
        ok = False
        for s, r in shapes:
            nonreader, reader = shapes_for(s, r)
            if "bindings" in f:
                for tup in f["bindings"][i]:
                    rz = tup[-1][0] == "Z"
                    if len(tup) == r and ((rz and reader) or (not rz and nonreader)):
                        ok = True
            elif B[i]:
                ok = True
        if not ok:
            raise IntakeError("empty_declared_local_class", i)
    # evidence
    eps = f["episodes"]
    if not eps:
        raise IntakeError("no_episodes", 0)
    if len(eps) > 1 and not f["reset"]:
        raise IntakeError("multiple_episodes_without_reset_interface", len(eps))
    for e, ep in enumerate(eps):
        if len(ep.get("start", [])) != n or not all(_bit(x) for x in ep["start"]):
            raise IntakeError("bad_start", e)
        for t, st in enumerate(ep["steps"]):
            act = st["a"]
            ids = [p[0] for p in act]
            if len(set(ids)) != len(ids) or any(len(p) != 2 or not _bit(p[1]) for p in act):
                raise IntakeError("malformed_factual_action", (e, t))
            outside = [j for j in ids if j not in Ac]
            if outside:
                raise IntakeError("factual_clamp_outside_A_collection", (e, t, outside))
            if len(ids) > f["b"]:
                raise IntakeError("factual_clamp_budget", (e, t))
            amap = dict((p[0], p[1]) for p in act)
            if len(st["r"]) != n:
                raise IntakeError("reading_length", (e, t))
            for i, rd in enumerate(st["r"]):
                src, v = rd
                if i in amap:
                    if src != "action" or v != amap[i]:
                        raise IntakeError("clamped_reading_not_action_record", (e, t, i))
                elif src == "sensor":
                    if not _bit(v):
                        raise IntakeError("bad_sensor_value", (e, t, i))
                elif src == "missing":
                    if v is not None:
                        raise IntakeError("missing_reading_with_value", (e, t, i))
                else:
                    raise IntakeError("bad_reading_source", (e, t, i, src))
    qids = [q.get("id") for q in f["queries"]]
    if len(set(qids)) != len(qids):
        raise IntakeError("duplicate_query_id", qids)
    return {"n": n, "contract": CONTRACT, "A_collection_explicit": "A_collection" in f}


def query_error(f: dict, q: dict):
    """Legality of a query.  Returns None if legal, else the reason."""
    n = len(f["B"])
    if q.get("origin") not in ("CURRENT", "ANCHOR", "RESET"):
        return "unknown_origin"
    if not _int(q.get("target")) or not 0 <= q["target"] < n:
        return "target_out_of_range"
    acts = q.get("actions", [])
    if not _int(q.get("horizon")) or q["horizon"] < 1 or q["horizon"] != len(acts):
        return "horizon_mismatch"
    for a in acts:
        ids = [p[0] for p in a]
        if len(set(ids)) != len(ids) or any(len(p) != 2 or not _bit(p[1]) for p in a):
            return "malformed_action"
        if any(j not in f["A"] for j in ids):
            return "clamp_outside_A"
        if len(ids) > f["b"]:
            return "clamp_budget_exceeded"
    if q["origin"] == "RESET":
        if not f["reset"]:
            return "RESET_in_no_reset_interface"
        v = q.get("v")
        if v is None or len(v) != n or not all(_bit(x) for x in v):
            return "malformed_RESET_vector"
    elif "v" in q:
        return "visible_vector_on_non_RESET_origin"
    return None


def engine_view(f: dict) -> dict:
    """The record handed to an engine after intake."""
    g = {k: v for k, v in f.items() if k != "A_collection"}
    return g
