#!/usr/bin/env python3
"""Build Fidelity tasks from Evans's own task files, fetched at the pinned commit.

Nothing of upstream is stored in this repository: a task is named by its upstream path and
sha256, and this tool converts it on demand. The conversion reads the facts of the upstream
file (senses, hidden, objects, time steps), the two constraint idioms its generator writes,
and the background facts of the domain's auxiliary files (grounded with clingo).
"""
import hashlib, json, os, re, subprocess

# domain -> (upstream data folder, pattern of the prediction tasks, auxiliary files that hold background facts)
DOMAINS = {
    'eca': ('eca', r'^predict_\d+_b5_t14\.lp$', []),
    'music': ('music', r'^predict_.*\.lp$', ['music_loudness.lp', 'music_space.lp']),
    'rhythm': ('rhythm', r'^predict_.*\.lp$', ['rhythm_loudness.lp', 'rhythm_space.lp', 'rhythm_drums.lp', 'rhythm_numbers.lp']),
    'sw': ('sw', r'^predict_.*\.lp$', ['letters.lp']),
    'binding': ('binding', r'^predict_.*\.lp$', ['aux_eca_space11.lp', 'aux_eca_touch.lp']),
    'occlusion': ('occlusion', r'^input_occlusion_.*\.lp$', []),
}


def list_tasks(upstream, domain):
    folder, pat, _ = DOMAINS[domain]
    return sorted(f for f in os.listdir(os.path.join(upstream, 'data', folder)) if re.match(pat, f))


def sha256_file(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def expand(arg):
    """'1..14' -> [1..14]; 'a;b' -> ['a','b']"""
    out = []
    for part in arg.split(';'):
        part = part.strip()
        m = re.match(r'^(\d+)\.\.(\d+)$', part)
        out += [str(i) for i in range(int(m.group(1)), int(m.group(2)) + 1)] if m else [part]
    return out


def atom_of(text):
    m = re.match(r'^s2?\(\s*(\w+)\s*,\s*(\w+)\s*(?:,\s*(\w+)\s*)?\)$', text.strip())
    if not m:
        raise ValueError('unexpected atom %r' % text)
    return [x for x in m.groups() if x is not None]


def background(upstream, aux, clingo_python, own_facts):
    if not aux and not own_facts:
        return {}
    out = ''
    if aux:
        files = [os.path.join(upstream, 'asp', a) for a in aux]
        out = subprocess.run([clingo_python, '-m', 'clingo', '--mode=gringo', '--text', '--warn=none'] + files,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout.decode()
    facts = [list(f) for f in own_facts]
    for line in out.split('\n'):
        m = re.match(r'^(?:gen_)?permanent\((isa2?)\((\w+),(\w+)(?:,(\w+))?\)\)\.$', line.strip())
        if m:
            facts.append([x for x in m.groups()[1:] if x is not None])
        elif line.strip() and not re.match(r'^(is_given_concept|is_concept)\(', line.strip()):
            raise ValueError('unexpected background line %r' % line)
    typing = {}
    for f in facts:
        if len(f) == 2 and f[0].startswith('t_'):
            typing.setdefault(f[1], []).append(f[0])
    size = {}
    for c, ts in typing.items():
        for t in ts:
            size[t] = size.get(t, 0) + 1
    constants = {}
    for c, ts in typing.items():
        ts = sorted(ts, key=lambda t: -size[t])
        if len(ts) > 1 and size[ts[0]] == size[ts[1]]:
            raise ValueError('constant %s has no main type' % c)
        constants[c] = ts[0]
    preds, out_facts = {}, []
    for f in facts:
        if len(f) == 2 and f[0].startswith('t_') and constants.get(f[1]) == f[0]:
            continue
        args = [constants.get(o, 'object') for o in f[1:]]
        if preds.setdefault(f[0], args) != args:
            raise ValueError('background predicate %s has inconsistent argument types' % f[0])
        out_facts.append(f)
    return {'types': sorted(set(constants.values())), 'constants': constants, 'predicates': preds, 'facts': sorted(out_facts)}


def convert(upstream, domain, fname, clingo_python):
    folder, _, aux = DOMAINS[domain]
    path = os.path.join(upstream, 'data', folder, fname)
    text = open(path).read()
    given, held, objects, steps, own_facts = {}, {}, [], [], []
    link, unique = {}, set()

    def find(p):
        while link.setdefault(p, p) != p:
            p = link[p]
        return p

    # split the file into statements (each ends with a full stop at the end of a line), so that a
    # line of a rule body is never mistaken for a fact
    statements, cur = [], []
    for line in text.split('\n'):
        line = line.split('%')[0].strip()
        if not line:
            continue
        cur.append(line)
        if line.endswith('.'):
            statements.append(' '.join(cur))
            cur = []
    if cur:
        raise ValueError('unterminated statement in %s' % fname)
    for s in statements:
        m = re.match(r'^(senses|hidden)\((.*),\s*(\d+)\)\.$', s)
        if m:
            (given if m.group(1) == 'senses' else held).setdefault(m.group(3), []).append(atom_of(m.group(2)))
            continue
        m = re.match(r'^is_object\((.*)\)\.$', s)
        if m:
            objects += expand(m.group(1))
            continue
        m = re.match(r'^is_time\((.*)\)\.$', s)
        if m:
            steps += [int(x) for x in expand(m.group(1))]
            continue
        m = re.match(r'^(?:gen_)?permanent\(isa2?\((\w+),\s*(\w+)(?:,\s*(\w+))?\)\)\.$', s)
        if m and any(x[0].isupper() for x in m.groups() if x):
            raise ValueError('a fact with a variable in %s: %r' % (fname, s))
        if m:
            own_facts.append([x for x in m.groups() if x is not None])
            continue
        m = re.match(r'^incompossible\(s\((\w+), X\), s\((\w+), X\)\)', s)
        if m:
            link[find(m.group(1))] = find(m.group(2))
            continue
        m = re.match(r'^incompossible\(s2\((\w+), X, Y\), s2\((\w+), X, Y2\)\)', s)
        if m and m.group(1) == m.group(2):
            unique.add(m.group(1))
            continue
        if s.startswith('incompossible('):
            raise ValueError('unexpected constraint in %s: %r' % (fname, s))
    if sorted(steps) != list(range(1, len(steps) + 1)):
        raise ValueError('time steps of %s are not 1..n' % fname)
    preds = {}
    for atoms in list(given.values()) + list(held.values()):
        for a in atoms:
            if preds.setdefault(a[0], len(a) - 1) != len(a) - 1:
                raise ValueError('predicate %s has two arities' % a[0])
    groups = {}
    for p in list(link):
        groups.setdefault(find(p), set()).add(p)
    constraints = [{'xor': sorted(g)} for g in sorted(groups.values(), key=sorted)] + [{'exists_unique': p} for p in sorted(unique)]
    covered = set(unique)
    for g in groups.values():
        covered |= g
    for p in preds:
        if p not in covered:
            raise ValueError('input predicate %s of %s has no constraint' % (p, fname))
    task_id = 'fidelity/%s/%s' % (domain, fname[:-len('.lp')])
    task = {'format': 'ae-lab-task/1', 'id': task_id, 'track': 'fidelity', 'steps': len(steps), 'objects': objects,
            'input_predicates': preds, 'constraints': constraints, 'given': given,
            'source': {'kind': 'upstream', 'domain': domain, 'file': fname, 'sha256': sha256_file(path)}}
    bg = background(upstream, aux, clingo_python, own_facts)
    if bg:
        task['background'] = bg
    truth = {'format': 'ae-lab-truth/1', 'id': task_id, 'held_out': held}
    return task, truth
