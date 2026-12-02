#!/usr/bin/env python3
"""Reuse across episodes (E25): re-run the experiment and compare with the cited numbers.

usage: run.py [--csv ../evidence.csv]

Each input in inputs/ is one world observed for two episodes of 8 steps: the world is reset
between them and keeps its mechanisms. For every prefix k = 0..7 of the second episode and every
object whose next reading is a sensor reading, the learner is asked for that reading (one step
ahead, with the action actually taken). The reading itself is never given to the learner: this
script reads it from the tape to score the answer.

Arms, each building a new learner for every prefix:
  no_reuse                    the second episode alone;
  reuse                       the second episode alone, after restricting every object's
                              candidate (table, readers) pairs to those that survived the first
                              episode. Only these pairs cross the reset: no readings, no state;
  reuse_empty_first_episode   the same with a first episode of zero steps (control: nothing can
                              be ruled out, so it must equal no_reuse).

Criteria: `all_theories` (L: a prediction is made only when every consistent explanation gives
the same value) and `cheapest_only` (O0: only the cheapest explanations must agree).
"""
import copy
import csv
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', '_shared'))
from learner import intake, replay                                  # noqa: E402
from learner.factorized2.engine import FactorizedLearner2           # noqa: E402
from learner.model import Table                                     # noqa: E402

ARMS = ('no_reuse', 'reuse', 'reuse_empty_first_episode')
CRITERIA = (('all_theories', 'L'), ('cheapest_only', 'O0'))


def with_episodes(world, episodes):
    g = copy.deepcopy(world)
    g['episodes'] = copy.deepcopy(episodes)
    g['queries'] = []
    return g


def surviving_pairs(world_first_episode):
    """Per object, the (table, readers) pairs still consistent after the first episode, as JSON."""
    e = FactorizedLearner2(world_first_episode)
    e.ingest()
    kept = [sorted([[r.table.s, r.table.r, list(r.table.delta), list(r.table.lam), [list(b) for b in r.binding]]
                    for r in rows]) for rows in e.local.rows]
    return json.loads(json.dumps(kept))


def as_sets(kept):
    return [frozenset((Table(s, r, tuple(d), tuple(l)), tuple((str(k), int(j)) for k, j in b))
                      for s, r, d, l, b in pairs) for pairs in kept]


def legal(world, q):
    try:
        return intake.query_error(world, q) is None
    except Exception:
        return False


def run_arm(world, arm):
    """{(k, object, criterion): (status, value)} for one arm on one world."""
    first, second = world['episodes']
    keep = None
    if arm == 'reuse':
        keep = as_sets(surviving_pairs(with_episodes(world, [first])))
    elif arm == 'reuse_empty_first_episode':
        keep = as_sets(surviving_pairs(with_episodes(world, [{'start': list(first['start']), 'steps': []}])))
    out = {}
    for k in range(len(second['steps'])):
        shown = {'start': list(second['start']), 'steps': copy.deepcopy(second['steps'][:k])}
        g = with_episodes(world, [shown])
        e = FactorizedLearner2(g)
        if keep is not None:
            e.local.rows = [[row for row in rows if (row.table, row.binding) in keep[i]] for i, rows in enumerate(e.local.rows)]
        e.ingest()
        nxt = second['steps'][k]
        for i in range(len(world['B'])):
            if nxt['r'][i][0] != 'sensor':
                continue
            q = {'id': 'k%do%d' % (k, i), 'origin': 'CURRENT', 'target': i, 'horizon': 1, 'actions': [nxt['a']]}
            for name, mode in CRITERIA:
                try:
                    if not legal(g, q):
                        r = {'status': 'invalid_query'}
                    else:
                        r = json.loads(json.dumps(e.answer(q, mode)))
                        for w in r.get('witnesses', []) or []:
                            ok, why = replay.verify_witness(g, q, w, r.get('threshold'))
                            if not ok:
                                r = {'status': 'semantic_failure'}
                                break
                except Exception as x:
                    r = {'status': 'unresolved', 'failure': type(x).__name__}
                out[(k, i, name)] = (r.get('status'), r.get('value'))
    return out


def outcome(answer, label):
    status, value = answer
    if status == 'determined':
        return 'correct' if value == label else 'wrong'
    return 'undetermined' if status == 'ambiguous' else 'other'


def main():
    csv_path = sys.argv[sys.argv.index('--csv') + 1] if '--csv' in sys.argv else None
    names = sorted(f for f in os.listdir(os.path.join(HERE, 'inputs')) if f.endswith('.json'))
    t0 = time.process_time()
    table = []          # one dict per world, with the column names of evidence.csv
    resolved_by_reuse = []
    other = 0
    for name in names:
        world = json.load(open(os.path.join(HERE, 'inputs', name)))
        intake.validate_fixture(world)
        second = world['episodes'][1]
        answers = {arm: run_arm(world, arm) for arm in ARMS}
        row = {'world': name[len('world_'):-len('.json')], 'objects': len(world['B']),
               'prediction_opportunities': sum(1 for k, i, c in answers['no_reuse'] if c == 'all_theories')}
        for arm in ARMS:
            for crit, _ in CRITERIA:
                for o in ('correct', 'wrong', 'undetermined'):
                    row['%s_%s_%s' % (arm, crit, o)] = 0
            for (k, i, crit), a in answers[arm].items():
                o = outcome(a, second['steps'][k]['r'][i][1])
                if o == 'other':
                    other += 1
                else:
                    row['%s_%s_%s' % (arm, crit, o)] += 1
        resolved_by_reuse.append(sum(1 for key, a in answers['reuse'].items() if key[2] == 'all_theories'
                                     and a[0] == 'determined' and answers['no_reuse'][key][0] == 'ambiguous'))
        table.append(row)
        print('world %s  opportunities %2d  all theories agree: no reuse %2d, reuse %2d, empty first episode %2d'
              % (row['world'], row['prediction_opportunities'], row['no_reuse_all_theories_correct'],
                 row['reuse_all_theories_correct'], row['reuse_empty_first_episode_all_theories_correct']), flush=True)
    cpu = time.process_time() - t0
    tot = lambda col: sum(r[col] for r in table)
    failed = []

    def check(label, got, cited):
        ok = got == cited
        print('%-66s %6s   cited %6s   %s' % (label, got, cited, 'ok' if ok else 'MISMATCH'))
        if not ok:
            failed.append(label)

    print()
    check('worlds', len(table), 16)
    check('objects in every world', sorted({r['objects'] for r in table}) == [4], True)
    check('prediction opportunities per arm', tot('prediction_opportunities'), 448)
    check('no reuse, all theories agree: predictions made', tot('no_reuse_all_theories_correct') + tot('no_reuse_all_theories_wrong'), 225)
    check('no reuse, all theories agree: wrong', tot('no_reuse_all_theories_wrong'), 0)
    check('no reuse, all theories agree: undetermined', tot('no_reuse_all_theories_undetermined'), 223)
    check('reuse, all theories agree: predictions made', tot('reuse_all_theories_correct') + tot('reuse_all_theories_wrong'), 346)
    check('reuse, all theories agree: wrong', tot('reuse_all_theories_wrong'), 0)
    check('reuse, all theories agree: undetermined', tot('reuse_all_theories_undetermined'), 102)
    check('undetermined without reuse that reuse resolves', sum(resolved_by_reuse), 121)
    check('  fewest in one world', min(resolved_by_reuse), 4)
    check('  most in one world', max(resolved_by_reuse), 13)
    check('reuse with an empty first episode: predictions made', tot('reuse_empty_first_episode_all_theories_correct'), 225)
    check('no reuse, cheapest only: wrong', tot('no_reuse_cheapest_only_wrong'), 24)
    check('reuse, cheapest only: wrong', tot('reuse_cheapest_only_wrong'), 11)
    check('answers that are neither a value nor undetermined', other, 0)
    if csv_path:
        with open(csv_path, newline='') as f:
            cited = list(csv.DictReader(f))
        same = 0
        for r, c in zip(table, cited):
            cols = [k for k in c if k not in ('world', 'family')]
            same += all(int(c[k]) == r[k] for k in cols) and c['world'] == r['world']
        check('worlds whose 20 counts equal the row of evidence.csv', same, len(cited))
    print('%-66s %6.1f   cited %6s   (machine-dependent; the cited run had two more control arms)' % ('CPU seconds', cpu, '20.7'))
    print()
    print('MISMATCH in %d line(s)' % len(failed) if failed else 'all counts match the cited numbers')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
