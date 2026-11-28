# Pinned Bell reference execution plan

This follows the published returned-data and exact-arithmetic diagnostic. It
tests a distinct question: what do the original references actually do under
the already installed Python 3.12 / Qiskit 2.4.2 / Aer 0.17.0 / Runtime 0.45.0
Windows environment? No Docker isolation or model qualification is claimed.

Before any reference executes, write an exclusive machine plan binding the
eight full source identities, native payloads, unchanged native worker, probe
script, engine source manifest, raw root lock, Python executable, installed
distribution inventory and installed Qiskit/Aer/Runtime file hashes. Validate
the eight identities against the previous diagnostic. Never rewrite a dataset,
candidate, check, shot count, seed, sampler option or statistical threshold.

Reserve three fresh-process repetitions for every normal/hard Task 1, 14, 15
and 31, in two separate arms (48 planned processes). The first invokes the
unchanged native worker directly. The second invokes that same worker with a
Python profiling callback that records entry-point calls and JSON snapshots of
returned values. The callback adds overhead; its observations are explicitly
instrumented and cannot replace the uninstrumented reproduction. Neither arm
changes the candidate or complete original test. Hard tests invoke their own
check; normal checks retain the worker's existing invocation rule.

Each process has a predeclared 120-second timeout. Save every payload, stdout,
stderr, process status and available worker result in an exclusive experiment
directory. No retries, best-of selection or outcome-dependent narrowing. A
timeout or missing result remains an execution failure, never a model failure.
An interrupted experiment remains incomplete and cannot be reused or overwritten.
Verification checks source/runtime bindings and the full roster without running
the references again. Stochastic result bytes are never reconstructed by reruns.

The first complete v1 capture retained all process results but omitted runtime
cache directories from its manifest. Its verifier rejected the unlisted
directories. Preserve that capture and its original script. The v2 capture
records directory entries and hashes regular files throughout each process
directory, including nested byproducts. The full 48-slot roster is reserved
again under v2 because the evidence schema changed. The payloads, reference
programs, check text, worker, runtime and repetitions carry forward as before.

Test the profiling observer first with real worker execution: a single call,
unchanged pass/fail/error decisions, a returned value later mutated by the
check, and restoration of the profiler after an exception. Run focused and full
engine regressions and request a fresh read-only review before publication.
Publish the actual outcomes and limits, including warnings and any mismatch;
keep both the historical arithmetic bundle and this host experiment separate.
Task admission, process attestation, Docker qualification and model scoring
remain pending regardless of a reference pass.
