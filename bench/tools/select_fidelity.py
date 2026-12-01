#!/usr/bin/env python3
"""Choose the Fidelity tasks: a scripted, seeded selection, run once for a benchmark version.

  select_fidelity.py probe    run the baseline at the quick budget on the candidate tasks
  select_fidelity.py select   choose the tasks from the probe results

Candidates: every prediction task of music, rhythm, Seek Whence, binding and occlusion, and a
seeded sample of 60 of the 256 ECA prediction tasks. The selection takes every candidate the
baseline solved at the quick budget and, as headroom, a fixed number of candidates per domain
that it did not solve, drawn with the seed.
"""
import json, os, random, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'judge'))
import fidelity

SEED = 20261130
ECA_CANDIDATES = 60
UNSOLVED = [('eca', ['eca'], 4), ('rhythm and music', ['music', 'rhythm'], 2), ('seek whence', ['sw'], 1),
            ('binding', ['binding'], 3), ('occlusion', ['occlusion'], 2)]
UP = os.path.join(REPO, 'baseline', 'upstream')
PY = os.path.join(REPO, 'baseline', 'build', 'venv', 'bin', 'python')
OUT = os.path.join(REPO, 'bench', 'fidelity')


def candidates():
    rng = random.Random(SEED)
    out = []
    for d in ('music', 'rhythm', 'sw', 'binding', 'occlusion'):
        out += [(d, f) for f in fidelity.list_tasks(UP, d)]
    eca = fidelity.list_tasks(UP, 'eca')
    out += [('eca', f) for f in sorted(rng.sample(eca, ECA_CANDIDATES))]
    return out


def probe():
    import aejudge, harness
    budget = json.load(open(os.path.join(REPO, 'bench', 'budgets.json')))['fidelity']['quick']
    path = os.path.join(OUT, 'probe.json')
    done = json.load(open(path)) if os.path.isfile(path) else {'budget_cpu_s': budget, 'rows': []}
    seen = set((r['domain'], r['file']) for r in done['rows'])
    work = os.path.join(REPO, 'baseline', 'build', 'probe')
    os.makedirs(work, exist_ok=True)
    for d, f in candidates():
        if (d, f) in seen:
            continue
        task, truth = fidelity.convert(UP, d, f, PY)
        tp, hp = os.path.join(work, 'task.json'), os.path.join(work, 'theory.json')
        json.dump(task, open(tp, 'w'))
        if os.path.exists(hp):
            os.remove(hp)
        r = harness.run_solver([sys.executable, '-B', os.path.join(REPO, 'baseline', 'run_task.py'), tp, hp, str(budget)], budget)
        row = {'domain': d, 'file': f, 'sha256': task['source']['sha256'], 'cpu_s': r['cpu_s'], 'killed': r['killed']}
        if not r['killed'] and os.path.isfile(hp):
            keep = os.path.join(work, 'theories')
            os.makedirs(keep, exist_ok=True)
            shutil.copy(hp, os.path.join(keep, '%s__%s.json' % (d, f)))
            v = aejudge.judge(task, truth, aejudge.load(hp))
            row.update(valid=v['valid'], correct=bool(v['valid'] and v['correct']), reason=v['reason'], detail=v['detail'], cost=v['cost'])
        else:
            row.update(valid=False, correct=False, reason='timeout' if r['killed'] else 'no_theory', detail=None, cost=None)
        done['rows'].append(row)
        json.dump(done, open(path, 'w'), indent=1, sort_keys=True)
        print('%-10s %-44s valid=%-5s correct=%-5s cpu=%6.2f %s' % (d, f, row['valid'], row['correct'], row['cpu_s'], row['reason'] or ''), flush=True)


def select():
    rows = json.load(open(os.path.join(OUT, 'probe.json')))['rows']
    rng = random.Random(SEED + 1)
    chosen, report = [], []
    for name, domains, headroom in UNSOLVED:
        pool = sorted((r for r in rows if r['domain'] in domains), key=lambda r: (r['domain'], r['file']))
        take_s = [r for r in pool if r['correct']]
        unsolved = [r for r in pool if not r['correct']]
        rng.shuffle(unsolved)
        take_u = unsolved[:headroom]
        report.append({'group': name, 'candidates': len(pool), 'chosen_solved': len(take_s), 'chosen_unsolved': len(take_u)})
        for r in take_s + take_u:
            chosen.append({'domain': r['domain'], 'file': r['file'], 'sha256': r['sha256'], 'baseline_solved_at_selection': r['correct']})
    chosen.sort(key=lambda t: (t['domain'], t['file']))
    json.dump({'seed': SEED, 'selection': report, 'tasks': chosen}, open(os.path.join(OUT, 'tasks.json'), 'w'), indent=1, sort_keys=True)
    for r in report:
        print(r)
    print(len(chosen), 'tasks,', sum(1 for t in chosen if t['baseline_solved_at_selection']), 'solved by the baseline at selection')


if __name__ == '__main__':
    {'probe': probe, 'select': select}[sys.argv[1]]()
