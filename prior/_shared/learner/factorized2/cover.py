"""Exact weighted set cover over object obligations (the shared-library cost factor).

Cover(A_0..A_{n-1}) = min_S sum_{t in S} w(t)  s.t.  S intersects every A_i  (empty A_i => +inf).

Algorithm: memoised recursion over the mask U of still-uncovered obligations.
    D(0) = 0,   D(U) = min over raw types t covering a pivot i in U of  w(t) + D(U \\ H_t),
where H_t is t's incidence mask over the obligations.  Any cover contains a type covering the
pivot; choosing it clears all of H_t, and a cleared type never covers a later pivot, so it is never
paid twice.  Induction on |U| proves exactness.  Safe reduction: among types with an identical
incidence mask only a cheapest one (ties: smallest raw id) is retained as the transition label;
the retained label is a real raw identity, so every solution lifts back unchanged.

Only raw identities are used: no observational quotient is applied to types.
"""

from __future__ import annotations

import sys

from .caps import ResourceLimit


class CoverSolver:
    def __init__(self, weights, caps, stats):
        self.w = weights          # raw type id -> integer weight >= 1
        self.caps = caps
        self.stats = stats

    def solve(self, obligations, upper=None):
        """Return (cost, chosen type ids in reconstruction order) or (None, ()) if infeasible.

        ``upper`` (optional) prunes branches whose partial cost already exceeds it; the result is
        then exact whenever the true optimum is <= upper, and None means 'optimum > upper'."""
        n = len(obligations)
        if any(not a for a in obligations):
            return None, ()
        if n == 0:
            return 0, ()
        masks = {}
        for i, a in enumerate(obligations):
            bit = 1 << i
            for t in a:
                masks[t] = masks.get(t, 0) | bit
        cheapest = {}
        for t, m in masks.items():
            cur = cheapest.get(m)
            if cur is None or (self.w[t], t) < (self.w[cur], cur):
                cheapest[m] = t
        choices = [[] for _ in range(n)]
        for m, t in cheapest.items():
            for i in range(n):
                if m >> i & 1:
                    choices[i].append((self.w[t], t, m))
        for c in choices:
            c.sort()
        order = sorted(range(n), key=lambda i: (len(choices[i]), i))
        memo = {}
        cap = self.caps["cover_states"]
        INF = float("inf")
        created = [0]

        def rec(U):
            if U == 0:
                return 0
            hit = memo.get(U)
            if hit is not None:
                return hit[0]
            created[0] += 1                      # count a state when it is first entered
            if created[0] > cap:
                raise ResourceLimit("cover_state_cap", f"> {cap} cover DP states")
            i = next(k for k in order if U >> k & 1)
            best, arg = INF, None
            for w, t, m in choices[i]:
                if upper is not None and w > upper:
                    break
                v = w + rec(U & ~m)
                if v < best:
                    best, arg = v, (t, U & ~m)
            memo[U] = (best, arg)
            return best

        old = sys.getrecursionlimit()
        sys.setrecursionlimit(max(old, 4 * n + 100))
        try:
            full = (1 << n) - 1
            cost = rec(full)
        finally:
            sys.setrecursionlimit(old)
        self.stats["cover_calls"] = self.stats.get("cover_calls", 0) + 1
        self.stats["cover_states"] = self.stats.get("cover_states", 0) + len(memo) + 1
        self.stats["max_cover_states"] = max(self.stats.get("max_cover_states", 0), len(memo) + 1)
        self.stats["max_distinct_masks"] = max(self.stats.get("max_distinct_masks", 0), len(cheapest))
        if cost == INF:
            return None, ()
        chosen, U = [], (1 << n) - 1
        while U:
            t, U = memo[U][1]
            chosen.append(t)
        return int(cost), tuple(chosen)
