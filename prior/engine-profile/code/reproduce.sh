#!/bin/sh
# Repeats the profiling runs of this folder and prints the measurements next to the numbers cited
# in ../README.md. About 9 minutes.
#
# Needs: git, ghc (9.12 was used) with the packages the original engine imports, python3 with the
# `clingo` package (5.8.0 was used), and, for the memory figures, a systemd user manager.
# The original engine is not stored here: it is fetched at the pinned commit into build/ (not
# tracked) and used unmodified. UPSTREAM=<dir> uses an existing checkout of that commit instead.
# Exit status 0 when the counts (ground rules and atoms) match; times never fail the run.
set -eu
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
PIN=2d38e5a3deeded7347620628da5440dc439e9207
mkdir -p build
if [ -z "${UPSTREAM:-}" ]; then
    UPSTREAM=build/upstream
    [ -d "$UPSTREAM/.git" ] || git clone --quiet https://github.com/RichardEvans/apperception.git "$UPSTREAM"
    git -C "$UPSTREAM" checkout --quiet --detach "$PIN"
fi
test "$(git -C "$UPSTREAM" rev-parse HEAD)" = "$PIN" || { echo "upstream is not at the pinned commit" >&2; exit 1; }
test -z "$(git -C "$UPSTREAM" status --porcelain --untracked-files=no)" || { echo "upstream checkout is modified" >&2; exit 1; }
ghc -O2 -v0 -w -i"$UPSTREAM/code" -odir build/obj -hidir build/obj Generate.hs -o build/generate
"$PY" -c "import clingo" || { echo "the python package clingo is missing (PYTHON=<interpreter that has it>)" >&2; exit 1; }
exec "$PY" -B run.py "$UPSTREAM" build/generate build/runs
