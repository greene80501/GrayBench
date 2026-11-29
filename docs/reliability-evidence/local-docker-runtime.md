# Local Docker runtime policy

GrayBench resolves a local Unix socket or Windows named pipe before
launching a worker. It uses the resolved endpoint for launch and
cleanup. The candidate's Docker SDK control connection uses that same
endpoint. An upstream checker and its candidate, a complete fresh-case
evaluation, and the Task 82 candidate, parser and oracle each share
one binding. A campaign preflight checks all required image IDs through
one binding, including a separate parser image when configured.

Each worker command uses `--pull=never`. A missing cached image stops
the launch as an infrastructure problem. The Docker CLI receives an
empty client configuration in a temporary directory outside the worker
mounts. This keeps the user's Docker proxy settings out of container
environments. Detection of the selected context still uses the normal
client settings. The host-only SDK can read its usual configuration
when opening a control connection. It controls existing workers and
workspaces and does not construct container environments.
[Docker pull policy](https://docs.docker.com/reference/cli/docker/container/run/#pull-an-image-before-running---pull) ·
[Docker proxy configuration](https://docs.docker.com/engine/cli/proxy/)

Judge manifests record the launch policy and hash its implementation.
Fresh-case runtime preparation shares the evaluation deadline. It
records an infrastructure outcome with an empty receipt prefix when
preparation fails before a worker starts.

## Dispatch and evaluation preflight

`campaign-run`, `campaign-step`, `native-step`, and `protected-step`
verify the frozen local image IDs before creating a provider transport.
If image inspection fails, the driver probes the same endpoint for the
Engine version. A failed server probe reports
`docker_engine_unavailable`. A reachable engine with an unverified
image reports `frozen_judge_image_unavailable` with the affected IDs.
An unavailable local binding reports `local_docker_context_required`.
[Docker version](https://docs.docker.com/reference/cli/docker/version/) ·
[Image inspection](https://docs.docker.com/reference/cli/docker/image/inspect/)

Each operation holds one Docker binding from preflight through judge
execution. This also applies to `sentinel-check` and `saved-answer-run`.
An invocation keeps its selected local endpoint if the Docker context
changes while it runs. One-step commands retain the judgment-first
scheduler, so an unresolved delivery for one sample can coexist with
judgment of a returned answer for another sample.

The live Windows preflight rehearsal used refreshed plans for both
Native and Protected, Normal and Hard. For each suite and track,
single-step dispatch and the campaign driver stopped with
`docker_engine_unavailable` before attempting provider work. All
four dispatch ledgers retained their original chain heads. The guarded
plans also stopped before the first reference receipt. Every frozen
request path and body matched the previous plans.

The focused regression passed 145 tests with seven Docker-dependent
skips. Two additional cases used saved attempts to verify that a
manual step still judges a returned answer when another delivery is
unresolved or has exhausted its retries.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `3ca53ea8725a03796d3afddc464db0134412d2c7bfb242869a55518092a9430b` |
| Native Normal and Hard rehearsal | `aec0397941e5d4925d4d761d859ea0395d977863061ba9993840e92c7842ba78` |
| Protected Normal and Hard rehearsal | `08a09bb7094ce7b68c204773514c8d5498d012571e67631a975446d9971d47a5` |
| Focused regression JUnit | `0d200ed8cde774eef2d07ac272a098fb4c0690a5bafa74caafc5334479345c5e` |

## Verification

The installed Windows Docker CLI selected the same validated named
pipe after the surrounding context and proxy variables changed inside
a fixture process. The probe read context metadata and command help.
The normal and hard mixed fixtures exercised graph and value workers
in local processes. They checked the command options and temporary
configuration at launch and cleanup without contacting a daemon.
Separate local processes exercised four authored native controls and
two fixed-oracle controls. All six verdicts matched expectations, and
all cleanup commands used the same configuration as their launch.
The focused regression passed 166 tests with 57 skips.

Four archived runs still planned successfully under the revised
source. The archive runtime check stopped before creating judgment
evidence because the daemon was unavailable. The checks made zero
model requests. Container isolation and actual image execution still
require a working daemon.
