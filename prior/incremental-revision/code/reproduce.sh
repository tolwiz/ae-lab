#!/bin/sh
# Re-runs the two experiments of this folder and prints their counts next to the numbers cited
# in ../README.md. Needs python3 only. About 30 minutes of CPU; JOBS=4 runs four cases at a time.
# Exit status 0 when every count matches.
set -eu
cd "$(dirname "$0")"
exec "${PYTHON:-python3}" -B run.py --jobs "${JOBS:-1}" "$@"
