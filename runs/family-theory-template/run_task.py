#!/usr/bin/env python3
"""Search the family's theories, its successful templates, then ordinary Evans templates.

Usage: run_task.py TASK.json THEORY.json BUDGET_SECONDS STATE_DIRECTORY
Based on baseline/run_task.py. The engine, clingo shim and exporter are the pinned baseline's.
"""
import json, os, shlex, signal, subprocess, sys, tempfile, time
from pathlib import Path

from replay import covers
from templates import instantiate

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parents[1] / 'baseline'
sys.path.insert(0, str(BASELINE.parent))
from baseline.run_task import eca_input
import export

BUILD = BASELINE / 'build'
UP = BASELINE / 'upstream'
# domain -> (arguments of `solve`, whether upstream keeps searching after the first template with a solution)
SOLVE_ARGS = {
    'eca': (lambda f: ['eca', f], False),
    'music': (lambda f: ['music', f], False),
    'rhythm': (lambda f: ['rhythm', f], False),
    'sw': (lambda f: ['sw', f], True),
    'binding': (lambda f: ['binding', f], False),
    'occlusion': (lambda f: ['occlusion', f[len('input_occlusion_'):-len('.lp')]], False),
}


def engine_cpu(pid):
    """CPU seconds of the engine process and of the children it has waited for."""
    try:
        with open('/proc/%d/stat' % pid) as f:
            rest = f.read().rsplit(')', 1)[1].split()
    except (OSError, IndexError):
        return 0.0
    return sum(int(x) for x in rest[11:15]) / float(os.sysconf('SC_CLK_TCK'))


def death_guard(pgid):
    """A shell in the engine's process group that kills the group when this wrapper dies.

    Closing the write end of the pipe stops the engine group. The harness also
    cleans up the task session at exit. Keep the write end until the search ends."""
    r, w = os.pipe()
    try:
        subprocess.Popen(['/bin/sh', '-c', 'read _; kill -KILL 0'], stdin=r, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, process_group=pgid)
    except OSError:                 # the engine has already ended: nothing to guard
        pass
    finally:
        os.close(r)
    return w


def evans_input(task):
    """Render the public task using the argument domains of the current Evans template."""
    def term(atom, forms=('s', 's2')):
        return '%s(%s)' % (forms[len(atom) - 2], ','.join(atom))

    lines = []
    for t, row in sorted(task['given'].items(), key=lambda item: int(item[0])):
        for a in sorted(row, key=lambda a: (a[1:], a[0])):
            lines.append('senses(%s,%s).' % (term(a), t))
    lines.extend('is_object(%s).' % o for o in sorted(task['objects']))
    lines.append('is_time(1..%d).' % task['steps'])
    bg = task.get('background', {})
    for obj, kind in sorted(bg.get('constants', {}).items()):
        lines.append('permanent(isa(%s,%s)).' % (kind, obj))
    for a in sorted(bg.get('facts', [])):
        lines.append('permanent(%s).' % term(a, ('isa', 'isa2')))

    for c in task['constraints']:
        if 'xor' in c:
            names = sorted(c['xor'])
            arity = task['input_predicates'].get(names[0])
            if arity is None:
                arity = next(task['input_predicates'][p] for p in names if p in task['input_predicates'])
            atoms = [term([p, *('X', 'Y')[:arity]]) for p in names]
            lines.extend('is_concept(%s).' % p for p in names)
            missing = ','.join('not holds(%s,T)' % a for a in atoms)
            lines.append(':- is_ground_atom(%s),is_time(T),%s.' % (atoms[0], missing))
            for i, a in enumerate(atoms):
                for b in atoms[i + 1:]:
                    lines.append(':- holds(%s,T),holds(%s,T).' % (a, b))
                    lines.append('incompossible(%s,%s) :- is_ground_atom(%s).' % (a, b, a))
            lines.append('exclusion_output("%s").' % '+'.join(names))
        else:
            p = c['exists_unique']
            a, b = term([p, 'X', 'Y']), term([p, 'X', 'Z'])
            lines.extend([
                ':- holds(%s,T),holds(%s,T),Y!=Z.' % (a, b),
                ':- is_ground_atom(%s),is_time(T),not aux_%s(X,T).' % (a, p),
                'aux_%s(X,T) :- holds(%s,T).' % (p, a),
                'incompossible(%s,%s) :- is_ground_atom(%s),is_ground_atom(%s),Y!=Z.' % (a, b, a, b),
            ])
    return '\n'.join(lines) + '\n'


def interface(task):
    """Object identities, vocabulary, constraints and background, irrespective of file order."""
    constraints = sorted(tuple(sorted(c['xor'])) if 'xor' in c else (c['exists_unique'],)
                         for c in task['constraints'])
    bg = dict(task.get('background', {}))
    for key in ('types', 'facts'):
        if key in bg:
            bg[key] = sorted(bg[key])
    return json.dumps([sorted(task['objects']), task['input_predicates'], constraints, bg], sort_keys=True)


def prepare(task, run):
    (run / 'asp').symlink_to(UP / 'asp')
    for folder in ('temp', 'calls', 'templates', 'bin'):
        (run / folder).mkdir()
    src = task['source']
    if src['kind'] == 'upstream':
        args, keep_searching = SOLVE_ARGS[src['domain']]
        input_file = 'data/%s/%s' % (src['domain'], src['file'])
        cmd = [str(BUILD / 'solve'), *args(src['file'])]
        program = evans_input(task)
    elif src['kind'] == 'eca':
        input_file = 'data/gen/task.lp'
        cmd, keep_searching = [str(BUILD / 'ecan'), str(len(task['objects'])), 'data/gen', 'task.lp'], False
        # The baseline owns this input adapter and the engine's frame. Canonical
        # serialization lets permutations of either input list reach identical ASP.
        given = {t: sorted(row, key=lambda a: (a[1:], a[0])) for t, row in task['given'].items()}
        program = eca_input(dict(task, objects=sorted(task['objects']), given=given))
    else:
        raise ValueError('unknown Evans input adapter')
    (run / input_file).parent.mkdir(parents=True)
    (run / input_file).write_text(program)
    return cmd, input_file, keep_searching


def normal_search(cmd, run, env, keep_searching, remaining, budget):
    env = dict(env, AELAB_CPU_LIMIT=str(remaining))
    p = subprocess.Popen(['/bin/sh', '-c', 'AELAB_ENGINE_PID=$$ exec "$@"', 'engine', *cmd],
                         cwd=run, env=env, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, process_group=0)
    guard = death_guard(p.pid)
    start = time.monotonic()
    try:
        while p.poll() is None:
            if engine_cpu(p.pid) > remaining + 1.0 or time.monotonic() - start > 4 * budget + 60:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
                break
            time.sleep(0.2)
    finally:
        os.close(guard)

    best = None
    for report in sorted((run / 'calls').glob('call_*.txt')):
        answer = export.last_answer(report.read_text())
        if answer is None:
            continue
        if best is None or (keep_searching and answer[1] is not None
                            and best[0][1] is not None and answer[1] < best[0][1]):
            template_file = run / 'templates' / report.with_suffix('.json').name
            template = json.loads(template_file.read_text()) if template_file.exists() else None
            best = answer, template
        if not keep_searching:
            break
    return (best[0][0], best[1]) if best else None


def preferred_search(templates, input_file, run, env, limit):
    """Share half the available search CPU among known templates, reserving the rest for fallback."""
    reports = run / 'preferred'
    reports.mkdir()
    pid = os.getpid()
    deadline = (engine_cpu(pid) + limit) / 2
    for i, template in enumerate(templates):
        now = engine_cpu(pid)
        allowance = (deadline - now) / (len(templates) - i)
        if allowance < 0.5:
            break
        args = instantiate(template, run / 'temp', input_file)
        trial = dict(env, AELAB_ENGINE_PID=str(pid), AELAB_CPU_LIMIT=str(now + allowance),
                     AELAB_CALLS=str(reports))
        subprocess.run([sys.executable, '-B', env['AELAB_BASE_SHIM'], *args],
                       cwd=run, env=trial, stdout=subprocess.DEVNULL, check=True)
        found = export.last_answer((reports / ('call_%03d.txt' % (i + 1))).read_text())
        if found is not None:
            return found[0], template
    return None


def deliver(path, theory, step):
    result = dict(theory)
    result['note'] = 'Family search step %d.' % step
    if theory.get('note'):
        result['note'] += ' ' + theory['note']
    path.write_text(json.dumps(result, indent=1, sort_keys=True) + '\n')


def main():
    task_path, out_path, budget, state = sys.argv[1:]
    task = json.loads(Path(task_path).read_text())
    out_path, budget = Path(out_path), float(budget)
    limit = budget - min(20.0, max(4.0, 0.15 * budget))
    # The harness groups families and streams; every ungrouped task has an isolated state.
    grouped = 'group' in task
    library_path = Path(state) / 'evans.json'
    library = json.loads(library_path.read_text()) if library_path.exists() else {}
    entries = library.setdefault(interface(task), {'theories': [], 'templates': []})
    for theory in entries['theories']:
        if covers(theory, task):
            deliver(out_path, theory, 1)
            return 0

    with tempfile.TemporaryDirectory(prefix='evans_') as directory:
        run = Path(directory)
        cmd, input_file, keep_searching = prepare(task, run)
        base_shim = str(BASELINE / 'clingo_shim.py')
        shim = HERE / 'templates.py' if grouped else base_shim
        launcher = run / 'bin' / 'clingo'
        launcher.write_text('#!/bin/sh\nexec %s -B %s "$@"\n' %
                            (shlex.quote(sys.executable), shlex.quote(str(shim))))
        launcher.chmod(0o755)
        env = dict(os.environ, PATH=str(launcher.parent) + os.pathsep + os.environ.get('PATH', ''),
                   AELAB_BASE_SHIM=base_shim, AELAB_CALLS=str(run / 'calls'),
                   AELAB_CLINGO_PY=str(BUILD / 'venv' / 'bin' / 'python'))

        step = 2
        found = preferred_search(entries['templates'], input_file, run, env, limit) if entries['templates'] else None
        if found is None:
            step = 3
            remaining = limit - engine_cpu(os.getpid())
            if remaining < 0.5:
                return 124
            found = normal_search(cmd, run, env, keep_searching, remaining, budget)
        if found is None:
            return 124
        answer, template = found
        theory = export.export(answer, task)
        if grouped:
            if theory not in entries['theories']:
                entries['theories'].append(theory)
            if template not in entries['templates']:
                entries['templates'].append(template)
            pending = library_path.with_suffix('.tmp')
            pending.write_text(json.dumps(library))
            pending.replace(library_path)
        deliver(out_path, theory, step)
        return 0


if __name__ == '__main__':
    sys.exit(main())
