#!/usr/bin/env python3
"""Stands in for `clingo` on the path while the engine runs under a CPU budget.

It passes the engine's arguments to the real clingo unchanged and measures CPU time, not
wall-clock time: the solver is interrupted when the engine's process tree has used
AELAB_CPU_LIMIT seconds of CPU, and then prints the best answer it has, as it does at its
own time limit. Each call's output is also kept in AELAB_CALLS, because the engine
overwrites its result file.

Copy of baseline/clingo_shim.py for the run keep-theory. Changed here, and nothing else: a call
whose number is in AELAB_SKIP_CALLS is not run, and the shim answers with no output, as it does
when no budget is left; and every call leaves a record in AELAB_META: whether it was skipped, run
or not run for lack of budget, whether the shim stopped it, and clingo's result line. A call is
exhausted when clingo ran to its end, unstopped, and printed UNSATISFIABLE: it searched the whole
template and found no theory. A stopped call never counts as exhausted.

Copied from runs/keep-theory for the runs first-valid and first-valid-keep. Changed here, and
nothing else: the engine hands in the first theory it finds, without optimising its cost. clingo
gets `--opt-mode=enum --models=1`: it stops at its first answer set, which satisfies every
constraint of the template, and prints it with its cost, as it prints every answer it finds. Once
a call has an answer, the later calls of the same task are not run (answered with no output, as
when no budget is left): upstream's driver for Seek Whence tasks would otherwise go on through its
other templates and keep the cheapest answer.
"""
import json, os, signal, subprocess, sys, time

TICK = float(os.sysconf('SC_CLK_TCK'))


def cpu_of(pid, with_children):
    """CPU seconds of one process, optionally with the children it has already waited for."""
    try:
        with open('/proc/%d/stat' % pid) as f:
            rest = f.read().rsplit(')', 1)[1].split()
    except (OSError, IndexError):
        return 0.0
    return sum(int(x) for x in rest[11:(15 if with_children else 13)]) / TICK


def main():
    limit = float(os.environ['AELAB_CPU_LIMIT'])
    engine = int(os.environ['AELAB_ENGINE_PID'])
    calls = os.environ['AELAB_CALLS']
    py = os.environ['AELAB_CLINGO_PY']
    number = len(os.listdir(calls)) + 1
    out_path = os.path.join(calls, 'call_%03d.txt' % number)
    record = {'call': number, 'skipped': False, 'ran': False, 'stopped': False, 'result': None, 'exhausted': False}
    skip = {int(x) for x in os.environ.get('AELAB_SKIP_CALLS', '').split(',') if x}
    meta_path = os.path.join(os.environ['AELAB_META'], 'call_%03d.json' % number)
    if number in skip:
        open(out_path, 'w').close()
        record['skipped'] = True
        json.dump(record, open(meta_path, 'w'))
        return 0
    for name in sorted(os.listdir(calls)):      # first-valid: a theory is already found
        if name != os.path.basename(out_path) and any(l.startswith('Answer:') for l in open(os.path.join(calls, name))):
            open(out_path, 'w').close()
            record['after_answer'] = True
            json.dump(record, open(meta_path, 'w'))
            return 0
    # CPU already used: the engine and everything it has waited for, plus this shim
    left = limit - cpu_of(engine, True) - cpu_of(os.getpid(), True)
    if left < 0.5:
        open(out_path, 'w').close()
        json.dump(record, open(meta_path, 'w'))
        return 0
    with open(out_path, 'w') as out:
        p = subprocess.Popen([py, '-m', 'clingo'] + sys.argv[1:] + ['--opt-mode=enum', '--models=1'],
                             stdout=out, stderr=subprocess.DEVNULL)
        while p.poll() is None:
            used = cpu_of(p.pid, True)
            if used >= left:
                record['stopped'] = True
                p.send_signal(signal.SIGTERM)       # clingo stops and prints what it has
                try:
                    p.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
                break
            time.sleep(min(0.2, max(0.01, (left - used) / 2.0)))
    text = open(out_path).read()
    lines = [l.strip() for l in text.splitlines()]
    results = [l for l in lines if l in ('UNSATISFIABLE', 'SATISFIABLE', 'UNKNOWN', 'OPTIMUM FOUND')]
    record['ran'] = True
    record['result'] = results[-1] if results else None
    record['exhausted'] = (not record['stopped'] and record['result'] == 'UNSATISFIABLE'
                           and not any(l.startswith('INTERRUPTED') for l in lines))
    json.dump(record, open(meta_path, 'w'))
    sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
