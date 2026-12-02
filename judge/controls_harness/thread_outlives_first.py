#!/usr/bin/env python3
"""Control solver: its work is done by a second thread of a child process, after the first
thread of that process has ended. The thread uses a second of CPU and then takes memory until
it is stopped. It writes no theory.

When the first thread of a process ends and another goes on, the system lists the process as
ended, with no memory, while it still computes. The harness must count it as alive: stop the
task at the memory limit, record the CPU of the thread, and leave no thread of it running. A
harness that goes by the state of the process sees no memory, never stops the task, and would
not kill the thread at the end of it."""
import subprocess, sys

CHILD = r"""
import ctypes, sys, threading, time

def work():
    for _ in range(500):                 # wait until the first thread has ended
        if open('/proc/self/stat').read().rsplit(')', 1)[1].split()[0] == 'Z':
            break
        time.sleep(0.01)
    else:
        return
    if len(sys.argv) > 1:
        hold = open(sys.argv[1], 'wb', buffering=0)
        hold.write(b'.')
    start = time.time()
    while time.process_time() < 1.0:
        pass
    blocks = []
    while time.time() - start < 20:      # the control ends by itself if nothing stops it
        if len(blocks) < 128:            # 1 GiB at most
            blocks.append(b'x' * (8 << 20))
        time.sleep(0.05)

threading.Thread(target=work).start()
ctypes.CDLL(None).pthread_exit(None)     # ends this thread only: the process goes on in the other
"""

if len(sys.argv) > 1:
    hold = open(sys.argv[1], 'wb', buffering=0)
    hold.write(b'.')
sys.exit(subprocess.call([sys.executable, '-c', CHILD] + sys.argv[1:]))
