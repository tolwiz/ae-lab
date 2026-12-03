#!/usr/bin/env python3
"""The exact learner of prior/_shared/learner on the stream track, unchanged, behind a wrapper.

usage: solver.py TASK.json THEORY.json BUDGET STATE_DIR

The learner (E12 to E25 of REGISTRY.md) keeps every explanation of a narrow class consistent with
the evidence: each object shows one bit, keeps a hidden state and follows a transition table
that reads other objects. This wrapper declares the class of an ECA world in the learner's own
input fields, so that the learner itself is not modified:
  levels    one shape: a hidden state of 2 values and 2 inputs (8 table rows);
  catalogs  for every object, the 256 tables in which the hidden state is the cell's own bit
            (the next state equals the next visible bit), one per elementary rule;
  bindings  for every object, every ordered pair of two other objects: the layout is not known.
The cost of an explanation, in the learner, is the sum over its distinct tables, so its cheapest
explanations (criterion O0) use one table for every cell, as an ECA does.

Incremental use. At the first prefix of a stream the learner is built on the rows given; it is
then kept in STATE_DIR, and at the next prefix it absorbs the new rows one step at a time
(`extend_tick`) instead of being built again. If the rows do not extend the kept ones it is
built again.

Delivery. The learner answers, for every cell, whether the cheapest explanations agree on its
next bit, and gives one or two complete explanations as witnesses. One witness becomes the
theory: the table gives the causal rules, the two inputs of each cell become the permanent
relations p_in1 and p_in2 (one of each per cell), the first row gives the initial atoms.
The learner lets the hidden state at the first step differ from the bit shown. A witness that
still reproduces every given row when that state equals the bit shown is preferred, and its rules
read the cell's own bit; otherwise the first witness is written with its hidden state as a fluent
of its own (c_q0 / c_q1), which costs more and predicts the same.
Exit status: 0 a theory was written, 2 the task is not an ECA world of this form, 3 no witness
could be written as a theory (the layout of the witness leaves two groups of cells unlinked).
"""
import json
import os
import pickle
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'prior', '_shared'))
from learner import intake, replay                               # noqa: E402
from learner.factorized2.engine import FactorizedLearner2        # noqa: E402

ON, OFF = 'c_on', 'c_off'


def eca_catalog():
    """The 256 tables of shape (2, 2) whose hidden state is the cell's own bit. A row index is
    q*4 + u1*2 + u2 (the learner's order); elementary rule R gives bit 4*u1 + 2*q + u2."""
    out = []
    for rule in range(256):
        lam = [(rule >> (4 * ((i >> 1) & 1) + 2 * (i >> 2) + (i & 1))) & 1 for i in range(8)]
        out.append([2, 2, lam, list(lam)])
    return out


def read_rows(task):
    """The given rows as bit vectors in the order of task['objects'], or None if the task is not
    an ECA world of this form."""
    objs = task['objects']
    if task.get('input_predicates') != {ON: 1, OFF: 1} or task.get('background'):
        return None
    if [sorted(c.get('xor', [])) for c in task.get('constraints', [])] != [[OFF, ON]]:
        return None
    steps = sorted(int(t) for t in task['given'])
    if steps != list(range(1, len(steps) + 1)) or len(steps) < 2:
        return None
    rows = []
    for t in steps:
        bit = {}
        for a in task['given'][str(t)]:
            if len(a) != 2 or a[0] not in (ON, OFF) or a[1] not in objs or a[1] in bit:
                return None
            bit[a[1]] = 1 if a[0] == ON else 0
        if len(bit) != len(objs):
            return None
        rows.append([bit[o] for o in objs])
    return rows


def fixture(task_id, rows, n):
    return {
        'id': task_id, 'levels': [[2, 2]], 'B': [[j for j in range(n) if j != i] for i in range(n)],
        'A': [], 'b': 0, 'reset': False, 'x1': False, 'x2': False,
        'episodes': [{'start': rows[0], 'steps': [{'a': [], 'r': [['sensor', v] for v in r]} for r in rows[1:]]}],
        'queries': [{'id': 'next_%d' % i, 'origin': 'CURRENT', 'target': i, 'horizon': 1, 'actions': [[]]} for i in range(n)],
        'catalogs': [eca_catalog()] * n,
        'bindings': [[[['V', a], ['V', b]] for a in range(n) for b in range(n) if a != b and i not in (a, b)] for i in range(n)],
    }


def learner_for(task, rows, state_dir, log):
    """The learner on these rows: the kept one extended by the new rows when possible."""
    n = len(task['objects'])
    fx = fixture(task['id'], rows, n)
    intake.validate_fixture(fx)
    path = os.path.join(state_dir, 'learner.pickle') if state_dir else None
    if path and os.path.isfile(path):
        with open(path, 'rb') as f:
            kept = pickle.load(f)
        old = kept['rows']
        if kept['objects'] == task['objects'] and len(old) <= len(rows) and rows[:len(old)] == old:
            L = kept['learner']
            for r in rows[len(old):]:
                L.extend_tick([], [['sensor', v] for v in r])
            log['path'] = 'extended by %d rows' % (len(rows) - len(old))
            return L, fx
    L = FactorizedLearner2(intake.engine_view(fx))
    L.ingest()
    log['path'] = 'built on %d rows' % len(rows)
    return L, fx


def as_theory(task, rows, ex, hidden):
    """The theory of one complete explanation whose cells all use one table.

    hidden=False: the hidden state is the bit shown from the first step on, so the rules read
    the cell's own c_on / c_off and only the rows that change the bit need a rule.
    hidden=True: the hidden state is a fluent of its own (c_q1 / c_q0, initial values from the
    explanation), every row has a rule for the bit shown and the rows that change the hidden
    state have one for it."""
    objs = task['objects']
    tables = {tuple(o['table'][3]) for o in ex['objects']}
    if len(tables) != 1:
        return None
    lam = ex['objects'][0]['table'][3]
    shown = {1: ON, 0: OFF}
    state = {1: 'c_q1', 0: 'c_q0'} if hidden else shown
    T = 't_cell'
    ins = [[objs[j] for _, j in o['binding']] for o in ex['objects']]
    rules = []

    def rule(i, head):
        q, u1, u2 = i >> 2, (i >> 1) & 1, i & 1
        return {'kind': 'causal', 'vars': {'var_x': T, 'var_y': T, 'var_z': T},
                'body': [[state[q], 'var_x'], ['p_in1', 'var_x', 'var_y'], [shown[u1], 'var_y'],
                         ['p_in2', 'var_x', 'var_z'], [shown[u2], 'var_z']],
                'head': [head, 'var_x']}
    for i in range(8):
        if hidden or lam[i] != i >> 2:    # otherwise the cell keeps its bit: the frame axiom does it
            rules.append(rule(i, shown[lam[i]]))
    if hidden:
        rules += [rule(i, state[lam[i]]) for i in range(8) if lam[i] != i >> 2]
    permanent = sorted([['p_in1', o, a], ['p_in2', o, b]][k] for o, (a, b) in zip(objs, ins) for k in (0, 1))
    initial = sorted([shown[v], o] for o, v in zip(objs, rows[0]))
    preds = {ON: {'args': [T], 'kind': 'fluent'}, OFF: {'args': [T], 'kind': 'fluent'},
             'p_in1': {'args': [T, T], 'kind': 'permanent'}, 'p_in2': {'args': [T, T], 'kind': 'permanent'}}
    constraints = task['constraints'] + [{'exists_unique': 'p_in1'}, {'exists_unique': 'p_in2'}]
    if hidden:
        initial += sorted([state[v], o] for o, v in zip(objs, ex['episodes'][0]['q']))
        preds.update({state[1]: {'args': [T], 'kind': 'fluent'}, state[0]: {'args': [T], 'kind': 'fluent'}})
        constraints.append({'xor': [state[0], state[1]]})
    th = {
        'format': 'ae-lab-theory/1',
        'types': {T: 'object'},
        'objects': {o: T for o in objs},
        'predicates': preds,
        'constraints': constraints,
        'permanent': permanent,
        'initial': initial,
        'rules': rules,
    }
    th['cost'] = len(initial) + len(permanent) + sum(len(r['body']) + 1 for r in rules)
    return th


def connected(n, ex):
    seen, todo = {0}, [0]
    edges = {i: set() for i in range(n)}
    for i, o in enumerate(ex['objects']):
        for _, j in o['binding']:
            edges[i].add(j)
            edges[j].add(i)
    while todo:
        for j in edges[todo.pop()] - seen:
            seen.add(j)
            todo.append(j)
    return len(seen) == n


def main():
    task_path, out_path, _budget = sys.argv[1], sys.argv[2], float(sys.argv[3])
    state_dir = sys.argv[4] if len(sys.argv) > 4 else None
    t0 = time.process_time()
    task = json.load(open(task_path))
    rows = read_rows(task)
    if rows is None:
        sys.stderr.write('not an ECA world of the form this wrapper reads\n')
        return 2
    log = {'task': task['id']}
    L, fx = learner_for(task, rows, state_dir, log)
    answers = [L.answer(q, 'O0') for q in fx['queries']]
    log['o0'] = [a.get('status') for a in answers]
    witnesses = [json.loads(json.dumps(w['explanation'])) for a in answers for w in a.get('witnesses') or []]
    witnesses = [ex for ex in witnesses if connected(len(rows[0]), ex) and replay.replay(fx, ex)[0]]
    chosen, hidden = None, False
    for ex in witnesses:                       # first choice: one whose hidden state is the bit shown
        ex2 = json.loads(json.dumps(ex))
        ex2['episodes'][0]['q'] = list(rows[0])
        if replay.replay(fx, ex2)[0]:
            chosen = ex2
            break
    if chosen is None and witnesses:           # otherwise the first witness, its hidden state written out
        chosen, hidden = witnesses[0], True
    if state_dir:
        with open(os.path.join(state_dir, 'learner.pickle'), 'wb') as f:
            pickle.dump({'objects': task['objects'], 'rows': rows, 'learner': L}, f)
    th = as_theory(task, rows, chosen, hidden) if chosen else None
    log['form'] = None if th is None else 'hidden state' if hidden else 'own bit'
    log['cpu_s'] = round(time.process_time() - t0, 3)
    log['theory'] = th is not None
    if state_dir:
        with open(os.path.join(state_dir, 'log.jsonl'), 'a') as f:
            f.write(json.dumps(log) + '\n')
    if th is None:
        sys.stderr.write('no witness of the learner can be written as a theory\n')
        return 3
    th['note'] = 'learner, criterion O0: %d of %d next bits agree among the cheapest explanations; %s; %s' % (
        log['o0'].count('determined'), len(log['o0']), log['path'], log['form'])
    with open(out_path, 'w') as f:
        json.dump(th, f, indent=1, sort_keys=True)
        f.write('\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
