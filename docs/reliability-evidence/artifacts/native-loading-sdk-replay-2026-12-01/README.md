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
