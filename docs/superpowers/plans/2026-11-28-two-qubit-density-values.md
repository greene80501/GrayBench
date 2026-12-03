# Protected two-qubit density datasets

Implement separate normal and hard value conditions for Tasks 137, 138 and
144, bound to the pinned upstream parents. Tasks 137 and 138 accept 1–32
matrices and disclose that domain. Task 144 requires the stated ten matrices.
Each matrix is a 4-by-4 array of finite complex pairs in computational order.
Validate real trace and Hermiticity at 1e-12 with exact rationals. Normalize
after validation. Check the eigenvalue floor of -1e-12 with an exact
positive semidefinite test on the shifted matrix.

Use pinned NumPy 2.2.4 on the host for the four-dimensional spectral
calculation. Clip tolerated negative eigenvalues and renormalize after the
validity checks. Use two-qubit spin-flip singular values for concurrence,
binary entropy for entanglement of formation, and partial-trace entropies
for mutual information. Declare six-decimal, ties-to-even metric resolution
before generation. Compare inclusive EoF on [0, 1], strict mutual information
on [0, 2), and numerical zero concurrence. A fixed numerical guard that
straddles the rounded decision becomes unscored when the other checks leave
the verdict open. A definitive failure takes precedence. Retain original
arrays, raw measured metrics and decision ranges.

- [x] Reproduce failing cases for trace/Hermitian/PSD validation, one- and
  three-record valid returns, strict versus inclusive comparisons, and
  a case crossing the numerical guard.
- [x] Freeze calls, judge code and numerical policy across both suites.
  Use existing protected campaign and oracle review entry points. Reject
  incompatible judge dependencies before running a model.
- [x] Run authored positives and meaningful wrong cases, cross-check
  numeric values with pinned Qiskit across physical states and ranks,
  and verify stored evidence through local campaign and archive replay.
  Retain separate scope for isolated qualification and task admission.
