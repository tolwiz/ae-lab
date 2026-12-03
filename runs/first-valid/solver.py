#!/usr/bin/env python3
"""Variant A of runs/keep-theory (keep the previous step's theory while it still explains the task)
on top of first-valid, the engine that hands in the first theory it finds.

usage: solver.py TASK.json THEORY.json BUDGET STATE_DIR

If the theory handed in at the previous step of the same stream still explains the task, it is
handed in again and nothing is searched; otherwise first-valid searches. The check is
runs/keep-theory/trace.py, imported from there unchanged; this file is the `keep` part of
runs/keep-theory/solver.py, with run_task the copy in this folder. STATE_DIR (the harness's
{state}): last.json, the theory handed in at the previous step, removed at the start of every step;
log.jsonl; and the engine's working folder while it runs. Exit status as the baseline's: 0 a
theory, 124 none within the budget.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'keep-theory'))   # trace.py
sys.path.insert(0, HERE)                                                  # run_task.py: first-valid's
import run_task                                     # noqa: E402
import trace                                        # noqa: E402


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
    task_path, out_path, budget, state = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
    t0 = time.process_time()
    task = json.load(open(task_path))
    log = {'task': task['id']}
    last_path = os.path.join(state, 'last.json')
    last = load(last_path)
    if last is not None:
        os.remove(last_path)                        # only the previous step's theory is ever kept

    if last is not None:
        ok, info = trace.explains(last['theory'], task)
        log['previous'] = 'survives' if ok else 'fails: %s' % info
        if ok:
            theory = dict(last['theory'])
            theory['note'] = 'first-valid-keep: the previous step\'s theory, kept (it covers the %d given steps; trace checked through step %d%s)' % (
                len(task['given']), info['steps_checked'], ', repeating' if info['trace_repeats'] else '')
            write_theory(out_path, theory)
            save(last_path, {'theory': last['theory']})
            log.update(action='kept', wrapper_cpu_s=round(time.process_time() - t0, 3))
            with open(os.path.join(state, 'log.jsonl'), 'a') as f:
                f.write(json.dumps(log) + '\n')
            return 0

    status, meta = run_task.search(task, out_path, budget, workdir=state)
    log.update(action='searched',
               calls=[('after an answer' if m.get('after_answer') else m['result'] if m['ran'] else 'not run') + (' stopped' if m['stopped'] else '')
                      for m in meta])
    if status == 0:
        theory = json.load(open(out_path))
        theory['note'] = 'first-valid-keep: searched; %s' % theory.get('note', '')
        write_theory(out_path, theory)
        save(last_path, {'theory': theory})
    log.update(status=status, wrapper_cpu_s=round(time.process_time() - t0, 3))
    with open(os.path.join(state, 'log.jsonl'), 'a') as f:
        f.write(json.dumps(log) + '\n')
    return status


if __name__ == '__main__':
    sys.exit(main())
