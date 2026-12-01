"""Host capture of a Docker-confirmed candidate exit and its untrusted diagnostics."""

import base64
import hashlib

EXIT_CAPTURE = "docker-confirmed-exit-v1"
EXIT_CAPTURE_FIELD = "candidate_exit_capture"
CLOSED_CHANNEL = "Candidate exited before returning a value"
MEMORY_KILL = "Docker reported a candidate container memory kill"
EXIT_DETAILS = (CLOSED_CHANNEL, MEMORY_KILL)
STDERR_TAIL_BYTES = 8192


def capture_exit(*, stage, client_exit, container_exit, oom_killed, stderr, complete, limited):
    tail = stderr[-STDERR_TAIL_BYTES:]
    return {
        "stage": stage,
        "docker_exit_code": client_exit,
        "container_exit_code": container_exit,
        "oom_killed": oom_killed,
        "stderr": {
            "tail_base64": base64.b64encode(tail).decode("ascii"),
            "tail_sha256": hashlib.sha256(tail).hexdigest(),
            "buffered_bytes": len(stderr),
            "read_complete": complete,
            "output_limit_reached": limited,
        },
    }


def verify_exit(record, detail, *, output_limit):
    if type(record) is not dict or set(record) != {
        "stage",
        "docker_exit_code",
        "container_exit_code",
        "oom_killed",
        "stderr",
    }:
        raise ValueError("Invalid candidate exit diagnostic")
    code, killed = record["docker_exit_code"], record["oom_killed"]
    if (
        record["stage"] not in ("startup", "call")
        or type(code) is not int
        or code < 0
        or type(record["container_exit_code"]) is not int
        or record["container_exit_code"] != code
        or type(killed) is not bool
        or (detail != MEMORY_KILL if killed else detail != CLOSED_CHANNEL or not 0 < code < 125)
    ):
        raise ValueError("Candidate exit diagnostic differs from the recorded exit")
    stderr = record["stderr"]
    if type(stderr) is not dict or set(stderr) != {
        "tail_base64",
        "tail_sha256",
        "buffered_bytes",
        "read_complete",
        "output_limit_reached",
    }:
        raise ValueError("Invalid candidate exit diagnostic stream")
    n, encoded = stderr["buffered_bytes"], stderr["tail_base64"]
    if (
        type(output_limit) is not int
        or type(n) is not int
        or not 0 <= n <= output_limit
        or type(stderr["read_complete"]) is not bool
        or type(stderr["output_limit_reached"]) is not bool
        or (stderr["output_limit_reached"] and n != output_limit)
        or type(encoded) is not str
        or len(encoded) != 4 * ((min(n, STDERR_TAIL_BYTES) + 2) // 3)
    ):
        raise ValueError("Invalid candidate exit diagnostic stream bounds")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise ValueError("Invalid candidate exit diagnostic stream encoding") from exc
    if (
        len(raw) != min(n, STDERR_TAIL_BYTES)
        or base64.b64encode(raw).decode("ascii") != encoded
        or hashlib.sha256(raw).hexdigest() != stderr["tail_sha256"]
    ):
        raise ValueError("Candidate exit diagnostic stream differs from its captured bytes")
