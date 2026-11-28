# Offline mixed Qiskit HumanEval populations

Implement the frozen-population requirements from the
[dual-track design](../specs/2026-09-27-dual-track-qhe-design.md).
Extend the explicit mixed development workflow so an operator can audit the
whole pinned suite and explicitly require its exact 143 offline tasks.

The population field belongs to the protocol so ledgers, summaries and
comparisons replay the predeclared scope. Derive the roster and eight external
exclusions from the shared versioned policy. Require all offline keys, in pinned
order, with one explicit condition each and no implicit fallback. Leave legacy
protocol serialization intact by omitting the absent field.

The audit uses the same mixed judge configuration as planning and accounts for
all 151 pinned records of one suite. It reports compatible selections,
incompatible selections, pending choices and the external exclusions. No
candidate code, API call or Docker launch is needed to inspect the plan. A
complete planning roster leaves oracle admission and publication separate.

- [x] Demonstrate the missing full population contract and offline audit in tests.
- [x] Add the shared scope and bind it across protocol, planning, summary and comparison.
- [x] Add the deterministic whole-roster audit and exercise both suites through the CLI.
- [x] Verify partial and complete cases, replay evidence and adjacent regressions.
