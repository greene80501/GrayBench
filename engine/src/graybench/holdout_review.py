"""Signed review of a replayed private holdout screen."""

from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from graybench.binary_comparison import load_binary_json
from graybench.bundle_signature import read_regular_file
from graybench.contracts import Contract
from graybench.holdout import DeclaredText, _label, replay_holdout_screen
from graybench.identity import canonical
from graybench.ledger import StateError
from graybench.signed_admission_reviews import (
    MAX_NOTES_BYTES,
    MAX_TARGET_BYTES,
    Decision,
    Digest,
    Principal,
    load_canonical_record,
    verify_review_signatures,
)

NAMESPACE = "graybench-holdout-review-v1@github.com"


class HoldoutReviewTarget(Contract):
    method: Literal["holdout-review-target-v1"] = "holdout-review-target-v1"
    holdout_sha256: Digest
    report_sha256: Digest
    engine_source_digest: Digest
    families: int = Field(gt=0)
    flagged_pairs: int = Field(ge=0)
    identity_overlaps: int = Field(ge=0)


class HoldoutReviewStatement(Contract):
    method: Literal["holdout-review-statement-v1"] = "holdout-review-statement-v1"
    target_digest: Digest
    principal: Principal
    decision: Decision
    review_sha256: Digest


class HoldoutOverlapReview(Contract):
    decision: Literal["distinct", "overlap"]
    rationale: DeclaredText


class HoldoutReviewNotes(Contract):
    assessment: DeclaredText
    overlap_dispositions: tuple[HoldoutOverlapReview, ...]


def _holdout_review_subject(split: Path, cache: Path, report: Path, development):
    manifest, replay, raw = replay_holdout_screen(split, cache, report, development=development)
    pairs = replay["flagged_pairs"]
    target = HoldoutReviewTarget(
        holdout_sha256=replay["holdout_sha256"],
        report_sha256=sha256(raw).hexdigest(),
        engine_source_digest=replay["engine_source_digest"],
        families=replay["families"],
        flagged_pairs=len(pairs),
        identity_overlaps=sum(
            bool({"same_family", "same_task_id"}.intersection(pair["reasons"])) for pair in pairs
        ),
    )
    return target, manifest


def make_holdout_review_target(split: Path, cache: Path, report: Path, *, development=()):
    target, manifest = _holdout_review_subject(split, cache, report, development)
    return target, frozenset(_label(family.author) for family in manifest.families)


def replay_holdout_review_subject(
    target, split: Path, cache: Path, report: Path, *, development=()
):
    rebound, manifest = _holdout_review_subject(split, cache, report, development)
    if rebound != target:
        raise ValueError("Holdout review target differs from the replayed screen")
    return manifest


def load_holdout_review_target(path: Path):
    target, _ = load_canonical_record(
        HoldoutReviewTarget, path, MAX_TARGET_BYTES, "Holdout review target"
    )
    return target


def check_holdout_notes(target, decision, raw, *, notes_type=HoldoutReviewNotes):
    try:
        notes = notes_type.model_validate_json(canonical(load_binary_json(raw)))
    except (ValueError, StateError, RecursionError):
        raise ValueError("Holdout review notes violate their JSON schema") from None
    dispositions = notes.overlap_dispositions
    if len(dispositions) > target.flagged_pairs:
        raise ValueError("Holdout review notes cite more overlaps than the frozen screen")
    if decision == "approve":
        if target.identity_overlaps:
            raise ValueError("Approval requires distinct task and family identities")
        if len(dispositions) != target.flagged_pairs or any(
            item.decision != "distinct" for item in dispositions
        ):
            raise ValueError("Approval must resolve all flagged overlaps as distinct")


def make_holdout_review_statement(target, principal, decision, notes):
    raw = read_regular_file(notes, limit=MAX_NOTES_BYTES, label="Holdout review notes")
    statement = HoldoutReviewStatement(
        target_digest=target.digest,
        principal=principal,
        decision=decision,
        review_sha256=sha256(raw).hexdigest(),
    )
    check_holdout_notes(target, statement.decision, raw)
    return statement


def verify_holdout_reviews(
    target, split, cache, report, policy, inputs, *, development=(), verify_at=None
):
    manifest = replay_holdout_review_subject(target, split, cache, report, development=development)
    authors = frozenset(_label(family.author) for family in manifest.families)

    def check_notes(statement, raw):
        if _label(statement.principal) in authors:
            raise ValueError("Holdout reviewer must be distinct from every declared author")
        check_holdout_notes(target, statement.decision, raw)

    checks = verify_review_signatures(
        target.digest,
        policy,
        inputs,
        statement_type=HoldoutReviewStatement,
        namespace=NAMESPACE,
        target_label="holdout review target",
        verify_at=verify_at,
        check_notes=check_notes,
    )
    return {
        **target.model_dump(mode="json"),
        "target_digest": target.digest,
        **checks,
        "publication_eligible": False,
    }
