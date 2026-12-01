#!/bin/sh
# Fetch Evans's Apperception Engine at the pinned commit, build it, and install clingo.
# With --no-build: fetch and install clingo only, without building the engine.
# Nothing fetched or built is committed: everything goes under baseline/upstream and baseline/build.
set -eu
cd "$(dirname "$0")"
URL=https://github.com/RichardEvans/apperception.git
PIN=2d38e5a3deeded7347620628da5440dc439e9207
CLINGO=5.8.0

if [ ! -d upstream/.git ]; then
    git clone --quiet "$URL" upstream
fi
git -C upstream checkout --quiet --detach "$PIN"
test "$(git -C upstream rev-parse HEAD)" = "$PIN"
test -z "$(git -C upstream status --porcelain --untracked-files=no)" || { echo "upstream checkout is modified" >&2; exit 1; }

mkdir -p build
if [ ! -x build/venv/bin/python ]; then
    python3 -m venv build/venv
    build/venv/bin/python -m pip install --quiet "clingo==$CLINGO"
fi
build/venv/bin/python -c "import clingo, sys; assert clingo.__version__ == '$CLINGO', clingo.__version__"

# The Fidelity tasks are converted from the upstream files with clingo: that is all the judge needs.
if [ "${1:-}" = "--no-build" ]; then
    echo "upstream $PIN"
    echo "clingo $CLINGO"
    exit 0
fi

cabal build --builddir=build/dist -v0 exe:solve exe:ecan
for exe in solve ecan; do
    cp "$(cabal list-bin --builddir=build/dist exe:$exe)" build/$exe
done
{
    echo "upstream $PIN"
    echo "clingo $CLINGO"
    echo "ghc $(ghc --numeric-version)"
    echo "solve sha256 $(sha256sum build/solve | cut -d' ' -f1)"
    echo "ecan sha256 $(sha256sum build/ecan | cut -d' ' -f1)"
} > build/VERSIONS
cat build/VERSIONS
