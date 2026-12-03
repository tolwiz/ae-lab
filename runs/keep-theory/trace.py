"""Does a theory still explain a task? An interpreter written for this run from judge/FORMAT.md.

It imports nothing from judge/. `explains(theory, task)` follows the theory's trace (Def. 9 as
FORMAT.md states it: the heads of the causal rules whose body held, every earlier atom that nothing
in the new state is incompossible with, the closure of these under the static rules; the frame
axiom settled by computing what certainly holds and what may hold, alternately, until neither
changes) through the steps of the task and beyond, until a state repeats or 256 further steps.
On every state it checks static unity and spatial unity (every two objects linked by a chain of
binary atoms read in either direction), and it checks that every given atom is in the state of its
step. It also checks the parts of the theory's form that a new task could break: the task's objects,
input predicates and constraints.

Anything it does not handle (background facts, a work limit) gives False, and the caller searches
again: a False is never a claim that the theory is wrong, only that it is not kept.
"""

EXTRA_STEPS = 256
MAX_ATOMS = 200000
MAX_BINDINGS = 5000000


class Unhandled(Exception):
    pass


def _tuple(a):
    return tuple(a)


class Theory:
    def __init__(self, th):
        self.types = dict(th['types'])
        self.objects = dict(th['objects'])
        self.preds = th['predicates']
        self.permanent = frozenset(_tuple(a) for a in th['permanent'])
        self.initial = frozenset(_tuple(a) for a in th['initial'])
        self.xors, self.uniques = [], []
        for c in th['constraints']:
            if set(c) == {'xor'}:
                self.xors.append(list(c['xor']))
            elif set(c) == {'exists_unique'}:
                self.uniques.append(c['exists_unique'])
            else:
                raise Unhandled('constraint %r' % (c,))
        self.static = [r for r in th['rules'] if r['kind'] == 'static']
        self.causal = [r for r in th['rules'] if r['kind'] == 'causal']
        if len(self.static) + len(self.causal) != len(th['rules']):
            raise Unhandled('rule kind')
        self.domain = {}
        self.bindings = 0

    # ------------------------------------------------------------------ types
    def is_sub(self, t, ancestor):
        seen = set()
        while t not in seen:
            if t == ancestor:
                return True
            seen.add(t)
            if t == 'object' or t not in self.types:
                return False
            t = self.types[t]
        return False

    def dom(self, t):
        if t not in self.domain:
            self.domain[t] = sorted(o for o, ot in self.objects.items() if self.is_sub(ot, t))
        return self.domain[t]

    def well_typed(self, atom):
        p = self.preds.get(atom[0])
        if p is None or len(p['args']) != len(atom) - 1:
            return False
        return all(o in self.objects and self.is_sub(self.objects[o], t) for o, t in zip(atom[1:], p['args']))

    # ------------------------------------------------------------------ incompossibility
    def keys(self, atom):
        """Atoms that share a key and differ are incompossible."""
        out = []
        for g, members in enumerate(self.xors):
            if atom[0] in members:
                out.append(('x', g) + atom[1:])
        if atom[0] in self.uniques and len(atom) == 3:
            out.append(('u', atom[0], atom[1]))
        return out

    def index(self, atoms):
        ix = {}
        for a in atoms:
            for k in self.keys(a):
                ix.setdefault(k, set()).add(a)
        return ix

    def clashes(self, atom, ix):
        return any(ix.get(k, frozenset()) - {atom} for k in self.keys(atom))

    # ------------------------------------------------------------------ rules
    def fire(self, rule, state, by_pred):
        """The heads of one rule over every binding that makes its body hold in `state`."""
        vtypes = rule['vars']
        body = [_tuple(a) for a in rule['body']]
        head = _tuple(rule['head'])
        out = set()

        def ok(var, obj):
            return obj in self.objects and self.is_sub(self.objects[obj], vtypes[var])

        def go(i, b):
            self.bindings += 1
            if self.bindings > MAX_BINDINGS:
                raise Unhandled('work limit (bindings)')
            if i == len(body):
                free = [v for v in vtypes if v not in b and v in head[1:]]
                if free:
                    for o in self.dom(vtypes[free[0]]):
                        b2 = dict(b)
                        b2[free[0]] = o
                        go(i, b2)
                    return
                out.add((head[0],) + tuple(b[v] for v in head[1:]))
                return
            atom = body[i]
            for cand in by_pred.get(atom[0], ()):
                if len(cand) != len(atom):
                    continue
                b2 = dict(b)
                good = True
                for var, obj in zip(atom[1:], cand[1:]):
                    if var not in vtypes:
                        raise Unhandled('constant in a rule')
                    if var in b2:
                        if b2[var] != obj:
                            good = False
                            break
                    elif ok(var, obj):
                        b2[var] = obj
                    else:
                        good = False
                        break
                if good:
                    go(i + 1, b2)
        go(0, {})
        return out

    @staticmethod
    def by_pred(atoms):
        d = {}
        for a in atoms:
            d.setdefault(a[0], []).append(a)
        return d

    def closure(self, atoms):
        cur = set(atoms)
        while True:
            bp = self.by_pred(cur)
            new = set()
            for r in self.static:
                new |= self.fire(r, cur, bp)
            if new <= cur:
                return frozenset(cur)
            cur |= new
            if len(cur) > MAX_ATOMS:
                raise Unhandled('work limit (atoms)')

    def step(self, prev):
        """The next state, or None when the frame axiom does not settle it."""
        bp = self.by_pred(prev)
        caused = set()
        for r in self.causal:
            caused |= self.fire(r, prev, bp)
        base = self.permanent | caused
        fluents = [a for a in prev if self.preds[a[0]]['kind'] == 'fluent']

        def F(x):
            ix = self.index(x)
            return self.closure(base | {a for a in fluents if not self.clashes(a, ix)})
        low = self.closure(base)
        high = F(low)
        while True:
            low2 = F(high)
            high2 = F(low2)
            if low2 == low and high2 == high:
                break
            low, high = low2, high2
        return low if low == high else None

    # ------------------------------------------------------------------ unity
    def static_unity(self, state):
        for members in self.xors:
            args = self.preds[members[0]]['args']
            if any(self.preds[m]['args'] != args for m in members):
                return False
            tuples = [()]
            for t in args:
                tuples = [tu + (o,) for tu in tuples for o in self.dom(t)]
            for tu in tuples:
                if sum((m,) + tu in state for m in members) != 1:
                    return False
        for r in self.uniques:
            args = self.preds[r]['args']
            if len(args) != 2:
                return False
            count = {}
            for a in state:
                if a[0] == r:
                    count[a[1]] = count.get(a[1], 0) + 1
            if any(count.get(x, 0) != 1 for x in self.dom(args[0])):
                return False
        return True

    def spatial_unity(self, state):
        objs = list(self.objects)
        parent = {o: o for o in objs}

        def find(o):
            while parent[o] != o:
                parent[o] = parent[parent[o]]
                o = parent[o]
            return o
        for a in state:
            if len(a) == 3 and a[1] in parent and a[2] in parent:
                parent[find(a[1])] = find(a[2])
        return len({find(o) for o in objs}) <= 1


def explains(th, task):
    """(True, info) if the theory's trace covers the task and the checked conditions hold on every
    state visited; (False, reason) otherwise."""
    try:
        if task.get('background'):
            return False, 'the task has background facts'
        T = Theory(th)
        if any(o not in T.objects for o in task['objects']):
            return False, 'a task object is missing'
        for p, n in task['input_predicates'].items():
            d = T.preds.get(p)
            if d is None or d['kind'] != 'fluent' or len(d['args']) != n:
                return False, 'input predicate %s changed' % p
        def norm(c):                 # the predicates of an xor are a set
            return ('xor', frozenset(c['xor'])) if 'xor' in c else ('exists_unique', c.get('exists_unique'))
        if not {norm(c) for c in task['constraints']} <= {norm(c) for c in th['constraints']}:
            return False, 'an input constraint is dropped'
        united = {p for g in T.xors for p in g} | set(T.uniques)
        if any(p not in united for p in T.preds):
            return False, 'conceptual unity'
        if any(not T.well_typed(a) for a in T.permanent | T.initial):
            return False, 'ill-typed atom'
        if any(T.preds[a[0]]['kind'] != 'permanent' for a in T.permanent) or \
           any(T.preds[a[0]]['kind'] != 'fluent' for a in T.initial):
            return False, 'atom of the wrong kind'
        given = {int(t): [_tuple(a) for a in atoms] for t, atoms in task['given'].items()}
        steps = int(task['steps'])
        state = T.closure(T.initial | T.permanent)
        seen, t = {}, 1
        while True:
            if not T.static_unity(state):
                return False, 'static unity at step %d' % t
            if not T.spatial_unity(state):
                return False, 'spatial unity at step %d' % t
            missing = [a for a in given.get(t, ()) if a not in state]
            if missing:
                return False, 'step %d not covered (%d atoms)' % (t, len(missing))
            repeated = state in seen
            seen.setdefault(state, t)
            if t >= steps and (repeated or t >= steps + EXTRA_STEPS):
                return True, {'steps_checked': t, 'trace_repeats': repeated}
            nxt = T.step(state)
            if nxt is None:
                return False, 'frame axiom not settled at step %d' % (t + 1)
            state, t = nxt, t + 1
    except Unhandled as e:
        return False, 'not handled: %s' % e
    except (KeyError, TypeError, ValueError, IndexError) as e:
        return False, 'malformed theory: %r' % (e,)
