"""Associate independent signed assessments with exact task admission evidence."""

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from graybench.admission_bundle import load_verified_admission_bundle
from graybench.bundle_signature import (
    MAX_SIGNATURE_BYTES,
    MAX_SIGNER_POLICY_BYTES,
    read_regular_file,
    verify_openssh_signature,
)
from graybench.contracts import Contract
from graybench.identity import canonical
from graybench.oracle_case_roster import verify_oracle_roster
from graybench.task_admission import TRACK, admission_blockers, require_current_finding_registry

NAMESPACE = "graybench-task-review-v1@github.com"
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Principal = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9@._+\-]{0,127}$")]
Decision = Literal["approve", "reject"]
MAX_TARGET_BYTES = 128 * 1024
MAX_STATEMENT_BYTES = 16 * 1024
MAX_NOTES_BYTES = 8 * 1024 * 1024


class AdmissionReviewTarget(Contract):
    method: Literal["admission-review-target-v1"] = "admission-review-target-v1"
    track: Literal["graybench-protected-semantic-v1"] = TRACK
    bundle_manifest_sha256: Digest
    audit_sha256: Digest
    inventory_digest: Digest
    inventory_source_digest: Digest
    card_digests: dict[str, Digest] = Field(min_length=1, max_length=302)
    oracle_case_roster_sha256: Digest | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class AdmissionReviewStatement(Contract):
    method: Literal["admission-review-statement-v1"] = "admission-review-statement-v1"
    target_digest: Digest
    principal: Principal
    decision: Decision
    review_sha256: Digest


def load_canonical_record(model, path, limit, label):
    raw = read_regular_file(path, limit=limit, label=label)
    try:
        record = model.model_validate_json(raw)
    except ValidationError:
        raise ValueError(f"{label} violates its JSON schema") from None
    if canonical(record.model_dump(mode="json")) != raw:
        raise ValueError(f"{label} must use its exact canonical JSON bytes")
    return record, raw


def load_review_target(path: Path):
    target, _ = load_canonical_record(
        AdmissionReviewTarget, path, MAX_TARGET_BYTES, "Admission review target"
    )
    return target


def make_review_target(bundle, cache, task_keys, *, oracle_roster=None):
    keys = tuple(task_keys)
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("Admission review requires distinct selected task keys")
    inventory, inventory_sha256, audit = load_verified_admission_bundle(bundle, cache)
    cards = {card.source_key: card for card in inventory.cards}
    if set(keys) - cards.keys():
        raise ValueError("Admission review target includes a task outside the inventory")
    selected = {key: cards[key] for key in sorted(keys)}
    roster_digest, case_counts = None, None
    if oracle_roster is not None:
        roster_digest, case_counts = verify_oracle_roster(
            oracle_roster, inventory, inventory_sha256, selected
        )
    target = AdmissionReviewTarget(
        bundle_manifest_sha256=audit["manifest_sha256"],
        audit_sha256=audit["audit_sha256"],
        inventory_digest=inventory.digest,
        inventory_source_digest=inventory.source_digest,
        card_digests={key: card.digest for key, card in selected.items()},
        oracle_case_roster_sha256=roster_digest,
    )
    try:
        require_current_finding_registry(inventory)
        registry_current = True
    except ValueError:
        registry_current = False
    checks = {
        "target_digest": target.digest,
        "tasks": len(selected),
        "inventory_source_matches_running_source": audit["inventory_source_matches_running_source"],
        "current_finding_registry": registry_current,
        "oracle_cases_by_task": case_counts,
        "cards_missing_contract_or_judge": [
            key
            for key, card in selected.items()
            if card.public_contract_digest is None or card.protected_judge_digest is None
        ],
        "card_structural_blockers": {
            key: list(admission_blockers(card)) for key, card in selected.items()
        },
        "publication_eligible": False,
    }
    return target, checks


def _notes_digest(path):
    notes = read_regular_file(path, limit=MAX_NOTES_BYTES, label="Review notes")
    return hashlib.sha256(notes).hexdigest()


def make_review_statement(target, principal, decision, notes):
    return AdmissionReviewStatement(
        target_digest=target.digest,
        principal=principal,
        decision=decision,
        review_sha256=_notes_digest(notes),
    )


def verify_admission_reviews(
    target, bundle, cache, policy, inputs, *, oracle_roster=None, verify_at=None
):
    if (target.oracle_case_roster_sha256 is None) != (oracle_roster is None):
        raise ValueError("Supply the private oracle roster bound by the admission review target")
    rebound, checks = make_review_target(
        bundle, cache, target.card_digests, oracle_roster=oracle_roster
    )
    if rebound != target:
        raise ValueError("Admission review target differs from the verified bundle")
    return {
        **checks,
        **verify_review_signatures(
            target.digest,
            policy,
            inputs,
            statement_type=AdmissionReviewStatement,
            namespace=NAMESPACE,
            target_label="admission review target",
            verify_at=verify_at,
        ),
    }


def verify_review_signatures(
    target_digest,
    policy,
    inputs,
    *,
    statement_type,
    namespace,
    target_label,
    verify_at=None,
    check_notes=None,
):
    if not 1 <= len(inputs) <= 32:
        raise ValueError("Supply one to 32 signed review statements")
    if verify_at is not None:
        if not re.fullmatch(r"[0-9]{14}Z", verify_at):
            raise ValueError("OpenSSH verification time must use UTC YYYYMMDDHHMMSSZ")
        datetime.strptime(verify_at, "%Y%m%d%H%M%SZ")
    evaluated_at = verify_at or datetime.now(UTC).strftime("%Y%m%d%H%M%SZ")
    signers = read_regular_file(
        policy, limit=MAX_SIGNER_POLICY_BYTES, label="Trusted OpenSSH signers policy"
    )
    principals, keys, reviews = set(), set(), []
    for statement_path, notes_path, signature_path in inputs:
        statement, raw = load_canonical_record(
            statement_type, statement_path, MAX_STATEMENT_BYTES, "Review statement"
        )
        if statement.target_digest != target_digest:
            raise ValueError(f"Signed statement refers to a different {target_label}")
        if statement.principal in principals:
            raise ValueError("Review statements must identify distinct principals")
        principals.add(statement.principal)
        notes = read_regular_file(notes_path, limit=MAX_NOTES_BYTES, label="Review notes")
        if hashlib.sha256(notes).hexdigest() != statement.review_sha256:
            raise ValueError("Signed statement differs from the supplied review notes")
        signature = read_regular_file(
            signature_path, limit=MAX_SIGNATURE_BYTES, label="Review signature"
        )
        checked = verify_openssh_signature(
            raw,
            signature,
            signers,
            signer=statement.principal,
            namespace=namespace,
            include_key_fingerprint=True,
            verification_time=evaluated_at,
        )
        fingerprint = checked["signing_key_fingerprint"]
        if fingerprint in keys:
            raise ValueError("Review statements must use distinct signing keys")
        keys.add(fingerprint)
        if check_notes is not None:
            check_notes(statement, notes)
        reviews.append(
            {
                **checked,
                "decision": statement.decision,
                "statement_sha256": statement.digest,
                "review_sha256": statement.review_sha256,
            }
        )
    if any(item["decision"] == "reject" for item in reviews):
        status = "rejection_recorded"
    elif len(reviews) >= 2:
        status = "two_approval_signatures_verified"
    else:
        status = "awaiting_approvals"
    return {
        "review_status": status,
        "policy_verification_time_utc": evaluated_at,
        "policy_verification_time_source": "operator_supplied" if verify_at else "verifier_clock",
        "reviews": sorted(reviews, key=lambda item: item["signer"]),
    }
