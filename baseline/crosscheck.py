#!/usr/bin/env python3
"""Cross-check of the exporter and the judge against Evans's program.

For each task given (a task spec index of a track), run the engine, export its theory, let the
judge recompute the trace from the theory alone, and compare it, step by step, with the atoms
that Evans's own answer set says hold. Any difference is a defect of the exporter or the judge.

usage: crosscheck.py TRACK SIZE INDEX [INDEX ...]
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'judge'))
sys.path.insert(0, os.path.join(REPO, 'bench'))
import aejudge, export, tracks


def main():
    track, size = sys.argv[1], sys.argv[2]
    specs = tracks.tasks(track, size)
    budget = tracks.budget(track, size)
    bad = 0
    for i in [int(x) for x in sys.argv[3:]]:
        task, truth = tracks.build(specs[i])
        d = tempfile.mkdtemp(prefix='aelab_x_')
        tp, hp, ap = os.path.join(d, 'task.json'), os.path.join(d, 'theory.json'), os.path.join(d, 'answer.txt')
        json.dump(task, open(tp, 'w'))
        env = dict(os.environ, AELAB_DUMP_ANSWER=ap)
        subprocess.run([sys.executable, '-B', os.path.join(HERE, 'run_task.py'), tp, hp, str(budget)], env=env, stderr=subprocess.DEVNULL)
        if not os.path.isfile(hp):
            print('%-46s no theory within the budget' % task['id'])
            continue
        theirs = {}
        for a in export.parse_answer(open(ap).read()):
            if isinstance(a, tuple) and a[0] == 'holds':
                term, t = a[1]
                theirs.setdefault(int(t), set()).add(tuple([term[1][0]] + list(term[1][1:])))
        try:
            ours = aejudge.trace_states(task, json.load(open(hp)), task['steps'])
        except aejudge.Reject as e:
            print('%-46s judge rejects the exported theory: %s %s' % (task['id'], e.code, e.detail))
            bad += 1
            continue
        diff = [t for t in range(1, task['steps'] + 1) if set(map(tuple, ours[t - 1])) != theirs.get(t, set())]
        print('%-46s %d steps, %s' % (task['id'], task['steps'], 'identical traces' if not diff else 'DIFFERENT at steps %s' % diff))
        bad += 1 if diff else 0
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
