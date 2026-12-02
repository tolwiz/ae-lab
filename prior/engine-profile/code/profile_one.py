#!/usr/bin/env python3
"""One profiling run: one task, one template, one optimization strategy. Prints one JSON line.

usage: profile_one.py UPSTREAM GENERATE INPUT.lp CAUSAL_RULES STRATEGY RUN_DIR

UPSTREAM is a checkout of the original engine, GENERATE the program built from Generate.hs.
The original modules write the program for the template; the original ASP files (judgement.lp,
constraints.lp, costs.lp) are loaded unmodified through the clingo Python API. Search is
cancelled 55 s after the start of the run. STRATEGY is `default` or `unsat-core`.
"""
import json
import os
import resource
import shutil
import subprocess
import sys
import time

import clingo

CANCEL_AT_S = 55.0


def cgroup_peak_mib():
    """Peak memory charged to this process's control group (cache included), if it is readable."""
    try:
        rel = open('/proc/self/cgroup').read().strip().split('::')[-1]
        return int(open(os.path.join('/sys/fs/cgroup', rel.lstrip('/'), 'memory.peak')).read()) / 1024.0 ** 2
    except (OSError, ValueError):
        return None


def main():
    upstream, generate, task, rules, strategy, out = sys.argv[1:7]
    start = time.perf_counter()
    os.makedirs(os.path.join(out, 'data', 'eca'))
    os.makedirs(os.path.join(out, 'asp'))
    shutil.copyfile(os.path.join(upstream, 'data', 'eca', task), os.path.join(out, 'data', 'eca', task))
    for name in ('judgement', 'constraints', 'costs'):
        shutil.copyfile(os.path.join(upstream, 'asp', name + '.lp'), os.path.join(out, 'asp', name + '.lp'))
    t = time.perf_counter()
    subprocess.run([generate, out, task, rules], check=True, stdout=subprocess.DEVNULL)
    generation = time.perf_counter() - t
    stem = 'eca_' + task[:-len('.lp')]
    files = [os.path.join(out, 'data', 'eca', task)]
    files += [os.path.join(out, 'temp', '%s_%s.lp' % (stem, s)) for s in ('init', 'subs', 'var_atoms', 'interpretation')]
    files += [os.path.join(out, 'asp', n + '.lp') for n in ('judgement', 'constraints', 'costs')]
    options = ['--configuration=auto', '--parallel-mode=1', '--seed=0', '--opt-mode=opt', '--models=0', '--stats=2',
               '--warn=no-atom-undefined']
    if strategy == 'unsat-core':
        options += ['--opt-strategy=usc,oll,0', '--opt-usc-shrink=no']
    control = clingo.Control(options)
    for f in files:
        control.load(f)
    t = time.perf_counter()
    control.ground([('base', [])])
    grounding = time.perf_counter() - t
    costs = []
    t = time.perf_counter()
    handle = control.solve(on_model=lambda m: costs.append(list(m.cost)), async_=True)
    preparation = time.perf_counter() - t           # the call returns when the solver is ready to search
    with handle:
        if not handle.wait(max(0.0, CANCEL_AT_S - (time.perf_counter() - start))):
            handle.cancel()
        result = handle.get()
    stats = control.statistics
    usage = [resource.getrusage(w) for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    print(json.dumps({
        'task': task, 'causal_rules': int(rules), 'strategy': strategy, 'clingo': clingo.__version__,
        'status': 'optimum' if result.satisfiable and result.exhausted else 'unsatisfiable' if result.unsatisfiable else 'incomplete',
        'cost': costs[-1] if costs else None,
        'wall_s': time.perf_counter() - start, 'cpu_s': sum(u.ru_utime + u.ru_stime for u in usage),
        'generation_s': generation, 'grounding_s': grounding, 'solver_preparation_s': preparation,
        'search_s': stats['summary']['times']['solve'],
        'ground_rules': int(stats['problem']['lp']['rules']), 'ground_atoms': int(stats['problem']['lp']['atoms']),
        'peak_memory_mib': cgroup_peak_mib()}))


if __name__ == '__main__':
    main()
