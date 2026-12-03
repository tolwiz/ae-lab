"""Preserve an Evans template before the engine overwrites its generated programs."""
import json
import os
from pathlib import Path
import sys


def capture(args):
    # Only temp/ contains generated template code. Replace the input file with a
    # slot. Immutable upstream ASP modules and clingo flags stay in their positions.
    template = []
    for arg in args:
        if arg.startswith('data/'):
            template.append({'task': True})
        elif arg.startswith('temp/') and arg.endswith('.lp'):
            template.append({'program': Path(arg).read_text()})
        else:
            template.append(arg)
    if template.count({'task': True}) != 1:
        raise ValueError('expected one input file in the Evans command')
    return template


def instantiate(template, directory, input_file):
    args = []
    for i, part in enumerate(template):
        if isinstance(part, str):
            args.append(part)
        elif 'task' in part:
            args.append(input_file)
        else:
            path = directory / ('reuse_%d.lp' % i)
            path.write_text(part['program'])
            args.append(str(path))
    return args


if __name__ == '__main__':
    calls = Path(os.environ['AELAB_CALLS'])
    name = 'call_%03d.json' % (len(list(calls.iterdir())) + 1)
    (calls.parent / 'templates' / name).write_text(json.dumps(capture(sys.argv[1:])))
    shim = os.environ['AELAB_BASE_SHIM']
    os.execv(sys.executable, [sys.executable, '-B', shim, *sys.argv[1:]])
