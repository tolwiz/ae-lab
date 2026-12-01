#!/usr/bin/env python3
"""Stands in for `clingo` on the path while the engine runs under a CPU budget.

It passes the engine's arguments to the real clingo unchanged and measures CPU time, not
wall-clock time: the solver is interrupted when the engine's process tree has used
AELAB_CPU_LIMIT seconds of CPU, and then prints the best answer it has, as it does at its
own time limit. Each call's output is also kept in AELAB_CALLS, because the engine
overwrites its result file.
"""
import os, signal, subprocess, sys, time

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
    out_path = os.path.join(calls, 'call_%03d.txt' % (len(os.listdir(calls)) + 1))
    # CPU already used: the engine and everything it has waited for, plus this shim
    left = limit - cpu_of(engine, True) - cpu_of(os.getpid(), True)
    if left < 0.5:
        open(out_path, 'w').close()
        return 0
    with open(out_path, 'w') as out:
        p = subprocess.Popen([py, '-m', 'clingo'] + sys.argv[1:], stdout=out, stderr=subprocess.DEVNULL)
        while p.poll() is None:
            used = cpu_of(p.pid, True)
            if used >= left:
                p.send_signal(signal.SIGTERM)       # clingo stops and prints what it has
                try:
                    p.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
                break
            time.sleep(min(0.2, max(0.01, (left - used) / 2.0)))
    sys.stdout.write(open(out_path).read())
    return 0


if __name__ == '__main__':
    sys.exit(main())
