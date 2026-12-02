"""Exact global shared-library constraint for O0/O1 (one weighted hitting-set factor).

Each object i offers a set T_i of raw types (labelled tables of its surviving rows).  On the
factorized route the structural cost of a network is the weight of the set U of distinct raw
types it uses (weight s + 2(r-1)); bindings, starts and repeated use are free and the (unread)
mode is absent in every O-admissible network because it costs 2 > Delta.  Any network induces a
hitting set {type of i}; any hitting set S lets every object pick an independently compatible row
of a type in S (objects are independent given the evidence), and the network uses a subset of S.  Hence

    c_min = min { w(S) : S intersects every T_i }        (exact weighted hitting set),

proved here by depth-first branch-and-bound with an admissible lower bound.  The same routine
computes the cheapest completion of a partial library for O query admissibility.
"""

from __future__ import annotations

from .klass import ResourceLimit


def weight(t):
    return t.s + 2 * (t.r - 1)


class HittingSet:
    def __init__(self, caps):
        self.caps = caps
        self.nodes = 0
        self._order = {}            # per type-set sorted order, reused across solves

    def solve(self, sets, budget=None, free=frozenset()):
        """Minimum extra weight X (types outside ``free``) so that free|X hits every set.

        Returns (extra_weight, X) or None if no completion has extra weight <= budget.
        ``budget=None`` means unbounded.  Exhaustive: the result is a proof of optimality."""
        todo = [s for s in {frozenset(s) for s in sets} if not (s & free)]
        if any(not s for s in todo):
            return None
        # each set's types sorted by (weight, type); its minimum weight is an admissible bound
        for s in todo:
            if s not in self._order:
                self._order[s] = sorted(s, key=lambda t: (weight(t), t))
        order = self._order
        minw = {s: weight(order[s][0]) for s in todo}
        limit = float("inf") if budget is None else budget
        best = [None, None]

        def cutoff():
            # a branch is useful only if its final cost could be <= limit and < best
            return limit if best[0] is None else min(limit, best[0] - 1)

        def rec(rem, chosen, cost):
            self.nodes += 1
            if self.nodes > self.caps["library_nodes"]:
                raise ResourceLimit("library_search_cap", f"> {self.caps['library_nodes']} nodes")
            rem = [s for s in rem if not (s & chosen)]
            if not rem:
                if cost <= cutoff():
                    best[0], best[1] = cost, frozenset(chosen)
                return
            if cost + max(minw[s] for s in rem) > cutoff():
                return
            pick = min(rem, key=lambda s: (len(s), minw[s]))
            for t in order[pick]:
                if cost + weight(t) > cutoff():
                    break                     # sorted by weight: no later type can help
                rec(rem, chosen | {t}, cost + weight(t))

        rec(todo, frozenset(), 0)
        if best[1] is None:
            return None
        return best[0], best[1]
