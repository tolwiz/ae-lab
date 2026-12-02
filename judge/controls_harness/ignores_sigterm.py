#!/usr/bin/env python3
"""Control solver: it ignores the signals that ask a process to end (SIGTERM, SIGINT, SIGHUP,
SIGQUIT), starts a child that does the same, and both use CPU without end. It writes no theory.

The harness must stop the task at the CPU budget, a little after it, and leave no process of
it alive."""
import os, signal, sys, time

for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT):
    signal.signal(s, signal.SIG_IGN)
os.fork()                                # ignored signals stay ignored in the child
if len(sys.argv) > 1:
    hold = open(sys.argv[1], 'wb', buffering=0)
    hold.write(b'.')
start = time.time()
while time.time() - start < 60:          # the control ends by itself if nothing stops it
    pass
