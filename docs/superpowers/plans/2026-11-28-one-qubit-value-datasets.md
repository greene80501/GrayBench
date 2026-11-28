# Protected one-qubit state datasets

Develop separate value conditions for both pinned versions of Tasks 136, 142
and 143. Each returns ten records. Density matrices and statevector pairs
share the same array geometry with explicit real/imaginary components.
Use the existing value worker, campaign, judgment and reporting paths.

The density judge checks Hermiticity by component and trace with absolute
tolerance 1e-12, then symmetrizes and divides by the real trace. Its minimum
eigenvalue must be at least -1e-12. Clip tolerated negative eigenvalues to
zero and renormalize for metric evaluation. The statevector judge checks
both squared norms with the same tolerance.

Task 136 uses von Neumann entropy in bits and requires it to be strictly
below epsilon. Declare the interval [1e-12, 1] and use several frozen
tolerances. Task 142 requires purity strictly above 1/2. Task 143 requires
squared normalized overlap strictly above 9/10. Use exact rational operations
for state validation, purity and fidelity, and adaptive Decimal bounds for
the one-qubit entropy. Unresolved comparisons remain unscored. Snapshot each
call before the next call can mutate its result. Repeated values and alternate constructions are
allowed. Report the submitted arrays and measured values with each judgment.

- [x] Test dimension errors, valid alternatives, the known tolerance-blind
  witness, invalid density matrices and norm errors. Test equality and nearby
  valid cases independently of printed floating-point metrics.
- [x] Bind all six revised tasks to their exact upstream parents, freeze their
  case calls and wire them into protected planning and control review.
- [x] Run both suites' authored controls, compare metrics with pinned Qiskit
  on well-conditioned physical states, and verify retained evidence and
  regression boundaries. Keep the pinned upstream benchmark and development
  conditions identifiable by their own source and judge digests.
