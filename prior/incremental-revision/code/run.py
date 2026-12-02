#!/usr/bin/env python3
"""Updating against recomputing (E23, E24): re-run both arms and compare with the cited numbers.

usage: run.py [--jobs N] [--only short|long] [--keep DIR]

For every case and for two repetitions, the two arms of worker.py run one after the other, each
in its own process (updating first in the first repetition, rebuilding first in the second).
After every event the answers of the two arms to the same question under the same criterion are
paired and compared on everything an answer certifies. CPU is the CPU time of each worker
process, as the operating system reports it at exit.

--jobs N runs N cases at a time (default 1, as in the cited run); the counts do not depend on it.
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ARMS = ('updating', 'rebuilding')
CERTIFYING = ('determined', 'ambiguous', 'refuted')
FAILED = []


def run_worker(arm, case_path, out_path):
    p = subprocess.Popen([sys.executable, '-B', os.path.join(HERE, 'worker.py'), arm, case_path, out_path],
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = p.stderr.read()
    _, status, usage = os.wait4(p.pid, 0)
    p.returncode = os.waitstatus_to_exitcode(status)
    if p.returncode != 0:
        raise SystemExit('worker failed on %s (%s): %s' % (os.path.basename(case_path), arm, err.decode()[-400:]))
    return usage.ru_utime + usage.ru_stime


def load(path):
    return {r['k']: r for r in map(json.loads, open(path))}


def lowest_cost(record):
    """The lowest cost that the O0 and O1 answers of one version certify, if any."""
    values = {a['key'][2] for a in record['answers'] if a['mode'] in ('O0', 'O1') and a['key'][0] in CERTIFYING
              and a['key'][0] != 'refuted' and a['key'][2] is not None}
    return next(iter(values)) if len(values) == 1 else None


def is_refuted(record):
    return any(a['key'] and a['key'][0] == 'refuted' for a in record['answers'])


def one_case(case_path, work):
    """Both arms, two repetitions, on one case; returns the counts of the evidence tables."""
    case = json.load(open(case_path))
    name = os.path.basename(case_path)[:-len('.json')]
    events = case['events']
    depth = [0]
    for e in events:
        depth.append(depth[-1] + (1 if e['kind'] == 'tick' else 0))
    roster = [(q['id'], m) for q in case['start']['queries'] for m in ('L', 'O0', 'O1')]
    out = {'name': name, 'kind': case['kind'], 'objects': len(case['start']['B']),
           'time_steps': depth[-1], 'resets': sum(1 for e in events if e['kind'] != 'tick'), 'reps': []}
    for rep in (1, 2):
        cpu, recs = {}, {}
        for arm in (ARMS if rep % 2 else ARMS[::-1]):
            path = os.path.join(work, '%s_rep%d_%s.jsonl' % (name, rep, arm))
            cpu[arm] = run_worker(arm, case_path, path)
            recs[arm] = load(path)
        r = {'cpu': cpu, 'pairs': 0, 'identical': 0, 'uncertified_both': 0, 'disagreements': 0,
             'pairs_beyond_8': 0, 'identical_beyond_8': 0, 'paths': {}, 'steps': []}
        for k in range(len(events) + 1):
            u, f = recs['updating'][k], recs['rebuilding'][k]
            assert [(a['query'], a['mode']) for a in u['answers']] == roster == [(a['query'], a['mode']) for a in f['answers']], (name, k)
            if k:
                path = u['update'].get('path') or u['update']['status']
                r['paths'][path] = r['paths'].get(path, 0) + 1
            for au, af in zip(u['answers'], f['answers']):
                cu, cf = au['key'][0] in CERTIFYING, af['key'][0] in CERTIFYING
                stale = cu and not u.get('history_is_current')
                same = au['key'] == af['key'] and not stale
                r['pairs'] += 1
                r['identical'] += same
                r['uncertified_both'] += (not same) and not cu and not cf
                r['disagreements'] += (not same) and (cu or cf)
                if depth[k] > 8:
                    r['pairs_beyond_8'] += 1
                    r['identical_beyond_8'] += same
            r['steps'].append({'k': k, 'committed': u['update']['status'] == 'committed',
                               'lowest_cost': lowest_cost(f), 'refuted': is_refuted(f)})
        # time steps after which no previously cheapest theory survives: the lowest cost rises, or
        # the class becomes empty (judged on the rebuilding arm)
        r['losses'] = [b['k'] for a, b in zip(r['steps'], r['steps'][1:])
                       if (isinstance(a['lowest_cost'], int) and isinstance(b['lowest_cost'], int) and b['lowest_cost'] > a['lowest_cost'])
                       or (b['refuted'] and not a['refuted'])]
        # the same, counted only across versions that the updating arm committed
        seen, prev = set(), None
        for s in r['steps']:
            if s['k'] > 0 and s['committed']:
                if s['refuted'] and not prev['refuted']:
                    seen.add(s['k'])
                elif prev['lowest_cost'] is not None and s['lowest_cost'] is not None and s['lowest_cost'] > prev['lowest_cost']:
                    seen.add(s['k'])
            if s['committed'] or s['k'] == 0:
                prev = s
        r['losses_committed'] = seen
        out['reps'].append(r)
        out['depth'] = depth
    return out


def check(label, got, cited, tol=None):
    if tol is None:
        ok = got == cited
        print('%-64s %9s   cited %9s   %s' % (label, got, cited, 'ok' if ok else 'MISMATCH'))
        if not ok:
            FAILED.append(label)
    else:
        print('%-64s %9.1f   cited %9.1f   (machine-dependent)' % (label, got, cited))


def table(path):
    with open(os.path.join(HERE, '..', path), newline='') as f:
        return list(csv.DictReader(f))


def short_cases(results):
    rows = []
    for c in results:
        a, b = c['reps']
        paths = {k: a['paths'].get(k, 0) + b['paths'].get(k, 0) for k in set(a['paths']) | set(b['paths'])}
        attempts = sum(paths.values())
        inc, full = paths.get('copy_on_write_incremental', 0), paths.get('full_rebuild', 0)
        rows.append({'case': c['name'][len('case_'):], 'kind': c['kind'], 'objects': c['objects'], 'time_steps': c['time_steps'],
                     'resets': c['resets'], 'paired_answers': a['pairs'] + b['pairs'],
                     'identical_and_certified': a['identical'] + b['identical'],
                     'uncertified_on_both_sides': a['uncertified_both'] + b['uncertified_both'],
                     'disagreements': a['disagreements'] + b['disagreements'],
                     'transitions_losing_every_cheapest_theory': len(a['losses_committed'] | b['losses_committed']),
                     'updates_incremental': inc, 'updates_full_rebuild': full, 'updates_refused': attempts - inc - full,
                     'cpu_s_updating': a['cpu']['updating'] + b['cpu']['updating'],
                     'cpu_s_rebuilding': a['cpu']['rebuilding'] + b['cpu']['rebuilding']})
    tot = lambda col: sum(r[col] for r in rows)
    print('\nShort cases (E23)')
    check('cases', len(rows), 24)
    check('generated cases', sum(1 for r in rows if r['kind'] == 'generated'), 16)
    check('largest number of objects', max(r['objects'] for r in rows if r['kind'] == 'generated'), 8)
    check('paired answers', tot('paired_answers'), 3288)
    check('identical and certified on both sides', tot('identical_and_certified'), 3282)
    check('uncertified on both sides', tot('uncertified_on_both_sides'), 6)
    check('disagreements', tot('disagreements'), 0)
    check('update attempts', tot('updates_incremental') + tot('updates_full_rebuild') + tot('updates_refused'), 308)
    check('  of which rebuilt the whole history', tot('updates_full_rebuild'), 34)
    check('time steps that ruled out every cheapest theory', tot('transitions_losing_every_cheapest_theory'), 33)
    check('  cases with at least one', sum(1 for r in rows if r['transitions_losing_every_cheapest_theory']), 22)
    cited = table('evidence_short_cases.csv')
    cols = [k for k in cited[0] if not k.startswith('cpu_s')]
    same = sum(all(str(r[k]) == c[k] or (k == 'objects' and c[k] == '') for k in cols) for r, c in zip(rows, cited))
    check('cases whose counts equal the row of evidence_short_cases.csv', same, len(cited))
    check('CPU seconds, updating', tot('cpu_s_updating'), 851.5, tol=True)
    check('CPU seconds, rebuilding', tot('cpu_s_rebuilding'), 852.2, tol=True)


def long_histories(results):
    rows = []
    for c in results:
        for i, r in enumerate(c['reps'], 1):
            beyond = sum(1 for k in r['losses'] if c['depth'][k] > 8)
            rows.append({'history': c['name'][len('history_'):], 'repetition': i, 'objects': c['objects'],
                         'time_steps': c['time_steps'], 'resets': c['resets'], 'paired_answers': r['pairs'],
                         'identical_and_certified': r['identical'], 'paired_answers_beyond_step_8': r['pairs_beyond_8'],
                         'identical_beyond_step_8': r['identical_beyond_8'],
                         'transitions_losing_every_cheapest_theory': len(r['losses']), 'of_which_beyond_step_8': beyond,
                         'cpu_s_updating': r['cpu']['updating'], 'cpu_s_rebuilding': r['cpu']['rebuilding']})
    tot = lambda col: sum(r[col] for r in rows)
    print('\n32-step histories (E24)')
    check('histories', len(results), 2)
    check('time steps and objects', sorted({(r['time_steps'], r['objects']) for r in rows}), [(32, 4)])
    check('paired answers', tot('paired_answers'), 1224)
    check('identical and certified on both sides', tot('identical_and_certified'), 1224)
    check('  of which beyond step 8', tot('identical_beyond_step_8'), 900)
    cited = table('evidence_long_histories.csv')
    cols = [k for k in cited[0] if not k.startswith('cpu_s')]
    same = sum(all(str(r[k]) == c[k] for k in cols) for r, c in zip(rows, cited))
    check('rows whose counts equal the row of evidence_long_histories.csv', same, len(cited))
    check('CPU seconds, updating', tot('cpu_s_updating'), 83.7, tol=True)
    check('CPU seconds, rebuilding', tot('cpu_s_rebuilding'), 85.0, tol=True)


def main():
    args = sys.argv[1:]
    jobs = int(args[args.index('--jobs') + 1]) if '--jobs' in args else 1
    only = args[args.index('--only') + 1] if '--only' in args else None
    keep = args[args.index('--keep') + 1] if '--keep' in args else None
    work = keep or tempfile.mkdtemp(prefix='incremental_revision_')
    os.makedirs(work, exist_ok=True)
    lock = threading.Lock()

    def folder(sub):
        d = os.path.join(HERE, sub)
        return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith('.json')]

    def do(path):
        r = one_case(path, work)
        with lock:
            print('%-12s done: %4d paired answers, %4d identical; CPU %.1f s updating, %.1f s rebuilding' % (
                r['name'], sum(x['pairs'] for x in r['reps']), sum(x['identical'] for x in r['reps']),
                sum(x['cpu']['updating'] for x in r['reps']), sum(x['cpu']['rebuilding'] for x in r['reps'])), flush=True)
        return r

    try:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            if only in (None, 'short'):
                short_cases(list(pool.map(do, folder('short_cases'))))
            if only in (None, 'long'):
                long_histories(list(pool.map(do, folder('long_histories'))))
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
    print()
    print('MISMATCH in %d line(s)' % len(FAILED) if FAILED else 'all counts match the cited numbers')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
