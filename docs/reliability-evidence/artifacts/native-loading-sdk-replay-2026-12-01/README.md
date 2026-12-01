# Native Qiskit loading and SDK version replay

The [four archived Native runs](../response-audit-2026-12-01/portable-replay.json)
recorded 101 candidate-loading errors. Of these, 55 were `ImportError`
and 15 were `ModuleNotFoundError`. Twenty-four GPT-4o mini replies failed
while importing `Aer` from the `qiskit` package. The audit reconstructed
each selected program from its saved response and matched its code digest,
extraction method and pinned task to the original judgment.

The same worker ran each selected candidate with its original public prefix
and test bytes in two network-disabled containers. Both images have Python
3.12.14. The evaluator uses Qiskit 2.4.2 and Aer 0.17.0. The comparison image
uses Qiskit 0.46.3 and Aer 0.13.3 in its own environment, with its complete
package inventory and wheel hashes recorded. The import probe found
`qiskit_aer.Aer` in both images. `qiskit.Aer` was available only in the
older environment, consistent with its removal in Qiskit 1.0.
[IBM Qiskit 1.0 release notes](https://quantum.cloud.ibm.com/docs/en/api/qiskit/release-notes/1.0)

| Selected replies | Qiskit 2.4.2 import errors for `Aer` | Qiskit 0.46.3 loading errors | Qiskit 0.46.3 test failures | Qiskit 0.46.3 passes |
| --- | ---: | ---: | ---: | ---: |
| Normal | 5 | 0 | 2 | 3 |
| Hard | 19 | 6 | 8 | 5 |
| Total | 24 | 6 | 10 | 8 |

All 24 original import errors reproduced in the modern container and
cleared in the older one. The two frozen reference controls passed in
both. The observed pass changes are for this subset of replies selected
by their original error. An entire benchmark comparison requires fixing
the runtime before running every scheduled task.

The [plan](plan.json) binds the inputs and exact prepared payloads before
execution. The [verification receipt](verified.json) records 52 isolated
executions and zero provider requests. Linux and Windows reconstructed
the same payload and verdict bindings. The [runtime record](runtime.json)
binds both images and their installed distributions. The
[Dockerfile](Dockerfile) and [wheel manifest](wheels.sha256) describe the
diagnostic image. Build with the verified base image tag and the listed
wheel files in a sibling `wheels` directory.

```sh
test "$(docker image inspect --format '{{.Id}}' graybench-evaluator:qualification-direct)" = \
  sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac &&
  docker build --pull=false --network=none -t graybench-native-diagnostic:legacy-sdk-20261201 .
```

From `engine/`, replay verification using the archived ledgers, pinned
dataset cache, the LF bytes of the hosted receipt, the runtime record,
the original worker and the private output directory containing the
frozen plan and observations.

```sh
uv run --locked --extra dataset python ../docs/reliability-evidence/audit_native_loading.py \
  verify ARCHIVE CACHE HOSTED_RECEIPT RUNTIME WORKER OUTPUT \
  --plan-sha256 7ff72abac86f6f156c2646cbc2b029dd3ca8662ffd733269c7fe4aa82d2066f2
```

## Full offline SDK reference preflight

The [preflight auditor](../../audit_native_sdk_preflight.py) reuses the exact
candidate and test payloads from the [sealed modern Native controls](../current-protected-review-2026-12-01/native-current-full-preflight.json).
Each offline task has one reference answer and one answer that returns zero.
The verifier checks the sealed modern bundle, reconstructs the payload and
matches its candidate bytes and task identity to the original receipt.
It then freezes the legacy image and all 572 cases before execution.

The legacy run uses fresh, network-disabled containers and writes one receipt
per control. A worker error leaves an unresolved receipt. A difference from
either expected outcome blocks the legacy gate. The results measure whether
these pinned tasks and tests can run under that SDK condition.

| Runtime condition | Normal references passed | Hard references passed | Normal negative controls matched | Hard negative controls matched |
| --- | ---: | ---: | ---: | ---: |
| Qiskit 2.4.2, pinned modern runtime | 143/143 | 143/143 | 143/143 | 143/143 |
| Qiskit 0.46.3, initial comparison runtime | 90/143 | 90/143 | 103/143 | 143/143 |
| Qiskit 0.46.3, after restoring dependencies | 98/143 | 98/143 | 129/143 | 143/143 |

The first legacy preflight recorded 43 missing `pkg_resources` errors in
each suite. The second image restores that module through setuptools 80.9.0
and adds the drawing and OpenQASM dependencies named by the other optional
library errors. The build verified that each existing package version
matched the initial image and that the copied package files matched the
modern image. [Setuptools resource-module history](https://setuptools.pypa.io/en/stable/deprecated/pkg_resources.html)
· [Prerequisite image record](prerequisites/frozen-runtime.json)
· [Prerequisite Dockerfile](prerequisites/Dockerfile)

All 43 `pkg_resources` errors cleared per suite. Six of those references
passed, and two other references also changed to passes. Every reference
that passed initially still passed. Both suites retained the same 45
failing task IDs. Nineteen failures rejected the `mode` argument on the
older Sampler or Estimator constructor. Other failures included missing
Qiskit and Runtime APIs, and one missing `seaborn` dependency per suite.

Linux and Windows verified all 1,144 legacy control receipts against the
same 572 modern payloads. The SDK condition remains blocked for the full
offline suites. In the separate 24-reply diagnostic, all eight earlier
passes were reproduced with the added dependencies. Both investigations
made zero model requests.
[Full preflight receipts](full-preflight-verified.json)
· [Selected reply follow-up](prerequisites/selected-replies-verified.json)

Run the auditor from the archived engine at commit
`e34596b10e1049a357e7b0de759995f7737348c4`. Point `SEALED` to the modern
preflight directory containing `design.json`, both controls files and both
sealed suite bundles. Supply the LF bytes of the modern receipt and this
directory's runtime record for the intended condition. Start with a fresh
`OUTPUT` directory.

```sh
uv run --locked --extra dataset python AUDITOR plan SEALED CACHE MODERN_RECEIPT RUNTIME WORKER OUTPUT --parallel 3
uv run --locked --extra dataset python AUDITOR run SEALED CACHE MODERN_RECEIPT RUNTIME WORKER OUTPUT --parallel 3 --plan-sha256 PLAN_SHA256
uv run --locked --extra dataset python AUDITOR verify SEALED CACHE MODERN_RECEIPT RUNTIME WORKER OUTPUT --parallel 3 --plan-sha256 PLAN_SHA256
```
