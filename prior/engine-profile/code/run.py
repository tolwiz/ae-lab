#!/usr/bin/env python3
"""Profile of the original engine (E05): repeat the runs and compare with the cited numbers.

usage: run.py UPSTREAM GENERATE WORK_DIR

Two tasks of the original engine's own data (ECA rules 245 and 110, 11 cells, 14 time steps),
at the template with two causal rules, under clingo's default optimization strategy and under
its unsatisfiable-core strategy: three fresh runs each, one at a time. Every run is one process
of profile_one.py inside its own systemd scope (4 GiB of memory, no swap) with a hard limit of
60 s; search is cancelled at 55 s. Then, once, the three templates that the engine tries in
sequence for rule 245 (zero, one and two causal rules) under the unsatisfiable-core strategy.

Counts (ground rules and atoms) must equal the cited ones. Times and memory depend on the
machine: they are printed next to the cited figures and never fail the run.
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
TASKS = (('ECA 245, 11 cells, 14 steps (upstream task)', 'retrodict_245_b5_t14.lp'),
         ('ECA 110, 11 cells, 14 steps (upstream task)', 'predict_110_b5_t14.lp'))
STRATEGIES = ('default', 'unsat-core')
FAILED = []


def one_run(upstream, generate, task, rules, strategy, out):
    command = [sys.executable, '-B', os.path.join(HERE, 'profile_one.py'), upstream, generate, task, str(rules), strategy, out]
    command = ['timeout', '--kill-after=2s', '60s'] + command
    if shutil.which('systemd-run'):
        command = ['systemd-run', '--user', '--scope', '--quiet', '-p', 'MemoryMax=4G', '-p', 'MemorySwapMax=0'] + command
    start = time.perf_counter()
    p = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    wall = time.perf_counter() - start
    lines = [l for l in p.stdout.splitlines() if l.startswith('{')]
    if not lines:
        if p.returncode not in (124, 137):
            raise SystemExit('run failed (%s): %s' % (p.returncode, p.stderr[-400:]))
        return {'status': 'hard limit', 'outer_wall_s': wall}
    return dict(json.loads(lines[-1]), outer_wall_s=wall)


def med(runs, key):
    values = [r[key] for r in runs if isinstance(r.get(key), (int, float))]
    return median(values) if values else None


def show(label, got, cited, exact=False):
    if exact:
        ok = got == cited
        print('%-58s %12s   cited %12s   %s' % (label, got, cited, 'ok' if ok else 'MISMATCH'))
        if not ok:
            FAILED.append(label)
    else:
        text = 'not measured' if got is None else ('%.2f' % got if isinstance(got, float) else str(got))
        print('%-58s %12s   cited %12s   (machine-dependent)' % (label, text, cited))


def main():
    upstream, generate, work = [os.path.abspath(a) for a in sys.argv[1:4]]
    os.makedirs(work, exist_ok=True)
    runs = {(task, s): [] for _, task in TASKS for s in STRATEGIES}
    for rep in (1, 2, 3):
        for _, task in TASKS:
            for strategy in (STRATEGIES if rep % 2 else STRATEGIES[::-1]):
                out = os.path.join(work, '%s-%s-%d' % (task[:-len('.lp')], strategy, rep))
                r = one_run(upstream, generate, task, 2, strategy, out)
                runs[(task, strategy)].append(r)
                print('run %d  %-24s %-10s %-10s wall %6.2f s' % (rep, task, strategy, r['status'], r['outer_wall_s']), flush=True)
                shutil.rmtree(out, ignore_errors=True)
    sequence = []
    for rules in (0, 1, 2):
        out = os.path.join(work, 'sequence-%d' % rules)
        r = one_run(upstream, generate, TASKS[0][1], rules, 'unsat-core', out)
        sequence.append(r)
        print('template with %d causal rules: %-13s wall %6.2f s' % (rules, r['status'], r['outer_wall_s']), flush=True)
        shutil.rmtree(out, ignore_errors=True)
        if r['status'] != 'unsatisfiable':
            break

    with open(os.path.join(HERE, '..', 'evidence.csv'), newline='') as f:
        cited = {(r['task'], r['optimization_strategy']): r for r in csv.DictReader(f)}
    print()
    for label, task in TASKS:
        for strategy in STRATEGIES:
            rs, c = runs[(task, strategy)], cited[(label, strategy)]
            print('%s, %s strategy (medians of %d runs)' % (label, strategy, len(rs)))
            show('  ground rules', med(rs, 'ground_rules'), int(c['ground_rules']), exact=True)
            show('  ground atoms', med(rs, 'ground_atoms'), int(c['ground_atoms']), exact=True)
            show('  runs that finished before the cut-off', sum(r['status'] in ('optimum', 'unsatisfiable') for r in rs), c['runs_completed'])
            show('  wall s', med(rs, 'outer_wall_s'), c['median_wall_s'])
            show('  CPU s', med(rs, 'cpu_s'), c['median_cpu_s'])
            show('  grounding s', med(rs, 'grounding_s'), c['median_grounding_s'])
            show('  solver preparation s', med(rs, 'solver_preparation_s'), c['median_solver_preparation_s'])
            show('  search s', med(rs, 'search_s'), c['median_search_s'])
            show('  peak memory MiB (control group)', med(rs, 'peak_memory_mib'), c['median_peak_memory_mib'])
    head = runs[(TASKS[0][1], 'unsat-core')]
    print('\nThe numbers cited in ../README.md (ECA 245, unsat-core strategy)')
    show('wall s', med(head, 'outer_wall_s'), '10.57')
    g, s = med(head, 'grounding_s'), med(head, 'solver_preparation_s')
    show('grounding and solver preparation s', None if g is None or s is None else g + s, '7.86')
    show('search s', med(head, 'search_s'), '1.59')
    show('ground rules', med(head, 'ground_rules'), 2293951, exact=True)
    show('ground atoms', med(head, 'ground_atoms'), 1506435, exact=True)
    show('peak memory MiB (control group)', med(head, 'peak_memory_mib'), '816')
    show('the three templates in sequence, wall s', sum(r['outer_wall_s'] for r in sequence), '15.48')
    show('default strategy: runs that finished (of 3)', sum(r['status'] == 'optimum' for r in runs[(TASKS[0][1], 'default')]), '0')
    show('rule 110: runs that finished, either strategy (of 6)',
         sum(r['status'] == 'optimum' for s in STRATEGIES for r in runs[(TASKS[1][1], s)]), '0')
    print('clingo %s' % sorted({r['clingo'] for rs in runs.values() for r in rs if 'clingo' in r}))
    print()
    print('MISMATCH in %d line(s)' % len(FAILED) if FAILED else 'all counts match the cited numbers')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
