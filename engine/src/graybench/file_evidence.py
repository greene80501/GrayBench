"""Verify saved Task 82 file judgment evidence without loading candidate QPY."""

import base64
import re

from graybench.artifacts import MAX_ARTIFACT_BYTES, CapturedArtifact
from graybench.identity import identity

FILE_EVIDENCE_FIELD = "file_evidence_policy"
FILE_EVIDENCE = "bound-qpy-artifact-v1"
FILE_NAME = "bell.qpy"
ORACLE_ID = "task82-bell-file-state-v1"
HASH = re.compile(r"[0-9a-f]{64}")
ARTIFACT_PHASES = {"artifact_captured", "artifact_header", "parser", "oracle"}
PHASE_OUTCOMES = {
    "extraction": {"candidate_error"},
    "candidate": {"candidate_error", "timeout", "unsupported", "infrastructure_error"},
    "capture": {"fail", "unsupported", "infrastructure_error"},
    "artifact_captured": {"infrastructure_error"},
    "artifact_header": {"fail", "infrastructure_error"},
    "parser": {"unsupported", "infrastructure_error"},
    "oracle": {"pass", "fail", "candidate_error", "unsupported", "infrastructure_error"},
}


def _digest(value):
    return type(value) is str and HASH.fullmatch(value) is not None


def _verified_artifact(manifest, evidence, phase):
    encoded = evidence["artifact_bytes_base64"]
    if type(encoded) is not str or len(encoded) > 4 * ((MAX_ARTIFACT_BYTES + 2) // 3):
        raise ValueError("Invalid or oversized saved QPY artifact")
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise ValueError("Invalid base64 in saved QPY artifact") from exc
    actual = evidence["artifact"]
    expected = CapturedArtifact(FILE_NAME, data).manifest
    if (
        len(data) > MAX_ARTIFACT_BYTES
        or type(actual) is not dict
        or type(actual.get("size")) is not int
        or actual != expected
    ):
        raise ValueError("Saved QPY artifact differs from its captured file bytes")
    checks_header = manifest["track"] == "task82-file-semantic-v2"
    has_magic = data.startswith(b"QISKIT")
    if phase == "artifact_header" and (not checks_header or has_magic):
        raise ValueError("Unexpected QPY artifact header rejection")
    if phase in {"parser", "oracle"} and checks_header and not has_magic:
        raise ValueError("Saved QPY artifact header differs from the recorded phase")
    return expected["sha256"]


def _verified_parser(manifest, evidence, artifact_digest):
    parser = evidence.get("parser")
    if (
        type(parser) is not dict
        or parser.get("image") != manifest["parser_image"]
        or parser.get("input_sha256") != artifact_digest
    ):
        raise ValueError("QPY parser input differs from the captured artifact or parser image")
    response = parser.get("wire_response")
    if (
        type(response) is not dict
        or set(response) != {"protocol", "sequence", "value", "args_after", "kwargs_after"}
        or type(response["protocol"]) is not int
        or response["protocol"] != 3
        or type(response["sequence"]) is not int
        or response["sequence"] != 1
    ):
        raise ValueError("Invalid saved QPY parser response")
    return response["value"]


def _verify_oracle(outcome, frozen, evidence, value):
    scored = outcome in {"pass", "fail"}
    result = evidence.get("oracle_evidence")
    if type(result) is not dict:
        if scored or "oracle_evidence" in evidence:
            raise ValueError("QPY judgment lacks its trusted oracle evidence")
        return
    if scored or "manifest" in result or "input_sha256" in result:
        if result.get("manifest") != frozen or result.get("input_sha256") != identity(
            {"oracle": ORACLE_ID, "value": value}
        ):
            raise ValueError("QPY oracle input or manifest differs from the saved parser response")
    if scored:
        if result.get("passed") is not (outcome == "pass"):
            raise ValueError("QPY outcome differs from the trusted oracle result")
    elif "passed" in result:
        raise ValueError("Unexpected scored QPY oracle result for an unresolved outcome")


def verify_file_judgment(outcome, manifest, evidence):
    if type(manifest) is not dict or FILE_EVIDENCE_FIELD not in manifest:
        return
    frozen = manifest.get("oracle")
    if (
        manifest[FILE_EVIDENCE_FIELD] != FILE_EVIDENCE
        or manifest.get("track") not in ("task82-file-semantic-v1", "task82-file-semantic-v2")
        or not _digest(manifest.get("task_digest"))
        or manifest.get("source_task_digest") != manifest["task_digest"]
        or not _digest(manifest.get("public_contract_digest"))
        or manifest.get("artifact") != {"name": FILE_NAME, "max_bytes": MAX_ARTIFACT_BYTES}
        or not isinstance(manifest.get("parser_image"), str)
        or type(frozen) is not dict
        or frozen.get("oracle") != ORACLE_ID
    ):
        raise ValueError("Invalid bound QPY file judgment manifest")
    phase = evidence.get("phase")
    if type(phase) is not str or outcome not in PHASE_OUTCOMES.get(phase, ()):
        raise ValueError("Invalid QPY judgment phase or outcome")
    artifact_fields = {"artifact", "artifact_bytes_base64"}
    has_artifact = phase in ARTIFACT_PHASES
    if artifact_fields.intersection(evidence) != (artifact_fields if has_artifact else set()):
        raise ValueError("Missing or unexpected QPY artifact evidence")
    artifact_digest = _verified_artifact(manifest, evidence, phase) if has_artifact else None
    if phase != "oracle":
        if "parser" in evidence or "oracle_evidence" in evidence:
            raise ValueError("Unexpected QPY parser or oracle evidence")
        return
    value = _verified_parser(manifest, evidence, artifact_digest)
    _verify_oracle(outcome, frozen, evidence, value)
