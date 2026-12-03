#!/usr/bin/env python3
"""Turn an answer set of Evans's engine into a theory file in the judge's format.

Only the answer set printed by the engine's solver call and the task file are read.
Names are kept exactly as upstream writes them (c_on, p_r, obj_cell_1, t_sensor, var_s).
Anything this exporter does not understand makes it fail: it never guesses.
"""
import json
import sys


class ExportError(Exception):
    pass


def distinct_rules(rules):
    """The rules without repetitions, in their order. The engine fills numbered rule slots and can
    put the same rule in two of them; a theory is a set of rules, and the judge counts a rule
    once, so the theory handed in has each rule once and its cost is counted on that list.
    Same rule: same kind, variables with their types, head and set of body atoms."""
    seen, out = set(), []
    for r in rules:
        key = (r['kind'], tuple(sorted(r['vars'].items())), frozenset(tuple(a) for a in r['body']), tuple(r['head']))
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def parse_term(s, i=0):
    """Parse one term starting at s[i]; return (term, next index). A term is a str or (functor, [args])."""
    j = i
    if s[j] == '"':
        k = s.index('"', j + 1)
        return s[j:k + 1], k + 1
    while j < len(s) and (s[j].isalnum() or s[j] in '_-'):
        j += 1
    name = s[i:j]
    if j < len(s) and s[j] == '(':
        args = []
        j += 1
        while True:
            t, j = parse_term(s, j)
            args.append(t)
            if s[j] == ',':
                j += 1
            elif s[j] == ')':
                j += 1
                break
            else:
                raise ExportError('cannot parse term at %r' % s[i:i + 60])
        return (name, args), j
    return name, j


# the atoms of an answer set that the exporter reads; the rest (groundings, substitutions,
# the engine's own trace) is skipped unparsed
WANTED = ('exogenous', 'force', 'is_static_concept', 'is_type', 'sub_type', 'permanent', 'init', 'gen_permanent',
          'rule_body', 'rule_arrow_head', 'rule_head_causes', 'var_type', 'rule_var_group', 'contains_var',
          'is_ground_atom', 'incompossible', 'exclusion_output', 'aux_')


def parse_answer(line, wanted=None):
    atoms = []
    for tok in line.split():
        if wanted is not None and not tok.startswith(wanted):
            continue
        t, j = parse_term(tok, 0)
        if j != len(tok):
            raise ExportError('cannot parse atom %r' % tok[:80])
        atoms.append(t)
    return atoms


def last_answer(text):
    """The last answer set in a clingo output, with its optimization value; or None."""
    lines = text.split('\n')
    best, opt = None, None
    for i, l in enumerate(lines):
        if l.startswith('Answer:') and i + 1 < len(lines):
            best, opt = lines[i + 1], None
        elif l.startswith('Optimization:') and best is not None and opt is None:
            opt = [int(x) for x in l[len('Optimization:'):].split()]
    return (best, opt) if best is not None else None


def export(answer_line, task):
    atoms = parse_answer(answer_line, tuple(w + ('' if w.endswith('_') else '(') for w in WANTED))
    by = {}
    for a in atoms:
        if isinstance(a, tuple):
            by.setdefault(a[0], []).append(a[1])
        else:
            by.setdefault(a, []).append([])
    for unsupported in ('exogenous', 'force', 'is_static_concept'):
        if unsupported in by:
            raise ExportError('answer uses %s, which the theory format does not cover' % unsupported)

    bg = task.get('background') or {}
    bg_preds = set(bg.get('predicates', {}))
    bg_consts = dict(bg.get('constants', {}))
    bg_types = set(bg.get('types', []))
    ROOT_UP = 't_object'

    types = set(a[0] for a in by.get('is_type', []))
    sub = {}
    for a, b in by.get('sub_type', []):
        if a in sub and sub[a] != b:
            raise ExportError('type %s has two parents' % a)
        sub[a] = b

    perm = [a[0] for a in by.get('permanent', [])]            # isa / isa2 terms
    obj_types = {}
    for t in perm:
        if t[0] == 'isa' and t[1][0] in types:
            obj_types.setdefault(t[1][1], set()).add(t[1][0])
    spatial = sorted(o for o, ts in obj_types.items() if ROOT_UP in ts)
    for o in task['objects']:
        if o not in spatial:
            raise ExportError('task object %s is not an object in the answer' % o)
    # Objects that the engine's template adds without placing them in space (no t_object) and
    # that are not constants of the task: the light sensors of the binding template are the only
    # ones among the templates the baseline runs. The theory format has no place for them except
    # as objects in space, so they are handed in as such. The judge then requires them to be
    # united in space with the other objects, which the engine does not require of them: the
    # judge decides whether the theory still holds.
    added = sorted(o for o in obj_types if o not in spatial and o not in bg_consts)

    def ancestors(t):
        out = []
        while t in sub:
            t = sub[t]
            out.append(t)
        return out

    def tname(t):
        return 'object' if t == ROOT_UP else t

    type_of, parent = {}, {}
    for o in spatial + added:
        ts = obj_types[o] - {ROOT_UP}
        leaves = [t for t in ts if not any(t in ancestors(u) for u in ts if u != t)]
        if len(leaves) > 1:
            raise ExportError('object %s has unrelated types %s' % (o, sorted(leaves)))
        if not leaves:
            type_of[o] = 'object'
            continue
        t = leaves[0]
        type_of[o] = t
        chain = [t] + ancestors(t)
        if o in added and (ROOT_UP in chain or bg_types & set(chain)):
            raise ExportError('object %s, outside space, has the type %s' % (o, sorted(chain)))
        for a, b in zip(chain, chain[1:]):
            parent[a] = tname(b)
        if chain[-1] != ROOT_UP:
            parent[chain[-1]] = 'object'

    def otype(o):
        if o in type_of:
            return type_of[o]
        if o in bg_consts:
            return bg_consts[o]
        raise ExportError('unknown object %s' % o)

    def up(t):
        if t == 'object' or t in bg_types:
            return None
        return parent[t]

    def lca(a, b):
        if a is None:
            return b
        anc = []
        t = a
        while t is not None:
            anc.append(t)
            t = up(t)
        t = b
        while t is not None:
            if t in anc:
                return t
            t = up(t)
        raise ExportError('no common type for %s and %s' % (a, b))

    def conv(term):
        """isa/isa2/s/s2 term -> (kind, [pred, args...])"""
        f, args = term
        if f in ('s', 's2'):
            return 'fluent', [args[0]] + list(args[1:])
        if f in ('isa', 'isa2'):
            if args[0] in types:
                raise ExportError('type membership used as an atom: %s' % args[0])
            return 'permanent', [args[0]] + list(args[1:])
        raise ExportError('unknown atom form %s' % f)

    # predicates and the types of their arguments, from every ground atom the template defines
    arg_types, kinds = {}, {}

    def see(term):
        kind, a = conv(term)
        p = a[0]
        if p in bg_preds:
            return
        if kinds.setdefault(p, kind) != kind:
            raise ExportError('predicate %s is both fluent and permanent' % p)
        cur = arg_types.setdefault(p, [None] * (len(a) - 1))
        if len(cur) != len(a) - 1:
            raise ExportError('predicate %s has two arities' % p)
        for i, o in enumerate(a[1:]):
            cur[i] = lca(cur[i], otype(o))

    used = set()
    init = [a[0] for a in by.get('init', [])]
    gen_perm = [a[0] for a in by.get('gen_permanent', [])]
    bg_facts = set(tuple(f) for f in bg.get('facts', []))
    own_perm = []
    for t in gen_perm:
        kind, a = conv(t)
        if a[0] in bg_preds:
            if tuple(a) not in bg_facts:
                raise ExportError('the answer adds a fact to the background: %s' % a)
            continue
        own_perm.append(a)
        used.add(a[0])
    for t in init:
        used.add(conv(t)[1][0])

    rules = {}
    for r, a in by.get('rule_body', []):
        rules.setdefault(r, {'body': [], 'head': None, 'kind': None})['body'].append(a)
    for key, kind in (('rule_arrow_head', 'static'), ('rule_head_causes', 'causal')):
        for r, a in by.get(key, []):
            d = rules.setdefault(r, {'body': [], 'head': None, 'kind': None})
            if d['head'] is not None:
                raise ExportError('rule %s has two heads' % r)
            d['head'], d['kind'] = a, kind
    var_type = {v: t for v, t in by.get('var_type', [])}
    group_of = {r: g for r, g in by.get('rule_var_group', [])}
    group_vars = {}
    for g, v in by.get('contains_var', []):
        group_vars.setdefault(g, []).append(v)
    members = {}
    for o in list(type_of) + list(bg_consts):
        t = otype(o)
        while t is not None:
            members[t] = members.get(t, 0) + 1
            t = up(t)

    out_rules = []
    for r in sorted(rules):
        d = rules[r]
        if d['head'] is None:
            raise ExportError('rule %s has no head' % r)
        vs = {}
        conv_atoms = []
        for term in d['body'] + [d['head']]:
            kind, a = conv(term)
            used.add(a[0])
            conv_atoms.append(a)
            for v in a[1:]:
                t = tname(var_type[v])
                if t != 'object' and t not in parent and t not in bg_types:
                    raise ExportError('variable %s has a type outside the theory: %s' % (v, t))
                vs[v] = t
        for v in group_vars.get(group_of.get(r), []):
            if members.get(tname(var_type[v]), 0) == 0:
                raise ExportError('rule %s ranges over an empty type' % r)
        out_rules.append({'kind': d['kind'], 'vars': vs, 'body': conv_atoms[:-1], 'head': conv_atoms[-1]})

    written = len(out_rules)
    out_rules = distinct_rules(out_rules)

    for term in [a[0] for a in by.get('is_ground_atom', [])] + init + gen_perm:
        see(term)

    # constraints, read off the incompossibility relation of the answer
    link, unique = {}, set()

    def find(p):
        while link.setdefault(p, p) != p:
            p = link[p]
        return p

    for a, b in by.get('incompossible', []):
        ka, xa = conv(a)
        kb, xb = conv(b)
        if xa[0] == xb[0]:
            if len(xa) == 3 and xa[1] == xb[1] and xa[2] != xb[2]:
                unique.add(xa[0])
            else:
                raise ExportError('unexpected incompossibility %s / %s' % (xa, xb))
        elif xa[1:] == xb[1:]:
            link[find(xa[0])] = find(xb[0])
        else:
            raise ExportError('unexpected incompossibility %s / %s' % (xa, xb))
    # A constraint over a type with a single object leaves no incompossible pair behind, so two
    # more traces of the same constraints are read: the names the engine prints for its xor
    # groups, and the helper atoms (aux_<predicate>) of its exists-unique clauses.
    for (text,) in by.get('exclusion_output', []):
        names = text.strip('"').split('+')
        for q in names[1:]:
            link[find(names[0])] = find(q)
        find(names[0])
    for name, rows in by.items():
        if name.startswith('aux_') and rows and len(rows[0]) == 2:
            unique.add(name[len('aux_'):])
    groups = {}
    for p in list(link):
        groups.setdefault(find(p), set()).add(p)
    constraints = [{'xor': sorted(g)} for g in sorted(groups.values(), key=sorted)]
    constraints += [{'exists_unique': p} for p in sorted(unique)]
    in_constraint = set(unique)
    for g in groups.values():
        in_constraint |= g

    # declare the predicates that the theory uses or that carry a constraint
    preds = {}
    for p in sorted(arg_types):
        if p in used or p in in_constraint or p in task['input_predicates']:
            if None in arg_types[p]:
                raise ExportError('predicate %s has an argument of unknown type' % p)
            preds[p] = {'args': arg_types[p], 'kind': kinds[p]}
    for p in unique:
        if p in preds and len(preds[p]['args']) != 2:
            raise ExportError('exists-unique clause on a unary predicate: %s' % p)
    constraints = [c for c in constraints
                   if all(p in preds for p in (c['xor'] if 'xor' in c else [c['exists_unique']]))]
    for c in constraints:
        if 'xor' in c and len(c['xor']) < 2:
            raise ExportError('degenerate xor %s' % c)

    theory = {
        'format': 'ae-lab-theory/1',
        'types': {t: p for t, p in sorted(parent.items())},
        'objects': {o: type_of[o] for o in spatial + added},
        'predicates': preds,
        'constraints': constraints,
        'permanent': sorted(own_perm),
        'initial': sorted(conv(t)[1] for t in init),
        'rules': out_rules,
    }
    theory['cost'] = len(theory['initial']) + len(theory['permanent']) + sum(len(r['body']) + 1 for r in out_rules)
    notes = []
    if written != len(out_rules):
        notes.append('%d of the %d rules of the answer repeat another one and are left out' % (written - len(out_rules), written))
    if added:
        notes.append('%d objects that the engine does not place in space (%s) are handed in as objects in space'
                     % (len(added), ', '.join(sorted(set(type_of[o] for o in added)))))
    if notes:
        theory['note'] = '; '.join(notes)
    return theory


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.stderr.write('usage: export.py CLINGO_OUTPUT TASK.json THEORY.json\n')
        sys.exit(2)
    found = last_answer(open(sys.argv[1]).read())
    if found is None:
        sys.stderr.write('no answer in %s\n' % sys.argv[1])
        sys.exit(1)
    th = export(found[0], json.load(open(sys.argv[2])))
    with open(sys.argv[3], 'w') as f:
        json.dump(th, f, indent=1, sort_keys=True)
        f.write('\n')
