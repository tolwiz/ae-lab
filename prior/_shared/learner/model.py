"""The class of worlds and the parsed evidence of one input.

Conventions:
  * A table of state size s and total arity r has s*2^r rows.  The row index starts at
    zero, uses q first and folds each input bit left to right (u_1 most significant);
    for a reader of the shared mode bit, that bit is the last (least significant) input.
  * Sources: ("V", j) = y_j, ("H", j) = q_j mod 2 (extension x1 only), ("Z", -1) = shared mode
    bit (extension x2 only, last slot, at most once).
  * Type identity is the labelled tuple (s, r, delta, lambda).  The structural cost of an
    explanation is the sum over its distinct used tables of s + 2(r-1), plus 2 if the shared
    mode is present.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

KIND_RANK = {"V": 0, "H": 1, "Z": 2}
ORIGINS = ("CURRENT", "ANCHOR", "RESET")
MODES = ("L", "O0", "O1")
MODE_DELTA = {"O0": 0, "O1": 1}


class InputError(ValueError):
    """Malformed public input (not a query-level invalidity)."""


class ResourceLimit(RuntimeError):
    """Exact computation would exceed a declared resource cap."""

    def __init__(self, cause: str, detail: str = ""):
        super().__init__(f"{cause}: {detail}")
        self.cause = cause
        self.detail = detail


@dataclass(frozen=True, order=True)
class Table:
    s: int
    r: int
    delta: Tuple[int, ...]
    lam: Tuple[int, ...]

    def cost(self) -> int:
        return self.s + 2 * (self.r - 1)

    def as_list(self):
        return [self.s, self.r, list(self.delta), list(self.lam)]


Source = Tuple[str, int]
Binding = Tuple[Source, ...]


def binding_key(b: Binding):
    return tuple((KIND_RANK[k], j) for k, j in b)


@dataclass(frozen=True)
class Candidate:
    """One local (table, binding) choice for an object."""

    table: Table
    binding: Binding

    @property
    def reads_z(self) -> bool:
        return any(k == "Z" for k, _ in self.binding)

    def sort_key(self):
        # canonical order: (s, r, source tuples, delta rows, lambda rows)
        t = self.table
        return (t.s, t.r, binding_key(self.binding), t.delta, t.lam)


def all_tables(s: int, r: int, cap: int) -> List[Table]:
    rows = s * (2 ** r)
    count = (2 * s) ** rows
    if count > cap:
        raise ResourceLimit("table_enumeration_cap",
                            f"(s={s},r={r}) has {count} raw tables > cap {cap}")
    out = []
    for delta in itertools.product(range(s), repeat=rows):
        for lam in itertools.product((0, 1), repeat=rows):
            out.append(Table(s, r, tuple(delta), tuple(lam)))
    return out


def _bit(x, what):
    if x not in (0, 1) or isinstance(x, bool):
        raise InputError(f"{what}: expected bit 0/1, got {x!r}")
    return x


@dataclass
class Episode:
    start: Tuple[int, ...]
    # each step: (action dict id->bit, readings list of (source, value or None))
    steps: List[Tuple[Dict[int, int], List[Tuple[str, Optional[int]]]]]


@dataclass
class Query:
    qid: str
    origin: str
    target: int
    horizon: int
    actions: List[Dict[int, int]]
    v: Optional[Tuple[int, ...]]
    raw: dict


class Problem:
    """Parsed public configuration + evidence for one fixture."""

    def __init__(self, fx: dict, table_cap: int = 1 << 20):
        self.raw = fx
        self.fid = fx["id"]
        self.levels = sorted({(int(s), int(k)) for s, k in fx["levels"]})
        if not self.levels:
            raise InputError("empty profile")
        for s, k in self.levels:
            if s < 1 or k < 1:
                raise InputError(f"bad level {(s, k)}")
        self.B = [sorted(int(j) for j in bi) for bi in fx["B"]]
        self.n = len(self.B)
        for i, bi in enumerate(self.B):
            for j in bi:
                if j == i or not (0 <= j < self.n):
                    raise InputError(f"bad candidate parent {j} for object {i}")
        self.A = frozenset(int(a) for a in fx["A"])
        self.b = int(fx["b"])
        self.reset_allowed = bool(fx["reset"])
        self.x1 = bool(fx["x1"])
        self.x2 = bool(fx["x2"])
        self.catalogs = fx.get("catalogs")
        self.fixed_bindings = fx.get("bindings")
        self.table_cap = table_cap
        self.candidates: List[List[Candidate]] = [self._object_candidates(i) for i in range(self.n)]
        self.episodes = [self._parse_episode(e, ei) for ei, e in enumerate(fx["episodes"])]
        if not self.episodes:
            raise InputError("no episodes")
        if len(self.episodes) > 1 and not self.reset_allowed:
            # Episode boundaries are resets; a multi-episode tape needs a reset interface.
            raise InputError("multiple episodes in a no-reset interface")
        self.queries = [self._parse_query(q) for q in fx["queries"]]

    # ---------------------------------------------------------------- class
    def _shapes(self, s: int, r: int):
        """Which uses a table of state size s and total arity r admits."""
        nonreader = (s, r) in self.levels
        reader = self.x2 and r >= 2 and (s, r - 1) in self.levels
        return nonreader, reader

    def _ordinary_sources(self, i: int) -> List[Source]:
        srcs = [("V", j) for j in self.B[i]]
        if self.x1:
            srcs += [("H", j) for j in self.B[i]]
        return srcs

    def _check_binding(self, i: int, bnd: Binding, table: Table) -> bool:
        if len(bnd) != table.r:
            return False
        zpos = [p for p, (k, _) in enumerate(bnd) if k == "Z"]
        nonreader, reader = self._shapes(table.s, table.r)
        if zpos:
            if not reader or zpos != [table.r - 1]:
                return False
        elif not nonreader:
            return False
        for k, j in bnd:
            if k == "Z":
                if j != -1 or not self.x2:
                    raise InputError(f"bad Z source {(k, j)}")
                continue
            if k not in ("V", "H"):
                raise InputError(f"unknown source kind {k}")
            if k == "H" and not self.x1:
                raise InputError("H source without X1")
            if j == i or not (0 <= j < self.n):
                raise InputError(f"self/out-of-range binding {(k, j)} for {i}")
        return True

    def _object_tables(self, i: int) -> List[Table]:
        if self.catalogs is not None:
            tabs = []
            for ent in self.catalogs[i]:
                s, r, d, l = ent
                t = Table(int(s), int(r), tuple(int(x) for x in d), tuple(int(x) for x in l))
                rows = t.s * 2 ** t.r
                if len(t.delta) != rows or len(t.lam) != rows:
                    raise InputError(f"catalog row count mismatch for {ent}")
                if any(not (0 <= x < t.s) for x in t.delta):
                    raise InputError(f"catalog successor out of range {ent}")
                for x in t.lam:
                    _bit(x, "catalog lambda")
                nonreader, reader = self._shapes(t.s, t.r)
                if not (nonreader or reader):
                    raise InputError(f"catalog table {ent} outside declared levels/extensions")
                tabs.append(t)
            if len(set(tabs)) != len(tabs):
                raise InputError(f"duplicate catalog table for object {i}")
            return tabs
        shapes = set()
        for s, k in self.levels:
            shapes.add((s, k))
            if self.x2:
                shapes.add((s, k + 1))
        tabs = []
        for s, r in sorted(shapes):
            tabs.extend(all_tables(s, r, self.table_cap))
        return tabs

    def _object_candidates(self, i: int) -> List[Candidate]:
        tabs = self._object_tables(i)
        out = []
        if self.fixed_bindings is not None:
            allowed = [tuple((str(k), int(j)) for k, j in tup) for tup in self.fixed_bindings[i]]
            for t in tabs:
                for bnd in allowed:
                    if self._check_binding(i, bnd, t):
                        out.append(Candidate(t, bnd))
        else:
            ords = self._ordinary_sources(i)
            for t in tabs:
                nonreader, reader = self._shapes(t.s, t.r)
                if nonreader:
                    for bnd in itertools.product(ords, repeat=t.r):
                        out.append(Candidate(t, tuple(bnd)))
                if reader:
                    for bnd in itertools.product(ords, repeat=t.r - 1):
                        out.append(Candidate(t, tuple(bnd) + (("Z", -1),)))
        out = sorted(set(out), key=Candidate.sort_key)
        if not out:
            raise InputError(f"object {i} has an empty local class")
        return out

    def mode_options(self):
        """None = mode absent; otherwise (master, rho) with rho indexed 2*z + y_master."""
        if not self.x2:
            return [None]
        opts = [None]
        for a in range(self.n):
            for rho in itertools.product((0, 1), repeat=4):
                opts.append((a, tuple(rho)))
        return opts

    # ------------------------------------------------------------- evidence
    def _parse_action(self, act, what) -> Dict[int, int]:
        out = {}
        for pair in act:
            j, v = int(pair[0]), _bit(pair[1], what)
            if j in out:
                raise InputError(f"{what}: duplicate clamp on {j}")
            out[j] = v
        return out

    def action_violation(self, act: Dict[int, int]) -> Optional[str]:
        for j in act:
            if j not in self.A:
                return f"object {j} not actuable"
        if len(act) > self.b:
            return f"clamp budget {self.b} exceeded ({len(act)})"
        return None

    def _parse_episode(self, e, ei) -> Episode:
        start = tuple(_bit(x, "start") for x in e["start"])
        if len(start) != self.n:
            raise InputError("start vector length")
        steps = []
        for si, st in enumerate(e["steps"]):
            act = self._parse_action(st["a"], f"episode {ei} step {si}")
            bad = self.action_violation(act)
            if bad:
                raise InputError(f"illegal factual action at episode {ei} step {si}: {bad}")
            rd = []
            if len(st["r"]) != self.n:
                raise InputError("reading vector length")
            for i, (src, val) in enumerate(st["r"]):
                if src == "missing":
                    if val is not None:
                        raise InputError("missing reading with a value")
                    if i in act:
                        raise InputError("clamped coordinate reported missing")
                    rd.append(("missing", None))
                elif src == "sensor":
                    if i in act:
                        raise InputError("clamped coordinate reported as sensor")
                    rd.append(("sensor", _bit(val, "reading")))
                elif src == "action":
                    if i not in act or act[i] != val:
                        raise InputError("action reading disagrees with action record")
                    rd.append(("action", _bit(val, "reading")))
                else:
                    raise InputError(f"unknown reading source {src}")
            steps.append((act, rd))
        return Episode(start, steps)

    def _parse_query(self, q) -> Query:
        acts = []
        for a in q.get("actions", []):
            acts.append(self._parse_action(a, f"query {q.get('id')}"))
        v = q.get("v")
        return Query(str(q["id"]), str(q["origin"]), int(q["target"]), int(q["horizon"]),
                     acts, tuple(v) if v is not None else None, q)

    def query_invalidity(self, q: Query) -> Optional[str]:
        """Schema validation; returns a reason when the query is invalid."""
        if q.origin not in ORIGINS:
            return f"unknown origin {q.origin}"
        if not (0 <= q.target < self.n):
            return "target out of range"
        if q.horizon < 1:
            return "horizon must be >= 1"
        if len(q.actions) != q.horizon:
            return "horizon does not match action count"
        for a in q.actions:
            bad = self.action_violation(a)
            if bad:
                return bad
        if q.origin == "RESET":
            if not self.reset_allowed:
                return "RESET origin in a no-reset interface"
            if q.v is None or len(q.v) != self.n or any(x not in (0, 1) for x in q.v):
                return "malformed RESET visible vector"
        elif q.v is not None:
            return "visible vector supplied for a non-RESET origin"
        return None

    # ----------------------------------------------------------------- cost
    @staticmethod
    def structural_cost(tables, mode_present: bool) -> int:
        return sum(t.cost() for t in set(tables)) + (2 if mode_present else 0)

    def raw_count(self) -> int:
        """Number of raw full explanations (static x factual episode starts), before filtering."""
        modes = self.mode_options()
        E = len(self.episodes)
        total = 0
        for m in modes:
            per_obj = []
            for i in range(self.n):
                c = 0
                for cand in self.candidates[i]:
                    if cand.reads_z and m is None:
                        continue
                    c += cand.table.s ** E
                per_obj.append(c)
            prod = 1
            for c in per_obj:
                prod *= c
            total += prod * (2 ** E if m is not None else 1)
        return total
