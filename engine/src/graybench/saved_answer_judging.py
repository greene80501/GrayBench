"""Evaluate an immutable set of saved generations without a model transport."""

from collections import Counter
from contextlib import ExitStack, closing, contextmanager
from typing import Annotated, Literal

from pydantic import Field

from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.comparison import frozen_public_tasks
from graybench.contracts import Contract, Generation, PreparedRequest
from graybench.evaluation_campaign import prepare_judge
from graybench.identity import canonical
from graybench.judge import Judgment
from graybench.judgment_evidence import completion_binding, validate_judgment_result
from graybench.ledger import Ledger, StateError
from graybench.provenance import source_manifest
from graybench.providers import adapter
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
PURPOSE = "saved answer judgments; development only"
SCORABLE = frozenset({"pass", "fail", "candidate_error", "timeout"})
MAX_EVENT_BYTES = 256 * 1024 * 1024


class ArchiveSlot(Contract):
    sample_id: str
    task_key: str
    replicate: int = Field(ge=0)
    request_digest: Digest | None
    generation_digest: Digest | None
    original_outcome: str | None
    original_judgment_digest: Digest | None


class SavedAnswerPlan(Contract):
    method: Literal["saved-answer-judging-v1"] = "saved-answer-judging-v1"
    source_run_id: str
    source_protocol_digest: Digest
    source_chain_head: Digest
    target_setup_digest: Digest
    engine_source_digest: Digest
    slots: tuple[ArchiveSlot, ...] = Field(min_length=1)


@contextmanager
def saved_answer_snapshot(path, run_id, setup, tasks):
    """Bind archived attempts and read each answer on demand from one verified snapshot."""
    target = setup.protocol
    engine_source = source_manifest()["digest"]
    if (target.generation_code_digest, target.analysis_digest) != (engine_source, engine_source):
        raise StateError("Destination setup differs from the running engine source")
    public = frozen_public_tasks(target, tasks)
    provider = adapter(target.model.adapter)
    prepared = {
        key: provider.prepare(target.model, task, target.system_prompt)
        for key, task in public.items()
    }
    if {key: request.digest for key, request in prepared.items()} != target.request_digests:
        raise StateError("Destination request differs from its own frozen setup")
    with closing(Ledger(path, readonly=True)) as ledger:
        ledger.db.execute("BEGIN")
        checked = ledger.verify()
        source = ledger.protocol(run_id)
        ledger.require_protocol_serialization_stable(run_id, source)
        # A destination may omit credentials, including for source runs archived
        # before credential scope labels were required. No destination auth is used.
        credential_fields = {"credential_env", "credential_scope_id"}
        if (
            source.task_keys != target.task_keys
            or source.repeats != target.repeats
            or source.model.model_dump(exclude=credential_fields)
            != target.model.model_dump(exclude=credential_fields)
            or any(
                getattr(target.model, field) not in (None, getattr(source.model, field))
                for field in credential_fields
            )
            or source.system_prompt != target.system_prompt
        ):
            raise StateError("Destination setup differs from the original model or sample schedule")
        for row in ledger.db.execute(
            "SELECT DISTINCT s.task_key,a.request FROM attempts a "
            "JOIN samples s ON s.id=a.sample_id WHERE s.run_id=?",
            (run_id,),
        ):
            prior = PreparedRequest.model_validate_json(canonical(ledger.blob(row["request"])))
            current = prepared[row["task_key"]]
            if prior.path != current.path or canonical(prior.body) != canonical(current.body):
                raise StateError(f"Destination changes the archived request for {row['task_key']}")
        slots = tuple(
            ArchiveSlot(
                sample_id=row["id"],
                task_key=row["task_key"],
                replicate=row["replicate"],
                request_digest=row["request"],
                generation_digest=row["content"],
                original_outcome=row["outcome"],
                original_judgment_digest=row["evidence"],
            )
            for row in ledger.db.execute(
                "SELECT s.id,s.task_key,s.replicate,g.content,a.request,j.outcome,j.evidence "
                "FROM samples s LEFT JOIN generations g ON g.sample_id=s.id "
                "LEFT JOIN attempts a ON a.sample_id=s.id AND a.ordinal=1 "
                "LEFT JOIN judgments j ON j.sample_id=s.id AND j.judge_digest=? "
                "WHERE s.run_id=? ORDER BY s.task_key,s.replicate",
                (source.judge_digest, run_id),
            )
        )
        if {(slot.task_key, slot.replicate) for slot in slots} != {
            (key, replicate) for key in target.task_keys for replicate in range(target.repeats)
        }:
            raise StateError("Archived sample rows differ from the complete planned schedule")

        def read_completion(slot):
            return Generation.model_validate_json(
                canonical(ledger.blob(slot.generation_digest))
            ).text

        yield (
            SavedAnswerPlan(
                source_run_id=run_id,
                source_protocol_digest=source.digest,
                source_chain_head=checked["chain_head"],
                target_setup_digest=setup.digest,
                engine_source_digest=engine_source,
                slots=slots,
            ),
            read_completion,
        )


@contextmanager
def _bind_saved_answers(plan, path, setup, tasks, cache, *, docker="docker"):
    with saved_answer_snapshot(path, plan.source_run_id, setup, tasks) as (current, read):
        if current != plan:
            raise StateError(
                "Archive or destination setup differs from the frozen saved-answer plan"
            )
        binding, evaluate = prepare_judge(setup, tasks, cache, docker=docker)
        for field in ("dataset_digest", "judge_digest", "runtime_digest"):
            if binding[field] != getattr(setup.protocol, field):
                raise StateError("Destination judge differs from the frozen cohort")
        roster = {slot.sample_id: slot for slot in plan.slots if slot.generation_digest is not None}
        yield roster, read, binding["judges"], evaluate


def _validate_verdict(slot, text, judges, outcome, digest, evidence):
    if digest != judges[slot.task_key]:
        raise StateError("Saved-answer verdict differs from its frozen task judge")
    if type(evidence) is not dict or {
        key: value for key, value in evidence.items() if key != "judgment"
    } != completion_binding(text):
        raise ValueError("Judged completion differs from returned archive text")
    validate_judgment_result(
        outcome, evidence.get("judgment"), digest, completion=text, require_completion=True
    )


def _inspect_saved_answers(plan, path, roster, read, judges):
    tasks = {key: slot.digest for key, slot in roster.items()}
    selection = {"plan_digest": plan.digest}
    ordered = iter(tasks)

    def check(event):
        if event["kind"] == "header":
            if (
                event["purpose"] != PURPOSE
                or event["selection"] != selection
                or event["source"] != source_manifest()
                or event["source"]["digest"] != plan.engine_source_digest
                or event["tasks"] != tasks
            ):
                raise StateError("Saved-answer evidence differs from its frozen plan")
        elif event["kind"] == "started" and event["task_key"] != next(ordered, None):
            raise StateError("Saved-answer evidence does not follow the frozen sample order")
        elif event["kind"] == "result":
            key = event["task_key"]
            _validate_verdict(
                roster[key],
                read(roster[key]),
                judges,
                event["outcome"],
                event["judge_digest"],
                event["evidence"],
            )

    scan = inspect_reference_scan(path, check_event=check, max_event_bytes=MAX_EVENT_BYTES)
    outcomes = Counter(scan["results"].values())
    transitions = Counter(
        f"{roster[key].original_outcome or 'unjudged'} -> {outcome}"
        for key, outcome in scan["results"].items()
    )
    fraction = None
    if scan["complete"] and len(roster) == len(plan.slots) and outcomes.keys() <= SCORABLE:
        fraction = outcomes["pass"] / len(plan.slots)
    return {
        "plan_digest": plan.digest,
        "evidence_complete": scan["complete"],
        "evidence_sha256": scan["file_sha256"],
        "evidence_chain_head": scan["chain_head"],
        "pending_sample": scan["pending_task"],
        "planned_samples": len(plan.slots),
        "returned_samples": len(roster),
        "judged_samples": len(scan["results"]),
        "outcome_counts": dict(outcomes),
        "verdict_transitions": dict(transitions),
        "saved_answer_pass_fraction": fraction,
        "publication_eligible": False,
    }


def run_saved_answers(plan, path, setup, tasks, cache, output, *, docker="docker"):
    with ExitStack() as resources:
        runtime, blocked = docker, None
        try:
            runtime = bind_campaign_runtime(docker, resources)
        except OSError:
            blocked = {"state": "stopped", "reason": "local_docker_context_required"}
        roster, read, judges, evaluate = resources.enter_context(
            _bind_saved_answers(plan, path, setup, tasks, cache, docker=runtime)
        )
        if not roster:
            return {"state": "stopped", "reason": "no_returned_answers"}
        if blocked := blocked or unavailable_runtime(setup, runtime):
            return blocked

        def assess(slot):
            text = read(slot)
            result = evaluate(slot.task_key, text)
            evidence = {**completion_binding(text), "judgment": result.evidence}
            _validate_verdict(slot, text, judges, result.outcome, result.judge_digest, evidence)
            return Judgment(result.outcome, result.judge_digest, evidence)

        run_evidence_cases(
            [(key, slot.digest, slot) for key, slot in roster.items()],
            assess,
            output,
            purpose=PURPOSE,
            selection={"plan_digest": plan.digest},
            expected_source_digest=plan.engine_source_digest,
            max_event_bytes=MAX_EVENT_BYTES,
        )
        return _inspect_saved_answers(plan, output, roster, read, judges)


def verify_saved_answers(plan, path, setup, tasks, cache, evidence):
    with _bind_saved_answers(plan, path, setup, tasks, cache) as (roster, read, judges, _):
        return _inspect_saved_answers(plan, evidence, roster, read, judges)
