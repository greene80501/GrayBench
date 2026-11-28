"""Replay an external adapter's declared model metadata without loading the plugin."""

import hashlib
import re

import httpx

from graybench.contracts import ModelSpec, Observation, Protocol, valid_metadata_revision
from graybench.identity import canonical, identity
from graybench.request_evidence import CAPTURE_VERSION
from graybench.request_headers import freeze_public_headers
from graybench.transport import parse_provider_json


def _value_at(value, path):
    for key in path:
        if type(value) is not dict or key not in value:
            return None
        value = value[key]
    return value


def declared_identity(spec: ModelSpec, observations: list[Observation]) -> dict:
    rule = spec.metadata_identity
    if rule is None:
        raise ValueError("No declared metadata identity rule")
    if (
        len(observations) != 1
        or observations[0].name != rule.path
        or observations[0].status != "observed"
    ):
        return {"status": "unavailable", "reason": "required external model metadata unavailable"}
    value = observations[0].value
    model = _value_at(value, rule.model_path)
    if type(model) is not str or model != spec.model:
        return {"status": "unavailable", "reason": "metadata does not identify the exact model"}
    revision = _value_at(value, rule.revision_path)
    if not valid_metadata_revision(revision):
        return {"status": "unavailable", "reason": "metadata does not report a usable revision"}
    if rule.expected_revision is not None and revision != rule.expected_revision:
        return {"status": "unavailable", "reason": "metadata does not match the frozen revision"}
    stable_fields = [
        {"path": list(path), "value": _value_at(value, path)} for path in rule.stable_paths
    ]
    if any(field["value"] is None for field in stable_fields):
        return {"status": "unavailable", "reason": "a declared stable metadata field is missing"}
    stable = {
        "adapter": spec.adapter,
        "base_url": spec.base_url,
        "model": model,
        "revision": revision,
        "rule_digest": rule.digest,
        "stable_fields": stable_fields,
    }
    return {
        "status": "observed",
        "digest": identity(stable),
        "identity": stable,
        "verification": "provider-reported external metadata; weights and settings unverified",
    }


def _verify_headers(spec, rule, content_length, evidence):
    public = freeze_public_headers(rule.public_headers)
    captured = evidence.get("request_httpx_headers")
    wanted = {**public, "host": httpx.URL(spec.base_url).netloc.decode("ascii")}
    if rule.method == "POST":
        wanted["content-length"] = str(content_length)
    if type(captured) is dict and captured.get("connection") == "keep-alive":
        wanted["connection"] = "keep-alive"
    if (
        captured != wanted
        or evidence.get("request_public_headers") != public
        or evidence.get("request_public_headers_sha256") != identity(public)
        or evidence.get("request_httpx_headers_sha256") != identity(wanted)
        or evidence.get("request_accept_encoding") != "identity"
        or evidence.get("auth_header_names") != list(rule.credential_header_names)
    ):
        raise ValueError("External metadata client-built header evidence disagrees")


def _is_digest(value):
    return type(value) is str and bool(re.fullmatch(r"[0-9a-f]{64}", value))


def _response_capture(evidence, *, complete):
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
        raise ValueError("Invalid external metadata decoded entity evidence")
    if raw is not None:
        data = raw.encode("utf-8")
        if (decoded_hash, decoded_bytes) != (hashlib.sha256(data).hexdigest(), len(data)):
            raise ValueError("External metadata decoded entity evidence disagrees")
    mode = evidence.get("response_capture_version")
    if mode == "preconsumed_decoded_v1":
        if "wire_sha256" in evidence or evidence.get("wire_bytes", 0) is not None:
            raise ValueError("External metadata was decoded before wire capture")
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
            raise ValueError("Invalid external metadata encoded entity evidence")
        encoding = headers.get("content-encoding", "").strip().lower()
        if (
            complete
            and encoding in {"", "identity"}
            and (wire_hash, wire_bytes) != (decoded_hash, decoded_bytes)
        ):
            raise ValueError("External metadata uncompressed wire evidence disagrees")
        if complete and encoding not in {"", "identity", "gzip", "deflate"}:
            raise ValueError("Unknown external metadata response encoding")
        if complete and encoding in {"gzip", "deflate"} and wire_bytes == 0:
            raise ValueError("Invalid empty encoded metadata response")
    else:
        raise ValueError("Unknown external metadata response capture")
    return raw


def _verify_response(spec, observed):
    evidence = observed.evidence
    status = evidence.get("http_status")
    if "http_status" not in evidence or (status is not None and type(status) is not int):
        raise ValueError("Invalid external metadata HTTP status")
    transport_error = "error" in evidence
    error_type = evidence.get("error_type")
    redacted = error_type == "CredentialEcho"
    raw = _response_capture(
        evidence, complete=evidence.get("response_body") is not None or redacted
    )
    if (
        transport_error and (type(evidence["error"]) is not str or type(error_type) is not str)
    ) or (not transport_error and (status is None or raw is None or "error_type" in evidence)):
        raise ValueError("Invalid external metadata transport error evidence")
    if redacted and (not spec.credential_env or raw is not None or evidence["response_bytes"] == 0):
        raise ValueError("Invalid external metadata credential redaction")
    if (
        transport_error
        and not redacted
        and any(
            key not in evidence or canonical(evidence[key]) != canonical(evidence.get(total))
            for key, total in (
                ("partial_response_bytes", "response_bytes"),
                ("partial_wire_bytes", "wire_bytes"),
            )
        )
    ):
        raise ValueError("External metadata transport error has inconsistent partial-byte evidence")
    if status != 200 or transport_error:
        if observed.status != "error" or observed.value is not None or not observed.detail:
            raise ValueError("Invalid unavailable external metadata observation")
        return
    try:
        parsed = canonical(parse_provider_json(raw))
    except (ValueError, TypeError, RecursionError) as exc:
        if observed.status != "error" or observed.value is not None or not observed.detail:
            raise ValueError("External metadata response is not valid JSON") from exc
    else:
        if observed.status != "observed" or observed.detail is not None:
            raise ValueError("External metadata response was usable despite its error label")
        if parsed != canonical(observed.value):
            raise ValueError("External metadata bytes differ from the recorded observation")


def verify_metadata_record(protocol: Protocol, record: dict) -> None:
    """Check the captured HTTP operation and replay the exact frozen identity projection."""
    spec = protocol.model
    rule = spec.metadata_identity
    if rule is None:
        return
    if (
        type(record) is not dict
        or set(record) != {"model_spec_digest", "observations", "identity"}
        or record["model_spec_digest"] != spec.digest
        or type(record["observations"]) is not list
        or len(record["observations"]) != 1
    ):
        raise ValueError("External metadata record does not bind the frozen model")
    observed = Observation.model_validate_json(canonical(record["observations"][0]))
    evidence = observed.evidence
    body = b"" if rule.body is None else canonical(rule.body)
    expected = {
        "request_capture_version": CAPTURE_VERSION,
        "method": rule.method,
        "path": rule.path,
        "base_url": spec.base_url,
        "request_body": rule.body,
        "request_content_bytes": len(body),
        "request_content_sha256": hashlib.sha256(body).hexdigest(),
        "credential_scope_id": spec.credential_scope_id,
        "adapter_code_digest": identity(protocol.adapter_code_manifest),
    }
    if observed.name != rule.path or any(
        key not in evidence or canonical(evidence[key]) != canonical(value)
        for key, value in expected.items()
    ):
        raise ValueError("External metadata evidence differs from the frozen metadata request")
    _verify_headers(spec, rule, len(body), evidence)
    _verify_response(spec, observed)
    if canonical(record["identity"]) != canonical(declared_identity(spec, [observed])):
        raise ValueError("External metadata identity differs from the captured response")
