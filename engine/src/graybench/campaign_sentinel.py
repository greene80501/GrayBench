"""Bind authored reference controls to the exact judge of a guarded campaign."""

import sqlite3
from contextlib import closing, contextmanager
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
SENTINEL_CHECKPOINTED = "campaign-reference-sentinel-v3"
SENTINEL_CLAIMED = "campaign-reference-sentinel-v4"
CHECKPOINTED_METHODS = {SENTINEL_CHECKPOINTED, SENTINEL_CLAIMED}
SentinelMethod = Literal[
    "campaign-reference-sentinel-v1",
    "campaign-reference-sentinel-v2",
    "campaign-reference-sentinel-v3",
    "campaign-reference-sentinel-v4",
]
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
        if self.method != SENTINEL_SMOKE:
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


class SentinelPhaseBinding(Contract):
    plan_digest: Digest
    host_contract_digest: Digest
    run_id: str
    phase: Phase


class SentinelBatch(SentinelPhaseBinding):
    receipts: tuple[SentinelReceipt, ...]


class SentinelCheckpointReceipt(SentinelPhaseBinding):
    case_index: int = Field(ge=0)
    receipt: SentinelReceipt


class SentinelCaseClaim(SentinelPhaseBinding):
    case_index: int = Field(ge=0)


class SentinelCheckpointReport(SentinelPhaseBinding):
    receipt_digests: tuple[Digest, ...]
    outcomes: tuple[Outcome, ...]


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


def phase_binding(plan, run, phase, host_digest):
    return {
        "run_id": run,
        "phase": phase,
        "plan_digest": plan.digest,
        "host_contract_digest": host_digest,
    }


def _verify_receipt(plan, case, receipt):
    if (
        receipt.case_id != case.case_id
        or completion_binding(receipt.completion) != {"completion_sha256": case.completion_sha256}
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


def verified_batch(plan, run, phase, record, host_digest):
    batch = SentinelBatch.model_validate_json(canonical(record))
    binding = phase_binding(plan, run, phase, host_digest)
    if any(getattr(batch, key) != value for key, value in binding.items()):
        raise StateError("Sentinel receipts do not bind their run, phase, plan and host")
    if len(batch.receipts) != len(plan.cases):
        raise StateError("Sentinel phase lacks a receipt for every frozen control")
    for case, receipt in zip(plan.cases, batch.receipts, strict=True):
        _verify_receipt(plan, case, receipt)
    return batch


def verified_checkpoint_receipt(plan, binding, index, value):
    step = SentinelCheckpointReceipt.model_validate_json(canonical(value))
    if (
        index >= len(plan.cases)
        or index != step.case_index
        or any(getattr(step, key) != value for key, value in binding.items())
    ):
        raise StateError("Sentinel receipt does not bind its exact phase and ordered case")
    _verify_receipt(plan, plan.cases[index], step.receipt)
    return step


def verified_case_claim(plan, binding, index, value):
    if (
        plan.method != SENTINEL_CLAIMED
        or not 0 <= index < len(plan.cases)
        or SentinelCaseClaim.model_validate(value) != SentinelCaseClaim(**binding, case_index=index)
    ):
        raise StateError("Sentinel claim does not bind its exact phase and ordered case")


def checkpoint_report(plan, binding, receipts):
    if len(receipts) != len(plan.cases):
        raise StateError("Sentinel phase lacks a receipt for every frozen control")
    digests, outcomes = zip(*receipts, strict=True)
    return SentinelCheckpointReport(**binding, receipt_digests=digests, outcomes=outcomes)


def outcomes_passed(plan, outcomes):
    return tuple(case.expected for case in plan.cases) == tuple(outcomes)


def batch_passed(plan, batch):
    return outcomes_passed(plan, (receipt.outcome for receipt in batch.receipts))


def _phase_result(plan, report, outcomes):
    return {
        "run_id": report.run_id,
        "phase": report.phase,
        "state": "passed" if outcomes_passed(plan, outcomes) else "failed",
        "plan_digest": plan.digest,
        "report_digest": report.digest,
        "outcomes": {
            case.case_id: outcome for case, outcome in zip(plan.cases, outcomes, strict=True)
        },
    }


def prepare_sentinel(setup, tasks, cache, *, docker="docker"):
    from graybench.evaluation_campaign import prepare_judge

    binding, evaluate = prepare_judge(setup, tasks, cache, docker=docker)

    def evaluate_control(control):
        return evaluate(control.task_key, control.completion)

    return binding, evaluate_control


def evaluate_sentinel_receipt(protocol, plan, evaluate, control, index):
    case = plan.cases[index]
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
        return SentinelReceipt(**common, outcome=result.outcome, evidence=result.evidence)
    except Exception as exc:
        return SentinelReceipt(
            **common, outcome="infrastructure_error", error_type=type(exc).__name__
        )


def _append_phase(ledger, binding, mark, value):
    run, phase = binding["run_id"], binding["phase"]
    content = ledger._blob(value)
    ledger.db.execute(
        "INSERT INTO run_sentinel_events VALUES (?,?,?,?,?)",
        (run, phase, mark, now(), content),
    )
    ledger._event("sentinel_phase", run_id=run, phase=phase, mark=mark, content=content)


def _saved_checkpoint_report(ledger, scope):
    terminal = ledger.db.execute(
        "SELECT content FROM run_sentinel_events WHERE run_id=? AND phase=? AND mark='result'",
        scope,
    ).fetchone()
    if terminal is not None:
        return SentinelCheckpointReport.model_validate_json(
            canonical(ledger.blob(terminal["content"]))
        )
    return None


def unresolved_control(index):
    return {
        "state": "stopped",
        "reason": "unresolved_control",
        "case_index": index,
        "completed_controls": index,
    }


@contextmanager
def sentinel_worker_lock(ledger):
    # SQLite releases this lock on process exit without rolling back ledger commits.
    lock_path = ledger.path.with_name(ledger.path.name + ".sentinel-lock")
    with closing(sqlite3.connect(lock_path, timeout=0, isolation_level=None)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            yield False
        else:
            yield True


def interrupted_control(ledger, pending_index):
    """Inspect a possible unresolved claim without starting the judge runtime."""
    if pending_index() is None:
        return None
    with sentinel_worker_lock(ledger) as acquired:
        if not acquired:
            return {"state": "stopped", "reason": "sentinel_phase_busy"}
        index = pending_index()
        return unresolved_control(index) if index is not None else None


def _checkpoint_controls(ledger, plan, binding, scope, evaluate_one, max_controls):
    if report := _saved_checkpoint_report(ledger, scope):
        return _phase_result(plan, report, report.outcomes)
    index = ledger.db.execute(
        "SELECT COUNT(*) FROM run_sentinel_receipts WHERE run_id=? AND phase=?", scope
    ).fetchone()[0]
    for _ in range(max_controls or len(plan.cases)):
        with ledger.transaction():
            ledger.require_run_open(scope[0])
            if plan.method == SENTINEL_CLAIMED:
                if ledger.db.execute(
                    "SELECT 1 FROM run_sentinel_case_claims WHERE run_id=? AND phase=? "
                    "AND case_index=?",
                    (*scope, index),
                ).fetchone():
                    return {
                        "run_id": scope[0],
                        "phase": scope[1],
                        **unresolved_control(index),
                    }
                content = ledger._blob(
                    SentinelCaseClaim(**binding, case_index=index).model_dump(mode="json")
                )
                ledger.db.execute(
                    "INSERT INTO run_sentinel_case_claims VALUES (?,?,?,?,?)",
                    (*scope, index, now(), content),
                )
                ledger._event(
                    "sentinel_case_claimed",
                    run_id=scope[0],
                    phase=scope[1],
                    case_index=index,
                    content=content,
                )
        receipt = evaluate_one(index)
        step = SentinelCheckpointReceipt(**binding, case_index=index, receipt=receipt)
        with ledger.transaction():
            ledger.require_run_open(scope[0])
            content = ledger._blob(step.model_dump(mode="json"))
            ledger.db.execute(
                "INSERT INTO run_sentinel_receipts VALUES (?,?,?,?,?)",
                (*scope, index, now(), content),
            )
            ledger._event(
                "sentinel_receipt",
                run_id=scope[0],
                phase=scope[1],
                case_index=index,
                content=content,
            )
            if index + 1 == len(plan.cases):
                rows = ledger.db.execute(
                    "SELECT content FROM run_sentinel_receipts WHERE run_id=? AND phase=? "
                    "ORDER BY case_index",
                    scope,
                )
                report = checkpoint_report(
                    plan,
                    binding,
                    [(row[0], ledger.blob(row[0])["receipt"]["outcome"]) for row in rows],
                )
                _append_phase(ledger, binding, "result", report.model_dump(mode="json"))
                return _phase_result(plan, report, report.outcomes)
        index += 1
    return {
        "run_id": scope[0],
        "phase": scope[1],
        "state": "in_progress",
        "plan_digest": plan.digest,
        "completed_controls": index,
        "planned_controls": len(plan.cases),
    }


def _run_checkpointed(ledger, plan, binding, evaluate_one, max_controls):
    scope = (binding["run_id"], binding["phase"])
    if report := _saved_checkpoint_report(ledger, scope):
        return _phase_result(plan, report, report.outcomes)
    with sentinel_worker_lock(ledger) as acquired:
        if not acquired:
            return {
                "run_id": scope[0],
                "phase": scope[1],
                "state": "stopped",
                "reason": "sentinel_phase_busy",
            }
        return _checkpoint_controls(ledger, plan, binding, scope, evaluate_one, max_controls)


def run_sentinel(ledger, run, phase, controls, evaluate, *, max_controls=None):
    if phase not in {"before", "after"}:
        raise StateError("Unknown sentinel phase")
    controls = tuple(controls)
    protocol = ledger.protocol(run)
    context = ledger.context(run)
    plan = plan_from_context(protocol, context)
    if plan is None:
        raise StateError("Run has no frozen sentinel plan")
    checkpointed = plan.method in CHECKPOINTED_METHODS
    if max_controls is not None:
        if not checkpointed:
            raise StateError("Control limits require a checkpointed sentinel plan")
        if type(max_controls) is not int or max_controls < 1:
            raise StateError("Control limit must be a positive integer")
    if plan.cases != _roster(controls):
        raise StateError("Sentinel input differs from the frozen control roster")
    host_digest = sentinel_host(protocol, context)
    binding = phase_binding(plan, run, phase, host_digest)
    validate_host(context)
    for control in controls:
        reject_model_credential(protocol.model, control.model_dump(mode="json"), "sentinel control")

    with ledger.transaction():
        ledger.verify()
        ledger.require_run_open(run)
        status = ledger.sentinel_status(run)
        if not checkpointed and status[phase] != "pending":
            raise StateError("Sentinel phase already claimed")
        if status[phase] == "pending":
            if (
                phase == "before"
                and ledger.db.execute(
                    "SELECT 1 FROM attempts a JOIN samples s ON s.id=a.sample_id WHERE s.run_id=?",
                    (run,),
                ).fetchone()
            ):
                raise StateError("First sentinel must precede dispatch")
            if phase == "after":
                count = ledger.db.execute(
                    "SELECT COUNT(*) FROM judgments j JOIN samples s ON s.id=j.sample_id "
                    "WHERE s.run_id=? AND j.judge_digest=?",
                    (run, protocol.judge_digest),
                ).fetchone()[0]
                if (
                    count != len(protocol.task_keys) * protocol.repeats
                    or status["before"] != "passed"
                ):
                    raise StateError(
                        "Final sentinel requires all planned judgments and a passed first check"
                    )
            _append_phase(ledger, binding, "start", binding)

    def evaluate_one(index):
        receipt = evaluate_sentinel_receipt(protocol, plan, evaluate, controls[index], index)
        if checkpointed:
            _verify_receipt(plan, plan.cases[index], receipt)
            reject_model_credential(
                protocol.model, receipt.model_dump(mode="json"), "sentinel receipt"
            )
            validate_host(context)
        return receipt

    if checkpointed:
        return _run_checkpointed(ledger, plan, binding, evaluate_one, max_controls)

    receipts = tuple(evaluate_one(index) for index in range(len(controls)))
    batch = SentinelBatch(**binding, receipts=receipts)
    record = batch.model_dump(mode="json")
    verified_batch(plan, run, phase, record, host_digest)
    reject_model_credential(protocol.model, record, "sentinel receipts")
    validate_host(context)
    with ledger.transaction():
        ledger.require_run_open(run)
        _append_phase(ledger, binding, "result", record)
    return _phase_result(plan, batch, tuple(receipt.outcome for receipt in receipts))
