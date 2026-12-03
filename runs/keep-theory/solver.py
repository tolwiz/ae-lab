#!/usr/bin/env python3
"""Evans's engine through the baseline's wrapper, with what one step of a stream leaves to the next.

usage: solver.py VARIANT TASK.json THEORY.json BUDGET STATE_DIR      VARIANT: keep, skip or both

keep  If the theory handed in at the previous step of the same stream still explains the task, it
      is handed in again and nothing is searched: trace.py checks that its trace covers every given
      atom and is well defined, statically and spatially united on every state, up to a repeat or
      256 steps past the task. Otherwise the engine searches, as the baseline does.
skip  The engine searches at every step, but the templates that clingo exhausted at an earlier step
      of the same stream are not run again. An exhausted template (clingo ran to its end, was not
      stopped, and printed UNSATISFIABLE) has no theory for those observations, and none for
      observations that extend them: every constraint of upstream's encoding that involves time
      holds at every step, and nothing at a step depends on a later one. Applied only with the ECA
      driver, which runs one clingo call per template, call n for n - 1 causal rules; other tasks
      are searched as the baseline searches them.
both  keep, and skip when it searches.

Nothing here depends on the kind of world or on the order of the objects in the task file. The
engine, its templates and its input are the baseline's.

STATE_DIR (the harness's {state}): last.json, the theory handed in at the previous step, removed at
the start of every step so that only the previous step's theory is ever kept; exhausted.json, the
templates exhausted so far and the given atoms they were exhausted on; log.jsonl; and the engine's
working folder while it runs. Exit status as the baseline's: 0 a theory, 124 none within the budget.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_task                                     # noqa: E402  (the copy in this folder)
import trace                                        # noqa: E402

VARIANTS = ('keep', 'skip', 'both')


def observations(task):
    return {'objects': sorted(task['objects']), 'steps': int(task['steps']),
            'given': {t: sorted(tuple(a) for a in atoms) for t, atoms in task['given'].items()}}


def extends(new, old):
    """Whether the observations `new` contain `old`: same objects, every old given atom at its step."""
    if new['objects'] != old['objects'] or new['steps'] < old['steps']:
        return False
    for t, atoms in old['given'].items():
        if not set(map(tuple, atoms)) <= set(map(tuple, new['given'].get(t, []))):
            return False
    return True


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(data, f)
    os.replace(tmp, path)


def write_theory(out_path, theory):
    with open(out_path, 'w') as f:
        json.dump(theory, f, indent=1, sort_keys=True)
        f.write('\n')


def main():
    variant, task_path, out_path, budget, state = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5]
    if variant not in VARIANTS:
        sys.stderr.write(__doc__)
        return 2
    t0 = time.process_time()
    task = json.load(open(task_path))
    obs = observations(task)
    log = {'task': task['id'], 'variant': variant}
    last_path = os.path.join(state, 'last.json')
    last = load(last_path)
    if last is not None:
        os.remove(last_path)                        # only the previous step's theory is ever kept

    if variant in ('keep', 'both') and last is not None:
        ok, info = trace.explains(last['theory'], task)
        log['previous'] = 'survives' if ok else 'fails: %s' % info
        if ok:
            theory = dict(last['theory'])
            theory['note'] = 'keep-theory %s: the previous step\'s theory, kept (it covers the %d given steps; trace checked through step %d%s)' % (
                variant, len(task['given']), info['steps_checked'], ', repeating' if info['trace_repeats'] else '')
            write_theory(out_path, theory)
            save(last_path, {'theory': last['theory'], 'obs': obs})
            log.update(action='kept', wrapper_cpu_s=round(time.process_time() - t0, 3))
            with open(os.path.join(state, 'log.jsonl'), 'a') as f:
                f.write(json.dumps(log) + '\n')
            return 0

    ex_path = os.path.join(state, 'exhausted.json')
    ex = load(ex_path) or {'templates': [], 'obs': None}
    skip_ok = variant in ('skip', 'both') and (task.get('source') or {}).get('kind') == 'eca'
    skipped = sorted(ex['templates']) if skip_ok and ex['obs'] is not None and extends(obs, ex['obs']) else []
    status, meta = run_task.search(task, out_path, budget, workdir=state, skip_calls=[k + 1 for k in skipped])
    now = sorted(m['call'] - 1 for m in meta if m.get('exhausted'))
    if skip_ok:
        save(ex_path, {'templates': sorted(set(skipped) | set(now)), 'obs': obs})
    log.update(action='searched', skipped=skipped, exhausted_now=now,
               calls=[('skipped' if m['skipped'] else m['result'] if m['ran'] else 'not run') + (' stopped' if m['stopped'] else '')
                      for m in meta])
    if status == 0:
        theory = json.load(open(out_path))
        theory['note'] = 'keep-theory %s: searched, templates skipped %s, exhausted at this step %s; %s' % (
            variant, skipped, now, theory.get('note', ''))
        write_theory(out_path, theory)
        save(last_path, {'theory': theory, 'obs': obs})
    log.update(status=status, wrapper_cpu_s=round(time.process_time() - t0, 3))
    with open(os.path.join(state, 'log.jsonl'), 'a') as f:
        f.write(json.dumps(log) + '\n')
    return status


if __name__ == '__main__':
    sys.exit(main())
