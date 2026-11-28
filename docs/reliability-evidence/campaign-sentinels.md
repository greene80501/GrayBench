# Reference checks before and after a campaign

A guarded campaign freezes an ordered roster of authored controls before run
creation. Each control refers to a scheduled task and declares a known
expected verdict of `pass` or `fail`. At least one expects a pass. Both phases
exercise the same controls through the exact task judge, parser, runtime image
and resource settings frozen for candidate answers.

The plan holds completion digests. The control file stays on the evaluator
host. The control text is never included in a generation request. Completed
phase evidence includes the exact authored text and judge receipts, so a ledger
bundle that includes these records should be handled as private when the
controls are private.

## Run a guarded campaign

Use an existing native or protected development setup, or create a graph
campaign with `campaign-plan --protocol-version 3.3`. A control file is an
ordered JSON array. Every item supplies `case_id`, `task_key`, `expected`
and `completion`. For a protected hard Task 2 setup, these controls exercise
the Bell-state check with both a correct and an incorrect output.

```json
[
  {
    "case_id": "phi-plus",
    "task_key": "hard/qiskitHumanEval/2",
    "expected": "pass",
    "completion": "def bell_amplitudes():\n    r = 2 ** -0.5\n    return [[r,0],[0,0],[0,0],[r,0]]\n"
  },
  {
    "case_id": "product-state",
    "task_key": "hard/qiskitHumanEval/2",
    "expected": "fail",
    "completion": "def bell_amplitudes():\n    return [[1,0],[0,0],[0,0],[0,0]]\n"
  }
]
```

The same plan flag is available on `native-create` and `campaign-create`.

```sh
graybench sentinel-plan SETUP.json CACHE CONTROLS.json SENTINELS.json
graybench protected-create SETUP.json CACHE RUN.sqlite --sentinel-plan SENTINELS.json
graybench sentinel-check RUN.sqlite RUN_ID CACHE CONTROLS.json --phase before
graybench campaign-run RUN.sqlite RUN_ID CACHE
graybench sentinel-check RUN.sqlite RUN_ID CACHE CONTROLS.json --phase after
graybench summary RUN.sqlite RUN_ID
graybench verify-ledger RUN.sqlite
```

Both sentinel commands operate without a provider transport. If the local
daemon or a frozen image is unavailable, checking stops before making a
phase claim. The first successful check allows dispatch. The final phase is
available once the ledger contains all scheduled judgments. Until it passes,
the summary withholds the score and per-task outcome counts while retaining
returned and judged coverage. A failed or interrupted phase keeps the guard
closed. The ledger preserves model responses and original judgments for audit.

Each phase writes an immutable claim before execution. Replay binds the claim
and receipts to the run, frozen roster and recorded host contract. It checks
that the first pass preceded dispatch and that the second phase followed the
full judgment roster. Bundles carry the same evidence and can replay offline.

## Require a check for every task

Use `--require-every-task` to freeze a version 2 sentinel plan. For every
task key in the setup, supply at least one expected pass and one expected
failure. The incorrect answer should exercise an actual requirement of the
task. Completions for one task must have distinct text. A complete
143-task offline suite needs at least 286 controls per phase, regardless of
how many model answers are scheduled per task.

```sh
graybench sentinel-plan SETUP.json CACHE CONTROLS.json SENTINELS.json \
  --require-every-task
graybench campaign-create SETUP.json CACHE RUN.sqlite --sentinel-plan SENTINELS.json
```

Creation and ledger replay validate the recorded method. Both phases
reconstruct the plan with that method and the same ordered controls.
The run summary reports the method and controlled-task count. The default
version 1 smoke-check method retains its existing plan format.

## Verification

The version 2 planning fixtures froze 286 controls for each 143-task
offline suite and rejected incomplete and duplicate controls. Both
saved ledgers replayed with dispatch still awaiting the first phase.
These two fixtures check whole-suite planning and ledger integrity.

Separate normal and hard two-task fixtures ran four controls per phase
through the production value and graph workers in local subprocesses.
Both phases passed in each suite. Edits to the saved control inputs
failed before a phase claim. Between phases each fixture sent two
requests to a local test server. The four version 2 bundles replayed,
and the four saved version 1 ledgers retained their guard states and
receipt digests. The focused regression passed 63 tests. These checks
used zero live model calls and no Docker containers.

Four protected fixture campaigns covered normal and hard, with a passing
and a failing final phase in each suite. The CLI held dispatch until the
first controls passed, and each campaign made exactly one request to the
local fixture. The sentinel checks made no HTTP requests. Both failed final
phases withheld the summary score and outcome breakdown while the archived
judgment remained present. The native normal and hard setup checks froze
their pinned reference controls before dispatch.

All four bundles replayed offline. The local
`outputs/campaign-sentinel-loopback-20261128.json` receipt records the
exact engine source and both phase digests. Bundle manifest SHA-256 values
are listed below.

| Suite | Passed final phase | Failed final phase |
| --- | --- | --- |
| Normal | `254216ede75dbf3bfe95356e516b18d753e3f94c58205846923affdb99cb45cb` | `fd95bb045b2d1d5ca100e6b5144fe7861f4c311e2fe1f0a1de35770299e7d653` |
| Hard | `f23eadad99e23bd4d0eef568b9061ea8eaf0e8f784ceb5fcee8fbaa1155616e8` | `e00e1c996284f6d7cec49c4f0a4a85a548bf7bdd618852692f86cf0477d50476` |

The fixture used only authored code. It exercised production scheduling,
the ledger and the protected semantic checker with a local subprocess
runner. It made zero real model calls and used no Docker container.

## Scope

The guard screens the selected controls at two points and uses the campaign's
existing local evidence. Its pass does not establish complete oracle adequacy,
continuous hardware stability, trust against an operator who controls the
ledger, or publication eligibility. Independent runtime qualification and
task admission remain separate.
