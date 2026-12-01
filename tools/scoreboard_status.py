#!/usr/bin/env python3
"""Add to SCOREBOARD.md which sizes of the current benchmark version the baseline has been run on.

usage: scoreboard_status.py

`make scoreboard` runs it after judge/scoreboard.py, which writes tables only for the tracks that
have a score and so cannot say what is missing. The section is computed from
runs/baseline/score.json and bench/VERSION; a score counts only if it is complete and its seal
matches its content. Running it twice leaves one section."""
import hashlib, json, os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD = os.path.join(REPO, 'SCOREBOARD.md')
TRACKS = ('fidelity', 'scale', 'stream', 'reuse')
START, END = '<!-- status: tools/scoreboard_status.py -->', '<!-- end of status -->'


def sealed(entry):
    body = json.dumps({k: v for k, v in entry.items() if k != 'seal'}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest() == entry.get('seal')


def status():
    version = open(os.path.join(REPO, 'bench', 'VERSION')).read().strip()
    path = os.path.join(REPO, 'runs', 'baseline', 'score.json')
    results = json.load(open(path))['results'] if os.path.isfile(path) else {}
    out = []
    for size in ('quick', 'full'):
        done = [t for t in TRACKS if (lambda e: e and e['bench_version'] == version and e.get('complete', True)
                                      and e['seeds'] == 'development' and sealed(e))(results.get('%s/%s' % (t, size)))]
        if len(done) == len(TRACKS):
            out.append('The %s size has been run on all four tracks.' % size)
        elif done:
            out.append('The %s size has been run on %s only.' % (size, ', '.join(done)))
        else:
            out.append('The %s size has not been run yet.' % size)
    return ['## Status of the baseline', '',
            'Benchmark version %s, development seeds. %s Added by `tools/scoreboard_status.py`.' % (version, ' '.join(out)), '']


def main():
    text = open(BOARD).read()
    if START in text:
        text = text[:text.index(START)] + text[text.index(END) + len(END):].lstrip('\n')
    block = '\n'.join([START] + status() + [END, '', ''])
    at = text.find('\n## ')
    text = text.rstrip('\n') + '\n\n' + block.rstrip('\n') if at < 0 else text[:at + 1] + block + text[at + 1:]
    with open(BOARD, 'w') as f:
        f.write(text)
    print('status added to SCOREBOARD.md: ' + status()[2])


if __name__ == '__main__':
    main()
