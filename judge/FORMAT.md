# Judge: formats and rules

The judge reads three JSON files and nothing else from a solver: the task, the truth (held-out values, never shown to the solver) and the theory. It recomputes the trace, the unity conditions, the cost and the predictions itself. Definitions are those of Evans et al., "Making sense of sensory input" (Artificial Intelligence 293, 2021), cited below by number. Where Evans's program and the paper differ, the last section says which one the judge follows.

Names are upstream's own (`c_on`, `p_r`, `obj_cell_1`, `t_sensor`): letters, digits and `_`, at most 64 characters. An atom is a list: `["c_on", "obj_cell_1"]` or `["p_r", "obj_cell_1", "obj_cell_2"]`.

## Task (`ae-lab-task/1`), given to the solver

| Field | Meaning |
|---|---|
| `id`, `track` | Name of the task |
| `steps` | Number of time steps, 1 to `steps`, held-out steps included |
| `objects` | The sensors: objects situated in space |
| `input_predicates` | Predicate name to arity (1 or 2) for the predicates of the sequence |
| `constraints` | The input constraints (Def. 18): `{"xor": [p, q, ...]}` or `{"exists_unique": r}` |
| `given` | Step number to the list of atoms observed at that step |
| `background` | Optional. `types` (value types such as letters), `constants` (name to value type), `predicates` (name to argument types, each a value type or `object`), `facts`. These hold at every step and cost nothing |
| `source` | Where the task comes from; a solver may ignore it |

The solver is not told which values are held out. Any unobserved step may be asked.

## Truth (`ae-lab-truth/1`), read by the judge only

`id` and `held_out`: step number to the list of atoms that are true and were hidden.

Optional, used by the stream track: `determined`, false when the given steps do not determine the held-out values, and then `alternatives`, the list of every continuation the given steps allow, each written like `held_out` (the true one is among them). Such a task is not scored.

## Theory (`ae-lab-theory/1`), written by the solver

| Field | Meaning |
|---|---|
| `types` | Type name to parent type. Every type of the theory descends from the built-in type `object` (things in space). Value types come only from the task |
| `objects` | Object name to type: every task object and every object the theory adds |
| `predicates` | Name to `{"args": [types], "kind": "fluent" or "permanent"}`. A fluent can change; a permanent holds at every step |
| `constraints` | As in the task. All predicates of an xor have the same argument types and the same kind |
| `permanent` | Ground atoms of permanent predicates, true at every step |
| `initial` | Ground atoms of fluents: the initial conditions (Def. 6) |
| `rules` | `{"kind": "static" or "causal", "vars": {name: type}, "body": [atoms], "head": atom}`. Atoms in rules contain variables only (Def. 7); the head is a fluent; the body may use fluents, permanents and background predicates |
| `cost` | The cost the solver claims |
| `note` | Optional free text. The judge does not read it |

A variable of type t ranges over the objects of type t and of its subtypes. No other field is allowed.

## What the judge checks, in this order

1. **Form and types.** The file follows the format; every atom is well typed; the input predicates are fluents with the task's arity; the theory does not redefine or extend the background. Otherwise: `bad_*`, `ill_typed_atom`, `input_predicate_changed`.
2. **Input constraints kept** (Def. 18). Every constraint of the task appears unchanged among the theory's. Otherwise `input_constraint_dropped`.
3. **Cost** (Def. 17). Number of initial atoms, plus number of permanent atoms the theory adds, plus body atoms + 1 for every distinct rule. The rules of a theory are a set: a rule written twice is one rule and counts once. Two rules are the same when their kind, their variables with their types, their head and the set of their body atoms are the same; rules that differ only in the names of their variables are different rules. If the cost differs from the claimed cost: `cost_misreported`.
4. **Conceptual unity** (Def. 13). Every predicate of the theory is in an xor or an exists-unique constraint. Otherwise `conceptual_unity`.
5. **The trace** (Def. 9), computed from the initial conditions: the first state is their closure under the static rules; each next state holds the heads of the causal rules whose body held, every earlier atom that nothing in the new state is incompossible with, and the closure of all these under the static rules. Two atoms are incompossible if a constraint forbids both. Because the frame axiom refers to the new state itself, the judge computes what certainly holds and what may hold, alternately, until neither changes; if the two differ, the frame axiom does not settle the state and the verdict is `trace_not_well_defined`.
6. **Static unity** (Def. 14). Every state satisfies every constraint: exactly one predicate of an xor for each object (or pair) of its type; exactly one second argument for each first argument of an exists-unique. Otherwise `static_unity`.
7. **Spatial unity** (Def. 12). In every state, every two objects in space (the task's and those the theory adds) are linked by a chain of binary atoms. Otherwise `spatial_unity`.
8. **Temporal unity** (Def. 15) holds by construction, since the judge derives every state from the causal rules. A theory file cannot assert a state.
9. **Coverage** (Def. 10). Every given atom is in the state of its step. Otherwise `not_covered`.
10. **Prediction.** A task is *correct* only if the theory is valid and every held-out atom is in the state of its step. No partial credit.

The trace is followed through the steps of the task and beyond, until a state repeats (Theorem 1) or 256 further steps have been checked. Static and spatial unity are checked on every state visited. The verdict reports `steps_checked` and `trace_repeats`.

Work limits. A theory file is at most 16 MiB; a rule body has at most 32 atoms; a state has at most 200,000 atoms; the rule evaluations of one step try at most 5,000,000 bindings; the judge spends at most 120 seconds on one theory. A theory over one of the first two limits is rejected as `file_too_large` or `bad_rules`, one over the others as `work_limit`: the judge does not say that such a theory is wrong, only that it could not check it.

A verdict is a JSON object: `valid`, `reason` and `detail` (when not valid), `cost` (the judge's count), `cost_reported` (the cost the theory file claims), `correct`, `held_out`, `held_out_right`, `steps_checked`, `trace_repeats`, `spatial_unity_as_written`, `determined`, and `compatible` (only when not determined: whether the trace of a valid theory contains one of the alternatives in full).

## Outcomes in `score.json`

The harness gives every task one outcome: `solved`, `wrong_prediction` (a valid theory that misses a held-out value), `invalid_theory` (with the judge's `reason` and `detail`), `timeout` (stopped at the CPU budget, or the solver ended with exit status 124 to say the budget ran out before it had a theory), `memory` (stopped at the memory limit), `no_theory` (the solver ended within the budget without a theory). Budgets are CPU time of the solver's whole process tree. The row of a returned theory keeps `cost`, which the judge computed, and `cost_reported`, which the solver wrote in the theory file.

Stopping a solver. The harness starts the solver as the leader of a new session and reads from `/proc`, five times a second, the CPU and the resident memory of every process of that session. When a limit is passed, and also when the solver ends by itself, it sends SIGKILL to every process of the session, whatever its process group, until none is alive; it never asks with SIGTERM. A process is alive while any of its threads is: when the first thread of a process has ended and another still runs, `/proc` shows the process as ended and without memory, so the harness reads its threads, counts it as alive and takes its memory from a running thread. `cpu_s` is the highest CPU total read for the session: the processes alive at that reading and the children they had waited for. For a solver that ends by itself the last reading is taken after its end; for a stopped one it is the reading that passed the limit. If a killed process is still alive after 30 seconds the harness ends without writing a score. Limits: a process that leaves the session (`setsid`) is neither measured nor stopped, and the CPU of a process whose parent has ended is lost to the total when that process ends before the next reading.

Scaled budget. With `--budget-scale S` the CPU budget of the track is multiplied by S. The entry records `budget_scale` (1 at the full budget) and the resulting `budget_cpu_s`; its key in `score.json` is `TRACK/SIZE@S` and its theories are kept under `runs/RUN/theories/SIZE@S/`, so it never replaces the score at the full budget.

For every task the score also keeps: `steps_checked` and `trace_repeats` from the verdict; `peak_rss_mib`, the highest of the samples of the quantity the memory limit applies to (the resident memory of all live processes of the solver, added up, sampled five times a second), and `peak_process_rss_mib`, the largest size of a single process as the system reports it at exit; `theory_sha256`, the digest of the theory file as the solver wrote it. On development seeds that file is kept unchanged at `runs/RUN/theories/SIZE/TASK.json` (not if larger than 4 MiB), and `judge/rejudge.py RUN` judges the kept theories again and compares the outcomes with the score. Theories returned on held-out seeds are not kept: they would show the held-out worlds.

A task whose truth is not determined gets none of these. Its outcome is `undetermined_compatible` (a valid theory that gives one of the alternatives), `undetermined_abstained` (no theory, whether the solver ended or was stopped) or `undetermined_other` (a valid theory that gives none of them, or an invalid theory). These tasks count neither as solved nor as failed; each row has `scored`, and each track `scored` and `undetermined`.

## Where the judge departs from the paper

- **Spatial unity.** The judge requires the condition of Evans's program and reports the one of Def. 12 as `spatial_unity_as_written`, which does not affect the verdict. The two are stated in [SPATIAL_UNITY.md](SPATIAL_UNITY.md).
- **Background and permanent atoms.** The paper has no permanent atoms; Evans's program does, and gives each task fixed background facts (the order of the letters, the layout of the sensors). Here background facts come from the task, are exempt from conceptual unity and cost nothing. Permanent atoms chosen by the theory cost 1 each, as in Evans's program. Evans's program also charges the fixed spatial facts of some domains to the theory; here they are background, so costs differ from his by a constant per task.
- **Value types.** Constants of value types (letters, loudness levels) are not required to be united in space, as in Evans's program.
- **Finite check.** The paper asks the conditions of every state of the infinite trace. The judge stops 256 steps after the task if no state has repeated by then, and still calls the theory valid; `trace_repeats` is then false, and the scoreboard counts these theories apart.
- **Extra structure not checked.** Evans's program restricts theories further (an upper bound on rules per template, a part-of structure in some domains, symmetry-breaking orders). The judge does not require these.
- **A well-defined trace.** The paper says each state is "the smallest set" satisfying four conditions; with the frame axiom this is not always defined. The judge accepts a transition only when the computation of point 5 settles every atom. Evans's ASP program can in addition accept a theory whose next state is one of several possible ones; the judge rejects such a theory.

## What the judge does not protect against

- The development tasks and their truth are derivable from public files. A solver that reads them instead of solving is caught only by confirmation on held-out seeds.
- The harness does not pass the path of the held-out seeds to the solver, but both run as the same user: only a sandbox keeps a solver from reading files it was not given.
- `score.json` carries a seal that detects accidental edits. It is not a signature: anyone can recompute it. The control is a re-run from a clean clone.
