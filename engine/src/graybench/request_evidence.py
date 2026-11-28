"""Bind versioned client-side HTTP request evidence to a frozen attempt."""

import hashlib

import httpx

from graybench.contracts import ModelSpec, PreparedRequest
from graybench.identity import canonical, identity

LEGACY_CAPTURE_VERSION = "canonical-body-v1"
CAPTURE_VERSION = "client-built-httpx-v2"


def client_built_headers_match(base_url, method, public, content_length, evidence) -> bool:
    """Check the redacted client-built headers for one captured GET or POST."""
    captured = evidence.get("request_httpx_headers")
    wanted = {**public, "host": httpx.URL(base_url).netloc.decode("ascii")}
    if method == "POST":
        wanted["content-length"] = str(content_length)
    if type(captured) is dict and captured.get("connection") == "keep-alive":
        wanted["connection"] = "keep-alive"
    return (
        captured == wanted
        and evidence.get("request_public_headers") == public
        and evidence.get("request_public_headers_sha256") == identity(public)
        and evidence.get("request_httpx_headers_sha256") == identity(wanted)
        and evidence.get("request_accept_encoding") == "identity"
    )


def request_evidence_binding(request: PreparedRequest, model: ModelSpec, evidence: dict) -> str:
    """Return bound/unbound; reject a malformed or contradictory versioned claim.

    Historical evidence without a capture version remains readable but cannot
    claim a request binding. This verifies client records, not provider receipt.
    """
    if type(evidence) is not dict:
        raise ValueError("Delivery request evidence must be an object")
    if "request_capture_version" not in evidence:
        return "unbound"
    version = evidence["request_capture_version"]
    if version not in {LEGACY_CAPTURE_VERSION, CAPTURE_VERSION}:
        raise ValueError("Unknown delivery request evidence version")
    content = canonical(request.body)
    expected = {
        "request_body": request.body,
        "request_content_sha256": hashlib.sha256(content).hexdigest(),
        "request_content_bytes": len(content),
        "path": request.path,
        "method": "POST",
        "base_url": model.base_url,
        "adapter_code_digest": request.adapter_code_digest,
        "credential_scope_id": model.credential_scope_id,
        "request_public_headers": request.public_headers,
        "auth_header_names": list(request.credential_header_names or ()),
    }
    if any(key not in evidence for key in expected):
        raise ValueError("Incomplete delivery request evidence")
    observed = {key: evidence[key] for key in expected}
    if canonical(observed) != canonical(expected):
        raise ValueError("Delivery request evidence differs from frozen request")
    if version == LEGACY_CAPTURE_VERSION:
        return "unbound"
    httpx_headers = evidence.get("request_httpx_headers")
    if type(httpx_headers) is not dict:
        raise ValueError("Missing client-built HTTPX request headers")
    if not client_built_headers_match(
        model.base_url, "POST", request.public_headers, len(content), evidence
    ):
        raise ValueError("Client-built HTTPX request evidence differs from frozen request")
    return "bound"
