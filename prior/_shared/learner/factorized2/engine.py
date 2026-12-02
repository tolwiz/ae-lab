"""Second factorized engine: exact O0/O1 by typed cone supports and exact weighted set cover.

An extension of `learner.factorized` (the first engine, used unchanged).  L queries, the
coupled-class fallback and the first engine's O search (``o_method="maximal"``) are unchanged.

New O0/O1 path (default ``o_method="cover"``) on the factorized route:
  0. c* = Cover(T_0..T_{n-1}) over every object's surviving raw types, by the exact mask DP
     (cover.py).  A full replayed factual witness of cost c* comes from that cover.
  1. Typed cone factors M_j(p) (typed.py).  Their untyped projection is the v1 L factor, so bucket
     elimination gives the L-possible endpoint set E_L.  A bit outside E_L is impossible in every
     mode (proved by exhaustive elimination).
  2. One-library check: restrict every owner to the types of one proved optimum cover, eliminate,
     and complete each found bit with that same cover.  Its replayed cost is <= c*, so it is
     admissible in O0 and O1.  This is a positive certificate only; it never excludes a bit.
  3. For every bit in E_L still without a witness: exact threshold search for a complete visible
     cone assignment alpha with target = b and Cover(A_0(alpha)..A_{n-1}(alpha)) <= c* + Delta,
     where A_j = M_j(alpha|scope_j) for owners and A_i = T_i for all other objects
     (m_b = min_alpha Cover(...) is the exact minimum full-network cost for b).  Backtracking over the visible bits with incremental pattern filtering; a node is pruned
     only if a support is empty or the exact cover of the RELAXED supports (union over consistent
     patterns) EXCEEDS K -- a valid lower bound.  Exhaustion is the exclusion proof; a cap is
     ``unresolved``.  The leaf cover is lifted to a complete network and replayed independently;
     its replayed cost must equal the leaf cover cost.
  ``diagnostics=True`` additionally computes the exact endpoint minima (m_0, m_1) by the same
  search in minimisation mode, reported separately and never used for the answer.
"""

from __future__ import annotations

import copy
import time

from .caps import CAPS, ResourceLimit
from .cover import CoverSolver
from .typed import build_typed

from ..factorized import cone as C
from ..factorized.engine import FactorizedLearner, MODE_DELTA, Query, SemanticDiscrepancy, _new_counters
from ..factorized.library import weight

VERSION = "factorized-2.0"


class FactorizedLearner2(FactorizedLearner):
    def __init__(self, fx, caps=None, o_method="cover", diagnostics=False, one_library=True):
        super().__init__(copy.deepcopy(fx), caps=dict(CAPS, **(caps or {})))
        self.o_method = o_method
        self.diagnostics = diagnostics
        self.one_library = one_library   # False forces the complete typed search (testing only)
        self._invalidate()

    # ------------------------------------------------------------------ evidence (incremental)
    def _invalidate(self):
        self._lib = None
        self._ids = None
        self._fact = None

    def extend_tick(self, action_pairs, readings):
        """Append one factual tick to the last episode; every dependent cache is invalidated."""
        assert self.route == "factorized"
        self.fx["episodes"][-1]["steps"].append({"a": action_pairs, "r": readings})
        self.local.observe({int(j): int(v) for j, v in action_pairs}, readings)
        self._invalidate()

    def extend_reset(self, start):
        assert self.route == "factorized"
        self.fx["episodes"].append({"start": list(start), "steps": []})
        self.local.start_episode(start)
        self._invalidate()

    # ------------------------------------------------------------------ raw identities
    def ids(self):
        if self._ids is None:
            tables = sorted({r.table for rs in self.local.rows for r in rs})
            tid = {t: k for k, t in enumerate(tables)}
            self._ids = (tables, tid, [weight(t) for t in tables])
        return self._ids

    def factual(self, stats):
        """Exact factual optimum c* by the cover DP over every object's surviving raw types."""
        if self._fact is None:
            tables, tid, w = self.ids()
            obl = [frozenset(tid[t] for t in self.local.types(i)) for i in range(self.n)]
            st = {}
            cost, chosen = CoverSolver(w, self.caps, st).solve(obl)
            if cost is None:
                raise SemanticDiscrepancy("nonempty factual class without a cover")
            self._fact = {"c_min": cost, "cover_ids": frozenset(chosen),
                          "cover": frozenset(tables[t] for t in chosen), "obligations": obl, "stats": st}
        else:
            stats["factual_optimum_reused"] = True
        stats["factual_cover_states"] = self._fact["stats"].get("cover_states")
        return self._fact

    # ------------------------------------------------------------------ queries
    def answer(self, qraw, mode):
        if self.route != "factorized" or mode == "L" or self.o_method != "cover":
            r = super().answer(qraw, mode)
            r["o_method"] = None if mode == "L" else self.o_method
            r["set_cover_used"] = False
            return r
        t0 = time.process_time()
        q = Query(qraw)
        ctr = _new_counters()
        v2 = {"set_cover_used": True, "assignment_nodes": 0, "assignment_leaves": 0,
              "pruned_empty_support": 0, "pruned_lower_bound": 0, "cover_calls": 0, "cover_states": 0,
              "max_cover_states": 0, "max_distinct_masks": 0}
        out = {"route": "factorized", "o_method": "cover", "set_cover_used": True,
               "counters": ctr, "v2_counters": v2, "version": VERSION}
        empty = self.local.empty_objects()
        if empty:
            out.update(status="refuted", value=None, set_cover_used=False,
                       provenance={"exact": True, "method": "per-object local filtering",
                                   "objects_without_rows": empty})
            return out
        fact = self.factual(v2)
        cstar = fact["c_min"]
        K = cstar + MODE_DELTA[mode]
        tables, tid, w = self.ids()
        v2["raw_types_considered"] = len(tables)
        v2["local_support_obligations"] = self.n
        out.update(c_min=cstar, threshold=K)
        live = [sorted({k for row in rs for k in row.srcs}) for rs in self.local.rows]
        need, clamp = C.needed_bits(q, live)
        y0 = self.local.origin_visible(q, self.fx["episodes"])
        owners = sorted(j for j, ts in need.items() if any((j, t) not in clamp for t in ts))
        ctr["cone_objects"] = len(need)
        ctr["cone_factor_objects"] = len(owners)
        ctr["cone_variables"] = sum(1 for j in need for t in need[j] if (j, t) not in clamp)
        target = (q.target, q.horizon)
        evidence, found = {}, {}
        if target in clamp:
            e = clamp[target]
            found[e] = self._witness(q, {}, fact["cover"], K, None)
            evidence = {e: "forced_target_with_factual_optimum_witness", 1 - e: "forced_target"}
            if self.diagnostics:
                out["endpoint_minima"] = {"minima": {str(e): cstar, str(1 - e): None}, "stats": {}}
        else:
            typed = {}
            for j in owners:
                typed[j] = build_typed(j, self.local.rows[j], self._origins_fn(q), need[j], clamp, live[j],
                                       y0, tid, self.caps, v2)
            v2["typed_factors"] = len(typed)
            v2["max_patterns_one_factor"] = max(len(s) for _, s in typed.values())
            # step 1: L-possible endpoints (untyped projection of the typed factors)
            lf = [C.Factor(sc, set(sup), {p: next(iter(d.values())) for p, d in sup.items()}, owner=j)
                  for j, (sc, sup) in typed.items()]
            e_l, _, _ = C.eliminate(lf, target, self.caps, ctr)
            for b in (0, 1):
                if b not in e_l:
                    evidence[b] = "L_impossible_by_exhaustive_elimination"
            # step 2: one-library check under the proved factual optimum
            S = fact["cover_ids"]
            rf = []
            for j, (sc, sup) in typed.items():
                rel = {}
                for p, d in sup.items():
                    ok = sorted(t for t in d if t in S)
                    if ok:
                        rel[p] = d[ok[0]]
                rf.append(C.Factor(sc, set(rel), rel, owner=j))
            vals, buckets, _ = C.eliminate(rf, target, self.caps, ctr) if self.one_library else (set(), [], None)
            v2["one_library_bits"] = sorted(vals)
            for b in sorted(vals):
                _, om = C.backtrack(buckets, target, b, rf)
                found[b] = self._witness(q, om, fact["cover"], K, b)
                evidence[b] = "one_library_witness_at_c_min"
            # step 3: exact typed threshold search for open bits
            outside = [fact["obligations"][i] for i in range(self.n) if i not in typed]
            for b in (0, 1):
                if b in found or b not in e_l:
                    continue
                res = self._search(b, K, typed, outside, target, w, v2, minimize=False)
                if res is None:
                    evidence[b] = f"excluded_by_exhaustive_typed_cover_search_at_K={K}"
                else:
                    found[b] = self._lift(q, res, tables, K, b)
                    evidence[b] = "typed_cover_witness"
            if self.diagnostics:
                out["endpoint_minima"] = self._minima(e_l, found, cstar, typed, outside, target, w, q, tables)
        if not found:
            raise SemanticDiscrepancy("legal query on a nonempty class with both endpoints excluded")
        wits = [found[b] for b in sorted(found)]
        out["endpoint_evidence"] = {str(b): evidence.get(b) for b in (0, 1)}
        out["provenance"] = {"exact": True, "outer": False, "mode": mode, "threshold": K, "c_min": cstar,
                             "c_min_proved": True,
                             "method": "typed cone supports; exact weighted set cover (mask DP); "
                                       "exhaustive typed threshold search for open polarities"}
        if len(found) == 2:
            out.update(status="ambiguous", value=None, witnesses=wits)
        else:
            out.update(status="determined", value=wits[0]["endpoint"], witnesses=wits)
        v2["o_path_cpu_s"] = time.process_time() - t0
        return out

    # ------------------------------------------------------------------ typed search
    def _search(self, b, K, typed, outside, target, w, v2, minimize):
        """DFS over visible cone bits.  Threshold mode: first leaf with cover <= K, else None.
        Minimise mode: exact min over all leaves (K ignored); returns best leaf or None."""
        owners = list(typed)
        scopes = [typed[j][0] for j in owners]
        sups = [typed[j][1] for j in owners]
        variables = sorted({v for sc in scopes for v in sc} - {target}, key=lambda v: (v[1], v[0]))
        order = [target] + variables
        where = {v: [(f, sc.index(v)) for f, sc in enumerate(scopes) if v in sc] for v in order}
        solver = CoverSolver(w, self.caps, v2)
        cap = self.caps["minimization_nodes" if minimize else "assignment_nodes"]
        best = [None, None]  # (cost, leaf)
        key = "min_nodes" if minimize else "assignment_nodes"

        def bound(cands):
            obl = [frozenset().union(*(sups[f][p].keys() for p in cands[f])) for f in range(len(owners))]
            upper = None if minimize else K
            if minimize and best[0] is not None:
                upper = best[0] - 1
            cost, chosen = solver.solve(obl + outside, upper=upper)
            return cost, chosen

        def dfs(depth, cands):
            v2[key] = v2.get(key, 0) + 1
            if v2[key] > cap:
                raise ResourceLimit("assignment_search_cap", f"> {cap} partial assignments")
            lb, chosen = bound(cands)
            if lb is None or (not minimize and lb > K) or (minimize and best[0] is not None and lb >= best[0]):
                v2["pruned_lower_bound"] += 1
                return None
            if depth == len(order):
                v2["assignment_leaves"] += 1
                leaf = {"patterns": [cands[f][0] for f in range(len(owners))], "cost": lb,
                        "cover": chosen, "owners": owners, "sups": sups}
                if minimize:
                    if best[0] is None or lb < best[0]:
                        best[0], best[1] = lb, leaf
                    return None
                return leaf
            v = order[depth]
            for val in ((b,) if depth == 0 else (0, 1)):
                nc = list(cands)
                ok = True
                for f, pos in where[v]:
                    nc[f] = [p for p in cands[f] if p[pos] == val]
                    if not nc[f]:
                        ok = False
                        break
                if not ok:
                    v2["pruned_empty_support"] += 1
                    continue
                r = dfs(depth + 1, nc)
                if r is not None:
                    return r
            return None

        res = dfs(0, [list(s) for s in sups])
        return best[1] if minimize else res

    def _lift(self, q, leaf, tables, K, b):
        S = set(leaf["cover"])
        omegas = {}
        for f, j in enumerate(leaf["owners"]):
            d = leaf["sups"][f][leaf["patterns"][f]]
            t = min(t for t in d if t in S)
            omegas[j] = d[t]
        wit = self._witness(q, omegas, frozenset(tables[t] for t in S), K, b)
        if wit["cost"] != leaf["cost"]:
            raise SemanticDiscrepancy(f"lifted witness cost {wit['cost']} != leaf cover cost {leaf['cost']}")
        return wit

    def _minima(self, e_l, found, cstar, typed, outside, target, w, q, tables):
        """Diagnostic exact endpoint minima (m_0, m_1); None = impossible in L."""
        out, st = {}, {"min_nodes": 0, "assignment_leaves": 0, "pruned_empty_support": 0,
                       "pruned_lower_bound": 0}
        for b in (0, 1):
            if b not in e_l:
                out[str(b)] = None
            elif b in found and found[b]["cost"] == cstar:
                out[str(b)] = cstar
            else:
                leaf = self._search(b, None, typed, outside, target, w, st, minimize=True)
                if leaf is None:
                    raise SemanticDiscrepancy("L-possible bit without any cover")
                self._lift(q, leaf, tables, leaf["cost"], b)
                out[str(b)] = leaf["cost"]
        return {"minima": out, "stats": st}
