#!/usr/bin/env python3
"""Write SCOREBOARD.md from runs/*/score.json. The first row of every table is the baseline.

Every figure is counted again from the rows of the score, not read from its totals. A score
whose seal does not match its content is not shown. Scores of earlier benchmark versions are
listed apart, without the columns that only the current version records. A score made with a
scaled budget (harness.py --budget-scale) is a row of the table of its track and size, with
the scale in a Budget column. The page begins by saying which sizes of the current version
the baseline has been run on.

runs/borderline.json lists the tasks whose outcome changed between two runs of the same solver.
They are marked here and left out of comparisons by tools/promote.py."""
import hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ORDER = ['fidelity/quick', 'scale/quick', 'stream/quick', 'reuse/quick', 'fidelity/full', 'scale/full', 'stream/full', 'reuse/full']
TRACKS = ('fidelity', 'scale', 'stream', 'reuse')
OUTCOMES = ('solved', 'wrong_prediction', 'invalid_theory', 'timeout', 'memory', 'no_theory',
            'undetermined_compatible', 'undetermined_abstained', 'undetermined_other')


def seal(entry):
    body = json.dumps({k: v for k, v in entry.items() if k != 'seal'}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


def recount(e):
    """The figures of one track of one run, from its rows."""
    rows = e['rows']
    scored = [r for r in rows if r.get('scored', True)]
    solved = [r for r in scored if r['correct']]
    role = lambda name: [r for r in rows if r.get('role') == name]
    c = {'tasks': len(rows), 'scored': len(scored), 'undetermined': len(rows) - len(scored), 'solved': len(solved),
         'as_written': sum(1 for r in solved if r.get('spatial_unity_as_written')),
         'no_repeat': sum(1 for r in rows if r['valid'] and r.get('trace_repeats') is False),
         'targets': len(role('target')), 'targets_solved': sum(1 for r in role('target') if r['correct']),
         'sources': len(role('source')), 'sources_solved': sum(1 for r in role('source') if r['correct']),
         'cpu': sum(r['cpu_s'] for r in rows), 'peak': max([r['peak_rss_mib'] for r in rows] or [0])}
    for o in OUTCOMES:
        c[o] = sum(1 for r in rows if r['outcome'] == o)
    return c


def top_rung(e):
    """Highest rung on which every task was solved, counting up from the first rung."""
    rungs = {}
    for r in e['rows']:
        if 'rung' in r:
            rungs.setdefault(r['rung'], []).append(r['correct'])
    best = 0
    for k in sorted(rungs):
        if all(rungs[k]):
            best = k
        else:
            break
    return best if rungs else None


def base_key(key):
    """The key of the table a score belongs to: its own key without the budget scale."""
    return re.sub(r'@[^/]+', '', key)


def scale_of(e):
    return e.get('budget_scale', 1)


def status(version, baseline):
    """Which sizes of this benchmark version the baseline has been run on, at the full budget.
    A score counts only if it is complete, on development seeds, and its seal matches its content."""
    out = []
    for size in ('quick', 'full'):
        done = []
        for track in TRACKS:
            e = baseline.get('%s/%s' % (track, size))
            if e and e['bench_version'] == version and e.get('complete', True) and e['seeds'] == 'development' and seal(e) == e.get('seal'):
                done.append(track)
        if len(done) == len(TRACKS):
            out.append('The %s size has been run on all four tracks.' % size)
        elif done:
            out.append('The %s size has been run on %s only.' % (size, ', '.join(done)))
        else:
            out.append('The %s size has not been run yet.' % size)
    return ['## Status of the baseline', '', 'Benchmark version %s, development seeds. %s' % (version, ' '.join(out)), '']


def borderline():
    path = os.path.join(REPO, 'runs', 'borderline.json')
    return json.load(open(path)) if os.path.isfile(path) else {'why': '', 'tasks': [], 'retired': []}


def main():
    version = open(os.path.join(REPO, 'bench', 'VERSION')).read().strip()
    runs = {}
    edge = borderline()
    root = os.path.join(REPO, 'runs')
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name, 'score.json')
        if os.path.isfile(path):
            runs[name] = json.load(open(path))['results']
    names = (['baseline'] if 'baseline' in runs else []) + [n for n in sorted(runs) if n != 'baseline']
    every = [k for k in ORDER if any(k in runs[n] for n in names)]
    every += sorted(set(k for n in names for k in runs[n] if k not in ORDER))     # held-out seeds, scaled budgets
    unsealed = [(n, k) for k in every for n in names if k in runs[n] and seal(runs[n][k]) != runs[n][k].get('seal')]
    shown = lambda n, k: k in runs[n] and (n, k) not in unsealed
    current = [k for k in every if any(shown(n, k) and runs[n][k]['bench_version'] == version for n in names)]
    keys = []                                  # one table per track and size: scaled budgets join the table of the full one
    for k in [k for k in ORDER if k in current or any(base_key(c) == k for c in current)] + current:
        if base_key(k) not in keys:
            keys.append(base_key(k))
    L = ['# Scoreboard', '',
         'Generated by `judge/scoreboard.py` from `runs/*/score.json`. Do not edit by hand. Benchmark version %s.' % version, '',
         'A task is solved when the returned theory is valid for the judge and predicts every held-out value. '
         'The other columns say why the remaining tasks failed: a valid theory with a wrong prediction, a theory the judge '
         'rejects, the CPU budget, the memory limit, or a solver that ended without a theory. '
         'CPU is the total over the tasks of a track, in CPU seconds, timeouts included. '
         'Peak memory is the quantity the memory limit applies to.', '',
         'The judge requires spatial unity as Evans\'s program checks it, which is weaker than Def. 12 as written '
         '(`judge/SPATIAL_UNITY.md`). "Solved, Def. 12 as written" says how many of the solved tasks have a theory that '
         'also satisfies the written definition. "Valid, no cycle seen" counts the valid theories whose trace did not '
         'repeat within 256 steps after the end of the task: for these the unity conditions were checked on a finite stretch only.', '',
         'On the stream track a step is scored only when the rows given so far determine the next row '
         '(ring order known, all 256 elementary rules admitted). The other steps are neither solved nor failed: '
         'their columns say whether the solver gave one of the rows that can follow, gave no theory, or gave something else.', '']
    L += status(version, runs.get('baseline', {}))
    if not keys:
        L += ['No run on benchmark version %s yet.' % version, '']
    for k in keys:
        # every run at the full budget first (the baseline leads), then its scores with a scaled budget
        rows = [(n, runs[n][c]) for n in names
                for c in sorted((c for c in current if base_key(c) == k and shown(n, c) and runs[n][c]['bench_version'] == version),
                                key=lambda c: (scale_of(runs[n][c]) != 1, -scale_of(runs[n][c])))]
        scaled = any(scale_of(e) != 1 for _, e in rows)
        e0, c0 = rows[0][1], recount(rows[0][1])
        marked = sorted(b['task'] for b in edge['tasks'] if b['track'] == k)
        open_steps = any(recount(e)['undetermined'] for _, e in rows)
        line = ('%d tasks, %g CPU seconds and %s MiB per task, %s seeds.'
                % (c0['tasks'], e0['budget_cpu_s'] / scale_of(e0), e0['memory_limit_mib'], e0['seeds']))
        if scaled:
            line += ' The Budget column gives the scale applied to the CPU budget and the CPU seconds per task that result.'
        if open_steps:
            line += ' %d steps are scored; on the other %d the next row is not determined.' % (c0['scored'], c0['undetermined'])
        if marked:
            line += ' Borderline: %s (see the last section).' % ', '.join('`%s`' % t for t in marked)
        L += ['## %s' % k, '', line, '']
        families = c0['targets'] > 0
        head = ['Run'] + (['Budget'] if scaled else []) + (['Targets solved', 'Sources solved'] if families else ['Solved'])
        head += ['Solved, Def. 12 as written', 'Wrong prediction', 'Invalid theory', 'Timeout', 'Memory', 'No theory']
        if open_steps:
            head += ['Not determined: a row that can follow', 'Not determined: no theory', 'Not determined: other']
        head += ['Valid, no cycle seen', 'CPU s', 'Peak memory MiB']
        ladder = any(top_rung(e) is not None for _, e in rows)
        if ladder:
            head.append('Highest rung fully solved')
        head += ['Commit', 'Notes']
        L += ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
        for n, e in rows:
            c = recount(e)
            notes = []
            if not e.get('complete', True):
                notes.append('partial run')
            if e['bench_sha256'] != e0['bench_sha256'] or e['judge_sha256'] != e0['judge_sha256']:
                notes.append('different bench or judge')
            cells = [n] + (['x%g (%g s)' % (scale_of(e), e['budget_cpu_s'])] if scaled else [])
            cells += (['%d of %d' % (c['targets_solved'], c['targets']), '%d of %d' % (c['sources_solved'], c['sources'])]
                      if families else ['%d of %d' % (c['solved'], c['scored'])])
            cells += ['%d of %d' % (c['as_written'], c['solved'])]
            cells += [str(c[o]) for o in ('wrong_prediction', 'invalid_theory', 'timeout', 'memory', 'no_theory')]
            if open_steps:
                cells += [str(c[o]) for o in ('undetermined_compatible', 'undetermined_abstained', 'undetermined_other')]
            cells += [str(c['no_repeat']), '%.0f' % c['cpu'], '%.0f' % c['peak']]
            if marked:
                by = {r['task']: r['outcome'] for r in e['rows']}
                notes.append('borderline: ' + ', '.join('%s %s' % (t.rsplit('/', 1)[-1], by.get(t, 'not run').replace('_', ' ')) for t in marked))
            if ladder:
                t = top_rung(e)
                cells.append('-' if t is None else str(t))
            cells += ['`%s`' % e['commit'][:12], '; '.join(notes)]
            L.append('| ' + ' | '.join(cells) + ' |')
        L.append('')
    older = [(n, k) for k in every for n in names if shown(n, k) and runs[n][k]['bench_version'] != version]
    if older:
        L += ['## Earlier benchmark versions', '',
              'Scores produced with an earlier version of the benchmark or of the judge. They are not comparable with the tables above.', '',
              '| Run | Track | Version | Solved | Wrong prediction | Invalid theory | Timeout | Memory | No theory | CPU s | Commit |', '|' + '---|' * 11]
        for n, k in older:
            e = runs[n][k]
            c = recount(e)
            L.append('| %s | %s | %s | %d of %d | %d | %d | %d | %d | %d | %.0f | `%s` |'
                     % (n, k, e['bench_version'], c['solved'], c['scored'], c['wrong_prediction'], c['invalid_theory'],
                        c['timeout'], c['memory'], c['no_theory'], c['cpu'], e['commit'][:12]))
        L.append('')
    if unsealed:
        L += ['Not shown, because the seal does not match the content: %s.' % ', '.join('`%s` %s' % u for u in unsealed), '']
    if edge['tasks'] or edge.get('retired'):
        L += ['## Borderline tasks', '',
              'A task is borderline when two runs of the same solver gave it different outcomes at the same budget. '
              + edge['why'] + ' The counts above include these tasks; `tools/promote.py` leaves them out of every comparison. '
              'Any later re-run that changes an outcome adds the task to this list (`tools/stability.py --update`).', '',
              '| Track | Task | Outcomes seen | Where |', '|---|---|---|---|']
        for b in edge['tasks']:
            L.append('| %s | `%s` | %s | %s |' % (b['track'], b['task'], ', '.join(o.replace('_', ' ') for o in b['outcomes']), b['seen']))
        for b in edge.get('retired', []):
            L.append('| %s | `%s` (no longer in the benchmark) | %s | %s |' % (b['track'], b['task'], ', '.join(o.replace('_', ' ') for o in b['outcomes']), b['seen']))
        L.append('')
    with open(os.path.join(REPO, 'SCOREBOARD.md'), 'w') as f:
        f.write('\n'.join(L))
    print('wrote SCOREBOARD.md: %d runs, %d tables of version %s, %d earlier scores, %d not shown' % (len(names), len(keys), version, len(older), len(unsealed)))


if __name__ == '__main__':
    main()
