"""Exhaustive reference engine: exact learner and query engine for the whole class of worlds.

Representation:
  * Objects are grouped into **blocks** (components) of a coupling graph.  Two objects share a
    block when some admissible local candidate of one reads the *hidden* readout H of the other
    (extension x1), when a visible reading that one may read is missing (mask), and every
    potential Z reader shares a block with the shared mode (extension x2).  The mode is a
    pseudo-node; if the class has x2 the mode always has a block, possibly with no member objects
    (an unread mode).
  * A block's hypothesis space is an explicit list of live **branches**.  A branch fixes every
    member's local candidate (table, binding) and, for the mode block, the mode option
    (absent, or master and rho).  For every factual episode it holds the exact map
    ``initial joint block state -> current joint block state`` restricted to initial states
    that reproduce every reading so far.  A singleton block with visible-only reads under full
    visibility is exactly the local candidate set (table, binding, initial state).
  * Blocks are conditionally independent given the evidence, so the set of all consistent
    explanations is the Cartesian product over blocks of {branch x per-episode surviving initial
    state}.  Nothing else is assumed independent: once a coupling may exist the block is
    enumerated jointly.
  * Every live branch advances on every factual tick.  Nothing is pruned except by direct
    contradiction with a reading.  A branch dies when its current episode has no surviving state.
  * The O preference couples blocks only through the shared labelled-table library cost.  It is
    handled by an exact global search over block *signatures* (set of labelled tables used,
    mode presence), never by per-block minimisation.

Queries: the target's backward closure under all live potential sources defines the relevant
blocks R.  The engine enumerates every joint (branch tuple over R, origin state) and rolls it out
under the identical action sequence.  For O modes a branch tuple is admissible only if its
signature tuple extends to a global library within c_min + Delta.  Determination requires a
nonempty factual space and a single endpoint over all admissible pairs; ambiguity is reported
with two complete, independently replay-verified witnesses; resource caps yield ``unresolved``.
"""

from __future__ import annotations

import itertools
from typing import Dict, List, Optional, Tuple

from . import replay as scalar
from .model import MODE_DELTA, Problem, Query, ResourceLimit

NA = "NA"  # mode slot of a branch in a block that has no mode

DEFAULT_CAPS = {
    "component_branches": 1 << 22,
    "states_per_branch": 1 << 16,
    "joint_rollout": 1 << 24,
    "global_combos": 1 << 20,
}


class SemanticDiscrepancy(RuntimeError):
    """A witness emitted by the engine failed independent replay: an implementation bug."""


class Branch:
    __slots__ = ("cands", "mode", "eps", "sig")

    def __init__(self, cands, mode, eps, sig):
        self.cands = cands  # tuple of Candidate, aligned with block members
        self.mode = mode    # NA | None (absent) | (master, rho)
        self.eps = eps      # list over episodes of {init_state: current_state}
        self.sig = sig      # (frozenset(tables), mode_present)

    def mode_present(self):
        return self.mode is not NA and self.mode is not None

    def count(self):
        c = 1
        for d in self.eps:
            c *= len(d)
        return c


class Block:
    def __init__(self, members, has_mode):
        self.members = tuple(sorted(members))
        self.pos = {o: k for k, o in enumerate(self.members)}
        self.has_mode = has_mode
        self.branches: List[Branch] = []

    def label(self):
        return {"objects": list(self.members), "mode": self.has_mode}


def _sig(cands, mode):
    present = mode is not NA and mode is not None
    return (frozenset(c.table for c in cands), present)


def _sig_cost(tables, present):
    return sum(t.cost() for t in tables) + (2 if present else 0)


# ----------------------------------------------------------------------------- transition
def step_state(members, pos, cands, mode, state, action, known_y):
    """Engine transition of one joint block state.  Returns (q', y', z', natural outputs).

    ``known_y`` supplies visible values of non-member objects at the old tick; a non-member
    source whose value is unknown is a coupling error (blocks must have been merged)."""
    qs, ys, z = state
    nq = [0] * len(members)
    ny = [0] * len(members)
    for k, i in enumerate(members):
        cand = cands[k]
        row = qs[k]
        for kind, j in cand.binding:
            if kind == "V":
                p = pos.get(j)
                if p is None:
                    bit = known_y[j]
                    if bit is None:
                        raise AssertionError(f"unmerged latent visible source {j}")
                else:
                    bit = ys[p]
            elif kind == "H":
                bit = qs[pos[j]] % 2  # hidden readout q mod 2 of a block member
            else:
                bit = z
            row = row * 2 + bit
        nq[k] = cand.table.delta[row]
        nat = cand.table.lam[row]
        ny[k] = action[i] if i in action else nat
    nz = None
    if mode is not NA and mode is not None:
        a, rho = mode
        p = pos.get(a)
        ya = ys[p] if p is not None else known_y[a]
        if ya is None:
            raise AssertionError("unmerged latent master value")
        nz = rho[2 * z + ya]
    return tuple(nq), tuple(ny), nz


class JointLearner:
    def __init__(self, problem: Problem, caps: Optional[dict] = None):
        self.p = problem
        self.caps = dict(DEFAULT_CAPS)
        if caps:
            self.caps.update(caps)
        self.mode_opts = problem.mode_options()
        self.blocks: List[Block] = []
        self.known_y: Optional[List[Optional[int]]] = None
        self.n_episodes = 0
        self.stats = {"merges": 0, "ticks": 0, "branch_advances": 0, "state_advances": 0}
        self._build_blocks()
        self._global_cache = None

    # ------------------------------------------------------------------ construction
    def _build_blocks(self):
        n = self.p.n
        MODE = n
        parent = list(range(n + 1))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)

        for i in range(n):
            for c in self.p.candidates[i]:
                for kind, j in c.binding:
                    if kind == "H":
                        union(i, j)
                    elif kind == "Z":
                        union(i, MODE)
        groups: Dict[int, List[int]] = {}
        nodes = list(range(n)) + ([MODE] if self.p.x2 else [])
        for x in nodes:
            groups.setdefault(find(x), []).append(x)
        for g in sorted(groups.values(), key=min):
            has_mode = MODE in g
            blk = Block([x for x in g if x != MODE], has_mode)
            self._init_branches(blk)
            self.blocks.append(blk)

    def _init_branches(self, blk: Block):
        lists = [self.p.candidates[i] for i in blk.members]
        modes = self.mode_opts if blk.has_mode else [NA]
        size = len(modes)
        for l in lists:
            size *= len(l)
        if size > self.caps["component_branches"]:
            raise ResourceLimit("component_branch_cap",
                                f"block {blk.members} has {size} raw branches")
        out = []
        for mode in modes:
            for cands in itertools.product(*lists):
                if mode is None and any(c.reads_z for c in cands):
                    continue  # an absent mode supplies no Z binding
                out.append(Branch(tuple(cands), mode, [], _sig(cands, mode)))
        blk.branches = out

    def block_of(self, obj) -> int:
        for k, b in enumerate(self.blocks):
            if obj in b.pos:
                return k
        raise KeyError(obj)

    def mode_block(self) -> Optional[int]:
        for k, b in enumerate(self.blocks):
            if b.has_mode:
                return k
        return None

    # ------------------------------------------------------------------ evidence
    def ingest(self):
        for ep in self.p.episodes:
            self.start_episode(ep.start)
            for act, rd in ep.steps:
                self.observe(act, rd)

    def start_episode(self, start):
        """First episode or a real RESET: fresh, independent hidden starts."""
        self._global_cache = None
        self.n_episodes += 1
        for blk in self.blocks:
            ys = tuple(start[i] for i in blk.members)
            for br in blk.branches:
                ranges = [range(c.table.s) for c in br.cands]
                zs = (0, 1) if br.mode_present() else (None,)
                nst = len(zs)
                for c in br.cands:
                    nst *= c.table.s
                if nst > self.caps["states_per_branch"]:
                    raise ResourceLimit("states_per_branch_cap", f"{nst}")
                d = {}
                for qv in itertools.product(*ranges):
                    for z in zs:
                        st = (tuple(qv), ys, z)
                        d[st] = st
                br.eps.append(d)
        self.known_y = list(start)

    def _merge(self, ka: int, kb: int):
        if ka == kb:
            return ka
        a, b = self.blocks[ka], self.blocks[kb]
        new = Block(a.members + b.members, a.has_mode or b.has_mode)
        size = len(a.branches) * len(b.branches)
        if size > self.caps["component_branches"]:
            raise ResourceLimit("component_branch_cap", f"merge gives {size} branches")
        order = new.members
        src = {o: ("a", a.pos[o]) for o in a.members}
        src.update({o: ("b", b.pos[o]) for o in b.members})

        def comb(sa, sb):
            qa, ya, za = sa
            qb, yb, zb = sb
            qs = tuple((qa if src[o][0] == "a" else qb)[src[o][1]] for o in order)
            ys = tuple((ya if src[o][0] == "a" else yb)[src[o][1]] for o in order)
            z = za if a.has_mode else zb
            return (qs, ys, z)

        out = []
        for ba in a.branches:
            for bb in b.branches:
                cands = tuple((ba.cands if src[o][0] == "a" else bb.cands)[src[o][1]] for o in order)
                mode = ba.mode if a.has_mode else (bb.mode if b.has_mode else NA)
                eps = []
                for da, db in zip(ba.eps, bb.eps):
                    d = {}
                    for ia, ca in da.items():
                        for ib, cb in db.items():
                            d[comb(ia, ib)] = comb(ca, cb)
                    eps.append(d)
                out.append(Branch(cands, mode, eps, _sig(cands, mode)))
        new.branches = out
        lo, hi = sorted((ka, kb))
        self.blocks[lo] = new
        del self.blocks[hi]
        self.stats["merges"] += 1
        return lo

    def _merge_for_latents(self):
        """A missing visible value couples its producer with every potential reader (and mode)."""
        for j, v in enumerate(self.known_y):
            if v is not None:
                continue
            changed = True
            while changed:
                changed = False
                kj = self.block_of(j)
                for k, blk in enumerate(self.blocks):
                    if k == kj:
                        continue
                    needs = False
                    for br in blk.branches:
                        if any(kind == "V" and src == j for c in br.cands for kind, src in c.binding):
                            needs = True
                            break
                        if br.mode_present() and br.mode[0] == j:
                            needs = True
                            break
                    if needs:
                        self._merge(kj, k)
                        changed = True
                        break

    def observe(self, action: Dict[int, int], readings):
        """Incorporate one natural tick with its action record and readings."""
        self._global_cache = None
        self._merge_for_latents()
        self.stats["ticks"] += 1
        for blk in self.blocks:
            members, pos = blk.members, blk.pos
            checks = [(k, readings[i][1]) for k, i in enumerate(members) if readings[i][0] == "sensor"]
            live = []
            for br in blk.branches:
                self.stats["branch_advances"] += 1
                cur = br.eps[-1]
                nd = {}
                for init, st in cur.items():
                    self.stats["state_advances"] += 1
                    nq, ny, nz = step_state(members, pos, br.cands, br.mode, st, action, self.known_y)
                    if all(ny[k] == val for k, val in checks):
                        nd[init] = (nq, ny, nz)
                if nd:
                    br.eps[-1] = nd
                    live.append(br)
            blk.branches = live
        self.known_y = [val if src != "missing" else None for src, val in readings]

    # ------------------------------------------------------------------ global library (O)
    def is_empty(self):
        return any(not blk.branches for blk in self.blocks)

    def total_count(self):
        c = 1
        for blk in self.blocks:
            c *= sum(br.count() for br in blk.branches)
        return c

    def global_library(self):
        """Exact c_min and every block-signature combination with cost <= c_min + 1."""
        if self._global_cache is not None:
            return self._global_cache
        sigs = []
        for blk in self.blocks:
            d = {}
            for bi, br in enumerate(blk.branches):
                ent = d.setdefault(br.sig, [0, bi])
                ent[0] += br.count()
            sigs.append(sorted(d.items(), key=lambda kv: (_sig_cost(*kv[0]), sorted(kv[0][0]), kv[0][1])))
        explored = [0]
        cap = self.caps["global_combos"]

        def dfs(k, tables, present, bound, acc, chosen, collect):
            explored[0] += 1
            if explored[0] > cap:
                raise ResourceLimit("global_library_cap", f"> {cap} partial libraries")
            cost = _sig_cost(tables, present)
            if cost > bound[0]:
                return  # cost is monotone in the union of tables
            if k == len(sigs):
                if collect is None:
                    bound[0] = min(bound[0], cost - 1)  # strict improvement search
                    acc.append(cost)
                else:
                    cnt = 1
                    for (sg, (c, _)) in chosen:
                        cnt *= c
                    collect.append((tuple(sg for sg, _ in chosen), cost, cnt))
                return
            for sg, info in sigs[k]:
                chosen.append((sg, info))
                dfs(k + 1, tables | sg[0], present or sg[1], bound, acc, chosen, collect)
                chosen.pop()

        acc = []
        dfs(0, frozenset(), False, [float("inf")], acc, [], None)
        cmin = min(acc)
        combos = []
        dfs(0, frozenset(), False, [cmin + 1], [], [], combos)
        self._global_cache = {"c_min": cmin, "combos": combos, "sigs": sigs,
                              "partial_libraries_explored": explored[0]}
        return self._global_cache

    # ------------------------------------------------------------------ queries
    def relevant_blocks(self, target) -> List[int]:
        R = {self.block_of(target)}
        frontier = list(R)
        while frontier:
            k = frontier.pop()
            blk = self.blocks[k]
            ext = set()
            for br in blk.branches:
                for c in br.cands:
                    for kind, j in c.binding:
                        if kind in ("V", "H") and j not in blk.pos:
                            ext.add(j)
                if br.mode_present() and br.mode[0] not in blk.pos:
                    ext.add(br.mode[0])
            for j in ext:
                kj = self.block_of(j)
                if kj not in R:
                    R.add(kj)
                    frontier.append(kj)
        return sorted(R)

    def _origins(self, blk: Block, br: Branch, q: Query):
        """List of (origin joint block state, initial state chosen for the origin episode)."""
        if q.origin == "CURRENT":
            return [(cur, init) for init, cur in sorted(br.eps[-1].items())]
        if q.origin == "ANCHOR":
            return [(init, init) for init in sorted(br.eps[0])]
        ys = tuple(q.v[i] for i in blk.members)
        zs = (0, 1) if br.mode_present() else (None,)
        out = []
        for qv in itertools.product(*[range(c.table.s) for c in br.cands]):
            for z in zs:
                out.append(((tuple(qv), ys, z), None))
        return out

    def answer(self, q: Query, mode: str) -> dict:
        bad = self.p.query_invalidity(q)
        if bad:
            return {"status": "invalid_query", "value": None, "reason": bad}
        if self.is_empty():
            dead = [b.label() for b in self.blocks if not b.branches]
            return {"status": "refuted", "value": None,
                    "provenance": {"exact": True, "method": "exhaustive branch filtering",
                                   "empty_blocks": dead}}
        delta = MODE_DELTA.get(mode)
        glob = self.global_library() if delta is not None else None
        threshold = glob["c_min"] + delta if glob else None
        R = self.relevant_blocks(q.target)
        # admissible signature tuples projected onto R, each with one completing full combo
        proj = None
        if glob is not None:
            proj = {}
            for sgt, cost, cnt in glob["combos"]:
                if cost <= threshold:
                    key = tuple(sgt[k] for k in R)
                    proj.setdefault(key, sgt)
        per_block = []
        total = 1
        for k in R:
            blk = self.blocks[k]
            lst = [(bi, self._origins(blk, br, q)) for bi, br in enumerate(blk.branches)]
            per_block.append(lst)
            total *= sum(len(o) for _, o in lst)
        if total > self.caps["joint_rollout"]:
            raise ResourceLimit("joint_rollout_cap", f"{total} joint (branch, origin) pairs")
        members = tuple(o for k in R for o in self.blocks[k].members)
        pos = {o: x for x, o in enumerate(members)}
        mblk = self.mode_block()
        mode_in_R = mblk is not None and mblk in R
        found: Dict[int, tuple] = {}
        enumerated = 0
        for btuple in itertools.product(*per_block):
            brs = [self.blocks[k].branches[bi] for k, (bi, _) in zip(R, btuple)]
            if proj is not None:
                key = tuple(br.sig for br in brs)
                if key not in proj:
                    continue
            cands = tuple(c for br in brs for c in br.cands)
            jmode = NA
            if mode_in_R:
                jmode = brs[R.index(mblk)].mode
            for otuple in itertools.product(*[o for _, o in btuple]):
                enumerated += 1
                qs = tuple(x for (st, _) in otuple for x in st[0])
                ys = tuple(x for (st, _) in otuple for x in st[1])
                z = otuple[R.index(mblk)][0][2] if mode_in_R else None
                st = (qs, ys, z)
                for act in q.actions:
                    nq, ny, nz = step_state(members, pos, cands, jmode, st, act, None)
                    st = (nq, ny, nz)
                e = st[1][pos[q.target]]
                if e not in found:
                    found[e] = (tuple(bi for bi, _ in btuple), tuple(o for o in otuple))
            if len(found) == 2:
                break  # ambiguity established; both witnesses are verified below
        base = {"provenance": {"exact": True, "outer": False, "mode": mode,
                               "method": "exhaustive joint enumeration over relevant blocks; no pruning",
                               "threshold": threshold,
                               "c_min": glob["c_min"] if glob else None,
                               "c_min_proved": True if glob else None},
                "relevant_blocks": [self.blocks[k].label() for k in R],
                "joint_pairs_enumerated": enumerated,
                "joint_pairs_total": total}
        if not found:
            # cannot happen when V is nonempty and the threshold is attained; treat as a bug
            raise SemanticDiscrepancy("nonempty V but no admissible query pair")
        wits = {}
        for e, (bis, otuple) in sorted(found.items()):
            wits[e] = self._witness(q, mode, R, bis, otuple, proj, e, threshold)
        nonempty = self._nonempty_witness(glob)
        base["nonempty_witness"] = nonempty
        base["counts"] = self.counts(mode)
        if len(found) == 1:
            (v,) = found
            base.update({"status": "determined", "value": v, "witnesses": [wits[v]]})
        else:
            base.update({"status": "ambiguous", "value": None, "witnesses": [wits[0], wits[1]]})
        return base

    # ------------------------------------------------------------------ witnesses
    def _assemble(self, choice: Dict[int, Tuple[Branch, Dict[int, tuple]]]):
        n = self.p.n
        objs = [None] * n
        qs_eps = [[None] * n for _ in range(self.n_episodes)]
        zs_eps = [None] * self.n_episodes
        mode = None
        for k, blk in enumerate(self.blocks):
            br, inits = choice[k]
            for x, i in enumerate(blk.members):
                c = br.cands[x]
                objs[i] = {"table": c.table.as_list(), "binding": [list(s) for s in c.binding]}
            if br.mode_present():
                mode = {"master": br.mode[0], "rho": list(br.mode[1])}
            for e in range(self.n_episodes):
                init = inits.get(e)
                if init is None:
                    init = min(br.eps[e])
                for x, i in enumerate(blk.members):
                    qs_eps[e][i] = init[0][x]
                if br.mode_present():
                    zs_eps[e] = init[2]
        eps = []
        for e in range(self.n_episodes):
            d = {"q": qs_eps[e]}
            if mode is not None:
                d["z"] = zs_eps[e]
            eps.append(d)
        return {"objects": objs, "mode": mode, "episodes": eps}

    def _complete_choice(self, fixed: Dict[int, Tuple[Branch, Dict[int, tuple]]], full_sig):
        choice = dict(fixed)
        for k, blk in enumerate(self.blocks):
            if k in choice:
                continue
            br = None
            if full_sig is None:
                br = blk.branches[0]
            else:
                for b in blk.branches:
                    if b.sig == full_sig[k]:
                        br = b
                        break
            choice[k] = (br, {})
        return choice

    def _witness(self, q, mode, R, bis, otuple, proj, endpoint, threshold):
        fixed = {}
        fresh_q = [None] * self.p.n
        fresh_z = None
        oe = {"CURRENT": self.n_episodes - 1, "ANCHOR": 0}.get(q.origin)
        for k, bi, (st, init) in zip(R, bis, otuple):
            blk = self.blocks[k]
            br = blk.branches[bi]
            fixed[k] = (br, {oe: init} if oe is not None else {})
            if q.origin == "RESET":
                for x, i in enumerate(blk.members):
                    fresh_q[i] = st[0][x]
                if br.mode_present():
                    fresh_z = st[2]
        full_sig = None
        if proj is not None:
            full_sig = proj[tuple(fixed[k][0].sig for k in R)]
        choice = self._complete_choice(fixed, full_sig)
        ex = self._assemble(choice)
        wit = {"query_id": q.qid, "endpoint": endpoint, "explanation": ex,
               "cost": scalar.cost(ex)}
        if q.origin == "RESET":
            # objects outside R are irrelevant to the endpoint; give them their first fresh state
            for i in range(self.p.n):
                if fresh_q[i] is None:
                    fresh_q[i] = 0
            fo = {"q": fresh_q}
            if ex["mode"] is not None:
                fo["z"] = fresh_z if fresh_z is not None else 0
            wit["fresh_origin"] = fo
        ok, why = scalar.verify_witness(self.p.raw, q.raw, wit, threshold)
        if not ok:
            raise SemanticDiscrepancy(f"query {q.qid} witness for {endpoint} failed replay: {why}")
        wit["replay_verified"] = True
        return wit

    def _nonempty_witness(self, glob):
        full_sig = None
        if glob is not None:
            best = min(glob["combos"], key=lambda t: t[1])
            full_sig = best[0]
        ex = self._assemble(self._complete_choice({}, full_sig))
        ok, why, _ = scalar.replay(self.p.raw, ex)
        bad = scalar.membership_violations(self.p.raw, ex)
        if not ok or bad:
            raise SemanticDiscrepancy(f"nonempty witness failed: {why} {bad}")
        c = scalar.cost(ex)
        if glob is not None and c != glob["c_min"]:
            raise SemanticDiscrepancy(f"optimum witness cost {c} != c_min {glob['c_min']}")
        return {"explanation": ex, "cost": c, "replay_verified": True}

    # ------------------------------------------------------------------ reporting
    def counts(self, mode):
        out = {"factual_explanations_L": self.total_count()}
        if mode in MODE_DELTA:
            g = self.global_library()
            thr = g["c_min"] + MODE_DELTA[mode]
            out["factual_explanations_mode"] = sum(c for _, cost, c in g["combos"] if cost <= thr)
        else:
            out["factual_explanations_mode"] = out["factual_explanations_L"]
        return out

    def structure(self):
        return {"blocks": [dict(b.label(), live_branches=len(b.branches),
                                factual_explanations=sum(br.count() for br in b.branches))
                           for b in self.blocks],
                "n_blocks": len(self.blocks),
                "max_block_objects": max(len(b.members) for b in self.blocks),
                "live_branches": sum(len(b.branches) for b in self.blocks),
                **self.stats}

    def enumerate_explanations(self, limit):
        """All complete factual explanations (wire format), if at most ``limit``."""
        if self.is_empty():
            return []
        if self.total_count() > limit:
            return None
        per_block = []
        for blk in self.blocks:
            opts = []
            for br in blk.branches:
                for inits in itertools.product(*[sorted(d) for d in br.eps]):
                    opts.append((br, dict(enumerate(inits))))
            per_block.append(opts)
        out = []
        for combo in itertools.product(*per_block):
            ex = self._assemble(dict(enumerate(combo)))
            out.append(ex)
        return out
