"""Replay a complete exported Evans theory against the current observations."""
from itertools import product


def ground_rules(theory, background):
    domains = {}
    objects = dict(theory['objects'], **background.get('constants', {}))
    for obj, kind in objects.items():
        while kind is not None:
            domains.setdefault(kind, []).append(obj)
            kind = theory['types'].get(kind)
    permanent = {tuple(a) for a in theory['permanent'] + background.get('facts', [])}
    compiled = {'static': [], 'causal': []}
    for rule in theory['rules']:
        names = list(rule['vars'])
        for values in product(*(domains.get(rule['vars'][v], []) for v in names)):
            binding = dict(zip(names, values))

            def atom(a):
                return (a[0], *(binding[v] for v in a[1:]))

            body = {atom(a) for a in rule['body']}
            # A missing permanent/background atom can never become true.
            if any(theory['predicates'].get(a[0], {}).get('kind') != 'fluent'
                   for a in body - permanent):
                continue
            compiled[rule['kind']].append((body - permanent, atom(rule['head'])))
    return compiled


def covers(theory, task):
    rules = ground_rules(theory, task.get('background', {}))
    exclusive = {}
    functions = set()
    for c in theory['constraints']:
        if 'xor' in c:
            for p in c['xor']:
                exclusive.setdefault(p, set()).update(set(c['xor']) - {p})
        else:
            functions.add(c['exists_unique'])

    def close(facts):
        facts = set(facts)
        while True:
            new = {head for body, head in rules['static'] if body <= facts} - facts
            if not new:
                return facts
            facts.update(new)

    def advance(previous):
        effects = {head for body, head in rules['causal'] if body <= previous}

        def frame(bound):
            forbidden = {(q, *a[1:]) for a in bound for q in exclusive.get(a[0], ())}
            values = {}
            for a in bound:
                if a[0] in functions:
                    values.setdefault(a[:2], set()).add(a[2])
            kept = {a for a in previous - forbidden
                    if a[0] not in functions or not (values.get(a[:2], set()) - {a[2]})}
            return close(effects | kept)

        lower, upper = close(effects), close(effects | previous)
        while lower != upper:
            bounds = frame(upper), frame(lower)
            if bounds == (lower, upper):
                return None
            lower, upper = bounds
        return lower

    observations = {int(t): {tuple(a) for a in row} for t, row in task['given'].items()}
    state = close(tuple(a) for a in theory['initial'])
    for step in range(1, max(observations, default=0) + 1):
        if step > 1:
            state = advance(state)
        if state is None or not observations.get(step, set()) <= state:
            return False
    return True
