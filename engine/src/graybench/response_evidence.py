"""Validate complete and partial HTTP entity capture without provider I/O."""

import hashlib
import re


def _is_digest(value):
    return type(value) is str and bool(re.fullmatch(r"[0-9a-f]{64}", value))


def verify_response_capture(evidence, *, complete, label):
    raw = evidence.get("response_body")
    decoded_hash = evidence.get("decoded_body_sha256")
    decoded_bytes = evidence.get("response_bytes")
    if (
        "response_body" not in evidence
        or (raw is not None and type(raw) is not str)
        or type(decoded_bytes) is not int
        or decoded_bytes < 0
        or ((complete or "decoded_body_sha256" in evidence) and not _is_digest(decoded_hash))
    ):
        raise ValueError(f"Invalid {label} decoded entity evidence")
    if raw is not None:
        data = raw.encode("utf-8")
        if (decoded_hash, decoded_bytes) != (hashlib.sha256(data).hexdigest(), len(data)):
            raise ValueError(f"{label} decoded entity evidence disagrees")
    mode = evidence.get("response_capture_version")
    if mode == "preconsumed_decoded_v1":
        if "wire_sha256" in evidence or evidence.get("wire_bytes", 0) is not None:
            raise ValueError(f"{label} was decoded before wire capture")
    elif mode == "encoded_entity_v2":
        wire_hash = evidence.get("wire_sha256")
        wire_bytes = evidence.get("wire_bytes")
        headers = evidence.get("response_headers")
        if (
            ((complete or "wire_sha256" in evidence) and not _is_digest(wire_hash))
            or type(wire_bytes) is not int
            or wire_bytes < 0
            or type(headers) is not dict
            or type(headers.get("content-encoding", "")) is not str
        ):
            raise ValueError(f"Invalid {label} encoded entity evidence")
        encoding = headers.get("content-encoding", "").strip().lower()
        if (
            complete
            and encoding in {"", "identity"}
            and (wire_hash, wire_bytes) != (decoded_hash, decoded_bytes)
        ):
            raise ValueError(f"{label} uncompressed wire evidence disagrees")
        if complete and encoding not in {"", "identity", "gzip", "deflate"}:
            raise ValueError(f"Unknown {label} response encoding")
        if complete and encoding in {"gzip", "deflate"} and wire_bytes == 0:
            raise ValueError("Invalid empty encoded metadata response")
    else:
        raise ValueError(f"Unknown {label} response capture")
    return raw
