# Whole offline populations for mixed campaigns

Use `campaign-roster-audit` to inspect an explicit task condition map
against one pinned Qiskit HumanEval suite. The report accounts for all
151 source records. It identifies the eight predeclared external-service
exclusions, lists every offline task still awaiting a condition, and
records the source, public task and judge digests for configured tasks.
An incompatible condition stays visible with its reason.

```sh
graybench campaign-roster-audit CACHE CONDITIONS.json AUDIT.json \
  --suite normal --image sha256:IMAGE_ID
```

When all 143 offline keys have compatible conditions, the audit records
the planned dataset, judge and runtime digests. It uses the same recipe
constructors, extraction policy and image choices as `campaign-plan`.
The audit prepares configuration and reads pinned data without executing
answers or contacting a model. [Explicit task conditions](mixed-task-conditions.md)

```sh
graybench campaign-plan MODEL.json CACHE SETUP.json \
  --name normal-offline-mixed --image sha256:IMAGE_ID \
  --task-conditions CONDITIONS.json --offline-suite normal
graybench campaign-create SETUP.json CACHE RUN.sqlite
graybench summary RUN.sqlite RUN_ID
```

Use `--offline-suite hard` for hard. Both the planner and the audit accept
an exact complete map containing the 286 offline keys and select the
requested suite before freezing its conditions. The offline option
requires all 143 pinned source records of its selected suite in dataset
order. Planning rejects partial cross-suite maps, missing keys and
external-service substitutions.
The protocol binds the offline scope before dispatch. The ledger summary
distinguishes its 143 task keys from the sample denominator, which
includes repetitions. Paired analyses require identical scope declarations.
Use [per-task reference checks](campaign-sentinels.md#require-a-check-for-every-task)
to require a passing and failing control for every scheduled task before
dispatch and after judgment.

The normal and hard regression fixtures construct and replay both full
development plans with two slots per task. Their roster audit and
campaign plan independently produce identical dataset, judge and runtime
digests. The plans use explicitly mapped generic graph conditions for
most tasks and named value and circuit conditions for two tasks.
Both ledger bundles replayed, and the adjacent regression passed 262
tests with 9 skips.

The local census with one currently registered task-specific condition
per covered family found 33 configured and 110 pending offline tasks
in each suite, plus eight external exclusions. Twenty-one of the pending
families have findings in the existing oracle review inventory. Both
census reports reproduced byte for byte through the CLI. This records
configuration coverage. The current oracle reviews, Docker runtime
qualification, provider calibration and independent admission determine
whether a suite result can be published.

## Full offline plan rehearsal

The checked-in map contains all 286 offline keys. An exact shared map
gave a 143-slot Normal ledger and a separate 143-slot Hard ledger
using `--offline-suite`. Each roster audit produced the same dataset,
judge and runtime digests as its respective plan. All 286 protected
request paths and bodies matched the earlier combined planning rehearsal.

Two Native plans also froze 143 tasks per suite, with exact literal
suffix extraction for Normal and raw or single-fence extraction for
Hard. Their original source bindings and eight declared exclusions
were verified through their frozen cohorts. The four ledgers verified
independently. Each real runtime preflight stopped on the unavailable
frozen Docker image before constructing a model transport. The ledgers
recorded zero attempts, generations and judgments.

The focused regression passed 47 tests. It included malformed shared
maps, suite scope, comparison compatibility, sentinels and ledger replay.

| Evidence | SHA-256 |
| --- | --- |
| Engine source identity | `3cb8484ec8f3637969c41c3bdfa0c1374f6d2995bc7cee3177e67282643f4112` |
| Protected plan rehearsal report | `68e104f5c05c9467ea12bbcefc6fb81592d7c1c356d639c7c4ae17c641f77671` |
| Native plan rehearsal report | `ad9d3adc2ff50e1621f4bc81f3f2f493a5848f7c3b2f3828a044393792e5ae2d` |

## Guarded Native offline rehearsals

Two additional Native plans freeze the explicit
`test_exception_is_failure_v1` condition. Completed exceptions from the
pinned test count as failed answers under this condition. Each suite binds the
original cohort, all eight external exclusions, and one recorded passing
canonical answer and failing zero-return control for each scheduled task.
The conservative condition's archived literal screen has at least one
observed failure for 102 tasks per suite. The explicit condition's zero
control failed on all 143 in each suite, with 82 assertion failures and
61 other test exceptions. The two conditions have distinct identities.
[Native exception policy](native-exception-policy.md)

The rehearsal verified the historical chain and captured verdict for every
selected answer. Its current Native worker, answer assembly, extraction,
dataset and evaluator image match the recorded controls. The current
launcher and cohort identities differ, so the full checkpointed replay
requires fresh Docker execution. Both current ledgers verified with
286 scheduled controls, zero receipts, zero model requests and dispatch
still gated. The literal controls check basic rejection. The existing
Native oracle findings and independent admission remain open.
[Checkpointed reference checks](campaign-sentinels.md)

## Request comparison across tracks

The guarded Native and Protected plans pair all 143 task IDs per suite by
their original source-task digest. They use the same fixture model spec,
endpoint path, and request fields outside the public prompt. Each request
contains a single user message. Control code stays with the evaluator.
The public prompt matches exactly for 2 tasks per suite and changes with
the Protected condition for 141. Report the track, suite and condition
with every result and compare models within matched conditions.
[Paired comparison rules](dual-track-comparison.md)

The full offline regression on the separate-plan revision `489affe` had
3,587 passes and 297 skips. The Native and reference-check regression on
the checkpointed revision `d937cd9` had 88 passes and 10 skips. All ten
skips in the latter run require the pinned Docker image. Both runs used
Python 3.12 and the pinned Qiskit dependencies.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `11970aba1e25077ad7515db800632854c39b0548a86de645a7f04cf3c73293c5` |
| Guarded Native rehearsal | `65476ba0ffb62c68b4ad4bad9cd0d7ec9aa3039e25d948f8de8fc94b64619d77` |
| Paired request audit | `62820a16b58b0f50aada3288f9e01973c7dd4d209b644e57c27165b981116f94` |
| Separate-plan full regression JUnit | `eb791c10e28d79055de0b0867d2351a745fbb8cdfd563fce7fe9a5b5efdffb0b` |
| Checkpointed Native regression JUnit | `9eab362fa362136708584bed4599b19cda3b6611c686bf02473795deffc6477a` |
