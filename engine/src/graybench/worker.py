"""Untrusted candidate-side worker. Nothing emitted here is a verdict.

This file is copied into the disposable container with candidate.py. It receives no tests,
reference answers, ledger, provider credentials, or Docker socket. The host accepts only
bounded typed values and decides correctness independently. Numeric circuits are supported;
the remaining Qiskit interfaces still require explicit codecs.
"""

import contextlib
import json
import sys
from pathlib import Path

from value_wire import decode, encode


def _read_request(line):
    # An interrupted host connection may leave a partial line before EOF.
    # Use a reserved exit status so it cannot be mistaken for a candidate error.
    if not line.endswith("\n"):
        raise SystemExit(125)
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        raise SystemExit(125) from None


def main():
    channel = sys.stdout
    namespace = {"__name__": "candidate"}
    with contextlib.redirect_stdout(sys.stderr):
        prefix = Path("/input/public_prefix.py")
        if prefix.exists():
            exec(compile(prefix.read_text(encoding="utf-8"), "public_prefix.py", "exec"), namespace)
    print(json.dumps({"protocol": 3, "runtime_ready": True}), file=channel, flush=True)
    if _read_request(sys.stdin.readline()) != {"protocol": 3, "start": True}:
        raise SystemExit(125)
    with contextlib.redirect_stdout(sys.stderr):
        with open("/input/candidate.py", encoding="utf-8") as source:
            exec(compile(source.read(), "candidate.py", "exec"), namespace)
    print(json.dumps({"protocol": 3, "ready": True}), file=channel, flush=True)
    for line in sys.stdin:
        request = _read_request(line)
        phase = "decoding"
        try:
            with contextlib.redirect_stdout(sys.stderr):
                args, kwargs = decode(request["args"]), decode(request["kwargs"])
                phase = "execution"
                result = namespace[request["entry_point"]](*args, **kwargs)
                if request.get("discard_result") is True:
                    # Match an ignored Python call result, including prompt finalization.
                    result = None
            phase = "encoding"
            response = {
                "protocol": 3,
                "sequence": request["sequence"],
                "value": None if request.get("discard_result") is True else encode(result),
                "args_after": encode(args),
                "kwargs_after": encode(kwargs),
            }
        except BaseException as exc:
            response = {
                "protocol": 3,
                "sequence": request["sequence"],
                "error": type(exc).__name__,
                "phase": phase,
                "detail": str(exc)[:4096],
            }
        print(json.dumps(response, allow_nan=False), file=channel, flush=True)


if __name__ == "__main__":
    main()
