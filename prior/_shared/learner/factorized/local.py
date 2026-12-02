"""Per-object local supports and exact factual filtering (the case where the evidence factorizes).

For each object i and each admissible (raw table, complete ordered binding) row, and for each
factual episode, the support keeps the partial function  initial q -> current q  restricted to
initial states that reproduce every reading of object i so far.  Old visible inputs are the
public record (sensor or action values), so each object is filtered independently; no joint
state, no product over objects is ever formed.  A row dies when its current episode has no
surviving start; an object with no row refutes the whole class.
"""

from __future__ import annotations

from .klass import ResourceLimit


class Row:
    __slots__ = ("table", "binding", "eps", "srcs")

    def __init__(self, table, binding):
        self.table = table
        self.binding = binding
        self.eps = []
        self.srcs = tuple(j for _, j in binding)

    def count(self):
        c = 1
        for d in self.eps:
            c *= len(d)
        return c


class LocalSupports:
    def __init__(self, n, rows, caps):
        self.n = n
        self.caps = caps
        self.rows = [[Row(t, b) for t, b in rs] for rs in rows]
        self.known_y = None
        self.n_episodes = 0
        self.local_checks = 0
        self.tick_log = []          # per tick: live rows and viable (row, start) pairs, before/after

    def _snapshot(self):
        return {"live_rows": sum(len(r) for r in self.rows),
                "viable_row_starts": sum(len(row.eps[-1]) for rs in self.rows for row in rs) if self.n_episodes else 0,
                "per_object_rows": [len(r) for r in self.rows]}

    def start_episode(self, start):
        self.n_episodes += 1
        for rs in self.rows:
            for row in rs:
                row.eps.append({q: q for q in range(row.table.s)})
        self.known_y = list(start)
        self.tick_log.append({"event": "episode_start", "after": self._snapshot()})

    def observe(self, action, readings):
        before = self._snapshot()
        y = self.known_y
        checks = 0
        for i in range(self.n):
            src, val = readings[i]
            test = src == "sensor"
            clamp = action.get(i)
            cache = {}
            live = []
            for row in self.rows[i]:
                u = cache.get(row.srcs)
                if u is None:
                    u = 0
                    for j in row.srcs:
                        u = 2 * u + y[j]
                    cache[row.srcs] = u
                t = row.table
                base = 1 << t.r
                cur = row.eps[-1]
                nd = {}
                for init, q in cur.items():
                    idx = q * base + u
                    checks += 1
                    if test and t.lam[idx] != val:
                        continue
                    nd[init] = t.delta[idx]
                if nd:
                    row.eps[-1] = nd
                    live.append(row)
            self.rows[i] = live
        self.local_checks += checks
        if self.local_checks > self.caps["local_checks"]:
            raise ResourceLimit("local_check_cap", str(self.local_checks))
        self.known_y = [v for _, v in readings]
        self.tick_log.append({"event": "tick", "before": before, "after": self._snapshot(),
                              "local_checks": checks})

    # ------------------------------------------------------------------ summaries
    def empty_objects(self):
        return [i for i, rs in enumerate(self.rows) if not rs]

    def count(self):
        c = 1
        for rs in self.rows:
            c *= sum(row.count() for row in rs)
        return c

    def types(self, i):
        return frozenset(row.table for row in self.rows[i])

    def origins(self, row, origin, v=None):
        """[(origin hidden state, start chosen for the origin episode or None)]"""
        if origin == "CURRENT":
            seen = {}
            for init in sorted(row.eps[-1]):
                q = row.eps[-1][init]
                if q not in seen:
                    seen[q] = init
            return sorted(seen.items())
        if origin == "ANCHOR":
            return [(init, init) for init in sorted(row.eps[0])]
        return [(q, None) for q in range(row.table.s)]

    def origin_visible(self, q, episodes):
        if q.origin == "CURRENT":
            return list(self.known_y)
        if q.origin == "ANCHOR":
            return list(episodes[0]["start"])
        return list(q.v)
