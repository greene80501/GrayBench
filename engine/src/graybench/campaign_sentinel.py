"""Bind authored reference controls to the exact judge of a guarded campaign."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from graybench.campaign_setup import validate_host
from graybench.condition_evidence import bound_host_digest
from graybench.contracts import Contract, reject_model_credential
from graybench.identity import canonical, identity
from graybench.judgment_evidence import POLICY, completion_binding, validate_judgment_result
from graybench.ledger import StateError, now
from graybench.provenance import source_manifest

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Phase = Literal["before", "after"]
SENTINEL_SMOKE = "campaign-reference-sentinel-v1"
SENTINEL_EVERY_TASK = "campaign-reference-sentinel-v2"
SentinelMethod = Literal["campaign-reference-sentinel-v1", "campaign-reference-sentinel-v2"]
Outcome = Literal[
    "pass", "fail", "candidate_error", "timeout", "unsupported", "infrastructure_error"
]


class SentinelControl(Contract):
    case_id: str = Field(min_length=1)
    task_key: str = Field(min_length=1)
    expected: Literal["pass", "fail"]
    completion: str = Field(min_length=1)


class SentinelCase(Contract):
    case_id: str = Field(min_length=1)
    task_key: str = Field(min_length=1)
    expected: Literal["pass", "fail"]
    completion_sha256: Digest


class SentinelPlan(Contract):
    method: SentinelMethod = SENTINEL_SMOKE
    setup_digest: Digest
    protocol_digest: Digest
    source_digest: Digest
    judges: dict[str, Digest]
    cases: tuple[SentinelCase, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_roster(self):
        if len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("Sentinel case IDs must be unique")
        if not any(case.expected == "pass" for case in self.cases):
            raise ValueError("Sentinels need at least one expected pass")
        if any(case.task_key not in self.judges for case in self.cases):
            raise ValueError("Sentinel control must refer to a scheduled task")
        if self.method == SENTINEL_EVERY_TASK:
            if len({(case.task_key, case.completion_sha256) for case in self.cases}) != len(
                self.cases
            ):
                raise ValueError("Controls for a task must have distinct completions")
            coverage = {key: set() for key in self.judges}
            for case in self.cases:
                coverage[case.task_key].add(case.expected)
            missing = sorted(
                key for key, outcomes in coverage.items() if outcomes != {"pass", "fail"}
            )
            if missing:
                raise ValueError(f"Expected a pass and a fail control for {', '.join(missing)}")
        return self


class SentinelReceipt(Contract):
    case_id: str
    completion: str
    outcome: Outcome
    judge_digest: Digest
    evidence: dict | None = None
    error_type: str | None = Field(default=None, min_length=1)


class SentinelBatch(Contract):
    plan_digest: Digest
    host_contract_digest: Digest
    run_id: str
    phase: Phase
    receipts: tuple[SentinelReceipt, ...]


def _roster(controls):
    cases = []
    for control in controls:
        control.completion.encode("utf-8")
        cases.append(
            SentinelCase(
                case_id=control.case_id,
                task_key=control.task_key,
                expected=control.expected,
                **completion_binding(control.completion),
            )
        )
    return tuple(cases)


def plan_from_context(protocol, context):
    if not context or "sentinel_plan" not in context:
        return None
    plan = SentinelPlan.model_validate_json(canonical(context["sentinel_plan"]))
    if protocol.schema_version != "3.3" or protocol.judgment_evidence_policy != POLICY:
        raise StateError("Sentinels require protocol 3.3 with bound judgments")
    setup = context.get("setup")
    if (
        type(setup) is not dict
        or canonical(setup.get("protocol")) != canonical(protocol.model_dump(mode="json"))
        or plan.setup_digest != identity(setup)
        or plan.protocol_digest != protocol.digest
        or plan.source_digest != protocol.generation_code_digest
        or protocol.analysis_digest != plan.source_digest
        or protocol.retry.max_attempts != 1
        or set(plan.judges) != set(protocol.task_keys)
        or identity(plan.judges) != protocol.judge_digest
    ):
        raise StateError("Sentinel plan differs from the exact frozen campaign")
    return plan


def make_sentinel_plan(setup, binding, controls, *, method: SentinelMethod = SENTINEL_SMOKE):
    controls = tuple(controls)
    for control in controls:
        reject_model_credential(
            setup.protocol.model, control.model_dump(mode="json"), "sentinel control"
        )
    plan = SentinelPlan(
        method=method,
        setup_digest=setup.digest,
        protocol_digest=setup.protocol.digest,
        source_digest=source_manifest()["digest"],
        judges=binding["judges"],
        cases=_roster(controls),
    )
    plan_from_context(
        setup.protocol,
        {"setup": setup.model_dump(mode="json"), "sentinel_plan": plan.model_dump(mode="json")},
    )
    return plan


def sentinel_host(protocol, context):
    digest = bound_host_digest(context, protocol)
    if digest is None:
        raise StateError("Sentinel run needs a frozen host contract")
    return digest


def verified_batch(plan, run, phase, record, host_digest):
    batch = SentinelBatch.model_validate_json(canonical(record))
    if (batch.plan_digest, batch.run_id, batch.phase, batch.host_contract_digest) != (
        plan.digest,
        run,
        phase,
        host_digest,
    ):
        raise StateError("Sentinel receipts do not bind their run, phase, plan and host")
    if len(batch.receipts) != len(plan.cases):
        raise StateError("Sentinel phase lacks a receipt for every frozen control")
    for case, receipt in zip(plan.cases, batch.receipts, strict=True):
        if (
            receipt.case_id != case.case_id
            or completion_binding(receipt.completion)
            != {"completion_sha256": case.completion_sha256}
            or receipt.judge_digest != plan.judges[case.task_key]
        ):
            raise StateError("Sentinel receipt differs from its frozen case")
        if receipt.error_type is not None:
            if receipt.outcome != "infrastructure_error" or receipt.evidence is not None:
                raise StateError("Sentinel execution exception cannot claim a verdict")
        else:
            validate_judgment_result(
                receipt.outcome,
                receipt.evidence,
                receipt.judge_digest,
                completion=receipt.completion,
                require_completion=True,
            )
    return batch


def batch_passed(plan, batch):
    return all(
        case.expected == receipt.outcome
        for case, receipt in zip(plan.cases, batch.receipts, strict=True)
    )


def prepare_sentinel(setup, tasks, cache, *, docker="docker"):
    """Construct the identical task judge without creating a model transport."""
    from graybench.evaluation_campaign import cohort_identities
    from graybench.native_campaign import NativeCampaignSetup
    from graybench.protected_campaign import ProtectedCampaignSetup
    from graybench.protected_campaign import cohort_identities as protected_binding

    if isinstance(setup, ProtectedCampaignSetup):
        pinned = setup.validate_for_run(cache, setup.protocol, docker=docker)
        judge = setup.judge(docker)
        binding = protected_binding(tasks, pinned, judge)
        indexed = {
            f"{task.contract.public.suite}/{task.contract.public.task_id}": task for task in tasks
        }

        def evaluate(control):
            key = control.task_key
            return judge.evaluate(indexed[key], pinned[key], control.completion)
    else:
        judge = (
            setup.judge(cache, tasks, docker)
            if isinstance(setup, NativeCampaignSetup)
            else setup.judge(docker)
        )
        binding = cohort_identities(tasks, judge)
        indexed = {f"{task.public.suite}/{task.public.task_id}": task for task in tasks}

        def evaluate(control):
            return judge.evaluate(indexed[control.task_key], control.completion)

    return binding, evaluate


def run_sentinel(ledger, run, phase, controls, evaluate):
    if phase not in {"before", "after"}:
        raise StateError("Unknown sentinel phase")
    controls = tuple(controls)
    protocol = ledger.protocol(run)
    context = ledger.context(run)
    plan = plan_from_context(protocol, context)
    if plan is None:
        raise StateError("Run has no frozen sentinel plan")
    if plan.cases != _roster(controls):
        raise StateError("Sentinel input differs from the frozen control roster")
    host_digest = sentinel_host(protocol, context)
    validate_host(context)
    for control in controls:
        reject_model_credential(protocol.model, control.model_dump(mode="json"), "sentinel control")

    def append(mark, value):
        content = ledger._blob(value)
        ledger.db.execute(
            "INSERT INTO run_sentinel_events VALUES (?,?,?,?,?)",
            (run, phase, mark, now(), content),
        )
        ledger._event("sentinel_phase", run_id=run, phase=phase, mark=mark, content=content)

    with ledger.transaction():
        ledger.verify()
        ledger.require_run_open(run)
        status = ledger.sentinel_status(run)
        if status[phase] != "pending":
            raise StateError("Sentinel phase already claimed")
        if phase == "before":
            if ledger.db.execute(
                "SELECT 1 FROM attempts a JOIN samples s ON s.id=a.sample_id WHERE s.run_id=?",
                (run,),
            ).fetchone():
                raise StateError("First sentinel must precede dispatch")
        else:
            count = ledger.db.execute(
                "SELECT COUNT(*) FROM judgments j JOIN samples s ON s.id=j.sample_id "
                "WHERE s.run_id=? AND j.judge_digest=?",
                (run, protocol.judge_digest),
            ).fetchone()[0]
            if count != len(protocol.task_keys) * protocol.repeats or status["before"] != "passed":
                raise StateError(
                    "Final sentinel requires all planned judgments and a passed first check"
                )
        append(
            "start",
            {
                "run_id": run,
                "phase": phase,
                "plan_digest": plan.digest,
                "host_contract_digest": host_digest,
            },
        )

    receipts = []
    for control, case in zip(controls, plan.cases, strict=True):
        judge_digest = plan.judges[case.task_key]
        common = {
            "case_id": case.case_id,
            "completion": control.completion,
            "judge_digest": judge_digest,
        }
        try:
            result = evaluate(control)
            if result.judge_digest != judge_digest:
                raise StateError("Sentinel used a different judge")
            validate_judgment_result(
                result.outcome,
                result.evidence,
                judge_digest,
                completion=control.completion,
                require_completion=True,
            )
            reject_model_credential(protocol.model, result.evidence, "sentinel evidence")
            receipt = SentinelReceipt(**common, outcome=result.outcome, evidence=result.evidence)
        except Exception as exc:
            receipt = SentinelReceipt(
                **common, outcome="infrastructure_error", error_type=type(exc).__name__
            )
        receipts.append(receipt)
    batch = SentinelBatch(
        plan_digest=plan.digest,
        host_contract_digest=host_digest,
        run_id=run,
        phase=phase,
        receipts=tuple(receipts),
    )
    record = batch.model_dump(mode="json")
    verified_batch(plan, run, phase, record, host_digest)
    reject_model_credential(protocol.model, record, "sentinel receipts")
    validate_host(context)
    with ledger.transaction():
        ledger.require_run_open(run)
        append("result", record)
    return {
        "run_id": run,
        "phase": phase,
        "state": "passed" if batch_passed(plan, batch) else "failed",
        "plan_digest": plan.digest,
        "report_digest": batch.digest,
        "outcomes": {receipt.case_id: receipt.outcome for receipt in batch.receipts},
    }
