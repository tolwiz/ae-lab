"""Versioned incremental learner sessions with enforced operation ownership.

The fixed-history inference is the unchanged second factorized engine (`learner.factorized2`).
This module only decides WHICH committed history an answer is computed on and WHEN a new history
becomes visible.

Supported API (``open_session`` returns the only supported handle)
-----------------------------------------------------------------
  extend_tick(actions, readings, *, base_version, base_digest=None, request_id=None) -> receipt
  extend_reset(start, *, base_version, base_digest=None, request_id=None)            -> receipt
  rebuild(new_fx, *, base_version, base_digest=None, request_id=None)                -> receipt
  retry_pending(op_id, *, base_version) -> receipt        discard_pending(op_id) -> status
  cancel(op_id) -> cancel result                         set_caps(caps) -> status
  answer(query, mode) -> answer                          status() / operation(...) / committed_fixture()
  cache_checkpoint() -> opaque token                     cache_restore(token)
  rebuild_committed() / recover_abandoned() / diagnostics() / inject_fault(...) (test-only)
Every returned value is a freshly built JSON-like object (or an opaque token holding only
immutable scalars); no return value aliases session state.  The handle object has no instance
state: the session core is reachable only through function closures (reflective access to Python
internals is outside the threat model).

Invariants (enforced, not assumed)
----------------------------------
I1 one operation at a time: every state-changing call and every answer holds the session gate, an
   atomic test-and-set (dict.setdefault).  A second call while it is held -- from a callback, a
   signal handler, a trace function or another thread -- is rejected: updates/discard/retry/caps
   raise ``SessionBusy`` (never accepted); answers return non-certifying ``unresolved: session_busy``.
   Only ``status``, ``operation``, ``committed_fixture``, ``diagnostics``, ``recover_abandoned``
   (reports ``owner_alive``) and ``cancel`` run during an operation; they read one immutable state
   reference (``cancel`` also takes the publication lock).  A gate whose owner frame no longer exists
   (an interruption skipped its release) is taken over by the next caller, and any in-progress
   marker it left becomes a failed attempt (cause ``abandoned``); by I1 no attempt can then be running.
I2 acceptance is one store of an immutable state holding the operation record (op id, request id,
   canonical update BYTES, base version and digest, attempt).  The pipeline decodes its own private
   copy of those bytes; nothing it reads is reachable by a caller.
I3 commit is one store, made under the publication lock, and only if the state is still exactly the
   accepted state and the attempt's authority has not been revoked (``cancel``).  A failed,
   cancelled or interrupted attempt stores a failed pending record (or leaves the in-progress
   marker); it can never publish.  Versions form a chain: each version names its parent op.
I4 while an operation is pending (in progress, failed, or abandoned) no answer certifies.
I5 published engine shells are never mutated: answers run on a shallow shadow and publish their
   caches as a new shell of the SAME version by one store after completing.
I6 every answer and witness carries session id, history version and digest, class digest, the
   commit op id, mode, threshold, query id and query digest.
"""

from __future__ import annotations

import copy
import hashlib
import itertools
import json
import os
import threading
import types
import weakref
from collections import namedtuple

from learner.factorized2.caps import ResourceLimit
from learner.factorized2.engine import FactorizedLearner2
from learner.factorized.klass import classify_public
from learner.factorized.local import LocalSupports, Row
from learner import replay as scalar
from learner import intake

VERSION = "session-2"



def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _sha(s):
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


def _detach(x):
    """A fresh plain-JSON copy (exact JSON types; no object shared with ``x``)."""
    return json.loads(json.dumps(x))


def history_digest(fx):
    """Digest of the declaration and the complete factual tape (queries excluded)."""
    return _sha(_canon({k: v for k, v in fx.items() if k != "queries"}))


def class_digest(fx):
    """Digest of the hypothesis-class declaration alone (everything but the tape and the queries)."""
    return _sha(_canon({k: v for k, v in fx.items() if k not in ("queries", "episodes")}))


# ------------------------------------------------------------------------------ exceptions
class UpdateRejected(RuntimeError):
    """The request was NOT accepted; the session is unchanged.  ``receipt`` is a detached dict."""

    def __init__(self, code, detail, session_id, committed_version, committed_digest, request_id=None):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.receipt = {"status": "rejected", "code": code, "detail": detail, "session_id": session_id,
                        "request_id": request_id, "committed_version": committed_version,
                        "committed_digest": committed_digest, "accepted": False, "certifying": False}


class UpdateConflict(UpdateRejected):
    pass


class SessionBusy(UpdateRejected):
    pass


class InvalidRequest(UpdateRejected):
    pass


class _Cancelled(Exception):
    pass


class _OwnershipLost(Exception):
    pass


# ------------------------------------------------------------------------------ engine helpers
class VersionedEngine(FactorizedLearner2):
    """An engine bound to one history version; its in-place extension methods are disabled."""

    def extend_tick(self, *a, **k):
        raise RuntimeError("in-place evidence update disabled")

    def extend_reset(self, *a, **k):
        raise RuntimeError("in-place evidence update disabled")


CACHE_FIELDS = ("_lib", "_ids", "_fact")


def supports_fingerprint(eng):
    """Structural digest of the evidence-derived state: tape, route, per-object supports (rows,
    every per-episode start map, visible vector, counters, the complete tick log) or the fallback's
    blocks, branches and complete episode maps.  Lazy caches are excluded (see I5)."""
    h = hashlib.sha256()
    h.update(_canon([eng.route, history_digest(eng.fx)]).encode())
    if eng.local is not None:
        L = eng.local
        h.update(_canon([L.known_y, L.n_episodes, L.local_checks, L.tick_log]).encode())
        for rs in L.rows:
            h.update(b"|")
            for r in rs:
                h.update(repr((r.table.s, r.table.r, r.table.delta, r.table.lam, r.binding,
                               [sorted(d.items()) for d in r.eps])).encode())
    if eng.fallback is not None:
        fb = eng.fallback
        h.update(repr((fb.known_y, fb.n_episodes,
                       [(b.label(), len(b.branches),
                         [sorted(map(repr, d.items())) for br in b.branches for d in br.eps])
                        for b in fb.blocks])).encode())
    return h.hexdigest()


def _clone_local(L):
    """Copy-on-write clone: new Row and list objects; episode maps shared (LocalSupports never
    mutates an episode map in place: it rebinds ``row.eps[-1]`` and appends to ``row.eps``)."""
    M = LocalSupports.__new__(LocalSupports)
    M.n, M.caps = L.n, L.caps
    rows = []
    for rs in L.rows:
        nrs = []
        for r in rs:
            c = Row.__new__(Row)
            c.table, c.binding, c.srcs = r.table, r.binding, r.srcs
            c.eps = list(r.eps)
            nrs.append(c)
        rows.append(nrs)
    M.rows = rows
    M.known_y = None if L.known_y is None else list(L.known_y)
    M.n_episodes = L.n_episodes
    M.local_checks = L.local_checks
    M.tick_log = list(L.tick_log)
    return M


def _clone_engine(E, new_fx):
    F = copy.copy(E)
    F.fx = new_fx
    F.local = _clone_local(E.local)
    F.caps = dict(E.caps)
    F.local.caps = F.caps
    F.ingest_counters = {k: v for k, v in E.ingest_counters.items() if k != "tick_log"}
    F._lib = F._ids = F._fact = None
    F.fallback = None
    return F


def _shadow(E):
    """A shell for one answer: shares the (never mutated) supports, owns its cache attributes."""
    S = copy.copy(E)
    if E.fallback is not None:
        S.fallback = copy.copy(E.fallback)
    return S


def _cache_ids(E):
    return tuple(id(getattr(E, f)) for f in CACHE_FIELDS) + \
        ((id(E.fallback._global_cache),) if E.fallback is not None else ())


# ------------------------------------------------------------------------------ records
# Internal immutable records.  ``engine`` (in _Version) and ``auth`` (in _Pending) are the only
# mutable referents and are never handed out.
_Version = namedtuple("_Version", "version digest class_digest fx engine op_id parent_op_id epoch "
                                  "fingerprint receipt")
_Pending = namedtuple("_Pending", "op_id request_id kind update_bytes update_digest base_version "
                                  "base_digest attempt status cause rollback auth")
_State = namedtuple("_State", "committed pending poisoned ledger cfg")
_Cfg = namedtuple("_Cfg", "caps_json o_method diagnostics one_library")
_OpRecord = namedtuple("_OpRecord", "op_id request_id kind update_digest base_version base_digest "
                                    "state attempts cause receipt_json")


class _Authority:
    """The commit authority of ONE attempt.  Revocation is final."""
    __slots__ = ("op_id", "attempt", "revoked")

    def __init__(self, op_id, attempt):
        self.op_id, self.attempt, self.revoked = op_id, attempt, False


class _Owner:
    __slots__ = ("kind", "thread", "__weakref__")

    def __init__(self, kind):
        self.kind, self.thread = kind, threading.get_ident()


UPDATE_POINTS = ("begin", "after_tape", "after_intake", "after_classify", "after_clone",
                 "mid_filter", "after_filter", "after_prepare", "before_commit")
NON_CERT = "unresolved"


def _frozen(d):
    return types.MappingProxyType(d)


class _Core:
    """Session state machine.  Never returned to callers (see ``open_session``)."""

    def __init__(self, fx, caps=None, o_method="cover", diagnostics=False, one_library=True,
                 prepare_factual=False, verify_rollback=True, paranoid=False):
        self.pins = {}
        self.pins_digest = _sha(_canon(self.pins))
        self.session_id = os.urandom(16).hex()
        self.prepare_factual = bool(prepare_factual)
        self.verify_rollback = bool(verify_rollback)
        self.paranoid = bool(paranoid)
        self._gate = {}
        self._pub = threading.Lock()
        self._recover_lock = threading.Lock()
        self._seq = itertools.count(1)
        self._ckpt_seq = itertools.count(1)
        self._ckpt = None
        self._fault = None
        self.abandoned_gates = 0
        fx = _detach(fx)
        intake.validate_fixture(fx)
        cfg = _Cfg(_canon(dict(caps or {})), o_method, bool(diagnostics), bool(one_library))
        eng = self._fresh_engine(fx, cfg)
        v0 = self._version(0, eng, "genesis:" + self.session_id, None, 0, None)
        self._S = _State(v0, None, None, _frozen({}), cfg)

    # -------------------------------------------------------------- construction helpers
    def _fresh_engine(self, fx, cfg):
        eng = VersionedEngine(fx, caps=json.loads(cfg.caps_json), o_method=cfg.o_method,
                              diagnostics=cfg.diagnostics, one_library=cfg.one_library)
        eng.ingest()
        return eng

    def _version(self, k, eng, op_id, parent_op_id, epoch, receipt):
        return _Version(k, history_digest(eng.fx), class_digest(eng.fx), eng.fx, eng, op_id, parent_op_id,
                        epoch, supports_fingerprint(eng) if self.verify_rollback else None, receipt)

    def _reject(self, cls, code, detail, request_id=None):
        c = self._S.committed
        return cls(code, detail, self.session_id, c.version, c.digest, request_id)

    # -------------------------------------------------------------- the gate (I1)
    def _acquire(self, kind):
        tok = _Owner(kind)
        ref = weakref.ref(tok)
        cur = self._gate.setdefault("owner", ref)
        if cur is not ref:
            if cur() is not None or not self._take_over(cur, ref):
                raise self._reject(SessionBusy, "session_busy", "another session operation is executing")
        self._mark_abandoned()          # gate held: no attempt can be running (I1)
        return tok

    def _take_over(self, dead, ref):
        """The gate is held by an owner whose frame no longer exists (an interruption skipped the
        release).  No code can still execute as that owner, so the gate is taken over -- once, under
        a non-blocking lock (a re-entrant or concurrent second taker is simply busy)."""
        if not self._recover_lock.acquire(blocking=False):
            return False
        try:
            if self._gate.get("owner") is dead and dead() is None:
                self._gate["owner"] = ref
                self.abandoned_gates += 1
                return True
            return False
        finally:
            self._recover_lock.release()

    def _mark_abandoned(self):
        """Gate held: an in-progress marker whose attempt can no longer run becomes a failed attempt."""
        S = self._S
        if S.pending is not None and S.pending.status == "in_progress":
            rb = {"checked": False, "verified": None}
            poisoned = S.poisoned
            if self.verify_rollback:
                ok = supports_fingerprint(S.committed.engine) == S.committed.fingerprint
                rb = {"checked": True, "verified": ok}
                poisoned = poisoned or (None if ok else "rollback_unverified")
            self._S = _State(S.committed, S.pending._replace(status="failed", cause="abandoned", rollback=_frozen(rb)),
                             poisoned, S.ledger, S.cfg)

    def _owner(self):
        ref = self._gate.get("owner")
        return (ref, None if ref is None else ref())

    # -------------------------------------------------------------- faults (test-only) and authority
    def _hit(self, point, pend, obj=None):
        if pend.auth.revoked:
            raise _Cancelled(point)
        f = self._fault
        if f is not None and f[0] == point and (obj is None or f[2] is None or f[2] == obj):
            self._fault = None
            raise f[1]()

    def inject_fault(self, point, exc=None, obj=None):
        if point not in UPDATE_POINTS:
            raise ValueError(point)
        self._fault = (point, exc or (lambda: ResourceLimit("injected_fault", point)), obj)

    # -------------------------------------------------------------- read-only views (no gate)
    def _pending_view(self, p, owner):
        if p is None:
            return None
        st = p.status
        if st == "in_progress" and (owner is None or owner.kind != "update"):
            st = "abandoned_in_progress"
        return {"op_id": p.op_id, "request_id": p.request_id, "kind": p.kind,
                "update": json.loads(p.update_bytes), "update_digest": p.update_digest,
                "base_version": p.base_version, "base_digest": p.base_digest, "attempt": p.attempt,
                "status": st, "cause": p.cause, "rollback": None if p.rollback is None else dict(p.rollback)}

    def status(self):
        S = self._S
        ref, owner = self._owner()
        c = S.committed
        return {"session_id": self.session_id, "session_version": VERSION,
                "committed_version": c.version, "committed_digest": c.digest, "class_digest": c.class_digest,
                "commit_op_id": c.op_id, "parent_op_id": c.parent_op_id, "route": c.engine.route,
                "caps": json.loads(S.cfg.caps_json),
                "pending": self._pending_view(S.pending, owner),
                "poisoned": S.poisoned, "busy": owner is not None,
                "busy_kind": None if owner is None else owner.kind,
                "gate_abandoned": ref is not None and owner is None, "abandoned_gates_taken_over": self.abandoned_gates,
                "certifying": S.pending is None and S.poisoned is None and owner is None,
                "operations_closed": sum(1 for k in S.ledger if k.startswith("op:"))}

    def operation(self, op_id=None, request_id=None):
        S = self._S
        if op_id is None and request_id is not None:
            op_id = S.ledger.get("req:" + request_id)
            if op_id is None:
                return {"state": "never_accepted", "request_id": request_id, "session_id": self.session_id,
                        "committed_version": S.committed.version, "committed_digest": S.committed.digest}
        p = S.pending
        if p is not None and p.op_id == op_id:
            _, owner = self._owner()
            v = self._pending_view(p, owner)
            return dict(v, state="pending_" + v["status"], session_id=self.session_id,
                        committed_version=S.committed.version, committed_digest=S.committed.digest)
        rec = S.ledger.get("op:" + str(op_id))
        if rec is None:
            return {"state": "never_accepted", "op_id": op_id, "request_id": request_id,
                    "session_id": self.session_id, "committed_version": S.committed.version,
                    "committed_digest": S.committed.digest}
        out = {k: getattr(rec, k) for k in _OpRecord._fields if k != "receipt_json"}
        out["receipt"] = None if rec.receipt_json is None else json.loads(rec.receipt_json)
        out["session_id"] = self.session_id
        out["is_head"] = S.committed.op_id == rec.op_id
        return out

    def committed_fixture(self):
        return _detach(self._S.committed.fx)

    def diagnostics(self):
        c = self._S.committed
        e = c.engine
        return _detach({"route": e.route, "route_reasons": e.route_reasons,
                        "ingest_counters": {k: v for k, v in e.ingest_counters.items() if k != "tick_log"},
                        "history_version": c.version, "history_digest": c.digest, "class_digest": c.class_digest,
                        "pins_digest": self.pins_digest})

    # -------------------------------------------------------------- updates
    def submit(self, kind, payload, base_version, base_digest, request_id):
        tok = self._acquire("update")
        try:
            return self._submit(kind, payload, base_version, base_digest, request_id)
        finally:
            del self._gate["owner"]
            del tok

    def _submit(self, kind, payload, base_version, base_digest, request_id):
        if type(base_version) is not int:
            raise self._reject(InvalidRequest, "base_version_required", "base_version must be an int", request_id)
        if request_id is not None and (type(request_id) is not str or not 0 < len(request_id) <= 200):
            raise self._reject(InvalidRequest, "bad_request_id", "request_id must be a short str", request_id)
        try:
            if kind == "tick":
                upd = {"kind": "tick", "actions": _detach(payload[0]), "readings": _detach(payload[1])}
            elif kind == "reset":
                upd = {"kind": "reset", "start": _detach(payload[0])}
            else:
                upd = {"kind": "rebuild", "fx": _detach(payload[0])}
        except (TypeError, ValueError) as e:
            raise self._reject(InvalidRequest, "payload_not_json", repr(e), request_id)
        ub = _canon(upd).encode()
        udig = _sha(ub)
        S = self._S
        c = S.committed
        if request_id is not None:
            prev = S.ledger.get("req:" + request_id)
            if prev is not None:
                return self._replay(S, prev, udig, base_version, request_id)
        if S.poisoned is not None:
            raise self._reject(UpdateConflict, "session_poisoned", S.poisoned, request_id)
        if S.pending is not None:
            raise self._reject(UpdateConflict, "operation_pending",
                               f"op {S.pending.op_id} is pending; retry_pending or discard_pending it", request_id)
        if base_version != c.version:
            raise self._reject(UpdateConflict, "stale_base_version",
                               f"based on {base_version}, committed is {c.version}", request_id)
        if base_digest is not None and base_digest != c.digest:
            raise self._reject(UpdateConflict, "base_digest_mismatch", "base digest is not the committed digest",
                               request_id)
        op_id = f"op-{self.session_id[:16]}-{next(self._seq):06d}-{os.urandom(6).hex()}"
        pend = _Pending(op_id, request_id, upd["kind"], ub, udig, c.version, c.digest, 1, "in_progress", None,
                        None, _Authority(op_id, 1))
        ledger = S.ledger if request_id is None else _frozen(dict(S.ledger, **{"req:" + request_id: op_id}))
        accepted = _State(c, pend, None, ledger, S.cfg)
        self._S = accepted                                           # ACCEPTANCE (one store)
        return self._attempt(accepted)

    def _replay(self, S, op_id, udig, base_version, request_id):
        """A repeated request id: acknowledge only the SAME operation, never a different one."""
        p = S.pending
        rec = S.ledger.get("op:" + op_id)
        same = (p.update_digest, p.base_version) if (p is not None and p.op_id == op_id) else \
            (rec.update_digest, rec.base_version) if rec is not None else None
        if same != (udig, base_version):
            raise self._reject(UpdateConflict, "request_id_reused", "request id names a different operation",
                               request_id)
        if p is not None and p.op_id == op_id:
            raise self._reject(UpdateConflict, "request_pending",
                               f"request is pending as {op_id}; retry_pending or discard_pending it", request_id)
        if rec.state == "committed":
            return dict(json.loads(rec.receipt_json), replayed_receipt=True)
        raise self._reject(UpdateConflict, "request_" + rec.state, f"request was {rec.state} as {op_id}", request_id)

    def retry_pending(self, op_id, base_version):
        tok = self._acquire("update")
        try:
            S = self._S
            p = S.pending
            if p is None or p.op_id != op_id:
                raise self._reject(UpdateConflict, "not_pending", f"{op_id} is not the pending operation")
            if type(base_version) is not int or base_version != S.committed.version:
                raise self._reject(UpdateConflict, "stale_base_version", "retry base is not the committed version")
            if S.poisoned is not None:
                raise self._reject(UpdateConflict, "session_poisoned", S.poisoned)
            pend = p._replace(attempt=p.attempt + 1, status="in_progress", cause=None, rollback=None,
                              auth=_Authority(op_id, p.attempt + 1))
            accepted = _State(S.committed, pend, None, S.ledger, S.cfg)
            self._S = accepted                                       # new attempt of the same op
            return self._attempt(accepted)
        finally:
            del self._gate["owner"]
            del tok

    def _attempt(self, accepted):
        pend = accepted.pending
        C = accepted.committed
        try:
            upd = json.loads(pend.update_bytes)                       # private decode (I2)
            hv = self._provisional(C, upd, pend, accepted.cfg)
            if _canon(upd).encode() != pend.update_bytes:
                raise _OwnershipLost("update_payload_changed_during_pipeline")
            rc = {"status": "committed", "session_id": self.session_id, "session_version": VERSION,
                  "op_id": pend.op_id, "request_id": pend.request_id, "attempt": pend.attempt, "kind": pend.kind,
                  "update_digest": pend.update_digest, "base_version": pend.base_version,
                  "base_digest": pend.base_digest, "committed_version": hv.version, "history_digest": hv.digest,
                  "class_digest": hv.class_digest, "parent_op_id": C.op_id, "route": hv.engine.route,
                  "path": hv.engine.ingest_counters.get("update_path")}
            rc["receipt_id"] = _sha(_canon(rc))
            rj = _canon(rc)
            hv = hv._replace(receipt=rj)
            rec = _OpRecord(pend.op_id, pend.request_id, pend.kind, pend.update_digest, pend.base_version,
                            pend.base_digest, "committed", pend.attempt, None, rj)
            new = _State(hv, None, None, _frozen(dict(accepted.ledger, **{"op:" + pend.op_id: rec})), accepted.cfg)
            self._hit("before_commit", pend)
        except BaseException as e:  # noqa: BLE001  (every failure is recorded; non-Exceptions re-raised)
            return self._fail(accepted, e)
        with self._pub:                                               # COMMIT (I3)
            owns = self._S is accepted and not pend.auth.revoked
            if owns:
                self._S = new
        if not owns:
            return self._fail(accepted, _Cancelled("before_commit") if pend.auth.revoked else
                              _OwnershipLost("state_changed_before_commit"))
        return json.loads(rj)

    def _fail(self, accepted, e):
        pend = accepted.pending
        C = accepted.committed
        cause = (("resource_cap:" + e.cause) if isinstance(e, ResourceLimit) else
                 ("invalid_update:" + e.code) if isinstance(e, intake.IntakeError) else
                 "cancelled" if isinstance(e, _Cancelled) else
                 ("ownership_lost:" + str(e)) if isinstance(e, _OwnershipLost) else
                 "interrupted:" + type(e).__name__)
        poisoned = None
        if self.verify_rollback:
            ok = supports_fingerprint(C.engine) == C.fingerprint
            rollback = {"checked": True, "verified": ok}
            poisoned = None if ok else "rollback_unverified"
        else:
            rollback = {"checked": False, "verified": None}
        failed = pend._replace(status="failed", cause=cause, rollback=_frozen(dict(rollback)))
        cur = self._S
        if cur is accepted:                         # still ours (always, under the gate)
            self._S = _State(C, failed, poisoned, cur.ledger, cur.cfg)
        if not isinstance(e, Exception):
            raise e
        return {"status": "failed", "session_id": self.session_id, "op_id": pend.op_id,
                "request_id": pend.request_id, "attempt": pend.attempt, "kind": pend.kind,
                "update_digest": pend.update_digest, "base_version": pend.base_version, "cause": cause,
                "committed_version": C.version, "committed_digest": C.digest, "pending": True,
                "rollback": dict(rollback), "certifying": False, "detail": str(getattr(e, "detail", e))[:500]}

    def _provisional(self, C, upd, pend, cfg):
        self._hit("begin", pend)
        old = C.fx
        if upd["kind"] == "rebuild":
            new_fx = upd["fx"]
        else:
            new_fx = dict(old)                     # structural sharing of private, never-mutated parts
            eps = list(old["episodes"])
            if upd["kind"] == "tick":
                last = dict(eps[-1])
                last["steps"] = list(last["steps"]) + [{"a": upd["actions"], "r": upd["readings"]}]
                eps[-1] = last
            else:
                eps.append({"start": upd["start"], "steps": []})
            new_fx["episodes"] = eps
        self._hit("after_tape", pend)
        intake.validate_fixture(new_fx)
        self._hit("after_intake", pend)
        E = C.engine
        same_route = upd["kind"] != "rebuild" and E.route == "factorized" and not classify_public(new_fx)
        self._hit("after_classify", pend)
        if same_route:
            F = _clone_engine(E, new_fx)
            self._hit("after_clone", pend)
            if upd["kind"] == "tick":
                action = {int(j): int(v) for j, v in upd["actions"]}
                if self._fault is not None and self._fault[0] == "mid_filter":
                    self._filter_with_midpoint_fault(F, action, upd["readings"], pend)
                else:
                    F.local.observe(action, upd["readings"])
            else:
                F.local.start_episode(upd["start"])
            path = "copy_on_write_incremental"
        else:
            F = VersionedEngine(new_fx, caps=dict(E.caps), o_method=cfg.o_method, diagnostics=cfg.diagnostics,
                                one_library=cfg.one_library)
            self._hit("after_clone", pend)
            F.ingest()
            path = "full_rebuild"
        self._hit("after_filter", pend)
        F.ingest_counters.update(local_checks=None if F.local is None else F.local.local_checks,
                                 final_rows_per_object=None if F.local is None else [len(r) for r in F.local.rows],
                                 update_path=path)
        if self.prepare_factual and F.route == "factorized" and not F.local.empty_objects():
            F.factual({})
        self._hit("after_prepare", pend)
        return self._version(C.version + 1, F, pend.op_id, C.op_id, C.epoch + 1, None)

    def _filter_with_midpoint_fault(self, F, action, readings, pend):
        obj = self._fault[2] if self._fault[2] is not None else 0
        L = F.local
        core = self

        class Tripwire(list):
            def __setitem__(inner, i, v):
                super().__setitem__(i, v)
                if i == obj:
                    core._hit("mid_filter", pend)
        L.rows = Tripwire(L.rows)
        L.observe(action, readings)

    def discard_pending(self, op_id):
        tok = self._acquire("discard")
        try:
            S = self._S
            p = S.pending
            if p is None or p.op_id != op_id:
                raise self._reject(UpdateConflict, "not_pending", f"{op_id} is not the pending operation")
            poisoned = S.poisoned
            if self.verify_rollback and supports_fingerprint(S.committed.engine) != S.committed.fingerprint:
                poisoned = "rollback_unverified"
            rec = _OpRecord(p.op_id, p.request_id, p.kind, p.update_digest, p.base_version, p.base_digest,
                            "discarded", p.attempt, p.cause, None)
            self._S = _State(S.committed, None, poisoned, _frozen(dict(S.ledger, **{"op:" + p.op_id: rec})), S.cfg)
        finally:
            del self._gate["owner"]
            del tok
        return self.status()

    def cancel(self, op_id):
        """Revoke the commit authority of the in-flight attempt of ``op_id``.  Linearized with the
        commit by the publication lock: 'revoked' means it will not commit; 'too_late' means it did."""
        S = self._S
        p = S.pending
        ref, owner = self._owner()
        if p is None or p.op_id != op_id or p.status != "in_progress" or owner is None or owner.kind != "update":
            return {"status": "not_in_flight", "op_id": op_id, "operation": self.operation(op_id=op_id)}
        same_thread = owner.thread == threading.get_ident()
        if not self._pub.acquire(blocking=not same_thread):
            return {"status": "indeterminate", "op_id": op_id,
                    "detail": "cancel re-entered the commit critical section; reconcile with operation()"}
        try:
            cur = self._S
            if cur.committed.op_id == op_id:
                return {"status": "too_late", "op_id": op_id, "committed_version": cur.committed.version}
            if cur.pending is None or cur.pending.auth is not p.auth:
                return {"status": "not_in_flight", "op_id": op_id}
            p.auth.revoked = True
            return {"status": "revoked", "op_id": op_id, "attempt": p.attempt}
        finally:
            self._pub.release()

    def set_caps(self, caps):
        """New resource limits for future work.  Limits gate work and never change a value, so the
        committed version keeps its number and supports; its engine shell is replaced by one store."""
        tok = self._acquire("set_caps")
        try:
            S = self._S
            new_caps = dict(json.loads(S.cfg.caps_json), **_detach(caps))
            E = S.committed.engine
            F = copy.copy(E)
            F.caps = dict(E.caps, **_detach(caps))
            if E.local is not None:
                F.local = copy.copy(E.local)
                F.local.caps = F.caps
            hv = S.committed._replace(engine=F, epoch=S.committed.epoch + 1)
            if self.verify_rollback and supports_fingerprint(F) != S.committed.fingerprint:
                raise RuntimeError("cap change altered the evidence-derived state")
            self._S = _State(hv, S.pending, S.poisoned, S.ledger, S.cfg._replace(caps_json=_canon(new_caps)))
        finally:
            del self._gate["owner"]
            del tok
        return self.status()

    def rebuild_committed(self):
        tok = self._acquire("rebuild_committed")
        try:
            S = self._S
            c = S.committed
            try:
                eng = self._fresh_engine(_detach(c.fx), S.cfg._replace(
                    caps_json=_canon(dict(c.engine.caps))))
            except Exception as e:  # noqa: BLE001
                return {"status": "failed", "cause": getattr(e, "cause", type(e).__name__)}
            hv = self._version(c.version, eng, c.op_id, c.parent_op_id, c.epoch + 1, c.receipt)
            if hv.digest != c.digest:
                return {"status": "failed", "cause": "digest_mismatch"}
            self._S = _State(hv, S.pending, None, S.ledger, S.cfg)
            return {"status": "rebuilt", "version": hv.version, "history_digest": hv.digest}
        finally:
            del self._gate["owner"]
            del tok

    def recover_abandoned(self):
        """Explicit form of the automatic take-over: if the gate is held by a dead owner, take it,
        turn any in-progress marker into a failed attempt ('abandoned'), and release it."""
        ref, owner = self._owner()
        if ref is None:
            return {"status": "not_busy", "session": self.status()}
        if owner is not None:
            return {"status": "owner_alive", "busy_kind": owner.kind}
        tok = self._acquire("recover")
        try:
            self._mark_abandoned()
        finally:
            del self._gate["owner"]
            del tok
        return {"status": "recovered", "session": self.status()}

    # -------------------------------------------------------------- cache checkpoints (opaque)
    def cache_checkpoint(self):
        tok = self._acquire("checkpoint")
        try:
            c = self._S.committed
            k = next(self._ckpt_seq)
            self._ckpt = (k, c)
            return ReuseToken(self.session_id, c.version, c.op_id, c.epoch, k)
        finally:
            del self._gate["owner"]
            del tok

    def cache_restore(self, token):
        tok = self._acquire("restore")
        try:
            S = self._S
            c = S.committed
            ck = self._ckpt
            if (not isinstance(token, ReuseToken) or ck is None or token.key != (self.session_id, c.version, c.op_id,
                                                                                    c.epoch, ck[0])
                    or ck[1].op_id != c.op_id or ck[1].epoch != c.epoch):
                raise self._reject(UpdateConflict, "stale_reuse_token",
                                   "token is not the latest checkpoint of the current version")
            self._S = S._replace(committed=ck[1])          # the checkpointed shell, never mutated (I5)
            return {"status": "restored", "history_version": c.version}
        finally:
            del self._gate["owner"]
            del tok

    # -------------------------------------------------------------- answers
    def answer(self, qraw, mode):
        try:
            tok = self._acquire("answer")
        except SessionBusy:
            S = self._S
            return self._noncert(S, "session_busy")
        try:
            return self._answer(qraw, mode)
        finally:
            del self._gate["owner"]
            del tok

    def _labels(self, hv, cfg):
        return {"session_id": self.session_id, "session_version": VERSION, "history_version": hv.version,
                "history_digest": hv.digest, "class_digest": hv.class_digest, "commit_op_id": hv.op_id,
                "pins_digest": self.pins_digest, "caps_digest": _sha(cfg.caps_json)}

    def _noncert(self, S, why, **extra):
        out = dict(self._labels(S.committed, S.cfg), status=NON_CERT, value=None, certifying=False, failure=why)
        if S.pending is not None:
            out["pending"] = {"op_id": S.pending.op_id, "status": S.pending.status, "cause": S.pending.cause}
        out.update(extra)
        return out

    def _answer(self, qraw, mode):
        S = self._S
        hv = S.committed
        if S.pending is not None:
            return self._noncert(S, "evidence_update_uncommitted")
        if S.poisoned is not None:
            return self._noncert(S, "session_poisoned:" + S.poisoned)
        if mode not in ("L", "O0", "O1"):
            return dict(self._noncert(S, "unknown_mode"), status="invalid_query")
        try:
            q = _detach(qraw)
            bad = intake.query_error(hv.fx, q)
        except Exception as e:  # noqa: BLE001  (malformed structure is an invalid query, not a crash)
            q, bad = None, "malformed_query_structure:" + type(e).__name__
        if bad:
            return dict(self._noncert(S, "query:" + bad), status="invalid_query")
        qdig = _sha(_canon(q))
        E = hv.engine
        if E.route != "factorized" and E.fallback is None:
            raise RuntimeError("fallback version without an ingested fallback engine")
        if self.paranoid and history_digest(hv.fx) != hv.digest:
            return self._noncert(S, "tape_digest_mismatch_before_answer")
        before = {"factual_optimum": E._fact is not None, "raw_ids": E._ids is not None,
                  "library": E._lib is not None,
                  "fallback_global": E.fallback is not None and E.fallback._global_cache is not None}
        Sh = _shadow(E)
        r = Sh.answer(q, mode)                       # fixed-history inference (exceptions propagate)
        if self._S is not S:
            return self._noncert(self._S, "history_changed_during_answer")
        if self.paranoid and history_digest(hv.fx) != hv.digest:
            return self._noncert(S, "tape_digest_mismatch_after_answer")
        r = _detach(r)
        thr = r.get("threshold")
        lab = self._labels(hv, S.cfg)
        wl = dict(lab, mode=mode, threshold=thr, query_id=q.get("id"), query_digest=qdig)
        for w in r.get("witnesses", []) or []:
            ok, why = scalar.verify_witness(hv.fx, q, w, thr)
            if not ok:
                return self._noncert(S, "witness_replay_against_committed_history:" + str(why),
                                     status="semantic_failure")
            w.update(wl)
        r.update(lab)
        r.update(mode=mode, query_id=q.get("id"), query_digest=qdig, caches_before=before)
        r["certifying"] = r.get("status") in ("determined", "ambiguous", "refuted")
        if _cache_ids(Sh) != _cache_ids(E) and self._S is S:          # publish caches (I5), one store
            self._S = S._replace(committed=hv._replace(engine=Sh))
        return r


class ReuseToken:
    """Opaque cache checkpoint: immutable scalars only (no engine, cache or history reference)."""
    __slots__ = ("_key",)

    def __init__(self, *key):
        object.__setattr__(self, "_key", tuple(key))

    def __setattr__(self, k, v):
        raise AttributeError("ReuseToken is immutable")

    @property
    def key(self):
        return self._key

    def __repr__(self):
        return f"ReuseToken(version={self._key[1]}, op={self._key[2]}, epoch={self._key[3]}, serial={self._key[4]})"


class SessionAPI:
    """Type of every supported session handle (no instance state)."""
    __slots__ = ()


def open_session(fx, **kw):
    """Construct a session and return its handle (the only supported entry point)."""
    core = _Core(fx, **kw)

    def extend_tick(self, actions, readings, *, base_version, base_digest=None, request_id=None):
        return core.submit("tick", (actions, readings), base_version, base_digest, request_id)

    def extend_reset(self, start, *, base_version, base_digest=None, request_id=None):
        return core.submit("reset", (start,), base_version, base_digest, request_id)

    def rebuild(self, new_fx, *, base_version, base_digest=None, request_id=None):
        return core.submit("rebuild", (new_fx,), base_version, base_digest, request_id)

    def retry_pending(self, op_id, *, base_version):
        return core.retry_pending(op_id, base_version)

    def discard_pending(self, op_id):
        return core.discard_pending(op_id)

    def cancel(self, op_id):
        return core.cancel(op_id)

    def set_caps(self, caps):
        return core.set_caps(caps)

    def answer(self, query, mode):
        return core.answer(query, mode)

    def status(self):
        return core.status()

    def operation(self, op_id=None, *, request_id=None):
        return core.operation(op_id, request_id)

    def committed_fixture(self):
        return core.committed_fixture()

    def diagnostics(self):
        return core.diagnostics()

    def cache_checkpoint(self):
        return core.cache_checkpoint()

    def cache_restore(self, token):
        return core.cache_restore(token)

    def rebuild_committed(self):
        return core.rebuild_committed()

    def recover_abandoned(self):
        return core.recover_abandoned()

    def inject_fault(self, point, exc=None, obj=None):
        """Test-only: raise ``exc()`` once at ``point`` of the next update attempt (fails closed)."""
        return core.inject_fault(point, exc, obj)

    def fault_armed(self):
        return core._fault is not None

    def __setattr__(self, k, v):
        raise AttributeError("session handles are immutable")

    ns = {f.__name__: f for f in (extend_tick, extend_reset, rebuild, retry_pending, discard_pending, cancel,
                                  set_caps, answer, status, operation, committed_fixture, diagnostics,
                                  cache_checkpoint, cache_restore, rebuild_committed, recover_abandoned,
                                  inject_fault, fault_armed, __setattr__)}
    ns.update(__slots__=(), __doc__=SessionAPI.__doc__,
              committed_version=property(lambda self: core._S.committed.version),
              committed_digest=property(lambda self: core._S.committed.digest),
              session_id=property(lambda self: core.session_id))
    cls = type("LearnerSession", (SessionAPI,), ns)
    return cls()
