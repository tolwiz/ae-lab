#!/bin/sh
# Re-runs the experiment of this folder and prints its counts next to the numbers cited in
# ../README.md. Needs python3 only. Exit status 0 when every count matches.
set -eu
cd "$(dirname "$0")"
exec "${PYTHON:-python3}" -B run.py --csv ../evidence.csv
