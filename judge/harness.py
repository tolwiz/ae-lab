#!/usr/bin/env python3
"""Run a solver on one track of the benchmark under a CPU budget and score it with the judge.

usage: harness.py --run RUN_ID --track TRACK --size SIZE --solver 'COMMAND {task} {theory} {budget} {state}'
                  [--heldout] [--only N] [--budget-scale S]

The solver is started once per task with the task file, the path where it must write its
theory, and the budget in CPU seconds. On the stream and reuse tracks the tasks of one stream
or family come in order and share {state}, a directory the solver may use to keep what it
learned; it starts empty. The solver gets nothing else. The budget is CPU time, the total of
the solver's whole process tree; a solver that passes it, or the memory limit, is killed.
The solver runs in a session of its own. Whenever a task ends, by itself or at a limit, every
process of that session is killed, whatever its process group, so nothing of the solver
outlives the task. A process counts as alive while any of its threads is, also after its first
thread has ended. The CPU recorded for a task is the highest total read from /proc for the
session, so a task stopped at a limit reports the CPU its processes had really used.
The solver's environment does not carry the path of the held-out seeds.
--budget-scale S multiplies the CPU budget of the track by S (for example 0.5). Such a score
never replaces the one at the full budget: it is stored under its own key, TRACK/SIZE@S, with
`budget_scale` in the entry, and its theories are kept under theories/SIZE@S/.
The result goes to runs/RUN_ID/score.json, which only this program writes. Every theory a
solver returns on development seeds is kept, byte for byte, under runs/RUN_ID/theories/, and
its digest goes into the score, so that judge/rejudge.py can recompute the verdicts later.

Every task gets one outcome:
  solved            a valid theory that predicts every held-out value
  wrong_prediction  a valid theory that misses at least one held-out value
  invalid_theory    a theory the judge rejects (`reason` and `detail` say why)
  timeout           stopped at the CPU budget, or the solver itself reported that the budget
                    ran out before it had a theory (exit status 124)
  memory            stopped at the memory limit
  no_theory         the solver ended within the budget without writing a theory

A task whose truth says that the given steps do not determine the held-out values (stream
track) is not scored: it is neither solved nor failed. It gets one of three other outcomes:
  undetermined_compatible  a valid theory that gives one of the continuations the given steps allow
  undetermined_abstained   no theory (`detail` says whether the solver ended, or was stopped)
  undetermined_other       a valid theory that gives no such continuation, or an invalid theory
"""
import argparse, hashlib, json, os, platform, resource, shlex, shutil, signal, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'bench'))
import aejudge
import tracks

TICK = os.sysconf('SC_CLK_TCK')
KEEP_BYTES = 4 * 1024 * 1024      # a returned theory larger than this is judged but not kept
OUTCOMES = ('solved', 'wrong_prediction', 'invalid_theory', 'timeout', 'memory', 'no_theory',
            'undetermined_compatible', 'undetermined_abstained', 'undetermined_other')


PAGE = os.sysconf('SC_PAGE_SIZE')


def stat_fields(path):
    """The fields of a /proc stat file after the name of the program, or None if it cannot be read."""
    try:
        with open(path) as f:
            return f.read().rsplit(')', 1)[1].split()
    except (OSError, IndexError):
        return None


def session_stats(sid):
    """One (pid, alive, CPU ticks, resident pages) for every process of a session, ended ones included.

    A process is alive while any of its threads is. The first thread of a process can end and
    leave the others running: /proc then shows the process itself as ended (a zombie) and with
    no memory, although it still computes, and its CPU total still grows. So for a process
    shown as ended every thread is read, and if one still runs the process counts as alive,
    with the memory read from that thread."""
    out = []
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        rest = stat_fields('/proc/%s/stat' % name)
        if rest is None or int(rest[3]) != sid:       # field 6 of stat: session id
            continue
        alive, pages = rest[0] not in ('Z', 'X'), int(rest[21])
        if not alive:
            try:
                threads = os.listdir('/proc/%s/task' % name)
            except OSError:
                threads = []
            for t in threads:
                one = stat_fields('/proc/%s/task/%s/stat' % (name, t)) if t != name else None
                if one is not None and one[0] not in ('Z', 'X'):
                    alive, pages = True, int(one[21])     # the threads of a process share its memory
                    break
        # utime stime cutime cstime of the whole process, all its threads together
        out.append((int(name), alive, sum(int(x) for x in rest[11:15]), pages))
    return out


def tree_usage(sid):
    """(CPU seconds used so far by every process of a session, finished children included;
    resident memory of its live processes in MiB)."""
    stats = session_stats(sid)
    return sum(s[2] for s in stats) / float(TICK), sum(s[3] for s in stats) * PAGE / 1048576.0


def session_pids(sid):
    """The processes of a session that are still alive: those with at least one thread that has
    not ended. A process with none has ended and only waits for its parent."""
    return [s[0] for s in session_stats(sid) if s[1]]


def kill_session(sid, patience=30.0):
    """Kill every process of a session, whatever its process group, until none is alive.

    A process started while the others are being killed belongs to the same session and is found
    by the next pass. Returns the number of processes still alive when patience ran out: 0 unless
    the system could not end a killed process in that time. A process that has left the session
    (setsid) is not found: see FORMAT.md."""
    end = time.time() + patience
    while True:
        pids = session_pids(sid)
        if not pids:
            return 0
        if time.time() > end:
            return len(pids)
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        time.sleep(0.01)


def run_solver(cmd, budget, memory_mib=None):
    start = time.time()
    env = {k: v for k, v in os.environ.items() if k != 'AE_LAB_HELDOUT'}
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env=env)
    sid = p.pid                               # start_new_session: the solver leads a session of its own
    killed = False
    why = None
    tree_peak = cpu_peak = 0.0
    try:
        while True:
            # has the solver ended? It is not collected yet: until it is, its id cannot be given to
            # another process, so the session id below can only mean this solver's session
            try:
                ended = os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
            except ChildProcessError:
                ended = True
            cpu_now, rss_now = tree_usage(sid)
            cpu_peak, tree_peak = max(cpu_peak, cpu_now), max(tree_peak, rss_now)
            if ended:
                break
            if cpu_now > budget or time.time() - start > 4 * budget + 60:
                why = 'timeout'
            elif memory_mib and rss_now > memory_mib:
                why = 'memory_limit'
            if why:
                killed = True
                break
            time.sleep(0.2)
    finally:
        left = kill_session(sid)              # nothing of the solver survives the task, or an interrupted harness
    try:
        pid, status, ru = os.wait4(p.pid, 0)
    except ChildProcessError:
        pid, status, ru = p.pid, 0, None
    p.returncode = os.waitstatus_to_exitcode(status)
    # cpu_s is the highest total read from /proc for the session: the solver's processes alive at
    # that moment and the children they had waited for. For a solver that ends by itself the last
    # reading is taken after its end; for one stopped at a limit it is the reading that passed the
    # limit. The CPU the system reports for the solver's first process is used if it is higher.
    cpu = max(cpu_peak, (ru.ru_utime + ru.ru_stime) if ru else 0.0)
    one = (ru.ru_maxrss / 1024.0) if ru else 0.0
    code = p.returncode if not killed else None
    # peak_rss_mib is the quantity the memory limit applies to: the resident memory of all live
    # processes of the solver, added up, at the highest of the samples taken five times a second.
    # peak_process_rss_mib is the largest size of a single process, as the system reports it at exit.
    return {'killed': killed, 'why': why, 'exit': code, 'cpu_s': round(cpu, 3), 'wall_s': round(time.time() - start, 3),
            'peak_rss_mib': round(tree_peak, 1), 'peak_process_rss_mib': round(one, 1), 'session': sid, 'left_alive': left}


def scale_tag(scale):
    """'' at the full budget, otherwise '@S': the suffix of the score key and of the theories folder."""
    return '' if scale == 1 else '@%g' % scale


def sha_tree(folder):
    """One digest for a folder: the sha256 of the sorted list of (path, sha256 of file)."""
    lines = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d != '__pycache__')
        for fn in sorted(files):
            if fn.endswith('.pyc'):
                continue
            path = os.path.join(root, fn)
            lines.append('%s  %s' % (hashlib.sha256(open(path, 'rb').read()).hexdigest(), os.path.relpath(path, REPO)))
    return hashlib.sha256(('\n'.join(sorted(lines)) + '\n').encode()).hexdigest()


def machine():
    model = ''
    try:
        for line in open('/proc/cpuinfo'):
            if line.startswith('model name'):
                model = line.split(':', 1)[1].strip()
                break
    except OSError:
        pass
    mem = 0
    try:
        mem = int(open('/proc/meminfo').readline().split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return {'cpu': model, 'threads': os.cpu_count(), 'ram_mib': mem, 'system': platform.system() + ' ' + platform.release(), 'python': platform.python_version()}


def git_commit():
    try:
        head = subprocess.run(['git', '-C', REPO, 'rev-parse', 'HEAD'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout.decode().strip()
        # results are not part of what produced them: runs/ and the scoreboard do not count as changes
        dirty = subprocess.run(['git', '-C', REPO, 'status', '--porcelain', '--untracked-files=no', '--', '.', ':(exclude)runs', ':(exclude)SCOREBOARD.md'],
                               stdout=subprocess.PIPE, check=True).stdout.decode().strip() != ''
        return head + ('+uncommitted' if dirty else '')
    except Exception:
        return 'unknown'


def seal(entry):
    body = json.dumps({k: v for k, v in entry.items() if k != 'seal'}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True)
    ap.add_argument('--track', required=True)
    ap.add_argument('--size', required=True, choices=['quick', 'full'])
    ap.add_argument('--solver', required=True)
    ap.add_argument('--heldout', action='store_true')
    ap.add_argument('--only', type=int, default=0)
    ap.add_argument('--budget-scale', type=float, default=1.0)
    a = ap.parse_args()

    if not all(c.isalnum() or c in '-_' for c in a.run):
        raise SystemExit('run id: letters, digits, - and _ only')
    import selftest
    if selftest.main(quiet=True) != 0:
        raise SystemExit('the judge self-test fails: no score is written')

    specs = tracks.tasks(a.track, a.size, a.heldout)
    if a.only:
        specs = specs[:a.only]
    if not 0 < a.budget_scale < float('inf'):
        raise SystemExit('budget scale: a positive number')
    budget = tracks.budget(a.track, a.size)
    if a.budget_scale != 1:
        budget = budget * a.budget_scale
        budget = int(budget) if budget == int(budget) else budget
    memory = tracks.memory_limit()
    work = tempfile.mkdtemp(prefix='aelab_')
    out_dir = os.path.join(REPO, 'runs', a.run)
    kept = os.path.join(out_dir, 'theories', a.size + scale_tag(a.budget_scale))    # task ids begin with the name of the track
    if not a.heldout:
        shutil.rmtree(os.path.join(kept, a.track), ignore_errors=True)
    rows = []
    started = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    try:
        for i, spec in enumerate(specs):
            task, truth = tracks.build(spec)
            d = os.path.join(work, '%04d' % i)
            os.mkdir(d)
            task_path, theory_path = os.path.join(d, 'task.json'), os.path.join(d, 'theory.json')
            with open(task_path, 'w') as f:
                json.dump(task, f)
            state = os.path.join(work, 'state_' + task.get('group', '%04d' % i))
            os.makedirs(state, exist_ok=True)
            cmd = [x.format(task=task_path, theory=theory_path, budget=budget, state=state) for x in shlex.split(a.solver)]
            r = run_solver(cmd, budget, memory)
            if r['left_alive']:
                raise SystemExit('%s: %d processes of the solver are still alive after being killed: no score is written' % (task['id'], r['left_alive']))
            row = {'task': task['id'], 'cpu_s': r['cpu_s'], 'wall_s': r['wall_s'], 'peak_rss_mib': r['peak_rss_mib'],
                   'peak_process_rss_mib': r['peak_process_rss_mib'], 'theory_sha256': None, 'steps_checked': None, 'trace_repeats': None,
                   'cost_reported': None}
            for k in ('rung', 'group', 'role'):
                if k in task:
                    row[k] = task[k]
            scored = truth.get('determined', True) is not False
            row['scored'] = scored
            if r['why'] == 'memory_limit':
                row.update(outcome='memory', returned=False, valid=False, correct=False, reason=None, detail='stopped at the memory limit', cost=None)
            elif r['killed'] or r['cpu_s'] > budget or (r['exit'] == 124 and not os.path.isfile(theory_path)):
                row.update(outcome='timeout', returned=False, valid=False, correct=False, reason=None, cost=None,
                           detail='stopped by the harness' if r['killed'] else 'reported by the solver' if r['exit'] == 124 else 'over the budget at exit')
            elif not os.path.isfile(theory_path):
                row.update(outcome='no_theory', returned=False, valid=False, correct=False, reason=None, detail='exit status %s' % r['exit'], cost=None)
            else:
                try:
                    v = aejudge.judge(task, truth, aejudge.load(theory_path))
                except aejudge.Reject as e:
                    v = {'valid': False, 'correct': False, 'reason': e.code, 'detail': e.detail, 'cost': None}
                except Exception as e:
                    v = {'valid': False, 'correct': False, 'reason': 'judge_error', 'detail': type(e).__name__, 'cost': None}
                solved = bool(v['valid'] and v['correct'])
                row.update(outcome='solved' if solved else 'wrong_prediction' if v['valid'] else 'invalid_theory', returned=True,
                           valid=v['valid'], correct=solved, reason=v['reason'], detail=v.get('detail'),
                           cost=v['cost'], cost_reported=v.get('cost_reported'),     # the judge's count, and the solver's own
                           held_out=v.get('held_out'), held_out_right=v.get('held_out_right'),
                           spatial_unity_as_written=v.get('spatial_unity_as_written'),
                           steps_checked=v.get('steps_checked'), trace_repeats=v.get('trace_repeats') if v['valid'] else None)
                digest = hashlib.sha256()
                with open(theory_path, 'rb') as f:
                    for block in iter(lambda: f.read(1 << 20), b''):
                        digest.update(block)
                row['theory_sha256'] = digest.hexdigest()
                if not a.heldout and os.path.getsize(theory_path) <= KEEP_BYTES:
                    dest = os.path.join(kept, task['id'] + '.json')
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    shutil.copyfile(theory_path, dest)
                if not scored:
                    row['compatible'] = bool(v['valid'] and v.get('compatible'))
            if not scored:
                # the given steps do not determine the answer: neither a success nor a failure
                if not row['returned']:
                    row.update(outcome='undetermined_abstained', detail='no theory: %s (%s)' % (row['outcome'], row['detail']))
                else:
                    row['outcome'] = 'undetermined_compatible' if row['compatible'] else 'undetermined_other'
                row['correct'] = None
            rows.append(row)
            print('%-46s %-23s cpu=%7.2f  %s' % (row['task'], row['outcome'], row['cpu_s'], row['reason'] or ''), flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    entry = {
        'track': a.track, 'size': a.size, 'seeds': 'held-out' if a.heldout else 'development',
        'bench_version': tracks.VERSION, 'bench_sha256': sha_tree(os.path.join(REPO, 'bench')), 'judge_sha256': sha_tree(HERE),
        'budget_cpu_s': budget, 'budget_scale': a.budget_scale, 'memory_limit_mib': memory, 'solver': a.solver, 'machine': machine(), 'commit': git_commit(),
        'started_utc': started, 'finished_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'complete': not a.only,
        'tasks': len(rows), 'scored': sum(1 for r in rows if r['scored']), 'undetermined': sum(1 for r in rows if not r['scored']),
        'outcomes': {o: sum(1 for r in rows if r['outcome'] == o) for o in OUTCOMES},
        'theories_returned': sum(1 for r in rows if r['returned']),
        'theories_valid': sum(1 for r in rows if r['valid']), 'solved': sum(1 for r in rows if r['correct']),
        'sources': sum(1 for r in rows if r.get('role') == 'source'), 'sources_solved': sum(1 for r in rows if r.get('role') == 'source' and r['correct']),
        'targets': sum(1 for r in rows if r.get('role') == 'target'), 'targets_solved': sum(1 for r in rows if r.get('role') == 'target' and r['correct']),
        'solved_as_written': sum(1 for r in rows if r['correct'] and r.get('spatial_unity_as_written')),
        'valid_without_repeat': sum(1 for r in rows if r['valid'] and r['trace_repeats'] is False),
        'cpu_s_total': round(sum(r['cpu_s'] for r in rows), 3), 'peak_rss_mib_max': max([r['peak_rss_mib'] for r in rows] or [0]),
        'rows': rows,
    }
    entry['seal'] = seal(entry)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'score.json')
    score = {'format': 'ae-lab-score/1', 'run': a.run, 'results': {}}
    if os.path.isfile(path):
        score = json.load(open(path))
    key = '%s/%s%s%s' % (a.track, a.size, scale_tag(a.budget_scale), '/held-out' if a.heldout else '')
    score['results'][key] = entry
    with open(path, 'w') as f:
        json.dump(score, f, indent=1, sort_keys=True)
        f.write('\n')
    print('%s: solved %d of %d scored tasks (%d not determined), valid %d, cpu %.1f s -> %s'
          % (key, entry['solved'], entry['scored'], entry['undetermined'], entry['theories_valid'], entry['cpu_s_total'], os.path.relpath(path, REPO)))


if __name__ == '__main__':
    main()
