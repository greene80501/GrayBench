"""Standalone candidate-side value worker; it has no private oracle or verdict.

The output channel is candidate-controllable. It represents a submitted answer
value only, never native-object provenance or trusted completion evidence.
"""

import contextlib
import json
import sys

READY_MARKER = "graybench-protected-value-worker-ready-v1"


def announce_ready():
    sys.stderr.write(READY_MARKER + "\n")
    sys.stderr.flush()


def main():
    ready_before_payload = sys.argv[1:] == ["--ready-before-payload"]
    if ready_before_payload:
        announce_ready()
    payload = json.load(sys.stdin)
    if (
        set(payload) != {"protocol", "entry_point", "code", "calls"}
        or payload.get("protocol") != "protected-value-v1"
    ):
        raise ValueError("Invalid protected value payload")
    channel = sys.stdout
    # Host uses this pre-candidate marker to distinguish worker execution from
    # Docker launch errors when the process exits without a JSON answer.
    if not ready_before_payload:
        announce_ready()
    safe_dumps = json.dumps
    namespace = {"__name__": "candidate"}
    try:
        with contextlib.redirect_stdout(sys.stderr):
            exec(compile(payload["code"], "candidate.py", "exec"), namespace)
        values = []
        for call in payload["calls"]:
            with contextlib.redirect_stdout(sys.stderr):
                value = namespace[payload["entry_point"]](*call["args"], **call["kwargs"])
                values.append(safe_dumps(value, allow_nan=False, separators=(",", ":")))
        response = '{"protocol":"protected-value-v1","completed":true,"values":['
        response += ",".join(values) + "]}"
    except BaseException as exc:
        response = safe_dumps(
            {"protocol": "protected-value-v1", "completed": True, "error": type(exc).__name__},
            separators=(",", ":"),
        )
    channel.write(response)
    channel.flush()


if __name__ == "__main__":
    main()
