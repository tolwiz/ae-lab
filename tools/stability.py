#!/usr/bin/env python3
"""Compare repeated runs of the same solver: which tasks change outcome from one run to another.

usage: stability.py [--csv OUT.csv] [--update 'WHERE'] SCORE.json SCORE.json [SCORE.json ...]

Prints one line per task whose outcome differs between the runs and a summary per track.
Only tasks present in every run are compared (a track whose tasks were replaced has none).
  --csv OUT.csv    also write the full table: one row per task, one column per run
  --update WHERE   add every task that changes outcome to runs/borderline.json, with WHERE
                   as the description of the runs compared. A task already listed keeps its
                   entry and gains the new outcomes. Nothing is ever removed.
"""
import csv, json, os, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIST = os.path.join(REPO, 'runs', 'borderline.json')


def main():
    args = sys.argv[1:]
    out = where = None
    while args[:1] in (['--csv'], ['--update']):
        if args[0] == '--csv':
            out = args[1]
        else:
            where = args[1]
        args = args[2:]
    if len(args) < 2:
        sys.stderr.write(__doc__)
        sys.exit(2)
    runs = [json.load(open(p))['results'] for p in args]
    rows, changes = [], []
    for key in sorted(set(runs[0]).intersection(*runs[1:])):
        per_run = [{r['task']: r for r in run[key]['rows']} for run in runs]
        tasks = [r['task'] for r in runs[0][key]['rows'] if all(r['task'] in p for p in per_run)]
        changed = 0
        for t in tasks:
            outs = [p[t]['outcome'] for p in per_run]
            cpus = ['%.2f' % p[t]['cpu_s'] for p in per_run]
            same = len(set(outs)) == 1
            changed += 0 if same else 1
            rows.append([key, t, 'stable' if same else 'CHANGES'] + outs + cpus)
            if not same:
                changes.append((key, t, sorted(set(outs))))
                print('%-14s %-44s %s' % (key, t, ' / '.join(outs)))
        solved = [sum(1 for t in tasks if p[t]['outcome'] == 'solved') for p in per_run]
        cpu = ['%.0f' % sum(p[t]['cpu_s'] for t in tasks) for p in per_run]
        print('%-14s %d tasks in every run, %d change outcome; solved per run: %s; CPU s per run: %s'
              % (key, len(tasks), changed, ' '.join(map(str, solved)), ' '.join(cpu)))
    if out:
        n = len(runs)
        with open(out, 'w', newline='') as f:
            w = csv.writer(f, lineterminator='\n')
            w.writerow(['track', 'task', 'stability'] + ['outcome_run%d' % (i + 1) for i in range(n)] + ['cpu_s_run%d' % (i + 1) for i in range(n)])
            w.writerows(rows)
    if where is not None:
        data = json.load(open(LIST))
        listed = {(b['track'], b['task']): b for b in data['tasks']}
        added = 0
        for key, t, outs in changes:
            if (key, t) in listed:
                listed[(key, t)]['outcomes'] = sorted(set(listed[(key, t)]['outcomes']) | set(outs))
            else:
                data['tasks'].append({'track': key, 'task': t, 'outcomes': outs, 'seen': where})
                added += 1
        with open(LIST, 'w') as f:
            json.dump(data, f, indent=1)
            f.write('\n')
        print('borderline list: %d tasks added, %d listed' % (added, len(data['tasks'])))


if __name__ == '__main__':
    main()
