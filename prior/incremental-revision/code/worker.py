#!/usr/bin/env python3
"""One arm on one case: writes one JSON record per history version.

usage: worker.py ARM CASE.json OUT.jsonl        ARM is `updating` or `rebuilding`

A case file gives the starting input (declaration, first start vector, questions), the events
that follow (one time step or one reset each) and optional resource caps.

  updating     one session for the whole case (session.py). It receives the starting input once,
               then one event at a time, and answers on the history it has committed.
  rebuilding   at every version a new learner is built from scratch on the complete history so
               far; every witness is replayed with the independent interpreter.

Both arms use the same engine options and caps, and answer the same questions in the same order
under the three criteria (L, O0, O1) after every event.
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', '_shared'))
sys.path.insert(0, HERE)
from learner import intake, replay                               # noqa: E402
from learner.factorized2.engine import FactorizedLearner2        # noqa: E402
from session import UpdateRejected, open_session                 # noqa: E402

MODES = ('L', 'O0', 'O1')


def key(r):
    """What an answer certifies: status, value, lowest cost, threshold, the diagnostic minima and
    the (cost, endpoint) pairs of its witnesses."""
    status = r.get('status')
    if status == 'invalid_query':
        return ['invalid_query']
    if status == 'unresolved':
        return ['unresolved', r.get('failure') or r.get('cause')]
    return [status, r.get('value'), r.get('c_min'), r.get('threshold'),
            (r.get('endpoint_minima') or {}).get('minima'),
            sorted([w['cost'], w['endpoint']] for w in r.get('witnesses', []) or [])]


def error_key(x):
    return ['exception', type(x).__name__, str(getattr(x, 'cause', None) or x)[:200]]


def legal(fx, q):
    try:
        return intake.query_error(fx, q) is None
    except Exception:
        return False


def answers_updating(session, queries):
    out = []
    for q in queries:
        for m in MODES:
            try:
                k = key(json.loads(json.dumps(session.answer(q, m))))
            except Exception as x:
                k = error_key(x)
            out.append({'query': q['id'], 'mode': m, 'key': k})
    return out


def answers_rebuilding(engine, fx, queries):
    out = []
    for q in queries:
        for m in MODES:
            try:
                if not legal(fx, q):
                    k = ['invalid_query']
                else:
                    r = json.loads(json.dumps(engine.answer(q, m)))
                    for w in r.get('witnesses', []) or []:
                        ok, why = replay.verify_witness(fx, q, w, r.get('threshold'))
                        if not ok:
                            r = {'status': 'semantic_failure'}
                            break
                    k = key(r)
            except Exception as x:
                k = error_key(x)
            out.append({'query': q['id'], 'mode': m, 'key': k})
    return out


def apply_event(fx, event):
    g = copy.deepcopy(fx)
    if event['kind'] == 'tick':
        g['episodes'][-1]['steps'].append({'a': event['actions'], 'r': event['readings']})
    else:
        g['episodes'].append({'start': list(event['start']), 'steps': []})
    return g


def main():
    arm, case_path, out_path = sys.argv[1:4]
    assert arm in ('updating', 'rebuilding')
    case = json.load(open(case_path))
    start, events, caps = case['start'], case['events'], case.get('caps')
    queries = start['queries']
    with open(out_path, 'w') as out:
        session = None
        history = start
        for k in range(len(events) + 1):
            rec = {'k': k}
            if k:
                history = apply_event(history, events[k - 1])
            if arm == 'updating':
                try:
                    if k == 0:
                        session = open_session(start, caps=caps, diagnostics=True, one_library=True, paranoid=False)
                        rec['update'] = {'status': 'committed'}
                    else:
                        e = events[k - 1]
                        base = session.committed_version
                        if e['kind'] == 'tick':
                            r = session.extend_tick(e['actions'], e['readings'], base_version=base, request_id='step-%d' % k)
                        else:
                            r = session.extend_reset(e['start'], base_version=base, request_id='step-%d' % k)
                        rec['update'] = {'status': r.get('status'), 'path': r.get('path')}
                except UpdateRejected:
                    rec['update'] = {'status': 'rejected'}
                except Exception:
                    rec['update'] = {'status': 'exception'}
                rec['answers'] = answers_updating(session, queries) if session is not None else []
                if session is not None:
                    rec['history_is_current'] = session.committed_fixture() == history
            else:
                try:
                    engine = FactorizedLearner2(history, caps=caps, diagnostics=True, one_library=True)
                    engine.ingest()
                    rec['answers'] = answers_rebuilding(engine, history, queries)
                except Exception as x:
                    rec['answers'] = [{'query': q['id'], 'mode': m, 'key': error_key(x)} for q in queries for m in MODES]
            out.write(json.dumps(rec) + '\n')
            out.flush()


if __name__ == '__main__':
    main()
