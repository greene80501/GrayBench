# Fresh containers for protected value cases

Select `fresh_container_per_case_v3` when freezing a protected value
campaign or authored control run. The host validates the entire case set
first. It sends the same extracted candidate code with exactly one
call to each new container. Each call starts with fresh program state and
its own temporary filesystem. Expected values and the rest of the case
roster stay on the host. Image inputs are local and digest-pinned.
[Docker container run reference](https://docs.docker.com/reference/cli/docker/container/run/)

This is a separate frozen condition from `shared_worker_v1`. The judge
digest records the execution policy, image, extraction contract, ordered
call digests and limits. The same public task and model request can be
used in both conditions. Comparison tooling requires matching judge
identities, so the conditions get separate scores.

The v2 and v3 clocks measure wall time from the host's observation of the
worker-ready marker to the Docker CLI exit. The host releases the answer
and its call only after observing the marker. An exit before input delivery
is an infrastructure outcome. Each case gets up to the configured timeout,
limited by the remaining total. The total is the
larger of the configured timeout and one second per frozen case. This
allows large rosters to repeat routine library initialization without
requiring any particular implementation. The host separately allows
up to 15 seconds for each startup and 10 seconds for cleanup. A startup
timeout or incomplete capture is an infrastructure outcome. Timing
receipts record the elapsed worker window, and the verifier checks each
charge against the remaining budget. The captured-output limit still
applies across the whole answer.

V3 can replace one worker that fails to start before the host begins writing
the candidate payload. The Docker client must exit before the daemon
acknowledges removal or confirms the exact name is absent. If the host killed
the client, it requires a removal acknowledgment. The receipt retains both
launches and their distinct worker names. The first launch does not consume
candidate time or output budget, and the replacement uses the same prepared
bytes and remaining limits. A failure after payload handoff keeps its original
outcome.

The historical `fresh_container_per_case_v1` condition uses one wall
deadline that includes startup and staging across all cases. Conditions
and resulting scores have distinct frozen judge identities. The campaign
checks the exact local image before provider dispatch and before claiming
a pending judgment. An unavailable image leaves the ledger unchanged.
[Docker image inspect reference](https://docs.docker.com/reference/cli/docker/image/inspect/)

Each receipt binds the actual call in order, prepared payload digest
and captured execution status. Successful receipts include the exact
worker stdout, the value and its canonical digest. Trusted case
results identify the same submitted values. Ledger and control-log
verification rebuild the single-call payload from the saved completion and
frozen contract and parse the retained response using the live value
schema. A failure retains the verified prefix and the recorded stop
reason. Replay uses the matching extraction implementation. These
receipts record candidate-submitted values and host observations.

From `engine/`, freeze a development plan or run the authored controls
using the mode explicitly:

```sh
uv run --locked --extra dataset graybench protected-plan MODEL.json CACHE SETUP.json --name "Fresh case pilot" --label "Entropy values" --suite normal --task normal/qiskitHumanEval/140 --image sha256:IMAGE_DIGEST --case-execution fresh_container_per_case_v3 --judge-timeout 180
uv run --locked --extra dataset graybench protected-oracle-review CACHE REVIEW.jsonl --suite both --task 140 --image sha256:IMAGE_DIGEST --case-execution fresh_container_per_case_v3 --timeout 180
```

The [authored control log](artifacts/fresh-protected-cases-2026-11-28/controls.jsonl)
uses v2 and 92 separately launched local worker processes, each with a single
call payload and a distinct requested container name. All 22 control
outcomes matched across normal and hard. Two simulated provider campaigns
created with the production planning commands saved and replayed four
judgments and 24 case receipts. An unavailable-image fixture sent zero
provider requests and made zero judgment claims.

The actual Docker image check on the verification host also stopped the
campaign before a provider request and left the ledger unchanged. The
targeted regression passed 166 tests with 18 skips.

The [verification record](artifacts/fresh-protected-cases-2026-11-28/verification.json)
binds the source, capture and test scopes. The recorded processes executed
trusted authored completions. Actual Docker separation, throughput on
large case sets and independent task admission remain open.
