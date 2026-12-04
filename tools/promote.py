#!/usr/bin/env python3
"""Apply the promotion rule of LAB.md to a run: compare its score with the baseline's.

usage: promote.py RUN [quick|full]

Guard rails: every returned theory is valid; on Fidelity the run is not worse than the
baseline (paired exact McNemar test, one-sided, 0.05). Gain: at least one of the gains of
LAB.md section 3. On Scale, Stream and Reuse a gain is either more accuracy at the same budget
or a CPU gain. For the second the run is made again with `harness.py --budget-scale 0.5`
(score key TRACK/SIZE@0.5); with half the budget it must reach at least the accuracy of the
baseline at the full budget, have more accuracy than the baseline at the same budget (the run
`baseline-half`, the baseline's command unchanged with `--budget-scale 0.5`), and a lower
cumulative CPU than `baseline-half` over the same tasks. Accuracy is the highest rung fully
solved (Scale), the scored steps solved (Stream), the targets solved (Reuse); "at least" means
at least the baseline's. "More" means strictly more and, since 4 December 2026, a significant
paired test against the baseline at the same budget: the exact two-sided McNemar test on the
tasks the metric counts (every task on Scale, the scored steps on Stream, the targets on Reuse),
with more tasks gained than lost and p < 0.05; with no task lost, that takes 6 gained. A
baseline that solves nothing at the full budget gives no CPU gain, nor does a track that
`baseline-half` has no score for. A track is compared only if both scores carry a valid seal, are complete, and have
the same benchmark and judge digests, memory limit, seeds and tasks, and the budgets expected:
equal, or half the baseline's full budget. Borderline tasks (runs/borderline.json) are left out
of every comparison, and so are the stream steps that are not scored. This program only reads
files; it writes nothing.
"""
import hashlib, json, os, sys
from math import comb

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE_HALF = 'baseline-half'


def results(run):
    path = os.path.join(REPO, 'runs', run, 'score.json')
    if run == BASELINE_HALF and not os.path.isfile(path):
        return {}
    return json.load(open(path))['results']


def sealed(entry):
    body = json.dumps({k: v for k, v in entry.items() if k != 'seal'}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest() == entry.get('seal')


HALF = 0.5
ALPHA = 0.05


def mcnemar(base, run):
    """Exact two-sided McNemar test on paired outcomes, two dicts task -> solved.
    Returns the tasks gained and lost by the run, and p."""
    won = sum(1 for t in run if run[t] and not base[t])
    lost = sum(1 for t in run if base[t] and not run[t])
    n, k = won + lost, min(won, lost)
    p = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / float(2 ** n)) if n else 1.0
    return won, lost, p


def paired(base_rows, run_rows, count):
    """(significant, text): does the run solve more of the counted tasks than the baseline, by
    the paired test? The two lists hold the same tasks (comparable() checks it)."""
    b = {r['task']: r['correct'] for r in base_rows if count(r)}
    m = {r['task']: r['correct'] for r in run_rows if count(r)}
    won, lost, p = mcnemar(b, m)
    return won > lost and p < ALPHA, '+%d -%d, p = %.3f' % (won, lost, p)


def comparable(m, b, scale=1, base_scale=1):
    """None if the two scores of a track can be compared, otherwise the reason why not.
    `scale` and `base_scale` are the budgets of the run's and the baseline's scores as fractions
    of the full budget."""
    for e, who in ((m, 'the run'), (b, 'the baseline')):
        if not sealed(e):
            return 'the seal of %s does not match its content' % who
        if not e.get('complete', True):
            return '%s is partial' % who
    for field, what in (('bench_sha256', 'benchmark'), ('judge_sha256', 'judge'),
                        ('memory_limit_mib', 'memory limit'), ('seeds', 'seeds')):
        if m.get(field) != b.get(field):
            return 'different %s' % what
    if b.get('budget_scale', 1) != base_scale or m.get('budget_scale', 1) != scale or \
            m.get('budget_cpu_s') != b.get('budget_cpu_s') * scale / base_scale:
        return 'the CPU budgets are not %g and %g times the full budget' % (scale, base_scale)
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
    mine, base, base_half = results(run), results('baseline'), results(BASELINE_HALF)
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
        # the same run with half the budget, and the baseline with half the budget, for the CPU gain
        half_key = '%s@%g' % (key, HALF)
        h, hr, bhr, half_note = mine.get(half_key), None, None, 'not run with half the budget'
        if h is not None and track != 'fidelity':
            why_not = comparable(h, b, HALF)
            if why_not:
                half_note = 'with half the budget not comparable: %s' % why_not
            else:
                if h['theories_valid'] != h['theories_returned']:
                    print('%-9s with half the budget, %d returned theories are not valid' % (track, h['theories_returned'] - h['theories_valid']))
                    rails = False
                bh = base_half.get(half_key)
                why_not = 'the run %s has no score' % BASELINE_HALF if bh is None else comparable(h, bh, HALF, HALF)
                if why_not:
                    half_note = 'with half the budget not comparable with the baseline at that budget: %s' % why_not
                else:
                    hr = [r for r in h['rows'] if r['task'] not in skip]
                    bhr = [r for r in bh['rows'] if r['task'] not in skip]
        cpu_gain = ('GAIN (with half the budget, the baseline\'s accuracy at the full budget, more than the baseline\'s at half '
                    'with p < %g, and less CPU)' % ALPHA)
        more_gain = 'GAIN (more accuracy, p < %g)' % ALPHA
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
            every = lambda r: True
            tm, tb = top_rung(mr), top_rung(br)
            sig, test = paired(br, mr, every)
            more = tm >= tb + 1 and sig
            if hr is not None:
                th, tbh = top_rung(hr), top_rung(bhr)
                sig_h, test_h = paired(bhr, hr, every)
                lower = cpu(hr) < cpu(bhr)
                same_at_half = tb >= 1 and th >= tb and th > tbh and sig_h and lower
                half_note = 'with half the budget %d (baseline %d; %s; CPU %.1f s, baseline %.1f s)' % (th, tbh, test_h, cpu(hr), cpu(bhr))
            else:
                same_at_half = False
            gain = more or same_at_half
            print('scale     highest rung fully solved %d (baseline %d; tasks %s)%s; %s: %s'
                  % (tm, tb, test, left_out, half_note,
                     more_gain if more else cpu_gain if same_at_half else 'no gain'))
            if gain:
                gains.append('scale')
        else:
            # stream: the scored steps; reuse: the targets. CPU is cumulative over the rows kept.
            count = (lambda r: r.get('scored', True)) if track == 'stream' else (lambda r: r.get('role') == 'target')
            sm = sum(1 for r in mr if count(r) and r['correct'])
            sb = sum(1 for r in br if count(r) and r['correct'])
            sig, test = paired(br, mr, count)
            more = sm > sb and sig
            if hr is not None:
                sh = sum(1 for r in hr if count(r) and r['correct'])
                sbh = sum(1 for r in bhr if count(r) and r['correct'])
                sig_h, test_h = paired(bhr, hr, count)
                lower = cpu(hr) < cpu(bhr)
                same_at_half = sb >= 1 and sh >= sb and sh > sbh and sig_h and lower
                half_note = 'with half the budget %d (baseline %d; %s; CPU %.1f s, baseline %.1f s)' % (sh, sbh, test_h, cpu(hr), cpu(bhr))
            else:
                same_at_half = False
            gain = more or same_at_half
            print('%-9s %s solved %d (baseline %d; %s)%s; %s; cumulative CPU %.1f s (baseline %.1f s): %s'
                  % (track, 'scored steps' if track == 'stream' else 'targets', sm, sb, test, left_out, half_note, cpu(mr), cpu(br),
                     more_gain if more else cpu_gain if same_at_half else 'no gain'))
            if gain:
                gains.append(track)
    print('guard rails: %s; gains: %s; promotion to confirmation: %s'
          % ('hold' if rails else 'FAIL', ', '.join(gains) or 'none', 'yes' if rails and gains else 'no'))


if __name__ == '__main__':
    main()
