"""Typed local supports for a query cone:  pattern p -> { raw type id -> realization omega }.

For an owner j with factor scope B_j (its unclamped needed outputs, then the earlier unclamped
bits of every potential surviving source), M_j(p) is the set of raw types t having SOME
omega = (row of type t, query-origin hidden state, factual start for the origin episode) that, fed
with the source bits of p and the identical named clamps, produces all of j's own bits of p.
One fixed omega is simulated across j's whole local trajectory.  Every raw type that can realize
p is retained (keeping only the first realization would lose affordable O witnesses).  Source bits a row's binding does not read are free (wildcards).
"""

from __future__ import annotations

import itertools

from .caps import ResourceLimit


def build_typed(j, rows_j, origins_of, need_j, clamp, live_sources_j, y0, tid, caps, stats):
    own = sorted(t for t in need_j if (j, t) not in clamp)
    tj = max(own)
    src_vars = sorted({(k, tp) for k in live_sources_j for tp in range(1, tj) if (k, tp) not in clamp})
    scope = tuple([(j, t) for t in own] + src_vars)
    if 2 ** len(scope) > caps["factor_tuples"]:
        raise ResourceLimit("factor_scope_cap", f"object {j}: scope {len(scope)} bits")
    support = {}
    seen = set()
    sims = entries = 0
    for row in rows_j:
        t_ = row.table
        t_id = tid[t_]
        base = 1 << t_.r
        bound = row.srcs
        bvars = sorted({(k, tp) for k in set(bound) for tp in range(1, tj) if (k, tp) not in clamp})
        for oq, oinit in origins_of(row):
            for combo in itertools.product((0, 1), repeat=len(bvars)):
                val = dict(zip(bvars, combo))
                qh = oq
                outs = {}
                for step in range(tj):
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
                key = (t_id, tuple(outs[t] for t in own), tuple(val.get(v) for v in src_vars))
                if key in seen:
                    continue
                seen.add(key)
                free = [x for x, v in enumerate(src_vars) if v not in val]
                fixed = list(key[1]) + list(key[2])
                for fill in itertools.product((0, 1), repeat=len(free)):
                    tup = fixed[:]
                    for x, b in zip(free, fill):
                        tup[len(own) + x] = b
                    tup = tuple(tup)
                    d = support.get(tup)
                    if d is None:
                        d = support[tup] = {}
                    if t_id not in d:
                        d[t_id] = (row, oq, oinit)
                        entries += 1
                        if entries > caps["typed_entries"]:
                            raise ResourceLimit("typed_entry_cap", f"object {j}: > {caps['typed_entries']}")
    stats["local_simulations"] = stats.get("local_simulations", 0) + sims
    stats["typed_entries"] = stats.get("typed_entries", 0) + entries
    stats["typed_patterns"] = stats.get("typed_patterns", 0) + len(support)
    stats["max_typed_entries_one_factor"] = max(stats.get("max_typed_entries_one_factor", 0), entries)
    return scope, support
