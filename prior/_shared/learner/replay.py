"""Direct interpreter used to replay and verify complete explanations.

Deliberately written without importing the engine or model modules: it reads the raw input
dict and a wire-format explanation, and applies the transition directly.  It is the second code
path behind every witness the engines emit.

Wire format of a complete factual explanation:
    {"objects": [{"table": [s, r, delta, lam], "binding": [["V", j] | ["H", j] | ["Z", -1], ...]}, ...],
     "mode": null | {"master": a, "rho": [b0, b1, b2, b3]},      # rho index = 2*z + y_master
     "episodes": [{"q": [q_0, ..., q_{n-1}], "z": 0|1 (only when the mode is present)}, ...]}
A query origin for RESET carries {"q": [...], "z": ...} fresh starts.
"""

from itertools import product


def _row(q, bits):
    idx = q
    for b in bits:
        idx = idx * 2 + b
    return idx


def membership_violations(fx, ex):
    """Independent check that a complete explanation lies in the fixture's declared class."""
    out = []
    n = len(fx["B"])
    levels = {(s, k) for s, k in fx["levels"]}
    x1, x2 = fx["x1"], fx["x2"]
    mode = ex.get("mode")
    if mode is not None and not x2:
        out.append("mode present without X2")
    if mode is not None:
        if not (0 <= mode["master"] < n):
            out.append("master out of range")
        if len(mode["rho"]) != 4 or any(b not in (0, 1) for b in mode["rho"]):
            out.append("bad rho")
    if len(ex["objects"]) != n:
        out.append("object count")
        return out
    for i, ob in enumerate(ex["objects"]):
        s, r, d, l = ob["table"]
        bnd = [tuple(x) for x in ob["binding"]]
        if len(d) != s * 2 ** r or len(l) != s * 2 ** r:
            out.append(f"obj {i}: table rows")
        if any(not (0 <= x < s) for x in d) or any(x not in (0, 1) for x in l):
            out.append(f"obj {i}: table values")
        if len(bnd) != r:
            out.append(f"obj {i}: binding length")
        zs = [p for p, (k, _) in enumerate(bnd) if k == "Z"]
        if zs:
            if zs != [r - 1] or not x2 or (s, r - 1) not in levels:
                out.append(f"obj {i}: illegal reader shape")
            if mode is None:
                out.append(f"obj {i}: reads Z with mode absent")
        elif (s, r) not in levels:
            out.append(f"obj {i}: shape outside levels")
        for k, j in bnd:
            if k == "Z":
                continue
            if k == "H" and not x1:
                out.append(f"obj {i}: H without X1")
            if fx.get("bindings") is None and j not in fx["B"][i]:
                out.append(f"obj {i}: source {j} outside B_i")
            if j == i:
                out.append(f"obj {i}: self binding")
        if fx.get("bindings") is not None:
            allowed = [[tuple(x) for x in t] for t in fx["bindings"][i]]
            if bnd not in allowed:
                out.append(f"obj {i}: binding not in fixed list")
        if fx.get("catalogs") is not None:
            if [s, r, list(d), list(l)] not in [[c[0], c[1], list(c[2]), list(c[3])] for c in fx["catalogs"][i]]:
                out.append(f"obj {i}: table not in catalog")
    if len(ex["episodes"]) != len(fx["episodes"]):
        out.append("episode count")
    for e, ep in enumerate(ex["episodes"]):
        for i, ob in enumerate(ex["objects"]):
            if not (0 <= ep["q"][i] < ob["table"][0]):
                out.append(f"episode {e}: q_{i} out of range")
        if (mode is None) != ("z" not in ep or ep["z"] is None):
            out.append(f"episode {e}: z presence mismatch")
    return out


def tick(ex, y, q, z, action):
    """One synchronous transition. Returns (y_next, q_next, z_next, natural_outputs)."""
    objs = ex["objects"]
    n = len(objs)
    ny, nq, nat = [0] * n, [0] * n, [0] * n
    for i, ob in enumerate(objs):
        s, r, d, l = ob["table"]
        bits = []
        for k, j in ob["binding"]:
            if k == "V":
                bits.append(y[j])
            elif k == "H":
                bits.append(q[j] % 2)
            else:
                bits.append(z)
        idx = _row(q[i], bits)
        nq[i] = d[idx]
        nat[i] = l[idx]
        ny[i] = action[i] if i in action else nat[i]
    mode = ex.get("mode")
    nz = None
    if mode is not None:
        nz = mode["rho"][2 * z + y[mode["master"]]]
    return ny, nq, nz, nat


def replay(fx, ex):
    """Replay every factual episode.  Returns (ok, reason, final_state_of_last_episode)."""
    final = None
    for e, (fe, xe) in enumerate(zip(fx["episodes"], ex["episodes"])):
        y = list(fe["start"])
        q = list(xe["q"])
        z = xe.get("z")
        for t, st in enumerate(fe["steps"]):
            act = {int(j): v for j, v in st["a"]}
            y, q, z, _ = tick(ex, y, q, z, act)
            for i, (src, val) in enumerate(st["r"]):
                if src == "missing":
                    continue
                if y[i] != val:
                    return False, f"episode {e} step {t}: object {i} gives {y[i]} not {val}", None
        final = (y, q, z)
    return True, "ok", final


def origin_state(fx, ex, query, fresh=None):
    o = query["origin"]
    if o == "CURRENT":
        ok, why, final = replay(fx, ex)
        if not ok:
            raise ValueError(why)
        return final
    if o == "ANCHOR":
        return list(fx["episodes"][0]["start"]), list(ex["episodes"][0]["q"]), ex["episodes"][0].get("z")
    if o == "RESET":
        return list(query["v"]), list(fresh["q"]), fresh.get("z")
    raise ValueError(o)


def rollout(fx, ex, query, fresh=None):
    y, q, z = origin_state(fx, ex, query, fresh)
    for a in query["actions"]:
        act = {int(j): v for j, v in a}
        y, q, z, _ = tick(ex, y, q, z, act)
    return y[query["target"]]


def cost(ex):
    seen = set()
    for ob in ex["objects"]:
        s, r, d, l = ob["table"]
        seen.add((s, r, tuple(d), tuple(l)))
    c = sum(s + 2 * (r - 1) for s, r, _, _ in seen)
    return c + (2 if ex.get("mode") is not None else 0)


def fresh_origins(ex):
    """Every admissible RESET fresh origin of a static explanation (product of q, z)."""
    sizes = [ob["table"][0] for ob in ex["objects"]]
    zs = [0, 1] if ex.get("mode") is not None else [None]
    for qv in product(*[range(s) for s in sizes]):
        for z in zs:
            yield {"q": list(qv), "z": z} if z is not None else {"q": list(qv)}


def verify_witness(fx, query, wit, threshold=None):
    """Full check of a query witness: class membership, factual replay, origin, endpoint, cost."""
    ex = wit["explanation"]
    bad = membership_violations(fx, ex)
    if bad:
        return False, "class: " + "; ".join(bad)
    ok, why, _ = replay(fx, ex)
    if not ok:
        return False, "replay: " + why
    fresh = wit.get("fresh_origin")
    if query["origin"] == "RESET":
        if fresh is None:
            return False, "RESET witness lacks fresh origin"
        sizes = [ob["table"][0] for ob in ex["objects"]]
        if any(not (0 <= fresh["q"][i] < sizes[i]) for i in range(len(sizes))):
            return False, "fresh q out of range"
        if (ex.get("mode") is None) != (fresh.get("z") is None):
            return False, "fresh z presence mismatch"
    end = rollout(fx, ex, query, fresh)
    if end != wit["endpoint"]:
        return False, f"endpoint {end} != claimed {wit['endpoint']}"
    c = cost(ex)
    if c != wit["cost"]:
        return False, f"cost {c} != claimed {wit['cost']}"
    if threshold is not None and c > threshold:
        return False, f"cost {c} above threshold {threshold}"
    return True, "verified"
