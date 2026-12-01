# Spatial unity: Def. 12 and Evans's program

- Def. 12 of "Making sense of sensory input": in every state, for each pair (x, y) of distinct objects there is a chain of binary atoms r1(x, z1), r2(z1, z2), ..., rn+1(zn, y), in which the second argument of each atom is the first argument of the next.
- Evans's program (`asp/constraints.lp`, predicate `related`): two terms are related when a binary atom holds between them in either order, the relation is closed under transitivity through any term, object or constant, and every two objects of type `t_object` must be related at every time step.
- The judge requires the second condition and reports the first, per task, in the field `spatial_unity_as_written`.
