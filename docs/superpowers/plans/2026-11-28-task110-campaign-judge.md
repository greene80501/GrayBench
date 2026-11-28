# Task 110 campaign judge

Continue the [protected graph design](../../reliability-evidence/task110-protected-graph-design.md)
by placing a versioned deterministic Clifford-list condition in the campaign
registry. Preserve the historical native and standalone evidence.

Use the existing matrix-judge wrapper and exact source ancestry. Freeze the
original Clifford tableau's operator and width before the candidate can
modify its input. Check the length and every returned circuit across counts
0 through 10. A strict matrix comparison after a unit-modulus phase alignment
accepts valid decompositions with canceling non-Clifford gates and equivalent
unitary instructions. Declare the graph, circuit and numeric scope publicly.

- [x] Add failing campaign and authored control tests for both pinned suites.
- [x] Implement and register the versioned Clifford-list matrix condition.
- [x] Exercise production graph workers and preserve exact control evidence.
- [x] Verify adjacent regressions and publish the new development condition.
