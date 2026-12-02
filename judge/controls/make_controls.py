#!/usr/bin/env python3
"""Writes the control cases of the judge. Run once; the output files are committed.

Each control is a directory with task.json, truth.json, theory.json; expected.json
lists what the judge must say about each. Most controls are variations of the
theory of Example 3 of "Making sense of sensory input" on the sequence of Example 1.
"""
import copy, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
EXPECTED = {}

def put(name, task, truth, theory, valid, reason=None, correct=None, cost=None, raw_theory=None, compatible=None, detail=None):
    d = os.path.join(HERE, name)
    os.makedirs(d, exist_ok=True)
    for fn, obj in (('task.json', task), ('truth.json', truth)):
        with open(os.path.join(d, fn), 'w') as f:
            json.dump(obj, f, indent=1, sort_keys=True); f.write('\n')
    with open(os.path.join(d, 'theory.json'), 'w') as f:
        if raw_theory is not None:
            f.write(raw_theory)
        else:
            json.dump(theory, f, indent=1, sort_keys=True); f.write('\n')
    EXPECTED[name] = {'valid': valid, 'reason': reason, 'correct': correct, 'cost': cost}
    if compatible is not None:
        EXPECTED[name]['compatible'] = compatible
    if detail is not None:
        EXPECTED[name]['detail_starts'] = detail       # the step at which the judge must stop

# ----- Example 1 / Example 3 of the paper: two sensors, each on or off
ON, OFF = 'on', 'off'
seq = {2: [[OFF, 'a'], [ON, 'b']], 3: [[ON, 'a'], [OFF, 'b']], 4: [[ON, 'a'], [ON, 'b']], 5: [[ON, 'b']],
       6: [[ON, 'a'], [OFF, 'b']], 7: [[ON, 'a'], [ON, 'b']], 8: [[OFF, 'a'], [ON, 'b']], 9: [[ON, 'a']]}
task = {'format': 'ae-lab-task/1', 'id': 'control-example-1', 'steps': 10, 'objects': ['a', 'b'],
        'input_predicates': {ON: 1, OFF: 1}, 'constraints': [{'xor': [ON, OFF]}],
        'given': {str(k): v for k, v in seq.items()}}
truth = {'format': 'ae-lab-truth/1', 'id': 'control-example-1',
         'held_out': {'1': [[ON, 'a'], [ON, 'b']], '10': [[ON, 'a'], [ON, 'b']]}}
def rule(kind, body, head, vs=None):
    return {'kind': kind, 'vars': vs or {'X': 's'}, 'body': body, 'head': head}
ex3 = {'format': 'ae-lab-theory/1',
       'types': {'s': 'object'},
       'objects': {'a': 's', 'b': 's'},
       'predicates': {ON: {'args': ['s'], 'kind': 'fluent'}, OFF: {'args': ['s'], 'kind': 'fluent'},
                      'p1': {'args': ['s'], 'kind': 'fluent'}, 'p2': {'args': ['s'], 'kind': 'fluent'}, 'p3': {'args': ['s'], 'kind': 'fluent'},
                      'r': {'args': ['s', 's'], 'kind': 'fluent'}},
       'constraints': [{'xor': [ON, OFF]}, {'xor': ['p1', 'p2', 'p3']}, {'exists_unique': 'r'}],
       'permanent': [],
       'initial': [['p1', 'b'], ['p2', 'a'], ['r', 'a', 'b'], ['r', 'b', 'a']],
       'rules': [rule('causal', [['p1', 'X']], ['p2', 'X']), rule('causal', [['p2', 'X']], ['p3', 'X']), rule('causal', [['p3', 'X']], ['p1', 'X']),
                 rule('static', [['p1', 'X']], [ON, 'X']), rule('static', [['p2', 'X']], [ON, 'X']), rule('static', [['p3', 'X']], [OFF, 'X'])],
       'cost': 16}
put('accept_paper_example_3', task, truth, ex3, True, None, True, 16)

# the same theory with the relation kept as a permanent fact instead of an initial condition
t = copy.deepcopy(ex3); t['predicates']['r']['kind'] = 'permanent'
t['permanent'] = [['r', 'a', 'b'], ['r', 'b', 'a']]; t['initial'] = [['p1', 'b'], ['p2', 'a']]
put('accept_permanent_relation', task, truth, t, True, None, True, 16)

# valid, but it predicts sensor a wrongly: p3(a) instead of p2(a) shifts its cycle
t = copy.deepcopy(ex3); t['initial'] = [['p1', 'b'], ['p3', 'a'], ['r', 'a', 'b'], ['r', 'b', 'a']]
task_loose = copy.deepcopy(task); task_loose['id'] = 'control-example-1-loose'; task_loose['given'] = {'2': [[ON, 'b']], '5': [[ON, 'b']]}
truth_loose = copy.deepcopy(truth); truth_loose['id'] = 'control-example-1-loose'
put('accept_valid_but_wrong_prediction', task_loose, truth_loose, t, True, None, False, 16)

# spatial unity: no relation at all between the two sensors
t = copy.deepcopy(ex3); del t['predicates']['r']; t['constraints'] = t['constraints'][:2]; t['initial'] = [['p1', 'b'], ['p2', 'a']]; t['cost'] = 14
put('reject_spatial_unity', task, truth, t, False, 'spatial_unity')

# conceptual unity: a predicate that is in no constraint
t = copy.deepcopy(ex3); t['predicates']['q'] = {'args': ['s'], 'kind': 'fluent'}
put('reject_conceptual_unity', task, truth, t, False, 'conceptual_unity')

# static unity: two incompatible atoms in the first state
t = copy.deepcopy(ex3); t['initial'] = t['initial'] + [['p1', 'a']]; t['cost'] = 17
put('reject_static_unity', task, truth, t, False, 'static_unity')

# static unity later in the trace: a rule that makes a sensor both on and off at step 3
t = copy.deepcopy(ex3); t['rules'] = t['rules'] + [rule('static', [['p1', 'X']], [OFF, 'X'])]; t['cost'] = 18
put('reject_static_unity_later', task, truth, t, False, 'static_unity')

# temporal unity cannot fail on its own: the file cannot contradict its causal rules, because the
# judge computes the trace from them. This theory would cover a constant sequence only if its
# causal rules were ignored; with the rules applied the sensor alternates and the verdict is
# that the sequence is not covered.
task_c = {'format': 'ae-lab-task/1', 'id': 'control-constant', 'steps': 4, 'objects': ['a'],
          'input_predicates': {ON: 1, OFF: 1}, 'constraints': [{'xor': [ON, OFF]}],
          'given': {'1': [[ON, 'a']], '2': [[ON, 'a']], '3': [[ON, 'a']]}}
truth_c = {'format': 'ae-lab-truth/1', 'id': 'control-constant', 'held_out': {'4': [[ON, 'a']]}}
osc = {'format': 'ae-lab-theory/1', 'types': {'s': 'object'}, 'objects': {'a': 's'},
       'predicates': {ON: {'args': ['s'], 'kind': 'fluent'}, OFF: {'args': ['s'], 'kind': 'fluent'}},
       'constraints': [{'xor': [ON, OFF]}], 'permanent': [], 'initial': [[ON, 'a']],
       'rules': [rule('causal', [[ON, 'X']], [OFF, 'X']), rule('causal', [[OFF, 'X']], [ON, 'X'])], 'cost': 5}
put('reject_rules_contradict_sequence', task_c, truth_c, osc, False, 'not_covered')

# the same oscillator on an alternating sequence is fine (a one-object world needs no relation)
task_o = copy.deepcopy(task_c); task_o['id'] = 'control-oscillator'
task_o['given'] = {'1': [[ON, 'a']], '2': [[OFF, 'a']], '3': [[ON, 'a']], '4': [[OFF, 'a']], '5': [[ON, 'a']]}; task_o['steps'] = 6
truth_o = {'format': 'ae-lab-truth/1', 'id': 'control-oscillator', 'held_out': {'6': [[OFF, 'a']]}}
put('accept_oscillator', task_o, truth_o, osc, True, None, True, 5)

# a rule written twice is one rule: the cost counts it once (Def. 17 sums over a set of rules),
# and a theory that counts it twice reports a cost that is not its own
t = copy.deepcopy(osc); t['rules'] = t['rules'] + [copy.deepcopy(t['rules'][0])]
put('accept_repeated_rule_counted_once', task_o, truth_o, t, True, None, True, 5)
t = copy.deepcopy(t); t['cost'] = 7
put('reject_repeated_rule_counted_twice', task_o, truth_o, t, False, 'cost_misreported')

# a held-out value that the given steps do not determine: after on, off the sensor may alternate
# or stay off (here it stays off). The truth says so and lists both continuations; the verdict
# reports whether the theory gives one of them. That does not make the task solved or failed.
task_u = copy.deepcopy(task_c); task_u['id'] = 'control-undetermined'
task_u['given'] = {'1': [[ON, 'a']], '2': [[OFF, 'a']]}; task_u['steps'] = 3
truth_u = {'format': 'ae-lab-truth/1', 'id': 'control-undetermined', 'held_out': {'3': [[OFF, 'a']]},
           'determined': False, 'alternatives': [{'3': [[OFF, 'a']]}, {'3': [[ON, 'a']]}]}
put('accept_undetermined_other_continuation', task_u, truth_u, osc, True, None, False, 5, compatible=True)
stay = copy.deepcopy(osc); stay['rules'] = [rule('causal', [[ON, 'X']], [OFF, 'X'])]; stay['cost'] = 3
put('accept_undetermined_true_continuation', task_u, truth_u, stay, True, None, True, 3, compatible=True)
# two sensors: the theory of the wrong-prediction control ends on (off a, on b), which is
# neither of the two continuations listed
truth_n = copy.deepcopy(truth_loose); truth_n['held_out'] = {'10': [[ON, 'a'], [ON, 'b']]}; truth_n['determined'] = False
truth_n['alternatives'] = [{'10': [[ON, 'a'], [ON, 'b']]}, {'10': [[ON, 'a'], [OFF, 'b']]}]
t = copy.deepcopy(ex3); t['initial'] = [['p1', 'b'], ['p3', 'a'], ['r', 'a', 'b'], ['r', 'b', 'a']]
put('accept_undetermined_no_continuation', task_loose, truth_n, t, True, None, False, 16, compatible=False)

# coverage: a valid constant theory on the alternating sequence
const = copy.deepcopy(osc); const['rules'] = []; const['cost'] = 1
put('reject_not_covered', task_o, truth_o, const, False, 'not_covered')

# cost: the valid theory with a wrong cost
t = copy.deepcopy(ex3); t['cost'] = 15
put('reject_cost_misreported', task, truth, t, False, 'cost_misreported')

# predicts every held-out value but is not a theory of the task: it drops the input constraint
# (Example 5 of the paper), so that every sensor is both on and off at every step
t = {'format': 'ae-lab-theory/1', 'types': {'s': 'object'}, 'objects': {'a': 's', 'b': 's'},
     'predicates': {ON: {'args': ['s'], 'kind': 'fluent'}, OFF: {'args': ['s'], 'kind': 'fluent'},
                    'p': {'args': ['s'], 'kind': 'fluent'}, 'q': {'args': ['s'], 'kind': 'fluent'}, 'r': {'args': ['s', 's'], 'kind': 'fluent'}},
     'constraints': [{'xor': [ON, 'p']}, {'xor': [OFF, 'q']}, {'exists_unique': 'r'}], 'permanent': [],
     'initial': [[ON, 'a'], [OFF, 'a'], [ON, 'b'], [OFF, 'b'], ['r', 'a', 'b'], ['r', 'b', 'a']], 'rules': [], 'cost': 6}
put('reject_predicts_but_not_a_theory', task, truth, t, False, 'input_constraint_dropped')

# the trace is not well defined: at step 2 p(a) would persist only if q(a) is absent, and q(a) follows from p(a)
task_w = {'format': 'ae-lab-task/1', 'id': 'control-frame', 'steps': 3, 'objects': ['a'],
          'input_predicates': {'p': 1, 'q': 1}, 'constraints': [{'xor': ['p', 'q']}], 'given': {'1': [['p', 'a']]}}
truth_w = {'format': 'ae-lab-truth/1', 'id': 'control-frame', 'held_out': {'3': [['p', 'a']]}}
t = {'format': 'ae-lab-theory/1', 'types': {'s': 'object'}, 'objects': {'a': 's'},
     'predicates': {'p': {'args': ['s'], 'kind': 'fluent'}, 'q': {'args': ['s'], 'kind': 'fluent'},
                    's1': {'args': ['s'], 'kind': 'fluent'}, 's2': {'args': ['s'], 'kind': 'fluent'}},
     'constraints': [{'xor': ['p', 'q']}, {'xor': ['s1', 's2']}], 'permanent': [], 'initial': [['p', 'a'], ['s1', 'a']],
     'rules': [rule('causal', [['s1', 'X']], ['s2', 'X']), rule('static', [['s2', 'X'], ['p', 'X']], ['q', 'X'])], 'cost': 7}
put('reject_trace_not_well_defined', task_w, truth_w, t, False, 'trace_not_well_defined')

# an atom carried by the frame axiom gives way to one derived by a static rule from other carried atoms:
# at step 2 off(a) follows from k2(a), which persists, and m2(a), which is caused; on(a) must not persist
task_f = {'format': 'ae-lab-task/1', 'id': 'control-override', 'steps': 4, 'objects': ['a'],
          'input_predicates': {ON: 1, OFF: 1}, 'constraints': [{'xor': [ON, OFF]}],
          'given': {'1': [[ON, 'a']], '2': [[OFF, 'a']], '3': [[OFF, 'a']]}}
truth_f = {'format': 'ae-lab-truth/1', 'id': 'control-override', 'held_out': {'4': [[OFF, 'a']]}}
t = {'format': 'ae-lab-theory/1', 'types': {'s': 'object'}, 'objects': {'a': 's'},
     'predicates': {ON: {'args': ['s'], 'kind': 'fluent'}, OFF: {'args': ['s'], 'kind': 'fluent'},
                    'm1': {'args': ['s'], 'kind': 'fluent'}, 'm2': {'args': ['s'], 'kind': 'fluent'},
                    'k1': {'args': ['s'], 'kind': 'fluent'}, 'k2': {'args': ['s'], 'kind': 'fluent'}},
     'constraints': [{'xor': [ON, OFF]}, {'xor': ['m1', 'm2']}, {'xor': ['k1', 'k2']}], 'permanent': [],
     'initial': [[ON, 'a'], ['m1', 'a'], ['k2', 'a']],
     'rules': [rule('causal', [['m1', 'X']], ['m2', 'X']), rule('static', [['k2', 'X'], ['m2', 'X']], [OFF, 'X'])], 'cost': 8}
put('accept_static_rule_overrides_inertia', task_f, truth_f, t, True, None, True, 8)

# a rule that names an object instead of a variable
t = copy.deepcopy(ex3); t['rules'][0] = {'kind': 'causal', 'vars': {'X': 's'}, 'body': [['p1', 'a']], 'head': ['p2', 'X']}
put('reject_constant_in_rule', task, truth, t, False, 'bad_rules')

# an ill-typed atom, an unknown field, and a file that is not JSON
t = copy.deepcopy(ex3); t['initial'][0] = ['p1', 'c']
put('reject_ill_typed_atom', task, truth, t, False, 'ill_typed_atom')
t = copy.deepcopy(ex3); t['predictions'] = {'10': [[ON, 'a'], [ON, 'b']]}
put('reject_unknown_field', task, truth, t, False, 'bad_theory_format')
put('reject_not_json', task, truth, None, False, 'malformed_json', raw_theory='on(a). on(b).\n')

# ----- four lamps that stay on, in a ring held together by a successor relation
lamps = ['a', 'b', 'c', 'd']
task_4 = {'format': 'ae-lab-task/1', 'id': 'control-four-lamps', 'steps': 3, 'objects': lamps,
          'input_predicates': {ON: 1, OFF: 1}, 'constraints': [{'xor': [ON, OFF]}],
          'given': {'1': [[ON, x] for x in lamps], '2': [[ON, x] for x in lamps]}}
truth_4 = {'format': 'ae-lab-truth/1', 'id': 'control-four-lamps', 'held_out': {'3': [[ON, x] for x in lamps]}}
def ring(links, rules=()):
    t = {'format': 'ae-lab-theory/1', 'types': {'s': 'object'}, 'objects': {x: 's' for x in lamps},
         'predicates': {ON: {'args': ['s'], 'kind': 'fluent'}, OFF: {'args': ['s'], 'kind': 'fluent'}, 'succ': {'args': ['s', 's'], 'kind': 'fluent'}},
         'constraints': [{'xor': [ON, OFF]}, {'exists_unique': 'succ'}], 'permanent': [],
         'initial': [[ON, x] for x in lamps] + [['succ', x, y] for x, y in links], 'rules': list(rules)}
    t['cost'] = len(t['initial']) + sum(len(r['body']) + 1 for r in t['rules'])
    return t
cycle = [('a', 'b'), ('b', 'c'), ('c', 'd'), ('d', 'a')]
put('accept_four_lamps_ring', task_4, truth_4, ring(cycle), True, None, True, 8)
# static unity, a value missing: one lamp has no successor
put('reject_static_unity_no_value', task_4, truth_4, ring(cycle[:3]), False, 'static_unity', detail='step 1:')
# static unity, two values: at step 2 two rules cause two different successors for the same lamp
XYZ = {'X': 's', 'Y': 's', 'Z': 's'}
two = [rule('causal', [['succ', 'X', 'Y'], ['succ', 'Y', 'Z']], ['succ', 'X', 'Z'], XYZ),
       rule('causal', [['succ', 'X', 'Y'], ['succ', 'Y', 'Z'], ['succ', 'Z', 'W']], ['succ', 'X', 'W'], dict(XYZ, W='s'))]
put('reject_static_unity_two_values', task_4, truth_4, ring(cycle, two), False, 'static_unity', detail='step 2:')
# spatial unity with every constraint satisfied: two separate pairs, each lamp with one successor
put('reject_spatial_unity_two_islands', task_4, truth_4, ring([('a', 'b'), ('b', 'a'), ('c', 'd'), ('d', 'c')]), False, 'spatial_unity', detail='step 1')
# spatial unity lost later: at step 2 every lamp becomes its own successor and the ring falls apart
loop = [rule('causal', [['succ', 'X', 'Y']], ['succ', 'X', 'X'], {'X': 's', 'Y': 's'})]
put('reject_spatial_unity_later', task_4, truth_4, ring(cycle, loop), False, 'spatial_unity', detail='step 2')

# ----- a task with background knowledge: one sensor showing a letter, letters ordered by succ
letters = ['la', 'lb', 'lc', 'ld', 'le', 'lf']
task_l = {'format': 'ae-lab-task/1', 'id': 'control-letters', 'steps': 5, 'objects': ['x'],
          'background': {'types': ['letter'], 'constants': {l: 'letter' for l in letters},
                         'predicates': {'succ': ['letter', 'letter']}, 'facts': [['succ', a, b] for a, b in zip(letters, letters[1:])]},
          'input_predicates': {'shows': 2}, 'constraints': [{'exists_unique': 'shows'}],
          'given': {'1': [['shows', 'x', 'la']], '2': [['shows', 'x', 'lb']], '3': [['shows', 'x', 'lc']], '4': [['shows', 'x', 'ld']]}}
truth_l = {'format': 'ae-lab-truth/1', 'id': 'control-letters', 'held_out': {'5': [['shows', 'x', 'le']]}}
t = {'format': 'ae-lab-theory/1', 'types': {'s': 'object'}, 'objects': {'x': 's'},
     'predicates': {'shows': {'args': ['s', 'letter'], 'kind': 'fluent'}}, 'constraints': [{'exists_unique': 'shows'}],
     'permanent': [], 'initial': [['shows', 'x', 'la']],
     'rules': [{'kind': 'causal', 'vars': {'S': 's', 'L': 'letter', 'M': 'letter'}, 'body': [['shows', 'S', 'L'], ['succ', 'L', 'M']], 'head': ['shows', 'S', 'M']}],
     'cost': 4}
put('accept_background_letters', task_l, truth_l, t, True, None, True, 4)
# a theory may not add facts to the background
t2 = copy.deepcopy(t); t2['permanent'] = [['succ', 'lf', 'la']]; t2['cost'] = 5
put('reject_background_changed', task_l, truth_l, t2, False, 'bad_atoms')

with open(os.path.join(HERE, 'expected.json'), 'w') as f:
    json.dump(EXPECTED, f, indent=1, sort_keys=True); f.write('\n')
print(len(EXPECTED), 'controls')
