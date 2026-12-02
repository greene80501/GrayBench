"""Exact, bounded terminal-message capture from the trusted upstream judge."""

import hashlib
import json

from graybench.candidate_exit import EXIT_CAPTURE, EXIT_CAPTURE_FIELD, EXIT_DETAILS, verify_exit
from graybench.file_evidence import FILE_EVIDENCE_FIELD, verify_file_judgment
from graybench.identity import canonical, identity
from graybench.trusted_observation import (
    BOUND_POLICIES,
    OBSERVATION_FIELD,
    POLICY_FIELD,
    validate_observation,
)

CAPTURE = "bounded-trusted-stdout-v1"
REJECTED_ARTIFACT = "rejected_trusted_judgment_artifact"
OUTCOMES = frozenset(
    {"pass", "fail", "unsupported", "timeout", "candidate_error", "infrastructure_error"}
)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate trusted judgment key")
        result[key] = value
    return result


def _finite_constant(_value):
    raise ValueError("Nonfinite trusted judgment value")


def capture_judgment(raw: bytes, *, limit: int) -> tuple[dict, dict]:
    if (
        type(raw) is not bytes
        or type(limit) is not int
        or limit <= 0
        or len(raw) > limit
        or not raw.endswith(b"\n")
        or raw.count(b"\n") != 1
    ):
        raise ValueError("Invalid or incomplete trusted judgment bytes")
    try:
        text = raw.decode("utf-8")
        message = json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_finite_constant)
        canonical(message)
    except (UnicodeError, ValueError) as exc:
        raise ValueError("Invalid trusted judgment JSON") from exc
    if (
        type(message) is not dict
        or set(message) != {"kind", "outcome", "evidence"}
        or message["kind"] != "judgment"
        or type(message["outcome"]) is not str
        or message["outcome"] not in OUTCOMES
        or type(message["evidence"]) is not dict
    ):
        raise ValueError("Invalid trusted judgment schema")
    return message, {
        "capture": CAPTURE,
        "encoding": "utf-8",
        "text": text,
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def validate_terminal_observation(policy, message, transcript):
    """Match a captured pass to its recorded, completed graph calls."""
    validate_observation(policy, message["outcome"], message["evidence"])
    if policy is None or message["outcome"] != "pass":
        return
    if type(transcript) is not list or len(transcript) != message["evidence"]["calls"]:
        raise ValueError("A trusted observation requires every recorded graph call")
    for sequence, item in enumerate(transcript, 1):
        validate_returned_graph_exchange(sequence, item)
    if policy in BOUND_POLICIES:
        captured = message["evidence"][OBSERVATION_FIELD]["exchanges"]
        observed = [{key: item[key] for key in ("call", "response")} for item in transcript]
        if observed != captured:
            raise ValueError("Recorded exchanges differ from trusted observation")


def validate_returned_graph_exchange(sequence, item):
    if type(item) is not dict:
        raise ValueError("Invalid recorded graph call for trusted observation")
    call, response = item.get("call_data"), item.get("response_data")
    if (
        type(call) is not dict
        or call.get("kind") != "call"
        or type(call.get("sequence")) is not int
        or call["sequence"] != sequence
        or type(call.get("graph")) is not dict
        or call.get("batch", False) is not False
        or type(response) is not dict
        or type(response.get("sequence")) is not int
        or response["sequence"] != sequence
        or response.get("outcome") != "returned"
        or type(response.get("response")) is not dict
        or identity(call) != item.get("call")
        or identity(response) != item.get("response")
    ):
        raise ValueError("Recorded graph call or response differs for trusted observation")
    wire = response["response"]
    if (
        set(wire) != {"protocol", "sequence", "graph", "exception"}
        or type(wire["protocol"]) is not int
        or wire["protocol"] != 4
        or type(wire["sequence"]) is not int
        or wire["sequence"] != sequence
        or type(wire["graph"]) is not dict
        or wire["exception"] is not None
    ):
        raise ValueError("Invalid successful graph reply for trusted observation")


def count_holdout_returned_calls(evidence):
    calls, transcript = evidence.get("calls"), evidence.get("transcript")
    if type(calls) is not int or type(transcript) is not list or calls != len(transcript):
        raise ValueError("Holdout verdict is missing its returned call evidence")
    for sequence, exchange in enumerate(transcript, 1):
        validate_returned_graph_exchange(sequence, exchange)
    return calls


def verify_judgment(outcome: str, evidence: dict) -> dict:
    """Check local byte/outcome consistency, not author authenticity."""
    if type(evidence) is not dict:
        raise ValueError("Missing trusted judgment evidence")
    manifest = evidence.get("manifest")
    artifact = evidence.get("trusted_judgment_artifact")
    if (
        type(manifest) is not dict
        or manifest.get("trusted_judgment_capture") != CAPTURE
        or evidence.get("termination_source") != "trusted_judgment"
        or type(artifact) is not dict
        or type(artifact.get("text")) is not str
        or type(manifest.get("output_limit")) is not int
        or len(artifact["text"]) > manifest["output_limit"]
    ):
        raise ValueError("Missing or invalid trusted judgment capture")
    try:
        message, expected = capture_judgment(
            artifact["text"].encode("utf-8"), limit=manifest["output_limit"]
        )
        matches = (
            canonical(artifact) == canonical(expected)
            and canonical(evidence.get("trusted_judgment")) == canonical(message)
            and outcome == message["outcome"]
            and (OBSERVATION_FIELD in evidence) == (OBSERVATION_FIELD in message["evidence"])
            and all(
                key in evidence and canonical(evidence[key]) == canonical(value)
                for key, value in message["evidence"].items()
            )
        )
    except (UnicodeError, ValueError, TypeError) as exc:
        raise ValueError("Invalid saved trusted judgment") from exc
    if not matches:
        raise ValueError("Saved outcome or evidence differs from trusted judgment")
    validate_terminal_observation(manifest.get(POLICY_FIELD), message, evidence.get("transcript"))
    return message


def _declares_capture(manifest, depth=0):
    if depth > 16:
        raise ValueError("Excessive nested trusted judgment manifest")
    return type(manifest) is dict and (
        "trusted_judgment_capture" in manifest
        or EXIT_CAPTURE_FIELD in manifest
        or FILE_EVIDENCE_FIELD in manifest
        or POLICY_FIELD in manifest
        or _declares_capture(manifest.get("inner"), depth + 1)
    )


def _verify_rejected_observation(manifest, artifact, transcript):
    try:
        message, expected = capture_judgment(
            artifact["text"].encode("utf-8"), limit=manifest["output_limit"]
        )
        if canonical(artifact) != canonical(expected):
            raise ValueError("Rejected artifact differs from its recorded bytes")
    except (AttributeError, KeyError, TypeError, UnicodeError, ValueError) as exc:
        raise ValueError("Rejected trusted judgment has invalid captured bytes") from exc
    try:
        validate_terminal_observation(manifest.get(POLICY_FIELD), message, transcript)
    except ValueError:
        return
    raise ValueError("Rejected trusted judgment had a valid observation")


def _verify_candidate_exits(outcome, manifest, evidence):
    fields = {"candidate_exit", "candidate_exits"}.intersection(evidence)
    if type(manifest) is not dict or EXIT_CAPTURE_FIELD not in manifest:
        if fields:
            raise ValueError("Undeclared candidate exit diagnostic")
        return
    if manifest[EXIT_CAPTURE_FIELD] != EXIT_CAPTURE:
        raise ValueError("Unknown candidate exit diagnostic capture policy")
    if "trusted_judgment_capture" not in manifest:
        detail, phase = evidence.get("detail"), evidence.get("phase")
        recorded = detail in EXIT_DETAILS and (phase, outcome) in (
            ("candidate", "candidate_error"),
            ("parser", "unsupported"),
        )
        if fields != ({"candidate_exit"} if recorded else set()):
            raise ValueError("Missing or unexpected candidate exit diagnostic")
        if recorded:
            verify_exit(
                evidence["candidate_exit"], detail, output_limit=manifest.get("output_limit")
            )
        return

    expected = []
    transcript = evidence.get("transcript", [])
    if type(transcript) is not list or "candidate_exit" in fields:
        raise ValueError("Invalid transcript for candidate exit diagnostics")
    for sequence, item in enumerate(transcript, 1):
        response = item.get("response_data") if type(item) is dict else None
        if (
            type(response) is dict
            and response.get("outcome") == "candidate_error"
            and response.get("detail") in EXIT_DETAILS
        ):
            if (
                type(response.get("sequence")) is not int
                or response["sequence"] != sequence
                or identity(response) != item.get("response")
            ):
                raise ValueError("Candidate exit diagnostic response binding differs")
            expected.append((sequence, response["detail"]))
    terminal_detail = evidence.get("detail")
    if (
        outcome == "candidate_error"
        and terminal_detail in EXIT_DETAILS
        and all(detail != terminal_detail for _, detail in expected)
    ):
        raise ValueError("Candidate exit diagnostic lacks its terminal response")
    records = evidence.get("candidate_exits", [])
    if type(records) is not list or len(records) != len(expected):
        raise ValueError("Missing or unexpected candidate exit diagnostics")
    for record, (sequence, detail) in zip(records, expected, strict=True):
        if (
            type(record) is not dict
            or set(record) != {"sequence", "diagnostic"}
            or type(record["sequence"]) is not int
            or record["sequence"] != sequence
        ):
            raise ValueError("Candidate exit diagnostic differs from its recorded call")
        verify_exit(record["diagnostic"], detail, output_limit=manifest.get("output_limit"))


def verify_review_judgment(outcome: str, evidence: dict, *, _depth=0) -> None:
    """Require evidence for declared nested capture policies, including trusted errors."""
    if _depth > 16 or type(evidence) is not dict:
        raise ValueError("Invalid nested trusted judgment evidence")
    manifest = evidence.get("manifest")
    _verify_candidate_exits(outcome, manifest, evidence)
    verify_file_judgment(outcome, manifest, evidence)
    capture_fields = any(
        field in evidence
        for field in ("trusted_judgment", "trusted_judgment_artifact", OBSERVATION_FIELD)
    )
    if type(manifest) is dict and "trusted_judgment_capture" in manifest:
        host_error = (
            manifest["trusted_judgment_capture"] == CAPTURE
            and evidence.get("termination_source") == "host_error"
            and outcome not in {"pass", "fail"}
            and not capture_fields
        )
        if REJECTED_ARTIFACT in evidence:
            if not host_error or outcome != "infrastructure_error":
                raise ValueError("Rejected trusted judgment requires an infrastructure outcome")
            _verify_rejected_observation(
                manifest, evidence[REJECTED_ARTIFACT], evidence.get("transcript")
            )
        if not host_error:
            verify_judgment(outcome, evidence)
        else:
            validate_observation(manifest.get(POLICY_FIELD), outcome, {})
    elif (
        capture_fields
        or REJECTED_ARTIFACT in evidence
        or "termination_source" in evidence
        or (type(manifest) is dict and POLICY_FIELD in manifest)
    ):
        raise ValueError("Undeclared trusted judgment evidence")
    inner_manifest = manifest.get("inner") if type(manifest) is dict else None
    inner = evidence.get("inner")
    if _declares_capture(inner_manifest):
        if type(inner) is not dict or canonical(inner.get("manifest")) != canonical(inner_manifest):
            raise ValueError("Missing declared nested trusted judgment evidence")
        verify_review_judgment(outcome, inner, _depth=_depth + 1)
    elif type(inner) is dict:
        verify_review_judgment(outcome, inner, _depth=_depth + 1)
