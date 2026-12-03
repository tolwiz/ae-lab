#!/usr/bin/env python3
"""Run Evans's engine on one task and write its theory in the judge's format.

usage: run_task.py TASK.json THEORY.json BUDGET_SECONDS

Fidelity tasks are run from the original upstream input file with the upstream `solve`
executable. Generated ECA tasks are written in the upstream input format and run with the
`ecan` driver (same template constructor, any number of cells). The budget is CPU time. The
engine gets the budget minus a margin for exporting; when its process tree has used that much
CPU its solver is interrupted and the best theory found so far is exported, which is how the
engine behaves at its own time limit. Exit status: 0 a theory was written, 124 the budget ran
out before the engine found any theory, anything else is a failure of this wrapper.

Copy of baseline/run_task.py for the run keep-theory. Changed here, and nothing else:
- the engine and upstream's files are those that baseline/fetch.sh built in the checkout that holds
  them (`baseline_dir`): in a linked worktree, where they are not tracked, the main checkout's;
- the body of main() is `search()`, which takes the folder for the engine's working files (the
  stream's state folder, so that the harness removes what a stopped task leaves) and the clingo
  calls to skip, and also returns what the shim recorded about each call (`meta/`);
- the calls to skip reach the shim through AELAB_SKIP_CALLS, and the shim's records go to AELAB_META.

Copied from runs/keep-theory for the runs first-valid and first-valid-keep, with this paragraph
added and nothing else changed: what first-valid changes is in clingo_shim.py.
"""
import json, os, shutil, signal, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import export



def baseline_dir():
    """baseline/ of the checkout where baseline/fetch.sh built the engine."""
    root = os.path.dirname(os.path.dirname(HERE))
    here = os.path.join(root, 'baseline')
    git = os.path.join(root, '.git')
    if os.path.isfile(os.path.join(here, 'build', 'ecan')) or not os.path.isfile(git):
        return here
    gitdir = open(git).read().split('gitdir:', 1)[1].strip()
    gitdir = os.path.join(root, gitdir) if not os.path.isabs(gitdir) else gitdir
    common = os.path.normpath(os.path.join(gitdir, open(os.path.join(gitdir, 'commondir')).read().strip()))
    return os.path.join(os.path.dirname(common), 'baseline')


BUILD = os.path.join(baseline_dir(), 'build')
UP = os.path.join(baseline_dir(), 'upstream')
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

    The engine has its own process group, so a signal sent to the wrapper's group, which is how
    the harness stops a task at a limit, does not reach it: without the guard the engine and its
    clingo keep running, and growing, after a task has been recorded as stopped. The guard
    blocks reading a pipe whose only write end belongs to this wrapper; when the wrapper ends,
    however it ends, the read returns and the guard kills its group, itself included.
    Returns the write end, which must stay open for as long as the wrapper lives."""
    r, w = os.pipe()
    try:
        subprocess.Popen(['/bin/sh', '-c', 'read _; kill -KILL 0'], stdin=r, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, process_group=pgid)
    except OSError:                 # the engine has already ended: nothing to guard
        pass
    finally:
        os.close(r)
    return w


# These six statements are Richard Evans's, not ours. They are reproduced from
#   https://github.com/RichardEvans/apperception at commit 2d38e5a3deeded7347620628da5440dc439e9207,
#   file code/ECA.hs, lines 189-212, the function that writes upstream's ECA input files;
#   the same text is in each of them, for example data/eca/retrodict_245_b5_t14.lp, lines 198-221.
# Changed here: comments left out, each statement on one line. Nothing else.
# Upstream's licence is the Apache License 2.0 (its code/LICENSE and code/solve.cabal); a copy
# is in baseline/LICENSE-APACHE-2.0. Upstream has no NOTICE file and states no copyright line.
UPSTREAM_ECA_STATEMENTS = [
    'is_concept(c_on).', 'is_concept(c_off).',
    ':- holds(s(c_on, X), T), holds(s(c_off, X), T).',
    ':- permanent(isa(t_sensor, X)), is_time(T), not holds(s(c_on, X), T), not holds(s(c_off, X), T).',
    'incompossible(s(c_on, X), s(c_off, X)) :- permanent(isa(t_sensor, X)).',
    'exclusion_output("c_on+c_off").',
]


def eca_input(task):
    """A generated ECA task in the input format of upstream's data/eca files."""
    L = []
    for t in sorted(task['given'], key=int):
        for a in task['given'][t]:
            L.append('senses(s(%s, %s), %s).' % (a[0], a[1], t))
    L += ['is_object(%s).' % o for o in task['objects']]
    L.append('is_time(1..%d).' % task['steps'])
    L += UPSTREAM_ECA_STATEMENTS
    return '\n'.join(L) + '\n'


def main():
    task_path, out_path, budget = sys.argv[1], sys.argv[2], float(sys.argv[3])
    return search(json.load(open(task_path)), out_path, budget)[0]


def search(task, out_path, budget, workdir=None, skip_calls=()):
    """The baseline's main(), on a task already read. Returns (exit status, the shim's record of
    every clingo call in order). `skip_calls`: numbers of the calls (1, 2, ...) the shim skips."""
    start = time.time()
    margin = min(20.0, max(4.0, 0.15 * budget))
    cpu_limit = budget - margin
    run = tempfile.mkdtemp(prefix='run_', dir=workdir)
    meta = []
    try:
        os.symlink(os.path.join(UP, 'asp'), os.path.join(run, 'asp'))
        os.mkdir(os.path.join(run, 'temp'))
        os.mkdir(os.path.join(run, 'calls'))
        os.mkdir(os.path.join(run, 'meta'))
        os.mkdir(os.path.join(run, 'bin'))
        shim = os.path.join(run, 'bin', 'clingo')
        with open(shim, 'w') as f:
            f.write('#!/bin/sh\nexec "%s" -B "%s" "$@"\n' % (sys.executable, os.path.join(HERE, 'clingo_shim.py')))
        os.chmod(shim, 0o755)
        src = task.get('source')
        if src and src.get('kind') == 'upstream':
            os.symlink(os.path.join(UP, 'data'), os.path.join(run, 'data'))
            make_args, keep_searching = SOLVE_ARGS[src['domain']]
            cmd = [os.path.join(BUILD, 'solve')] + make_args(src['file'])
        elif src and src.get('kind') == 'eca':
            os.makedirs(os.path.join(run, 'data', 'gen'))
            with open(os.path.join(run, 'data', 'gen', 'task.lp'), 'w') as f:
                f.write(eca_input(task))
            cmd, keep_searching = [os.path.join(BUILD, 'ecan'), str(len(task['objects'])), 'data/gen', 'task.lp'], False
        else:
            sys.stderr.write('the baseline cannot run this kind of task\n')
            return 3, meta
        env = dict(os.environ)
        env['PATH'] = os.path.join(run, 'bin') + os.pathsep + env.get('PATH', '')
        env['AELAB_CPU_LIMIT'] = repr(cpu_limit)
        env['AELAB_CALLS'] = os.path.join(run, 'calls')
        env['AELAB_CLINGO_PY'] = os.path.join(BUILD, 'venv', 'bin', 'python')
        env['AELAB_META'] = os.path.join(run, 'meta')
        env['AELAB_SKIP_CALLS'] = ','.join(str(c) for c in sorted(skip_calls))
        # the engine is started through a tiny shell so that it learns its own process id
        p = subprocess.Popen(['/bin/sh', '-c', 'AELAB_ENGINE_PID=$$ exec "$@"', 'engine'] + cmd, cwd=run, env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, process_group=0)
        guard = death_guard(p.pid)      # held open until this wrapper ends
        # the solver calls stop themselves at the CPU limit; this loop only ends an engine that
        # keeps working past it (generating further templates) or hangs
        while p.poll() is None:
            if engine_cpu(p.pid) > cpu_limit + 1.0 or time.time() - start > 4 * budget + 60:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
                break
            time.sleep(0.2)
        for name in sorted(os.listdir(os.path.join(run, 'meta'))):
            meta.append(json.load(open(os.path.join(run, 'meta', name))))
        # the engine's answer: the first template with a solution, or the cheapest one where upstream keeps searching
        best = None
        for name in sorted(os.listdir(os.path.join(run, 'calls'))):
            found = export.last_answer(open(os.path.join(run, 'calls', name)).read())
            if found is None:
                continue
            if best is None or (keep_searching and found[1] is not None and best[1] is not None and found[1] < best[1]):
                best = found
            if not keep_searching:
                break
        if best is None:
            sys.stderr.write('no theory within the budget\n')
            return 124, meta
        if os.environ.get('AELAB_DUMP_ANSWER'):
            with open(os.environ['AELAB_DUMP_ANSWER'], 'w') as f:
                f.write(best[0])
        theory = export.export(best[0], task)
        said = set(best[0].split()) & {'correct', 'incorrect'}
        theory['note'] = 'upstream calls its own answer: %s%s' % (', '.join(sorted(said)) or 'nothing',
                                                                '; ' + theory['note'] if 'note' in theory else '')
        with open(out_path, 'w') as f:
            json.dump(theory, f, indent=1, sort_keys=True)
            f.write('\n')
        return 0, meta
    finally:
        if not os.environ.get('AELAB_KEEP_RUN'):
            shutil.rmtree(run, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
