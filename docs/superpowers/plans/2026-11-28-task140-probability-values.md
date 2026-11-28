# Task 140 protected probability vectors

Provide a value-based successor to the two pinned entropy-data tasks. Preserve
their native conditions. The public function returns exactly ten decoded
arrays of sixteen finite nonnegative probabilities and takes a threshold in
`[0, 4)` bits. Use absolute mass tolerance `1e-12`. First check the mass,
then compute base-2 Shannon entropy on the normalized values with
`math.fsum` and require a strict comparison with the threshold. Allow zeros,
repeated vectors, and valid uniform or nonuniform constructions. Lists and
tuples have the same protected value representation.

- [x] Write failing tests for the source identities, exact shapes, frozen calls,
  mass and entropy boundaries, and the existing protected worker/host path.
- [x] Implement the versioned task under the protected value registry. Freeze
  its public prompt and ordered private case calls for both suites. Bind the
  task and math module to the judge manifest. Preserve returned values and
  per-vector evidence for each valid response.
- [x] Expose authored control cases through the protected oracle review
  command. Include valid uniform and nonuniform alternatives, the known
  non-unit mass counterexample, threshold equality, and malformed output.
- [x] Verify protected campaign reconstruction and request rendering, run
  local worker controls and regressions, and record the scope in the draft
  PR. Isolated runtime and independent admission are separate release gates.
