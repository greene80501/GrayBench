"""Run existing pinned judges against an immutable batch result import."""

from pathlib import Path

from graybench.batch_grading_evidence import (
    BatchJudgmentResult,
    judgment_claim,
    verify_batch_judgment,
)
from graybench.batch_journal import BatchJournal
from graybench.campaign_setup import CampaignSetup, validate_host
from graybench.contracts import reject_model_credential
from graybench.evaluation_campaign import prepare_judge
from graybench.judgment_evidence import POLICY
from graybench.ledger import StateError, now
from graybench.native_campaign import NativeCampaignSetup
from graybench.protected_campaign import ProtectedCampaignSetup
from graybench.provenance import source_manifest


class BatchGrader:
    """Development grading for a completed batch, independent of provider I/O."""

    def __init__(
        self,
        journal: BatchJournal,
        run_id: str,
        setup: CampaignSetup | NativeCampaignSetup | ProtectedCampaignSetup,
        cache: Path,
        *,
        docker: str = "docker",
    ):
        self.journal = journal
        self.ledger = journal.ledger
        self.run_id = run_id
        registration = journal._registration(run_id)
        self.protocol = registration.protocol.evaluation
        self.context = registration.control_context
        if (
            not isinstance(setup, (CampaignSetup, NativeCampaignSetup, ProtectedCampaignSetup))
            or setup.protocol != self.protocol
        ):
            raise StateError("Batch evaluator setup differs from the frozen protocol")
        if self.context is not None:
            from graybench.identity import canonical

            if canonical(self.context["setup"]) != canonical(setup.model_dump(mode="json")):
                raise StateError("Batch grading setup differs from frozen control context")
            validate_host(self.context)
        if self.protocol.generation_code_digest != source_manifest()["digest"]:
            raise StateError("Batch grading requires the frozen engine source")
        if self.protocol.judgment_evidence_policy != POLICY:
            raise StateError("Batch grading requires cohort-bound judgment evidence")
        tasks = setup.tasks if isinstance(setup, ProtectedCampaignSetup) else setup.tasks(cache)
        self.binding, self.evaluate = prepare_judge(setup, tasks, cache, docker=docker)
        if any(
            self.binding[field] != getattr(self.protocol, field)
            for field in ("dataset_digest", "judge_digest", "runtime_digest")
        ):
            raise StateError("Batch evaluator differs from its frozen dataset, judge or runtime")
        self.imported = journal.import_results(run_id)

    def _append(self, item_key, stage, artifact, *, outcome=None):
        value = artifact.model_dump(mode="json")
        reject_model_credential(self.protocol.model, value, "batch judgment")
        content = self.ledger._blob(value)
        self.ledger.db.execute(
            "INSERT INTO batch_judgment_steps VALUES (?,?,?,?,?,?)",
            (self.run_id, item_key, stage, content, outcome, now()),
        )
        self.ledger._event(
            f"batch_judgment_{stage}", run_id=self.run_id, item_key=item_key, content=content
        )

    def step(self) -> dict:
        """Claim and grade one response. An unresolved earlier claim stops resume."""
        if self.context is not None:
            validate_host(self.context)
        with self.ledger.transaction():
            steps = self.ledger.db.execute(
                "SELECT item_key,stage,outcome FROM batch_judgment_steps WHERE run_id=?",
                (self.run_id,),
            ).fetchall()
            judged = {row["item_key"] for row in steps if row["stage"] == "recorded"}
            if any(row["stage"] == "claimed" and row["item_key"] not in judged for row in steps):
                return {"state": "stopped", "reason": "unresolved_judgment"}
            if blocker := next(
                (
                    row["outcome"]
                    for row in steps
                    if row["outcome"] in {"unsupported", "infrastructure_error"}
                ),
                None,
            ):
                return {"state": "stopped", "reason": blocker}
            waiting = next(
                (
                    (shard, slot)
                    for shard in self.imported.shards
                    for slot in shard.items
                    if slot.item.key not in judged
                ),
                None,
            )
            if waiting is None:
                return {"state": "judgments_complete"}
            shard, slot = waiting
            if self.journal.results(self.run_id, shard.shard_index) != shard:
                raise StateError("Batch result evidence changed after import")
            claim = judgment_claim(self.protocol, self.imported, slot)
            self._append(slot.item.key, "claimed", claim)

        bound = {"cohort": self.binding, "generation_digest": claim.generation_digest}
        try:
            verdict = self.evaluate(slot.item.task_key, slot.generation.text)
            result = BatchJudgmentResult(
                claim_digest=claim.digest,
                outcome=verdict.outcome,
                evidence={
                    **bound,
                    "task_judge_digest": verdict.judge_digest,
                    "judgment": verdict.evidence,
                },
            )
            verify_batch_judgment(self.protocol, slot, claim, result)
            reject_model_credential(
                self.protocol.model, result.model_dump(mode="json"), "batch judgment"
            )
        except Exception as exc:
            result = BatchJudgmentResult(
                claim_digest=claim.digest,
                outcome="infrastructure_error",
                evidence={**bound, "error_type": type(exc).__name__},
            )
            verify_batch_judgment(self.protocol, slot, claim, result)
        with self.ledger.transaction():
            if self.context is not None:
                validate_host(self.context)
            self._append(slot.item.key, "recorded", result, outcome=result.outcome)
        return {"state": "judged", "item_key": slot.item.key, "outcome": result.outcome}
