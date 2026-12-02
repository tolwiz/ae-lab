"""Exact factorized engine, with an explicitly charged exhaustive fallback.

Route per input, decided on the declaration and the evidence before inference:
  factorized            per-object local supports + cone/variable-elimination queries +
                        exact global hitting-set library for O0/O1;
  fallback_enumerative  the exhaustive joint engine (`learner.joint`; coupled or masked classes),
                        run in the same process and budget and tracked separately.

Query evidence contract: a determination carries one complete, independently replayed admissible
witness (which also proves nonemptiness); an ambiguity carries two opposite ones; O answers carry
the proved c_min.  ``refuted`` means a proved empty factual class.  Any declared cap yields
``unresolved`` with its cause, never a value.
"""

from __future__ import annotations

import itertools

from . import cone as C
from .klass import DEFAULT_CAPS, ResourceLimit, classify, classify_public, object_rows
from .library import HittingSet, weight
from .local import LocalSupports

from .. import replay as scalar   # independent interpreter used for every witness

MODE_DELTA = {"O0": 0, "O1": 1}


class SemanticDiscrepancy(RuntimeError):
    pass


class Query:
    def __init__(self, raw):
        self.raw = raw
        self.qid = raw["id"]
        self.origin = raw["origin"]
        self.target = int(raw["target"])
        self.horizon = int(raw["horizon"])
        self.actions = [{int(j): int(v) for j, v in a} for a in raw["actions"]]
        self.v = tuple(raw["v"]) if raw.get("v") is not None else None


def _new_counters():
    return {"cone_objects": 0, "cone_factor_objects": 0, "cone_variables": 0,
            "cone_depth_objects": {}, "local_origin_options": 0, "local_consistency_checks": 0,
            "factor_tuples_total": 0, "max_factor_tuples": 0, "join_operations": 0,
            "max_join_tuples": 0, "eliminated_variables": 0, "library_sets_considered": 0,
            "library_sets_maximal": 0, "library_nodes": 0, "csp_runs": 0,
            "library_search_nodes": 0, "library_conflicts": 0,
            "global_network_combinations_explored": 0}


class FactorizedLearner:
    def __init__(self, fx, caps=None):
        """``fx`` is the input after intake; only its declaration and tape are used."""
        self.fx = fx
        self.caps = dict(DEFAULT_CAPS, **(caps or {}))
        self.n = len(fx["B"])
        self.route_reasons = classify_public(fx)
        self.route = "factorized" if not self.route_reasons else "fallback_enumerative"
        self.fallback = None
        self.local = None
        self._lib = None
        self.ingest_counters = {}
        if self.route == "factorized":
            rows = [object_rows(fx, i, self.caps) for i in range(self.n)]
            assert not classify(fx, rows), "public classification disagrees with rows"
            self.local = LocalSupports(self.n, rows, self.caps)
            self.ingest_counters["initial_rows_per_object"] = [len(r) for r in rows]
        self.mode_unread = bool(fx["x2"]) and self.route == "factorized"
        self.o_search = "maximal"   # "conflict" selects the experimental search (not verified)

    # ------------------------------------------------------------------ evidence
    def ingest(self):
        if self.route != "factorized":
            from ..joint import JointLearner
            from ..model import Problem
            # guard the enumerative fallback before it materialises its class (estimate only)
            fb = dict(self.caps, rows_per_object=self.caps["fallback_rows_per_object"])
            est = [object_rows(self.fx, i, fb, estimate_only=True) for i in range(self.n)]
            if sum(est) > self.caps["fallback_rows_total"]:
                raise ResourceLimit("fallback_class_cap", f"{sum(est)} candidate rows > {self.caps['fallback_rows_total']}")
            view = dict(self.fx, queries=[])
            self.fallback = JointLearner(Problem(view))
            self.fallback.ingest()
            return
        for ep in self.fx["episodes"]:
            self.local.start_episode(ep["start"])
            for st in ep["steps"]:
                self.local.observe({int(j): int(v) for j, v in st["a"]}, st["r"])
        self.ingest_counters.update(
            local_checks=self.local.local_checks,
            final_rows_per_object=[len(r) for r in self.local.rows],
            factual_explanations=self.count(),
            tick_log=self.local.tick_log)

    def count(self):
        if self.local.empty_objects():
            return 0
        c = self.local.count()
        if self.mode_unread:
            E = self.local.n_episodes
            c *= 1 + self.n * 16 * 2 ** E   # absent, or any master x 16 maps x z start per episode
        return c

    # ------------------------------------------------------------------ library (O)
    def library(self):
        if self._lib is None:
            hs = HittingSet(self.caps)
            sets = [self.local.types(i) for i in range(self.n)]
            res = hs.solve(sets)
            if res is None:
                raise SemanticDiscrepancy("nonempty class without a library")
            cost, cover = res
            self._lib = {"c_min": cost, "cover": cover, "nodes": hs.nodes,
                         "distinct_types": len(set().union(*sets)),
                         "distinct_type_sets": len(set(sets))}
        return self._lib

    # ------------------------------------------------------------------ queries
    def answer(self, qraw, mode):
        q = Query(qraw)
        if self.route != "factorized":
            return self._fallback_answer(q, mode)
        ctr = _new_counters()
        out = {"route": "factorized", "counters": ctr}
        empty = self.local.empty_objects()
        if empty:
            out.update(status="refuted", value=None,
                       provenance={"exact": True, "method": "per-object local filtering",
                                   "objects_without_rows": empty})
            return out
        delta = MODE_DELTA.get(mode)
        lib = self.library() if delta is not None else None
        thr = lib["c_min"] + delta if lib else None
        if lib:
            ctr["library_nodes"] += lib["nodes"]
            out["c_min"] = lib["c_min"]
            out["threshold"] = thr
        live_sources = [sorted({k for row in rs for k in row.srcs}) for rs in self.local.rows]
        need, clamp = C.needed_bits(q, live_sources)
        y0 = self.local.origin_visible(q, self.fx["episodes"])
        fobjs = sorted(j for j, ts in need.items() if any((j, t) not in clamp for t in ts))
        ctr["cone_objects"] = len(need)
        ctr["cone_factor_objects"] = len(fobjs)
        ctr["cone_variables"] = sum(1 for j in need for t in need[j] if (j, t) not in clamp)
        for j, ts in need.items():
            ctr["cone_depth_objects"][str(q.horizon - max(ts))] = ctr["cone_depth_objects"].get(
                str(q.horizon - max(ts)), 0) + 1
        target_var = (q.target, q.horizon)
        found = {}
        if target_var in clamp:
            e = clamp[target_var]
            libset = lib["cover"] if lib else None
            found[e] = self._witness(q, {}, libset, thr, None)
        elif lib is None:
            self._run_csp(q, fobjs, need, clamp, live_sources, y0, None, ctr, found, thr)
        elif self.o_search == "conflict":
            # experimental exact alternative; not the verified path
            for b in (0, 1):
                w = self._o_endpoint(b, q, fobjs, need, clamp, live_sources, y0, thr, ctr)
                if w is not None:
                    found[b] = w
        else:
            # verified path: subset-maximal admissible cone libraries, one CSP each
            for S, completion in self._admissible_libraries(fobjs, lib, thr, ctr):
                self._run_csp(q, fobjs, need, clamp, live_sources, y0, S, ctr, found, thr, completion)
                if len(found) == 2:
                    break
        if not found:
            raise SemanticDiscrepancy("nonempty class but no admissible endpoint")
        out["provenance"] = {"exact": True, "outer": False, "mode": mode, "threshold": thr,
                             "c_min": lib["c_min"] if lib else None, "c_min_proved": bool(lib),
                             "method": "per-object supports; cone variable elimination" +
                                       ("; exact hitting-set library" if lib else "")}
        wits = [found[e] for e in sorted(found)]
        if len(found) == 1:
            out.update(status="determined", value=wits[0]["endpoint"], witnesses=wits)
        else:
            out.update(status="ambiguous", value=None, witnesses=wits)
        return out

    def _origins_fn(self, q):
        return lambda row: self.local.origins(row, q.origin)

    def _run_csp(self, q, fobjs, need, clamp, live_sources, y0, S, ctr, found, thr, completion=None):
        ctr["csp_runs"] += 1
        factors = []
        for j in fobjs:
            rows_j = self.local.rows[j] if S is None else [r for r in self.local.rows[j] if r.table in S]
            ctr["local_origin_options"] += sum(len(self.local.origins(r, q.origin)) for r in rows_j)
            factors.append(C.build_factor(j, rows_j, self._origins_fn(q), need[j], clamp,
                                          live_sources[j], y0, self.caps, ctr))
        target_var = (q.target, q.horizon)
        vals, buckets, _ = C.eliminate(factors, target_var, self.caps, ctr)
        libset = None if S is None else (S | completion)
        for e in sorted(vals):
            if e in found:
                continue
            _, omegas = C.backtrack(buckets, target_var, e, factors)
            found[e] = self._witness(q, omegas, libset, thr, e)

    def _o_endpoint(self, b, q, fobjs, need, clamp, live_sources, y0, thr, ctr):
        """Exact search for an O-admissible network with endpoint b (None if none exists).

        Node = a set X of excluded cone types.  Solve the cone CSP over the affordable types not
        in X; if b is impossible the node is closed.  Otherwise take the witness, let U be the raw
        types its factor objects use, and test U plus the cheapest outside completion against the
        threshold.  If it fails, every admissible library S must omit some t in U (else U with
        S's completion would be admissible), so branching on X|{t} for t in U is complete."""
        Tc = {j: self.local.types(j) for j in fobjs}
        afford = {t for T in Tc.values() for t in T if weight(t) <= thr}
        outside = [self.local.types(i) for i in range(self.n) if i not in Tc]
        hs = HittingSet(self.caps)
        cache = {}
        target_var = (q.target, q.horizon)
        stack, seen = [frozenset()], set()
        try:
            while stack:
                X = stack.pop()
                if X in seen:
                    continue
                seen.add(X)
                ctr["library_search_nodes"] += 1
                if ctr["library_search_nodes"] > self.caps["library_sets"]:
                    raise ResourceLimit("library_search_cap", f"> {self.caps['library_sets']} O-search nodes")
                allowed = afford - X
                factors = []
                feasible = True
                for j in fobjs:
                    key = (j, frozenset(Tc[j] & allowed))
                    if not key[1]:
                        feasible = False
                        break
                    if key not in cache:
                        rows_j = [r for r in self.local.rows[j] if r.table in allowed]
                        ctr["local_origin_options"] += sum(len(self.local.origins(r, q.origin)) for r in rows_j)
                        cache[key] = C.build_factor(j, rows_j, self._origins_fn(q), need[j], clamp,
                                                    live_sources[j], y0, self.caps, ctr)
                    factors.append(cache[key])
                if not feasible:
                    continue
                ctr["csp_runs"] += 1
                vals, buckets, _ = C.eliminate(factors, target_var, self.caps, ctr)
                if b not in vals:
                    continue
                _, omegas = C.backtrack(buckets, target_var, b, factors)
                U = frozenset(omegas[j][0].table for j in fobjs)
                cU = sum(weight(t) for t in U)
                if cU <= thr:
                    comp = hs.solve(outside, budget=thr - cU, free=U)
                    if comp is not None:
                        return self._witness(q, omegas, U | comp[1], thr, b)
                ctr["library_conflicts"] += 1
                for t in sorted(U, key=lambda t: (-weight(t), t), reverse=True):
                    stack.append(X | {t})
            return None
        finally:
            ctr["library_nodes"] += hs.nodes

    def _admissible_libraries(self, fobjs, lib, thr, ctr):
        """Yield the subset-maximal admissible cone libraries S (with a cheapest completion)."""
        Tc = {j: self.local.types(j) for j in fobjs}
        types = sorted({t for T in Tc.values() for t in T if weight(t) <= thr}, key=lambda t: (weight(t), t))
        outside = [self.local.types(i) for i in range(self.n) if i not in Tc]
        hs = HittingSet(self.caps)
        memo = {}

        def valid(S):
            if S in memo:
                return memo[S]
            cost = sum(weight(t) for t in S)
            ok = None
            if cost <= thr and all(Tc[j] & S for j in fobjs):
                r = hs.solve(outside, budget=thr - cost, free=S)
                if r is not None:
                    ok = r[1]
            memo[S] = ok
            return ok

        cands = []

        def rec(start, S, cost):
            # every node is one distinct subset of cone types within the budget
            ctr["library_sets_considered"] += 1
            if ctr["library_sets_considered"] > self.caps["library_sets"]:
                raise ResourceLimit("library_set_cap", f"> {self.caps['library_sets']} cone libraries")
            if S and valid(frozenset(S)) is not None:
                cands.append(frozenset(S))
            for k in range(start, len(types)):
                w = weight(types[k])
                if cost + w > thr:
                    break                      # types are sorted by weight
                S.append(types[k])
                rec(k + 1, S, cost + w)
                S.pop()

        if not fobjs:
            yield frozenset(), lib["cover"]
            return
        rec(0, [], 0)
        ctr["library_nodes"] += hs.nodes
        def extendable(S):
            room = thr - sum(weight(t) for t in S)
            for t in types:
                if weight(t) > room:
                    break
                if t not in S and valid(S | {t}) is not None:
                    return True
            return False

        maximal = [S for S in cands if not extendable(S)]
        ctr["library_sets_maximal"] = len(maximal)
        for S in maximal:
            yield S, memo[S]

    # ------------------------------------------------------------------ witnesses
    def _witness(self, q, omegas, libset, thr, endpoint_claim):
        """Complete a cone assignment to a full factual explanation and replay it independently."""
        origin_ep = {"CURRENT": self.local.n_episodes - 1, "ANCHOR": 0}.get(q.origin)
        objs, starts = [], []
        fresh_q = []
        for i in range(self.n):
            if i in omegas:
                row, oq, oinit = omegas[i]
            else:
                pool = self.local.rows[i] if libset is None else [r for r in self.local.rows[i] if r.table in libset]
                if not pool:
                    raise SemanticDiscrepancy(f"library completion has no row for object {i}")
                row = pool[0]
                oq, oinit = (None, None)
            objs.append({"table": row.table.as_list(), "binding": [list(b) for b in row.binding]})
            st = []
            for e in range(self.local.n_episodes):
                if e == origin_ep and oinit is not None:
                    st.append(oinit)
                else:
                    st.append(min(row.eps[e]))
            starts.append(st)
            fresh_q.append(oq if (q.origin == "RESET" and oq is not None) else 0)
        ex = {"objects": objs, "mode": None,
              "episodes": [{"q": [starts[i][e] for i in range(self.n)]} for e in range(self.local.n_episodes)]}
        e_real = scalar.rollout(self.fx, ex, q.raw, {"q": fresh_q} if q.origin == "RESET" else None)
        wit = {"query_id": q.qid, "endpoint": e_real, "explanation": ex, "cost": scalar.cost(ex)}
        if q.origin == "RESET":
            wit["fresh_origin"] = {"q": fresh_q}
        if endpoint_claim is not None and e_real != endpoint_claim:
            raise SemanticDiscrepancy(f"{q.qid}: cone witness replays to {e_real}, claimed {endpoint_claim}")
        ok, why = scalar.verify_witness(self.fx, q.raw, wit, thr)
        if not ok:
            raise SemanticDiscrepancy(f"{q.qid}: witness failed independent replay: {why}")
        wit["replay_verified"] = True
        return wit

    # ------------------------------------------------------------------ fallback
    def _fallback_answer(self, q, mode):
        p = self.fallback.p
        oq = p._parse_query(q.raw)
        r = self.fallback.answer(oq, mode)
        res = {"route": "fallback_enumerative", "fallback_reasons": self.route_reasons,
               "status": r["status"], "value": r.get("value"),
               "c_min": (r.get("provenance") or {}).get("c_min"),
               "threshold": (r.get("provenance") or {}).get("threshold"),
               "witnesses": r.get("witnesses", []), "provenance": r.get("provenance"),
               "counters": {"global_network_combinations_explored": r.get("joint_pairs_enumerated"),
                            "joint_pairs_total": r.get("joint_pairs_total"),
                            "fallback_blocks": [b.label() for b in self.fallback.blocks],
                            "fallback_live_branches": sum(len(b.branches) for b in self.fallback.blocks)}}
        return res
