"""Bind each batch judgment to an admitted generation and its exact provider row."""

from typing import Literal

from pydantic import JsonValue

from graybench.batch_results import BatchImportedResults, BatchSlotResult
from graybench.contracts import Contract, Protocol
from graybench.judgment_evidence import campaign_judgment_binding


class BatchJudgmentClaim(Contract):
    import_digest: str
    generation_digest: str
    provider_row_digest: str
    cohort_judge_digest: str


class BatchJudgmentResult(Contract):
    claim_digest: str
    outcome: Literal[
        "pass", "fail", "candidate_error", "timeout", "unsupported", "infrastructure_error"
    ]
    evidence: dict[str, JsonValue]


def judgment_claim(
    protocol: Protocol, imported: BatchImportedResults, slot: BatchSlotResult
) -> BatchJudgmentClaim:
    if slot.state != "returned" or slot.generation is None or len(slot.row_digests) != 1:
        raise ValueError("Batch judgment requires one verified generation")
    return BatchJudgmentClaim(
        import_digest=imported.digest,
        generation_digest=slot.generation.digest,
        provider_row_digest=slot.row_digests[0],
        cohort_judge_digest=protocol.judge_digest,
    )


def verify_batch_judgment(
    protocol: Protocol,
    slot: BatchSlotResult,
    claim: BatchJudgmentClaim,
    result: BatchJudgmentResult,
) -> None:
    if result.claim_digest != claim.digest or slot.generation is None:
        raise ValueError("Batch judgment differs from its committed claim")
    kind = campaign_judgment_binding(
        protocol,
        slot.item.task_key,
        claim.generation_digest,
        result.outcome,
        result.evidence,
        completion=slot.generation.text,
    )
    if kind != "bound":
        raise ValueError("Batch judgment requires its original completion and cohort")
