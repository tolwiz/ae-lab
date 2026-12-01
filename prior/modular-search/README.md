# Solving the parts separately and joining them (E26, E27, E28)

Reported, not re-run here. A second model reviewed each stage: it checked every saved proof, confirmed the 18 whole-input theories and re-ran two composites end to end. Tables: `evidence_composites.csv`, `evidence_derived_splits.csv`.

**Question.** Can a theory for a composite input be built by solving its parts separately and joining the results, and is it as cheap as the theory found by searching the whole input?

**Setting.** Evans's original ASP program, called through an adapter. 18 composites, each joining two small generated worlds (15 distinct pairs and 3 self-pairs of six cases). Without a link the smallest composite has no solution (spatial unity fails), so a link between one object on each side is supplied from outside at every step; it is not part of the theory and costs nothing in the original objective.

**Result.**
- All 188 joined theories pass the original program's check on the whole input, at the sum of the two parts' minimum costs. This is acceptance by Evans's program with the supplied link, not validity under the definitions in the top-level README: an independent evaluator did not accept the link in that form.
- The planned comparison did not complete: the whole-input search hit its 1,800 s limit on all 18, certified no minimum and answered no query. Checked afterwards, the best theory it had found is cheaper than the joined one on 15 composites (20 against 21 in eight, 21 against 22 in seven) and equal on 3. On 10 of the 15 it had found that theory before the modular procedure finished. All 15 have a rule mixing predicates of both parts; 10 use the link in a rule.
- When the split is derived from cheapest theories that are already known (16 of 73 solved cases allowed one), joined and whole-input results agree on cost and on all 576 answers.

**Limits.** One roster from six small cases. The exact gap and any time comparison are unknown. The 16 agreeing cases come from four worlds and every split tried was trivial: 12 detach a constant part with no rule, and in the other 4 the selected theories never use the interface and only 2 of the 6 known cheapest theories are recovered.
