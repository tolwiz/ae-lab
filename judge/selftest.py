#!/usr/bin/env python3
"""Self-test of the judge and of the harness. Exit 0 only if every control gets what is expected.

controls/           a task, its truth and a theory each: the judge must give the expected verdict
controls_harness/   a solver each, run by the harness under a small budget: the harness must stop
                    it for the expected reason, leave none of its processes or threads alive and
                    record its CPU
"""
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'bench'))
import aejudge

def harness_controls(quiet):
    """Every control solver gets the path of a named pipe that this program has open for reading;
    each of its processes opens it for writing, writes one byte and keeps it open. After the
    harness returns, the pipe tells how many processes got going and whether any is still there:
    a read finds the end of the pipe only when no process holds it any more. This does not go
    through /proc, which is what the harness itself reads to decide that nothing is alive."""
    import harness
    d = os.path.join(HERE, 'controls_harness')
    exp = json.load(open(os.path.join(d, 'expected.json')))
    bad = 0
    tmp = tempfile.mkdtemp(prefix='aelab_selftest_')
    try:
        for name in sorted(exp):
            e = exp[name]
            pipe = os.path.join(tmp, name)
            os.mkfifo(pipe)
            fd = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
            r = harness.run_solver([sys.executable, '-B', os.path.join(d, name + '.py'), pipe], e['budget_cpu_s'], e['memory_mib'])
            started, holding = 0, False
            try:
                while True:
                    data = os.read(fd, 4096)
                    if not data:
                        break
                    started += len(data)
            except BlockingIOError:
                holding = True                # no more bytes, and some process still has the pipe open
            os.close(fd)
            alive = len(harness.session_pids(r['session']))
            ok = (r['killed'] and r['why'] == e['why'] and r['left_alive'] == 0 and alive == 0 and not holding
                  and started == e['processes'] and e['cpu_s_min'] <= r['cpu_s'] <= e['cpu_s_max'] and r['wall_s'] <= e['wall_s_max'])
            if not quiet or not ok:
                print('%-40s %s  stopped=%s processes_left=%d cpu_s=%.2f' % ('harness_' + name, 'ok  ' if ok else 'FAIL', r['why'],
                                                                             max(alive, r['left_alive'], int(holding)), r['cpu_s']))
            if not ok:
                print('    expected', e, '\n    got', r, '\n    processes started %d, still holding the pipe: %s' % (started, holding))
                bad += 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    names = set(n[:-3] for n in os.listdir(d) if n.endswith('.py'))
    if names != set(exp):
        print('harness control files and expected.json differ:', sorted(names ^ set(exp))); bad += 1
    return len(exp), bad

def main(quiet=False):
    exp = json.load(open(os.path.join(HERE, 'controls', 'expected.json')))
    bad = 0
    for name in sorted(exp):
        d = os.path.join(HERE, 'controls', name)
        v = aejudge.judge_files(os.path.join(d, 'task.json'), os.path.join(d, 'truth.json'), os.path.join(d, 'theory.json'))
        e = exp[name]
        ok = v['valid'] == e['valid'] and v['reason'] == e['reason']
        if e['valid']:
            ok = ok and v['correct'] == e['correct'] and v['cost'] == e['cost'] and v['compatible'] == e.get('compatible')
        else:
            ok = ok and v['correct'] is False and str(v['detail']).startswith(e.get('detail_starts', ''))
        if not quiet or not ok:
            print('%-40s %s  valid=%s reason=%s correct=%s cost=%s%s' % (name, 'ok  ' if ok else 'FAIL', v['valid'], v['reason'], v['correct'], v['cost'],
                                                                         '' if v['determined'] else ' compatible=%s' % v['compatible']))
        if not ok:
            print('    expected', e, '\n    detail', v['detail'])
            bad += 1
    names = set(n for n in os.listdir(os.path.join(HERE, 'controls')) if os.path.isdir(os.path.join(HERE, 'controls', n)))
    if names != set(exp):
        print('control folders and expected.json differ:', sorted(names ^ set(exp))); bad += 1
    more, more_bad = harness_controls(quiet)
    bad += more_bad
    if not quiet or bad:
        print('%d controls, %d failed' % (len(exp) + more, bad))
    return 1 if bad else 0

if __name__ == '__main__':
    sys.exit(main())
