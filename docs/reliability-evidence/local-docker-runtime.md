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
