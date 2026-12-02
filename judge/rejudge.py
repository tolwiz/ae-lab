#!/usr/bin/env python3
"""Recompute the verdicts of a run from the theories it kept.

usage: rejudge.py RUN_ID

For every task of runs/RUN_ID/score.json that returned a theory on development seeds, the task
and its truth are built again, the kept theory is checked against the digest in the score and
judged again, and the outcome is compared with the recorded one. Exit 0 only if all agree.
Tasks without a theory (timeout, memory, no theory) have nothing to recompute.
"""
import hashlib, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'bench'))
import aejudge
import harness
import tracks


def outcome(task, truth, theory_path):
    try:
        v = aejudge.judge(task, truth, aejudge.load(theory_path))
    except Exception:               # a rejected theory, or one that breaks the judge
        v = {'valid': False, 'correct': False, 'compatible': None}
    if truth.get('determined', True) is False:
        return 'undetermined_compatible' if v['valid'] and v.get('compatible') else 'undetermined_other'
    return 'solved' if v['valid'] and v['correct'] else 'wrong_prediction' if v['valid'] else 'invalid_theory'


def main():
    if len(sys.argv) != 2:
        sys.stderr.write(__doc__)
        return 2
    run = sys.argv[1]
    score = json.load(open(os.path.join(REPO, 'runs', run, 'score.json')))['results']
    checked = bad = 0
    for key in sorted(score):
        e = score[key]
        if e['seeds'] != 'development':
            print('%-14s held-out seeds: theories are not kept' % key)
            continue
        if e['bench_version'] != tracks.VERSION:
            print('%-14s benchmark version %s, not the current one' % (key, e['bench_version']))
            continue
        rows = {r['task']: r for r in e['rows']}
        n = 0
        for spec in tracks.tasks(e['track'], e['size']):
            task, truth = tracks.build(spec)
            r = rows.get(task['id'])
            if r is None or not r.get('returned'):
                continue
            path = os.path.join(REPO, 'runs', run, 'theories', e['size'] + harness.scale_tag(e.get('budget_scale', 1)), task['id'] + '.json')
            n += 1
            if not os.path.isfile(path):
                print('%-14s %-44s theory not kept' % (key, task['id'])); bad += 1
            elif hashlib.sha256(open(path, 'rb').read()).hexdigest() != r['theory_sha256']:
                print('%-14s %-44s theory differs from the digest in the score' % (key, task['id'])); bad += 1
            else:
                again = outcome(task, truth, path)
                if again != r['outcome']:
                    print('%-14s %-44s recorded %s, now %s' % (key, task['id'], r['outcome'], again)); bad += 1
        checked += n
        print('%-14s %d theories judged again' % (key, n))
    print('%d theories, %d disagreements' % (checked, bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
