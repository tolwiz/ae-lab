"""Finite-horizon value query by a time-indexed dependency cone and exact variable elimination.

Variables are the *unclamped visible bits* y(j,t), 1 <= t <= h, that the requested output
y(target,h) can depend on.  y(.,0) is the public origin vector; a clamped bit is a constant.

Backward cone: an unclamped needed bit y(j,t) depends on object j's local choice
omega_j = (row, origin hidden state) and on y(k,t') for every potential source k of j's live rows
and every 1 <= t' <= t-1 (the hidden state at t-1 integrates all earlier inputs).

One factor per object j with an unclamped needed bit:
    C_j = { (y(j,t) for unclamped needed t ; y(k,t') for k in S_j, t' < t_j unclamped) :
            exists omega_j whose simulation from the origin, fed with those source bits and the
            identical clamps, outputs those own bits }.
A single omega_j generates all of j's bits jointly, so re-visits, reconvergence and time
consistency of one object's table/binding/start are exact.  The omega_j are mutually
independent given the factual history, so

    {possible endpoints} = { y(target,h) : the conjunction of all C_j is satisfiable }

exactly.  The conjunction is decided by bucket (variable) elimination over the binary variables
with a min-degree order; no product over objects or over hidden starts is formed.  Witnesses are
reconstructed by backtracking through the buckets and then reading omega_j from each factor.
"""

from __future__ import annotations

import itertools
from collections import defaultdict

from .klass import ResourceLimit


class Factor:
    __slots__ = ("scope", "rows", "witness", "owner")

    def __init__(self, scope, rows, witness=None, owner=None):
        self.scope = tuple(scope)
        self.rows = rows            # set of value tuples aligned with scope
        self.witness = witness      # tuple -> (row, origin_q, origin_init) for object factors
        self.owner = owner


def needed_bits(q, live_sources):
    """Return (needed times per object, set of clamp-fixed (j,t)) for the query."""
    clamp = {}
    for t, a in enumerate(q.actions, start=1):
        for j, v in a.items():
            clamp[(j, t)] = v
    need = defaultdict(set)
    stack = [(q.target, q.horizon)]
    while stack:
        j, t = stack.pop()
        if t in need[j]:
            continue
        need[j].add(t)
        if (j, t) in clamp:
            continue
        for k in live_sources[j]:
            for tp in range(1, t):
                if tp not in need[k]:
                    stack.append((k, tp))
    return need, clamp


def build_factor(j, rows_j, origins_of, need_j, clamp, live_sources_j, y0, caps, counters):
    """Exact factor C_j over (own unclamped needed bits, sources' unclamped bits before t_j)."""
    own = sorted(t for t in need_j if (j, t) not in clamp)
    tj = max(own)
    src_vars = sorted({(k, tp) for k in live_sources_j for tp in range(1, tj) if (k, tp) not in clamp})
    scope = [(j, t) for t in own] + src_vars
    if 2 ** len(scope) > caps["factor_tuples"]:
        raise ResourceLimit("factor_scope_cap", f"object {j}: scope {len(scope)} bits")
    pos = {v: x for x, v in enumerate(scope)}
    rel = {}
    seen = set()
    sims = 0
    for row in rows_j:
        t_ = row.table
        base = 1 << t_.r
        bound = row.srcs
        bvars = sorted({(k, tp) for k in set(bound) for tp in range(1, tj) if (k, tp) not in clamp})
        for oq, oinit in origins_of(row):
            for combo in itertools.product((0, 1), repeat=len(bvars)):
                val = dict(zip(bvars, combo))
                qh = oq
                outs = {}
                for step in range(tj):           # transition step -> visible time step+1
                    u = 0
                    for k in bound:
                        if step == 0:
                            b = y0[k]
                        else:
                            b = clamp.get((k, step))
                            if b is None:
                                b = val[(k, step)]
                        u = 2 * u + b
                    idx = qh * base + u
                    nat = t_.lam[idx]
                    qh = t_.delta[idx]
                    outs[step + 1] = clamp.get((j, step + 1), nat)
                sims += 1
                key = (tuple(outs[t] for t in own), tuple(val.get(v, None) for v in src_vars))
                if key in seen:
                    continue
                seen.add(key)
                # expand wildcards: source bits not read by this row are unconstrained
                free = [x for x, v in enumerate(src_vars) if v not in val]
                fixed = list(key[0]) + list(key[1])
                for fill in itertools.product((0, 1), repeat=len(free)):
                    tup = fixed[:]
                    for x, b in zip(free, fill):
                        tup[len(own) + x] = b
                    tup = tuple(tup)
                    if tup not in rel:
                        rel[tup] = (row, oq, oinit)
    counters["local_consistency_checks"] += sims
    counters["factor_tuples_total"] += len(rel)
    counters["max_factor_tuples"] = max(counters["max_factor_tuples"], len(rel))
    return Factor(scope, set(rel), rel, owner=j)


def _join(a, b, caps, counters):
    common = [v for v in a.scope if v in b.scope]
    extra = [v for v in b.scope if v not in a.scope]
    ia = [a.scope.index(v) for v in common]
    ib = [b.scope.index(v) for v in common]
    ie = [b.scope.index(v) for v in extra]
    index = defaultdict(list)
    for tb in b.rows:
        index[tuple(tb[x] for x in ib)].append(tuple(tb[x] for x in ie))
    out = set()
    for ta in a.rows:
        for ext in index.get(tuple(ta[x] for x in ia), ()):
            out.add(ta + ext)
            if len(out) > caps["join_tuples"]:
                raise ResourceLimit("join_size_cap", f"> {caps['join_tuples']} tuples")
    counters["join_operations"] += 1
    counters["max_join_tuples"] = max(counters["max_join_tuples"], len(out))
    return Factor(a.scope + tuple(extra), out)


def _join_all(fs, caps, counters):
    acc = fs[0]
    for f in fs[1:]:
        acc = _join(acc, f, caps, counters)
    return acc


def _project_out(f, var):
    x = f.scope.index(var)
    return Factor(f.scope[:x] + f.scope[x + 1:], {t[:x] + t[x + 1:] for t in f.rows})


def eliminate(factors, query, caps, counters):
    """Bucket elimination keeping ``query``.  Returns (possible query values, buckets, final)."""
    fs = list(factors)
    variables = {v for f in fs for v in f.scope if v != query}
    buckets = []
    while variables:
        def degree(v):
            nb = set()
            for f in fs:
                if v in f.scope:
                    nb.update(f.scope)
            return len(nb)
        var = min(variables, key=lambda v: (degree(v), v))
        inb = [f for f in fs if var in f.scope]
        rest = [f for f in fs if var not in f.scope]
        joined = _join_all(inb, caps, counters)
        fs = rest + [_project_out(joined, var)]
        buckets.append((var, inb))
        variables.discard(var)
        counters["eliminated_variables"] += 1
    final = _join_all(fs, caps, counters) if fs else Factor((), {()})
    if final.scope == (query,):
        vals = {t[0] for t in final.rows}
    elif final.scope == ():
        vals = set()
    else:
        raise AssertionError(f"unexpected final scope {final.scope}")
    return vals, buckets, final


def backtrack(buckets, query, value, object_factors):
    """Complete assignment with query=value, then pick omega_j for every object factor."""
    assign = {query: value}
    for var, inb in reversed(buckets):
        for b in (0, 1):
            assign[var] = b
            ok = True
            for f in inb:
                if tuple(assign[v] for v in f.scope) not in f.rows:
                    ok = False
                    break
            if ok:
                break
        else:
            raise AssertionError("elimination backtrack failed")
    omegas = {}
    for f in object_factors:
        omegas[f.owner] = f.witness[tuple(assign[v] for v in f.scope)]
    return assign, omegas
