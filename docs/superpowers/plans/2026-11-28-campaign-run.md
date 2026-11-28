# Run a frozen campaign from its ledger

Add one `campaign-run` command for the existing upstream, native and
protected value setups. Restore the setup and host identity from the
ledger and use the existing single-step state machines. Preserve the
track, model, schedule, retry policy, exact requests and judgment rules.

The driver accepts an optional per-invocation step limit. Its default
is the number of planned attempts and judgments plus one terminal check.
It stops on any non-returned delivery, unresolved or deferred work,
unsupported or failed infrastructure judgment, or the step limit. A
scored candidate failure or candidate timeout allows the next scheduled
sample. Check the local Docker context and exact image before each step,
including the parser image when the setup specifies one. A completed run
can return its verified summary without an image or transport.

- [x] Test the stop and step-limit cases, image gate and resume behavior.
- [x] Implement the driver through the same campaign classes and ledger
  checks used by the existing step commands.
- [x] Verify each setup route, inspect a complete mock campaign, and
  compare restored request, return and judgment evidence across resume.

## Verification

The targeted offline run passed 143 tests with nine skipped. The protected
fixture stops after its first returned answer, resumes the same run ID,
and records two bound requests and two bound judgments. The retry fixture
sends one simulated HTTP request, receives a rejection, and confirms a
second invocation leaves the ledger and request count unchanged during
the frozen backoff. The native control on this host verified the selected
local Docker context, found the pinned image unavailable and stopped with
zero steps, zero returned samples and an unchanged ledger.
