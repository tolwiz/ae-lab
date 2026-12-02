#!/usr/bin/env python3
"""The AE Lab judge: decides whether a theory makes sense of a task and scores it.

Input: a task file, a truth file and a theory file (see FORMAT.md). Nothing else.
The judge recomputes the trace, the unity conditions, the cost and the predictions
itself. It shares no code with any solver. Standard library only.

Usage:  aejudge.py TASK TRUTH THEORY        prints a JSON verdict, exit 0
"""
import json
import sys
import time

TASK_FORMAT = 'ae-lab-task/1'
TRUTH_FORMAT = 'ae-lab-truth/1'
THEORY_FORMAT = 'ae-lab-theory/1'
ROOT = 'object'            # built-in root type of everything situated in space
EXTRA_STEPS = 256          # how far past the task the trace is followed looking for a repetition
MAX_STATE_ATOMS = 200000   # refuse absurd traces instead of running out of memory
MAX_BINDINGS = 5000000     # work limit for the rule evaluations of one step
MAX_BODY = 32              # atoms in the body of one rule
MAX_SECONDS = 120.0        # time the judge spends on one theory before it gives up


DEADLINE = [float('inf')]


class Reject(Exception):
    def __init__(self, code, detail=''):
        Exception.__init__(self, code)
        self.code = code
        self.detail = detail


def need(cond, code, detail=''):
    if not cond:
        raise Reject(code, detail)


def is_name(x):
    return isinstance(x, str) and 0 < len(x) <= 64 and all(c.isalnum() or c == '_' for c in x)


def as_atom(a, code):
    need(isinstance(a, list) and 2 <= len(a) <= 3 and all(is_name(x) for x in a), code, repr(a)[:80])
    return tuple(a)


def no_dups(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Reject('malformed_json', 'duplicate key %r' % (k,))
        d[k] = v
    return d


def load(path):
    with open(path, 'rb') as f:
        raw = f.read()
    need(len(raw) <= 16 * 1024 * 1024, 'file_too_large', path)
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=no_dups)
    except Reject:
        raise
    except Exception as e:
        raise Reject('malformed_json', '%s: %s' % (path, e))


# --------------------------------------------------------------------------- task

class Task:
    def __init__(self, t):
        need(isinstance(t, dict) and t.get('format') == TASK_FORMAT, 'bad_task')
        self.id = t['id']
        self.steps = t['steps']
        need(isinstance(self.steps, int) and 1 <= self.steps <= 100000, 'bad_task', 'steps')
        self.objects = list(t['objects'])
        need(all(is_name(o) for o in self.objects) and len(set(self.objects)) == len(self.objects), 'bad_task', 'objects')
        bg = t.get('background') or {}
        self.value_types = set(bg.get('types', []))
        self.constants = dict(bg.get('constants', {}))
        self.bg_predicates = {p: tuple(a) for p, a in bg.get('predicates', {}).items()}
        self.bg_facts = set(as_atom(a, 'bad_task') for a in bg.get('facts', []))
        need(ROOT not in self.value_types, 'bad_task', 'object as value type')
        for c, ty in self.constants.items():
            need(ty in self.value_types and c not in self.objects, 'bad_task', 'constant %s' % c)
        for p, args in self.bg_predicates.items():
            need(1 <= len(args) <= 2 and all(a in self.value_types or a == ROOT for a in args), 'bad_task', 'background predicate %s' % p)
        for f in self.bg_facts:
            need(f[0] in self.bg_predicates and len(f) - 1 == len(self.bg_predicates[f[0]]), 'bad_task', 'background fact')
        self.input_predicates = dict(t['input_predicates'])
        need(all(a in (1, 2) for a in self.input_predicates.values()), 'bad_task', 'input predicate arity')
        self.constraints = [canon_constraint(c, 'bad_task') for c in t['constraints']]
        self.given = {}
        for k, atoms in t['given'].items():
            step = int(k)
            need(1 <= step <= self.steps, 'bad_task', 'given step')
            self.given[step] = [as_atom(a, 'bad_task') for a in atoms]
            for a in self.given[step]:
                need(a[0] in self.input_predicates and len(a) - 1 == self.input_predicates[a[0]], 'bad_task', 'given atom')


def canon_constraint(c, code):
    need(isinstance(c, dict) and len(c) == 1, code, 'constraint')
    if 'xor' in c:
        ps = c['xor']
        need(isinstance(ps, list) and len(ps) >= 2 and all(is_name(p) for p in ps) and len(set(ps)) == len(ps), code, 'xor')
        return ('xor', tuple(sorted(ps)))
    if 'exists_unique' in c:
        need(is_name(c['exists_unique']), code, 'exists_unique')
        return ('exists_unique', c['exists_unique'])
    raise Reject(code, 'unknown constraint')


# --------------------------------------------------------------------------- theory

class Theory:
    def __init__(self, th, task):
        need(isinstance(th, dict) and th.get('format') == THEORY_FORMAT, 'bad_theory_format')
        allowed = {'format', 'types', 'objects', 'predicates', 'constraints', 'permanent', 'initial', 'rules', 'cost', 'note'}
        need(set(th) <= allowed, 'bad_theory_format', 'unknown field')
        for k in ('types', 'objects', 'predicates', 'constraints', 'permanent', 'initial', 'rules', 'cost'):
            need(k in th, 'bad_theory_format', 'missing %s' % k)
        need(isinstance(th['cost'], int) and not isinstance(th['cost'], bool), 'bad_theory_format', 'cost')
        self.reported_cost = th['cost']

        # types: name -> parent; every theory type descends from the spatial root
        need(isinstance(th['types'], dict), 'bad_types')
        self.parent = {}
        for ty, par in th['types'].items():
            need(is_name(ty) and ty != ROOT and ty not in task.value_types, 'bad_types', str(ty))
            need(is_name(par), 'bad_types', 'parent of %s' % ty)
            self.parent[ty] = par
        for ty in self.parent:
            seen, cur = set(), ty
            while cur != ROOT:
                need(cur in self.parent and cur not in seen, 'bad_types', 'type %s does not descend from %s' % (ty, ROOT))
                seen.add(cur)
                cur = self.parent[cur]
        self.value_types = set(task.value_types)

        # objects: every task object and every latent object has a spatial type
        need(isinstance(th['objects'], dict), 'bad_objects')
        self.type_of = {}
        for o, ty in th['objects'].items():
            need(is_name(o) and o not in task.constants, 'bad_objects', str(o))
            need(ty == ROOT or ty in self.parent, 'bad_objects', 'type of %s' % o)
            self.type_of[o] = ty
        for o in task.objects:
            need(o in self.type_of, 'bad_objects', 'task object %s has no type' % o)
        self.spatial = sorted(self.type_of)
        for c, ty in task.constants.items():
            self.type_of[c] = ty
        self.members = {}        # type -> sorted list of objects of that type or a subtype
        for o, ty in self.type_of.items():
            cur = ty
            while True:
                self.members.setdefault(cur, []).append(o)
                if cur == ROOT or cur in self.value_types:
                    break
                cur = self.parent[cur]
        for ty in self.members:
            self.members[ty].sort()
        self.member_set = {ty: set(os) for ty, os in self.members.items()}

        # predicates
        need(isinstance(th['predicates'], dict), 'bad_predicates')
        self.args = {}
        self.kind = {}
        for p, d in th['predicates'].items():
            need(is_name(p) and p not in task.bg_predicates, 'bad_predicates', 'predicate %s' % p)
            need(isinstance(d, dict) and set(d) == {'args', 'kind'} and d['kind'] in ('fluent', 'permanent'), 'bad_predicates', str(p))
            a = d['args']
            need(isinstance(a, list) and 1 <= len(a) <= 2 and all(self.known_type(x) for x in a), 'bad_predicates', 'arguments of %s' % p)
            self.args[p] = tuple(a)
            self.kind[p] = d['kind']
        for p, args in task.bg_predicates.items():
            self.args[p] = args
            self.kind[p] = 'background'
        for p, ar in task.input_predicates.items():
            need(p in self.kind and self.kind[p] == 'fluent' and len(self.args[p]) == ar, 'input_predicate_changed', p)

        # constraints
        need(isinstance(th['constraints'], list), 'bad_constraints')
        self.constraints = []
        for c in th['constraints']:
            c = canon_constraint(c, 'bad_constraints')
            if c[0] == 'xor':
                ps = c[1]
                need(all(p in self.kind and self.kind[p] != 'background' for p in ps), 'bad_constraints', 'xor over unknown predicate')
                need(len(set(self.args[p] for p in ps)) == 1, 'bad_constraints', 'xor over different argument types')
                need(len(set(self.kind[p] for p in ps)) == 1, 'bad_constraints', 'xor mixes fluent and permanent')
            else:
                p = c[1]
                need(p in self.kind and self.kind[p] != 'background' and len(self.args[p]) == 2, 'bad_constraints', 'exists_unique')
            need(c not in self.constraints, 'bad_constraints', 'repeated constraint')
            self.constraints.append(c)
        for c in task.constraints:
            need(c in self.constraints, 'input_constraint_dropped', repr(c))

        # ground atoms
        need(isinstance(th['permanent'], list) and isinstance(th['initial'], list), 'bad_atoms')
        self.permanent = set()
        for a in th['permanent']:
            a = as_atom(a, 'bad_atoms')
            need(a[0] in self.kind and self.kind[a[0]] == 'permanent', 'bad_atoms', 'permanent atom of %s' % a[0])
            need(self.well_typed(a), 'ill_typed_atom', repr(a))
            need(a not in self.permanent, 'bad_atoms', 'repeated atom')
            self.permanent.add(a)
        self.initial = set()
        for a in th['initial']:
            a = as_atom(a, 'bad_atoms')
            need(a[0] in self.kind and self.kind[a[0]] == 'fluent', 'bad_atoms', 'initial atom of %s' % a[0])
            need(self.well_typed(a), 'ill_typed_atom', repr(a))
            need(a not in self.initial, 'bad_atoms', 'repeated atom')
            self.initial.add(a)

        # rules
        need(isinstance(th['rules'], list), 'bad_rules')
        # A theory is a set of rules (Def. 17 sums over it): a rule written twice is one rule.
        # Two rules are the same when their kind, variables with their types, head and set of
        # body atoms are the same; rules that differ in the names of their variables are not.
        self.static_rules, self.causal_rules = [], []
        distinct = set()
        for r in th['rules']:
            need(isinstance(r, dict) and set(r) == {'kind', 'vars', 'body', 'head'} and r['kind'] in ('static', 'causal'), 'bad_rules')
            vs = r['vars']
            need(isinstance(vs, dict) and all(is_name(v) and self.known_type(t) for v, t in vs.items()), 'bad_rules', 'variables')
            need(not (set(vs) & set(self.type_of)), 'bad_rules', 'a variable has the name of an object')
            need(isinstance(r['body'], list) and len(r['body']) <= MAX_BODY, 'bad_rules', 'body')
            body = [self.rule_atom(a, vs) for a in r['body']]
            head = self.rule_atom(r['head'], vs)
            need(self.kind[head[0]] == 'fluent', 'bad_rules', 'the head of a rule must be a fluent')
            need(len(set(body)) == len(body), 'bad_rules', 'repeated body atom')
            same = (r['kind'], tuple(sorted(vs.items())), frozenset(body), head)
            if same in distinct:
                continue
            distinct.add(same)
            (self.static_rules if r['kind'] == 'static' else self.causal_rules).append((dict(vs), body, head))

        self.cost = len(self.initial) + len(self.permanent) + sum(len(b) + 1 for _, b, _ in self.static_rules + self.causal_rules)
        self.fixed = set(self.permanent) | set(task.bg_facts)      # holds at every step

    def known_type(self, t):
        return t == ROOT or t in self.parent or t in self.value_types

    def has_type(self, o, t):
        return o in self.member_set.get(t, ())

    def well_typed(self, a):
        args = self.args[a[0]]
        return len(a) - 1 == len(args) and all(self.has_type(o, t) for o, t in zip(a[1:], args))

    def rule_atom(self, a, vs):
        a = as_atom(a, 'bad_rules')
        need(a[0] in self.kind, 'bad_rules', 'unknown predicate %s' % a[0])
        need(len(a) - 1 == len(self.args[a[0]]), 'bad_rules', 'arity of %s' % a[0])
        for v, t in zip(a[1:], self.args[a[0]]):
            need(v in vs, 'bad_rules', 'rules contain variables only, %s is not one' % v)
            need(self.subtype(vs[v], t), 'bad_rules', 'variable %s does not fit %s' % (v, a[0]))
        return a

    def subtype(self, a, b):
        cur = a
        while True:
            if cur == b:
                return True
            if cur == ROOT or cur in self.value_types:
                return False
            cur = self.parent[cur]


# --------------------------------------------------------------------------- semantics

def index(atoms):
    idx = {}
    for a in atoms:
        idx.setdefault(a[0], []).append(a)
    return idx


def fire(th, rule, idx, budget):
    """All ground heads of one rule whose body holds in the indexed atom set."""
    vs, body, head = rule
    out = set()
    order = sorted(body, key=lambda a: len(idx.get(a[0], ())))

    def bind(i, env):
        budget[0] -= 1
        need(budget[0] > 0, 'work_limit', 'rule evaluation')
        if budget[0] % 4096 == 0:
            need(time.time() < DEADLINE[0], 'work_limit', 'time')
        if i == len(order):
            free = [v for v in head[1:] if v not in env]
            if not free:
                out.add((head[0],) + tuple(env[v] for v in head[1:]))
                return
            v = free[0]
            for o in th.members.get(vs[v], ()):
                env2 = dict(env)
                env2[v] = o
                bind(i, env2)
            return
        a = order[i]
        for g in idx.get(a[0], ()):
            env2 = env
            ok = True
            for v, o in zip(a[1:], g[1:]):
                if v in env2:
                    if env2[v] != o:
                        ok = False
                        break
                else:
                    if not th.has_type(o, vs[v]):
                        ok = False
                        break
                    if env2 is env:
                        env2 = dict(env)
                    env2[v] = o
            if ok:
                bind(i + 1, env2)

    bind(0, {})
    return out


def close(th, atoms, budget):
    """Smallest superset of atoms closed under the static rules (fixed atoms included)."""
    cur = set(atoms)
    while True:
        idx = index(cur | th.fixed)
        new = set()
        for r in th.static_rules:
            new |= fire(th, r, idx, budget)
        new -= cur
        if not new:
            return cur
        cur |= new
        need(len(cur) <= MAX_STATE_ATOMS, 'work_limit', 'state too large')


class Excl:
    """Incompossibility of ground atoms under the theory's constraints."""

    def __init__(self, th):
        self.group = {}          # predicate -> set of predicates it shares an xor with
        self.unique = set()      # predicates under exists_unique
        for c in th.constraints:
            if c[0] == 'xor':
                for p in c[1]:
                    self.group.setdefault(p, set()).update(q for q in c[1] if q != p)
            else:
                self.unique.add(c[1])

    def blocked(self, a, state_idx):
        """True if some atom of the indexed state is incompossible with atom a."""
        for q in self.group.get(a[0], ()):
            for b in state_idx.get(q, ()):
                if b[1:] == a[1:]:
                    return True
        if a[0] in self.unique:
            for b in state_idx.get(a[0], ()):
                if b[1] == a[1] and b[2] != a[2]:
                    return True
        return False


def step(th, excl, prev, budget):
    """The next state of the trace (fluent atoms only), or Reject if it is not well defined."""
    idx_prev = index(prev | th.fixed)
    caused = set()
    for r in th.causal_rules:
        caused |= fire(th, r, idx_prev, budget)
    # The frame axiom refers to the new state itself, so the new state is found from two sides:
    # `low` holds what is certainly in it, `high` what may be in it. An earlier atom is certainly
    # kept if nothing that may hold is incompossible with it, and may be kept if nothing that
    # certainly holds is. When the two meet, that is the state; when they do not, the frame
    # axiom has no single reading for this theory and the trace is not defined.
    low = close(th, caused, budget)
    high = None
    while True:
        idx_low = index(low | th.fixed)
        new_high = close(th, caused | set(a for a in prev if not excl.blocked(a, idx_low)), budget)
        idx_high = index(new_high | th.fixed)
        new_low = close(th, caused | set(a for a in prev if not excl.blocked(a, idx_high)), budget)
        if new_low == low and new_high == high:
            break
        low, high = new_low, new_high
    if low != high:
        a = sorted(high - low)[0]
        raise Reject('trace_not_well_defined', 'the frame axiom does not settle %s' % list(a))
    return low


def constraint_violation(th, state):
    idx = index(state | th.fixed)
    have = set(state) | th.fixed
    for c in th.constraints:
        if c[0] == 'xor':
            ps = c[1]
            args = th.args[ps[0]]
            if len(args) == 1:
                for o in th.members.get(args[0], ()):
                    n = sum(1 for p in ps if (p, o) in have)
                    if n != 1:
                        return 'xor %s holds %d times for %s' % ('+'.join(ps), n, o)
            else:
                for o1 in th.members.get(args[0], ()):
                    for o2 in th.members.get(args[1], ()):
                        n = sum(1 for p in ps if (p, o1, o2) in have)
                        if n != 1:
                            return 'xor %s holds %d times for %s,%s' % ('+'.join(ps), n, o1, o2)
        else:
            p = c[1]
            count = {}
            for a in idx.get(p, ()):
                count[a[1]] = count.get(a[1], 0) + 1
            for o in th.members.get(th.args[p][0], ()):
                if count.get(o, 0) != 1:
                    return 'exists_unique %s: %s has %d values' % (p, o, count.get(o, 0))
    return None


def components(nodes, edges):
    par = {n: n for n in nodes}

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for a, b in edges:
        if a in par and b in par:
            par[find(a)] = find(b)
    return par, find


def spatially_united(th, state):
    """Every pair of objects in space is linked by a chain of binary atoms, read in either
    direction; the chain may pass through any object or constant (as in Evans's program)."""
    if len(th.spatial) < 2:
        return True
    edges = [(a[1], a[2]) for a in (set(state) | th.fixed) if len(a) == 3]
    _, find = components(list(th.type_of), edges)
    root = find(th.spatial[0])
    return all(find(o) == root for o in th.spatial)


def strictly_united(th, state):
    """Def. 12 read literally: a directed chain from each object in space to each other one."""
    if len(th.spatial) < 2:
        return True
    succ = {}
    for a in (set(state) | th.fixed):
        if len(a) == 3:
            succ.setdefault(a[1], set()).add(a[2])
    for s in th.spatial:
        seen, todo = {s}, [s]
        while todo:
            x = todo.pop()
            for y in succ.get(x, ()):
                if y not in seen:
                    seen.add(y)
                    todo.append(y)
        if not all(o in seen for o in th.spatial):
            return False
    return True


# --------------------------------------------------------------------------- verdict

def judge(task_json, truth_json, theory_json):
    v = {'format': 'ae-lab-verdict/1', 'task': None, 'valid': False, 'reason': None, 'detail': None,
         'cost': None, 'cost_reported': None, 'correct': False, 'held_out': None, 'held_out_right': None,
         'steps_checked': 0, 'trace_repeats': None, 'spatial_unity_as_written': None,
         'determined': True, 'compatible': None}
    task = Task(task_json)          # a broken task is the lab's fault: let it raise
    v['task'] = task.id
    need(isinstance(truth_json, dict) and truth_json.get('format') == TRUTH_FORMAT and truth_json.get('id') == task.id, 'bad_task', 'truth')
    held = []
    for k, atoms in truth_json['held_out'].items():
        for a in atoms:
            held.append((int(k), as_atom(a, 'bad_task')))
    need(all(1 <= t <= task.steps for t, _ in held), 'bad_task', 'held-out step')
    v['held_out'] = len(held)
    # a truth may say that the given steps do not determine the held-out values, and list every
    # continuation they allow; the verdict then also says whether the theory gives one of them
    v['determined'] = truth_json.get('determined', True) is not False
    alternatives = [[(int(k), as_atom(a, 'bad_task')) for k, atoms in alt.items() for a in atoms]
                    for alt in truth_json.get('alternatives', [])]
    need(v['determined'] != bool(alternatives), 'bad_task', 'alternatives')
    need(all(1 <= t <= task.steps for alt in alternatives for t, _ in alt), 'bad_task', 'alternative step')
    DEADLINE[0] = time.time() + MAX_SECONDS
    try:
        th = Theory(theory_json, task)
        v['cost'], v['cost_reported'] = th.cost, th.reported_cost
        need(th.reported_cost == th.cost, 'cost_misreported', 'reported %d, computed %d' % (th.reported_cost, th.cost))
        # conceptual unity (Def. 13): every predicate of the theory is in some constraint
        constrained = set()
        for c in th.constraints:
            constrained.update(c[1] if c[0] == 'xor' else [c[1]])
        for p, k in sorted(th.kind.items()):
            need(k == 'background' or p in constrained, 'conceptual_unity', 'predicate %s is in no constraint' % p)
        # the trace (Def. 9), followed until it repeats or EXTRA_STEPS past the task
        excl = Excl(th)
        budget = [MAX_BINDINGS]
        state = close(th, th.initial, budget)
        seen = {}
        at = {}
        strict = True
        right = 0
        t = 1
        limit = task.steps + EXTRA_STEPS
        v['trace_repeats'] = False
        while t <= limit:
            key = frozenset(state)
            if key in seen and t > task.steps:
                v['trace_repeats'] = True
                break
            seen.setdefault(key, t)
            bad = constraint_violation(th, state)                       # static unity (Def. 14)
            need(bad is None, 'static_unity', 'step %d: %s' % (t, bad))
            need(spatially_united(th, state), 'spatial_unity', 'step %d' % t)        # spatial unity (Def. 12)
            strict = strict and strictly_united(th, state)
            need(time.time() < DEADLINE[0], 'work_limit', 'time')
            if t <= task.steps:                                         # the trace covers the sequence (Def. 10)
                at[t] = key
                for a in task.given.get(t, ()):
                    need(a in state, 'not_covered', 'step %d: %s' % (t, list(a)))
                for (ht, a) in held:
                    if ht == t:
                        right += 1 if a in state else 0
            v['steps_checked'] = t
            budget[0] = MAX_BINDINGS
            state = step(th, excl, state, budget)                       # temporal unity (Def. 15) holds by construction
            t += 1
        v['spatial_unity_as_written'] = strict
        v['valid'] = True
        v['held_out_right'] = right
        v['correct'] = (right == len(held))
        if not v['determined']:
            v['compatible'] = any(all(a in at[t] for t, a in alt) for alt in alternatives)
    except Reject as e:
        v['valid'] = False
        v['reason'] = e.code
        v['detail'] = e.detail
        v['correct'] = False
        v['held_out_right'] = None
        v['compatible'] = None
    except (RecursionError, MemoryError, KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        # a theory file that breaks the judge is a theory the judge does not accept
        v['valid'] = False
        v['reason'] = 'bad_theory_format'
        v['detail'] = type(e).__name__
        v['correct'] = False
        v['held_out_right'] = None
    finally:
        DEADLINE[0] = float('inf')
    return v


def trace_states(task_json, theory_json, steps):
    """The first `steps` states of the theory's trace (fluent atoms only), for cross-checks."""
    task = Task(task_json)
    th = Theory(theory_json, task)
    excl = Excl(th)
    state = close(th, th.initial, [MAX_BINDINGS])
    out = []
    for _ in range(steps):
        out.append(sorted(state))
        state = step(th, excl, state, [MAX_BINDINGS])
    return out


def judge_files(task_path, truth_path, theory_path):
    task_json = load(task_path)
    truth_json = load(truth_path)
    try:
        theory_json = load(theory_path)
    except Reject as e:
        v = judge(task_json, truth_json, {'format': None})
        v['reason'], v['detail'] = e.code, e.detail
        return v
    except OSError as e:
        v = judge(task_json, truth_json, {'format': None})
        v['reason'], v['detail'] = 'no_theory', str(e)
        return v
    return judge(task_json, truth_json, theory_json)


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.stderr.write(__doc__)
        sys.exit(2)
    json.dump(judge_files(*sys.argv[1:]), sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write('\n')
