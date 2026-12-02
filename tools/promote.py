#!/usr/bin/env python3
"""Apply the promotion rule of LAB.md to a run: compare its score with the baseline's.

usage: promote.py RUN [quick|full]

Guard rails: every returned theory is valid; on Fidelity the run is not worse than the
baseline (paired exact McNemar test, one-sided, 0.05). Gain: at least one of the gains of
LAB.md section 3. On Scale, Stream and Reuse a gain is either more accuracy at the same budget
or a CPU gain: the same accuracy as the baseline with half the budget. For the second the run
is made again with `harness.py --budget-scale 0.5` (score key TRACK/SIZE@0.5) and compared
with the baseline at the full budget. Accuracy is the highest rung fully solved (Scale), the
scored steps solved (Stream), the targets solved (Reuse); "the same" means at least the
baseline's, and a baseline that solves nothing gives no CPU gain.
A track is compared only if both scores carry a valid seal, are complete, and have the same
benchmark and judge digests, memory limit, seeds and tasks, and the budgets expected: equal,
or half the baseline's for the CPU gain. Borderline tasks (runs/borderline.json) are left out
of every comparison, and so are the stream steps that are not scored. This program only reads
files; it writes nothing.
"""
import hashlib, json, os, sys
from math import comb

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def results(run):
    return json.load(open(os.path.join(REPO, 'runs', run, 'score.json')))['results']


def sealed(entry):
    body = json.dumps({k: v for k, v in entry.items() if k != 'seal'}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest() == entry.get('seal')


HALF = 0.5


def comparable(m, b, scale=1):
    """None if the two scores of a track can be compared, otherwise the reason why not.
    `scale` is the budget of the run's score as a fraction of the baseline's."""
    for e, who in ((m, 'the run'), (b, 'the baseline')):
        if not sealed(e):
            return 'the seal of %s does not match its content' % who
        if not e.get('complete', True):
            return '%s is partial' % who
    for field, what in (('bench_sha256', 'benchmark'), ('judge_sha256', 'judge'),
                        ('memory_limit_mib', 'memory limit'), ('seeds', 'seeds')):
        if m.get(field) != b.get(field):
            return 'different %s' % what
    if b.get('budget_scale', 1) != 1 or m.get('budget_scale', 1) != scale or m.get('budget_cpu_s') != b.get('budget_cpu_s') * scale:
        return 'the CPU budget is not %s the baseline\'s full budget' % ('equal to' if scale == 1 else '%g times' % scale)
    if [r['task'] for r in m['rows']] != [r['task'] for r in b['rows']]:
        return 'different tasks'
    return None


def borderline(key):
    path = os.path.join(REPO, 'runs', 'borderline.json')
    if not os.path.isfile(path):
        return set()
    return set(b['task'] for b in json.load(open(path))['tasks'] if b['track'] == key)


def top_rung(rows):
    rungs = {}
    for r in rows:
        rungs.setdefault(r['rung'], []).append(r['correct'])
    best = 0
    for k in sorted(rungs):
        if not all(rungs[k]):
            break
        best = k
    return best


def main():
    run = sys.argv[1]
    size = sys.argv[2] if len(sys.argv) > 2 else 'quick'
    mine, base = results(run), results('baseline')
    rails, gains = True, []
    for track in ('fidelity', 'scale', 'stream', 'reuse'):
        key = '%s/%s' % (track, size)
        if key not in mine:
            print('%-9s not run' % track)
            if track == 'fidelity':
                rails = False
            continue
        if key not in base:
            print('%-9s not comparable: the baseline has no score' % track)
            rails = False
            continue
        m, b = mine[key], base[key]
        why_not = comparable(m, b)
        if why_not:
            print('%-9s not comparable: %s' % (track, why_not))
            rails = False
            continue
        if m['theories_valid'] != m['theories_returned']:
            print('%-9s %d returned theories are not valid' % (track, m['theories_returned'] - m['theories_valid']))
            rails = False
        skip = borderline(key)
        mr = [r for r in m['rows'] if r['task'] not in skip]
        br = [r for r in b['rows'] if r['task'] not in skip]
        left_out = ' (%d borderline left out)' % len(skip) if skip else ''
        cpu = lambda rows: sum(r['cpu_s'] for r in rows)
        # the same run with half the budget, for the CPU gain
        h, hr, half_note = mine.get('%s@%g' % (key, HALF)), None, 'not run with half the budget'
        if h is not None and track != 'fidelity':
            why_not = comparable(h, b, HALF)
            if why_not:
                half_note = 'with half the budget not comparable: %s' % why_not
            else:
                hr = [r for r in h['rows'] if r['task'] not in skip]
                if h['theories_valid'] != h['theories_returned']:
                    print('%-9s with half the budget, %d returned theories are not valid' % (track, h['theories_returned'] - h['theories_valid']))
                    rails = False
        if track == 'fidelity':
            bs = {r['task']: r['correct'] for r in br}
            lost = sum(1 for r in mr if bs[r['task']] and not r['correct'])
            won = sum(1 for r in mr if not bs[r['task']] and r['correct'])
            n = lost + won
            p = sum(comb(n, k) for k in range(lost, n + 1)) / float(2 ** n) if n else 1.0
            worse = lost > won and p < 0.05
            print('fidelity  solved %d (baseline %d)%s; lost %d, gained %d; one-sided exact McNemar p = %.3f: %s'
                  % (sum(1 for r in mr if r['correct']), sum(1 for r in br if r['correct']), left_out, lost, won, p, 'WORSE' if worse else 'not worse'))
            rails = rails and not worse
        elif track == 'scale':
            tm, tb = top_rung(mr), top_rung(br)
            more = tm >= tb + 1
            if hr is not None:
                th = top_rung(hr)
                same_at_half = tb >= 1 and th >= tb
                half_note = 'with half the budget %d' % th
            else:
                same_at_half = False
            gain = more or same_at_half
            print('scale     highest rung fully solved %d (baseline %d)%s; %s: %s'
                  % (tm, tb, left_out, half_note,
                     'GAIN (more accuracy)' if more else 'GAIN (same accuracy with half the budget)' if same_at_half else 'no gain'))
            if gain:
                gains.append('scale')
        else:
            # stream: the scored steps; reuse: the targets. CPU is cumulative over the rows kept.
            count = (lambda r: r.get('scored', True)) if track == 'stream' else (lambda r: r.get('role') == 'target')
            sm = sum(1 for r in mr if count(r) and r['correct'])
            sb = sum(1 for r in br if count(r) and r['correct'])
            more = sm > sb
            if hr is not None:
                sh = sum(1 for r in hr if count(r) and r['correct'])
                same_at_half = sb >= 1 and sh >= sb
                half_note = 'with half the budget %d' % sh
            else:
                same_at_half = False
            gain = more or same_at_half
            print('%-9s %s solved %d (baseline %d)%s; %s; cumulative CPU %.1f s (baseline %.1f s): %s'
                  % (track, 'scored steps' if track == 'stream' else 'targets', sm, sb, left_out, half_note, cpu(mr), cpu(br),
                     'GAIN (more accuracy)' if more else 'GAIN (same accuracy with half the budget)' if same_at_half else 'no gain'))
            if gain:
                gains.append(track)
    print('guard rails: %s; gains: %s; promotion to confirmation: %s'
          % ('hold' if rails else 'FAIL', ', '.join(gains) or 'none', 'yes' if rails and gains else 'no'))


if __name__ == '__main__':
    main()
