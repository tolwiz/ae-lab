#!/usr/bin/env python3
"""Recompute the headline numbers of prior/*/README.md from the evidence tables.

The tables were extracted from the raw result files of each experiment. This script
does not re-run any experiment: it only shows that the published totals follow from
the published per-case counts. Exit status 0 means every total matches.
"""
import csv, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILED = []

def rows(rel):
    with open(os.path.join(HERE, rel), newline='') as f:
        return list(csv.DictReader(f))

def tot(rs, col):
    return sum(float(r[col]) for r in rs)

def check(label, got, want, tol=0.0):
    ok = abs(got - want) <= tol
    print('%-74s %12s  %s' % (label, ('%g' % got), 'ok' if ok else 'EXPECTED %g' % want))
    if not ok:
        FAILED.append(label)

print('determinacy-check (E22)')
r = rows('determinacy-check/evidence.csv')
check('  tasks', len(r), 14)
check('  predictions', tot(r, 'predictions'), 138)
check('  original engine: correct', tot(r, 'original_correct'), 134)
check('  original engine: wrong', tot(r, 'original_wrong'), 4)
check('  tasks on which the original engine is wrong', sum(1 for x in r if int(x['original_wrong']) > 0), 2)
check('  with the check: correct', tot(r, 'check_correct'), 115)
check('  with the check: wrong', tot(r, 'check_wrong'), 2)
check('  with the check: abstentions', tot(r, 'check_abstain'), 21)
check('  abstentions where the original engine was wrong', tot(r, 'abstain_where_original_wrong'), 2)
check('  abstentions where the original engine was correct', tot(r, 'abstain_where_original_correct'), 19)
check('  one cost unit wider: correct', tot(r, 'check_plus1_correct'), 115)
check('  one cost unit wider: wrong', tot(r, 'check_plus1_wrong'), 2)
check('  CPU s, original engine', tot(r, 'cpu_s_original'), 21.862, 0.01)
check('  CPU s, with the check', tot(r, 'cpu_s_with_check'), 96.503, 0.01)
check('  CPU s, one cost unit wider', tot(r, 'cpu_s_with_check_plus1'), 208.100, 0.01)
d = [x for x in r if x['used_in_development'] == 'no']
check('  without the development task: original correct', tot(d, 'original_correct'), 128)
check('  without the development task: check correct', tot(d, 'check_correct'), 113)
check('  without the development task: abstentions', tot(d, 'check_abstain'), 17)

print('incremental-revision (E23), short cases')
r = rows('incremental-revision/evidence_short_cases.csv')
check('  cases', len(r), 24)
check('  generated cases', sum(1 for x in r if x['kind'] == 'generated'), 16)
check('  paired answers', tot(r, 'paired_answers'), 3288)
check('  identical and certified', tot(r, 'identical_and_certified'), 3282)
check('  uncertified on both sides', tot(r, 'uncertified_on_both_sides'), 6)
check('  disagreements', tot(r, 'disagreements'), 0)
check('  time steps that ruled out every cheapest theory', tot(r, 'transitions_losing_every_cheapest_theory'), 33)
check('  cases with at least one such step', sum(1 for x in r if int(x['transitions_losing_every_cheapest_theory']) > 0), 22)
check('  update attempts (both repetitions)', tot(r, 'updates_incremental') + tot(r, 'updates_full_rebuild') + tot(r, 'updates_refused'), 308)
check('  of which rebuilt the whole history', tot(r, 'updates_full_rebuild'), 34)
check('  of which refused at the resource cap', tot(r, 'updates_refused'), 2)
check('  CPU s, updating', tot(r, 'cpu_s_updating'), 851.501, 0.01)
check('  CPU s, rebuilding', tot(r, 'cpu_s_rebuilding'), 852.164, 0.01)

print('incremental-revision (E24), 32-step histories')
r = rows('incremental-revision/evidence_long_histories.csv')
check('  paired answers', tot(r, 'paired_answers'), 1224)
check('  identical and certified', tot(r, 'identical_and_certified'), 1224)
check('  identical beyond step 8', tot(r, 'identical_beyond_step_8'), 900)
check('  CPU s, updating', tot(r, 'cpu_s_updating'), 83.744, 0.01)
check('  CPU s, rebuilding', tot(r, 'cpu_s_rebuilding'), 85.036, 0.01)

print('modular-search (E27), composites')
r = rows('modular-search/evidence_composites.csv')
check('  composites', len(r), 18)
check('  joined theories', tot(r, 'joined_theories'), 188)
check('  joined theories that failed the check', tot(r, 'joined_theories_failed'), 0)
c = [x for x in r if x['cheaper_than_joined'] == 'yes']
check('  composites with a cheaper whole-input theory', len(c), 15)
check('  of which mix predicates of both parts', sum(1 for x in c if int(x['rules_mixing_both_parts_in_that_theory']) > 0), 15)
check('  of which use the link in a rule', sum(1 for x in c if int(x['rules_using_the_link_in_that_theory']) > 0), 10)
check('  whole-input searches that timed out', sum(1 for x in r if x['whole_input_search_status'] == 'TIMEOUT'), 18)

print('modular-search (E28), splits derived from known theories')
r = rows('modular-search/evidence_derived_splits.csv')
check('  cases', len(r), 16)
check('  distinct worlds', len({x['world'] for x in r}), 4)
check('  cases that agree on cost and answers', sum(1 for x in r if x['outcome'] == 'AGREE' and x['answers_equal'] == 'True'), 16)
check('  splits that only detach a part with no interface', sum(1 for x in r if x['split_kind'] == 'disconnected'), 12)
s = [x for x in r if x['split_kind'] != 'disconnected']
check('  remaining cases', len(s), 4)
check('  cheapest theories recovered in them (of 6 known each)', min(int(x['cheapest_theories_recovered']) for x in s), 2)

print('episode-reuse (E25)')
r = rows('episode-reuse/evidence.csv')
check('  worlds', len(r), 16)
check('  prediction opportunities per arm', tot(r, 'prediction_opportunities'), 448)
check('  no reuse, all theories agree: correct', tot(r, 'no_reuse_all_theories_correct'), 225)
check('  no reuse, all theories agree: wrong', tot(r, 'no_reuse_all_theories_wrong'), 0)
check('  reuse, all theories agree: correct', tot(r, 'reuse_all_theories_correct'), 346)
check('  reuse, all theories agree: wrong', tot(r, 'reuse_all_theories_wrong'), 0)
check('  reuse with an empty first episode: correct', tot(r, 'reuse_empty_first_episode_all_theories_correct'), 225)
check('  no reuse, cheapest only: wrong', tot(r, 'no_reuse_cheapest_only_wrong'), 24)
check('  reuse, cheapest only: wrong', tot(r, 'reuse_cheapest_only_wrong'), 11)
check('  worlds where reuse resolves more', sum(1 for x in r if int(x['reuse_all_theories_correct']) > int(x['no_reuse_all_theories_correct'])), 16)

print('engine-profile (E05)')
r = rows('engine-profile/evidence.csv')
a = [x for x in r if x['task'].startswith('ECA 245, 11 cells, 14 steps') and x['optimization_strategy'] == 'unsat-core'][0]
check('  wall s', float(a['median_wall_s']), 10.567, 0.001)
check('  grounding + solver preparation s', float(a['median_grounding_s']) + float(a['median_solver_preparation_s']), 7.857, 0.001)
check('  search s', float(a['median_search_s']), 1.589, 0.001)
check('  peak memory MiB', float(a['median_peak_memory_mib']), 816.1, 0.05)
check('  ground rules', float(a['ground_rules']), 2293951)
b = [x for x in r if x['task'].startswith('ECA 245, 11 cells, 14 steps') and x['optimization_strategy'] == 'default'][0]
check('  default strategy: runs completed', float(b['runs_completed']), 0)

if FAILED:
    print('\nMISMATCH in %d line(s)' % len(FAILED)); sys.exit(1)
print('\nall totals match')
