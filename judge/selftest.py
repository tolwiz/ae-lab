#!/usr/bin/env python3
"""Self-test of the judge: every control must get the expected verdict. Exit 0 only then."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aejudge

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
    if not quiet or bad:
        print('%d controls, %d failed' % (len(exp), bad))
    return 1 if bad else 0

if __name__ == '__main__':
    sys.exit(main())
