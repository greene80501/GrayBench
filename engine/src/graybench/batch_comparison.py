"""Freeze a matched batch comparison before either job is submitted."""

from typing import Literal

from pydantic import model_validator

from graybench.batch_plan import BatchRoster, build_batch_roster
from graybench.comparison import ComparisonPlan, frozen_public_tasks, make_plan
from graybench.contracts import BatchGenerationCondition, BatchProtocol, Contract
from graybench.ledger import StateError
from graybench.providers import adapter


def _job_limits(condition: BatchGenerationCondition) -> tuple[int, int, int]:
    return condition.max_items_per_job, condition.max_input_bytes, condition.max_response_bytes


class BatchComparisonPlan(Contract):
    method: Literal["paired-batch-development-v1"] = "paired-batch-development-v1"
    evaluation: ComparisonPlan
    left_generation: BatchGenerationCondition
    right_generation: BatchGenerationCondition
    left_roster: BatchRoster
    right_roster: BatchRoster

    @model_validator(mode="after")
    def bind_sample_groups(self) -> "BatchComparisonPlan":
        if _job_limits(self.left_generation) != _job_limits(self.right_generation):
            raise ValueError("Both models must use the same batch input limits and response limit")
        if (
            self.left_generation.model_metadata_policy
            != self.right_generation.model_metadata_policy
        ):
            raise ValueError("Both models must use the same batch model metadata policy")
        if self.left_roster.run_id == self.right_roster.run_id:
            raise ValueError("Paired batch runs require distinct run IDs")
        if self.evaluation.request_audit is None:
            raise ValueError("Batch comparison requires an audited public request condition")

        groups = []
        for evaluation, generation, roster in (
            (self.evaluation.left, self.left_generation, self.left_roster),
            (self.evaluation.right, self.right_generation, self.right_roster),
        ):
            protocol = BatchProtocol(evaluation=evaluation, generation=generation)
            if roster.protocol_digest != protocol.digest:
                raise ValueError("Batch roster does not match its comparison protocol")
            positions = [
                tuple((item.task_key, item.replicate) for item in shard.items)
                for shard in roster.shards
            ]
            expected = [
                (key, replicate)
                for key in evaluation.task_keys
                for replicate in range(evaluation.repeats)
            ]
            if [slot for group in positions for slot in group] != expected:
                raise ValueError("Batch roster does not cover the exact comparison slots")
            if any(
                item.request_digest != evaluation.request_digests[item.task_key]
                for shard in roster.shards
                for item in shard.items
            ):
                raise ValueError("Batch roster contains a different frozen request")
            groups.append(positions)
        if groups[0] != groups[1]:
            raise ValueError("Both models must use the same batch grouping")
        return self


def make_batch_comparison(
    left: BatchProtocol,
    right: BatchProtocol,
    tasks,
    *,
    left_run_id: str,
    right_run_id: str,
    seed: int,
    configuration_comparison: str,
    resamples: int = 10_000,
    confidence: float = 0.95,
) -> BatchComparisonPlan:
    """Bind existing evaluation checks to two batch generation conditions."""
    if not isinstance(left, BatchProtocol) or not isinstance(right, BatchProtocol):
        raise StateError("Batch comparison requires a batch protocol for both models")
    if _job_limits(left.generation) != _job_limits(right.generation):
        raise ValueError("Both models must use the same batch input limits and response limit")

    evaluation = make_plan(
        left.evaluation,
        right.evaluation,
        tasks,
        seed=seed,
        configuration_comparison=configuration_comparison,
        resamples=resamples,
        confidence=confidence,
    )
    public_tasks = frozen_public_tasks(left.evaluation, tasks)
    rosters = []
    for batch, run_id in ((left, left_run_id), (right, right_run_id)):
        protocol = batch.evaluation
        provider = adapter(protocol.model.adapter)
        requests = {
            key: provider.prepare(protocol.model, task, protocol.system_prompt)
            for key, task in public_tasks.items()
        }
        rosters.append(build_batch_roster(batch, requests, run_id=run_id))
    return BatchComparisonPlan(
        evaluation=evaluation,
        left_generation=left.generation,
        right_generation=right.generation,
        left_roster=rosters[0],
        right_roster=rosters[1],
    )
