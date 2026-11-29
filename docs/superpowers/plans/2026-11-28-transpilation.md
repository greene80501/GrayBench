# Transpilation, scheduling, and routing conditions

- Bind exact Normal and Hard records for Tasks 16, 18, 19, 21, 22 and 25.
- Check the physical circuit against the pinned backend Target. Compare
  the entire unitary up to global phase after applying both layout
  permutations. Use Clifford tableaus for wide fixed inputs and bounded
  operators for non-Clifford Cairo inputs.
- Verify terminal measurement metadata, logical bit destinations, and
  the declared Toronto barrier and depth bound.
- Verify Auckland schedule starts against an independent critical path
  and backward latest-start calculation. Add a parallel workload that
  distinguishes ALAP from ASAP and independently verify delay padding.
- Verify Lookahead routing on several topologies. Track the permutation
  induced by SWAPs and check the logical operator.
- Exercise original and revised graders on known wrong answers. Accept
  correct alternate implementations in both suites and preserve the
  earlier provider request paths and bodies.
