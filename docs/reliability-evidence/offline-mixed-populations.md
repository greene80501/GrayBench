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

Use a separate map and `--offline-suite hard` for hard. The offline
option requires all 143 pinned source records of its selected suite in
dataset order, with a condition assigned to each. Planning rejects
missing keys, cross-suite keys and external-service substitutions.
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
