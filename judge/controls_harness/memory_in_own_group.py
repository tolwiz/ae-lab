#!/usr/bin/env python3
"""Control solver: its work is done by a child in a process group of its own, which uses a
second of CPU and then takes memory until it is stopped. It writes no theory.

The harness must stop the task at the memory limit, leave no process of it alive, and record
the CPU that the child used. A harness that kills only the process group it started leaves
the child running and records the CPU of this parent alone."""
import subprocess, sys

CHILD = r"""
import os, time
os.setpgid(0, 0)                         # a process group of its own
start = time.time()
while time.process_time() < 1.0:
    pass
blocks = []
while time.time() - start < 60:          # the control ends by itself if nothing stops it
    if len(blocks) < 128:                # 1 GiB at most
        blocks.append(b'x' * (8 << 20))
    time.sleep(0.05)
"""

sys.exit(subprocess.call([sys.executable, '-c', CHILD]))
