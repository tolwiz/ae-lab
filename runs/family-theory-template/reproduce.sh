#!/bin/sh
# From the run worktree, use the installed baseline from a checkout at the same revision.
set -eu
root=$(git rev-parse --show-toplevel)
cd "$root"
assets=${AELAB_BASELINE_DIR:-"$root/baseline"}
test -x "$assets/build/solve"
test -x "$assets/build/ecan"
test -x "$assets/build/venv/bin/python"
test "$(git -C "$assets/upstream" rev-parse HEAD)" = 2d38e5a3deeded7347620628da5440dc439e9207
solver='python3 -B runs/family-theory-template/run_task.py {task} {theory} {budget} {state}'
run_scoped() {
    systemd-run --user --scope -p MemoryMax=8G -p MemorySwapMax=0 -- \
        bwrap --bind / / --dev-bind /dev /dev --ro-bind "$assets" "$root/baseline" --chdir "$root" -- nice -n 19 "$@"
}
run_scoped make check-frozen judge-selftest
for spec in 'reuse 1.0' 'reuse 0.5' 'fidelity 1.0'; do
    set -- $spec
    run_scoped python3 -B judge/harness.py --run family-theory-template --track "$1" --size quick \
        --budget-scale "$2" --solver "$solver"
done
