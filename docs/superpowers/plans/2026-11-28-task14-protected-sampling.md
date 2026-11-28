# Task 14 protected sampling implementation plan

The upstream prompt requires a phi-plus Bell circuit, level-1 transpilation,
the Qiskit Sampler with a local Aer backend, and 100 per-shot strings. The
upstream assertion accepts a two-item list and gives no evidence of the
transpilation or sampling. The pinned task and original rules remain available
on the native track.

The separate development condition `qhe14-bell-sampling-request-graph-v1`
asks the candidate for a request containing an unmeasured two-qubit circuit,
optimization level 1, and 100 shots. Declare the circuit domain, measurement
mapping, tolerance, graph bounds and trusted sampler seeds before generation.
The protected judge validates the delivered circuit as a numeric unitary
preparation, compares its density to the independently specified Bell density,
adds measurement, transpiles it, and runs the real local Aer Sampler. The
model still has to design the Bell preparation and specify the requested
parameters. The judge owns the actual execution. This changes the public
interface and measures a different condition from performing the entire
procedure inside model code.

- [x] Test the independent state and request checks. Accept role-swapped Bell
  preparation and global phase. Reject relative-phase changes, product states,
  premeasured circuits, incorrect configuration and fabricated result lists.
- [x] Bind the recipe to the exact normal and hard source identities, pin the
  check to the planned judge and image, and test recipe selection and prompt
  binding before generation. Use the existing graph judge and its unsupported
  outcome for values outside the transport domain.
- [x] Run authored checks using the pinned host Qiskit/Aer/Runtime versions.
  Check exact per-shot count, binary labels, and deterministic replay. The
  judge treats malformed runtime output as an infrastructure error; it accepts
  all-identical ideal samples. Preserve all planned outcomes.
- [x] Run focused and offline regression tests, obtain read-only review, and
  document the evidence for the draft PR. A host replay does not
  qualify the isolated graph worker. The existing trusted verdict capture
  records completion, and this development step does not persist raw samples
  from every live graph judgment. Runtime qualification, recorded sampler
  provenance, and independent admission remain release work.
