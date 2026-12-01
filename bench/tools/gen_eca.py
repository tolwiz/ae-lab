#!/usr/bin/env python3
"""Generate ECA tasks: the ground truth comes from the automaton, not from a solver.

A task shows every cell at steps 1..T-1 and asks for every cell at step T. Cells form a ring.
Names follow Evans's ECA files (obj_cell_i, c_on, c_off) so that his engine reads them as is.

usage: gen_eca.py pool CELLS STEPS    how many of the 256 rules can give a stream world of that size
"""
import hashlib, itertools, random, sys


def eca_rows(rule, first, steps):
    rows = [list(first)]
    n = len(first)
    for _ in range(steps - 1):
        prev = rows[-1]
        rows.append([(rule >> (prev[(i - 1) % n] * 4 + prev[i] * 2 + prev[(i + 1) % n])) & 1 for i in range(n)])
    return rows


def first_row(seed_text, cells):
    """A random first row that is neither all on nor all off."""
    rng = random.Random(int(hashlib.sha256(seed_text.encode()).hexdigest(), 16))
    while True:
        row = [rng.randrange(2) for _ in range(cells)]
        if 0 < sum(row) < cells:
            return row


def world(track, rule, cells, steps, seed):
    """The rows of one world. It depends on (track, rule, cells, steps, seed) only."""
    return eca_rows(rule, first_row('%s|%d|%d|%d|%s' % (track, rule, cells, steps, seed), cells), steps)


def continuations(rows):
    """Every row that can come after `rows`: the next row under each elementary rule that
    reproduces all the transitions of `rows`, on the ring in the generator's order. All 256
    rules are admitted. The next row is determined by `rows` when exactly one row is returned."""
    fitting = [r for r in range(256) if eca_rows(r, rows[0], len(rows)) == rows]
    return sorted(set(tuple(eca_rows(r, rows[-1], 2)[1]) for r in fitting))


def lively(rows):
    """No row of the world occurs twice: the world has not entered a cycle within its steps."""
    return len(set(tuple(r) for r in rows)) == len(rows)


def stream_rules(count, cells, steps, seed):
    """`count` different rules for the stream worlds of one seed. Rules are drawn among the 256
    by the seed, one after the other; a rule is kept if its world for this seed is lively."""
    out, j = [], 0
    while len(out) < count:
        rule = int(hashlib.sha256(('stream-rules|%d|%d|%s|%d' % (cells, steps, seed, j)).encode()).hexdigest(), 16) % 256
        j += 1
        if rule not in out and lively(world('stream', rule, cells, steps, seed)):
            out.append(rule)
        if j > 100000:
            raise SystemExit('no %d lively worlds with %d cells and %d steps' % (count, cells, steps))
    return out


def make(task_id, track, rule, cells, steps, seed, shown=None, determinacy=False):
    """Returns (task, truth). Steps 1..shown are given in full (default: all but the last) and
    step shown+1 is held out in full; the task ends there. Tasks with different `shown` are
    prefixes of one world. With `determinacy` the truth also says whether the given steps
    determine the held-out row and, when they do not, lists every row that can follow them."""
    rows = world(track, rule, cells, steps, seed)
    objs = ['obj_cell_%d' % (i + 1) for i in range(cells)]
    shown = steps - 1 if shown is None else shown
    steps = shown + 1
    line = lambda row: [['c_on' if row[i] else 'c_off', objs[i]] for i in range(cells)]
    task = {'format': 'ae-lab-task/1', 'id': task_id, 'track': track, 'steps': steps, 'objects': objs,
            'input_predicates': {'c_on': 1, 'c_off': 1}, 'constraints': [{'xor': ['c_on', 'c_off']}],
            'given': {str(t + 1): line(rows[t]) for t in range(shown)},
            'source': {'kind': 'eca'}}
    truth = {'format': 'ae-lab-truth/1', 'id': task_id,
             'held_out': {str(t + 1): line(rows[t]) for t in range(shown, steps)}}
    if determinacy:
        nexts = continuations(rows[:shown])
        truth['determined'] = len(nexts) == 1
        if len(nexts) > 1:
            truth['alternatives'] = [{str(steps): line(row)} for row in nexts]
    return task, truth


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != 'pool':
        sys.stderr.write(__doc__)
        sys.exit(2)
    cells, steps = int(sys.argv[2]), int(sys.argv[3])
    firsts = [list(f) for f in itertools.product((0, 1), repeat=cells) if 0 < sum(f) < cells]
    rules = [r for r in range(256) if any(lively(eca_rows(r, f, steps)) for f in firsts)]
    print('%d of the 256 rules have a lively world with %d cells and %d steps' % (len(rules), cells, steps))
