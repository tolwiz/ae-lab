#!/usr/bin/env python3
"""The benchmark: which tasks each track and size contains, and how to build them.

tasks(track, size) -> list of task specifications (plain dicts)
build(spec)        -> (task, truth) in the judge's formats
budget(track, size)-> CPU seconds allowed per task
Development seeds are in this folder. Held-out seeds, used only to confirm a result on the
`full` size, are read from the file named by the environment variable AE_LAB_HELDOUT.
"""
import hashlib, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, 'tools'))
import fidelity, gen_eca

UPSTREAM = os.path.join(REPO, 'baseline', 'upstream')
CLINGO_PYTHON = os.path.join(REPO, 'baseline', 'build', 'venv', 'bin', 'python')
VERSION = open(os.path.join(HERE, 'VERSION')).read().strip()


def _load(name):
    with open(os.path.join(HERE, name)) as f:
        return json.load(f)


def budget(track, size):
    return _load('budgets.json')[track][size]


def memory_limit():
    return _load('budgets.json')['memory_mib']


def seeds(size, heldout):
    if not heldout:
        return _load('dev_seeds.json')[size]
    path = os.environ.get('AE_LAB_HELDOUT')
    if not path:
        raise SystemExit('held-out seeds requested but AE_LAB_HELDOUT is not set')
    with open(path) as f:
        return json.load(f)[size]


def tasks(track, size, heldout=False):
    if track == 'fidelity':
        return [dict(kind='upstream', **t) for t in _load('fidelity/tasks.json')['tasks']]
    if track == 'scale':
        lad = _load('scale/ladder.json')
        out = []
        for rung in lad['rungs'][size]:
            for rule in lad['rules']:
                for seed in seeds(size, heldout)['scale']:
                    out.append(dict(kind='eca', rule=rule, cells=rung['cells'], steps=rung['steps'], seed=seed, rung=rung['rung']))
        return out
    if track == 'stream':
        cfg = _load('stream/streams.json')[size]
        out = []
        for seed in seeds(size, heldout)['stream']:
            for rule in gen_eca.stream_rules(cfg['worlds'], cfg['cells'], cfg['steps'], seed):
                group = 'r%d-c%d-t%d-%s' % (rule, cfg['cells'], cfg['steps'], seed)
                for shown in range(cfg['first_prefix'], cfg['steps']):
                    out.append(dict(kind='eca_prefix', rule=rule, cells=cfg['cells'], steps=cfg['steps'], seed=seed, shown=shown, group=group))
        return out
    if track == 'reuse':
        cfg = _load('stream/families.json')[size]
        out = []
        for rule in cfg['rules']:
            for seed in seeds(size, heldout)['reuse']:
                group = 'r%d-%s' % (rule, seed)
                for i in range(cfg['sources'] + cfg['targets']):
                    out.append(dict(kind='eca_family', rule=rule, cells=cfg['cells'], steps=cfg['steps'], seed='%s-%02d' % (seed, i),
                                    group=group, role='source' if i < cfg['sources'] else 'target', index=i))
        return out
    raise SystemExit('unknown track %r' % track)


def tag(*parts):
    """A short opaque name: task names must not reveal the rule of the automaton."""
    return hashlib.sha256('|'.join(str(p) for p in parts).encode()).hexdigest()[:6]


def build(spec):
    if spec['kind'] == 'upstream':
        task, truth = fidelity.convert(UPSTREAM, spec['domain'], spec['file'], CLINGO_PYTHON)
        if task['source']['sha256'] != spec['sha256']:
            raise SystemExit('upstream file %s/%s does not have the recorded digest' % (spec['domain'], spec['file']))
        return task, truth
    if spec['kind'] == 'eca':
        tid = 'scale/rung%02d-%s' % (spec['rung'], tag('scale', spec['rule'], spec['cells'], spec['steps'], spec['seed']))
        task, truth = gen_eca.make(tid, 'scale', spec['rule'], spec['cells'], spec['steps'], spec['seed'])
        task['rung'] = spec['rung']
        return task, truth
    if spec['kind'] == 'eca_prefix':
        group = 'world-' + tag('stream', spec['group'])
        tid = 'stream/%s/k%02d' % (group, spec['shown'])
        task, truth = gen_eca.make(tid, 'stream', spec['rule'], spec['cells'], spec['steps'], spec['seed'], shown=spec['shown'], determinacy=True)
        task['group'] = group
        return task, truth
    if spec['kind'] == 'eca_family':
        group = 'family-' + tag('reuse', spec['group'])
        tid = 'reuse/%s/%s%02d' % (group, spec['role'][0], spec['index'])
        task, truth = gen_eca.make(tid, 'reuse', spec['rule'], spec['cells'], spec['steps'], spec['seed'])
        task['group'], task['role'] = group, spec['role']
        return task, truth
    raise SystemExit('unknown task kind %r' % spec.get('kind'))
