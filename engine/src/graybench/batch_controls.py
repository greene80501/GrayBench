"""Verify frozen before and after judge controls and derive a development batch score."""

import sqlite3
from collections import Counter
from contextlib import closing

from graybench.batch_metadata import read_batch_metadata
from graybench.batch_results import BatchImportedResults, completed_batch_import
from graybench.campaign_sentinel import (
    SENTINEL_CHECKPOINTED,
    SentinelCheckpointReceipt,
    _roster,
    evaluate_sentinel_receipt,
    outcomes_passed,
    phase_binding,
    plan_from_context,
    prepare_sentinel,
    sentinel_host,
    verified_checkpoint_receipt,
)
from graybench.campaign_setup import validate_host
from graybench.contracts import reject_model_credential
from graybench.identity import canonical
from graybench.ledger import StateError, now
from graybench.protected_campaign import ProtectedCampaignSetup
from graybench.provenance import source_manifest

SCORED_OUTCOMES = frozenset({"pass", "fail", "candidate_error", "timeout"})


class BatchControlProgress:
    """The same ordered control checks are used at execution and during ledger replay."""

    def __init__(self, registration):
        self.protocol = registration.protocol.evaluation
        self.run_id = registration.roster.run_id
        self.context = registration.control_context
        self.plan = plan_from_context(self.protocol, self.context)
        if self.plan is None or self.plan.method != SENTINEL_CHECKPOINTED:
            raise StateError("Batch scoring requires checkpointed pass and fail controls")
        reject_model_credential(self.protocol.model, self.context, "batch control context")
        self.host_digest = sentinel_host(self.protocol, self.context)
        self.outcomes = {"before": [], "after": []}

    def binding(self, phase):
        return phase_binding(self.plan, self.run_id, phase, self.host_digest)

    def state(self, phase):
        outcomes = self.outcomes[phase]
        if not outcomes:
            return "pending"
        if len(outcomes) != len(self.plan.cases):
            return "in_progress"
        return "passed" if outcomes_passed(self.plan, outcomes) else "failed"

    def require_before(self):
        if self.state("before") != "passed":
            raise StateError("Batch dispatch requires every before control to pass")

    def record(self, phase, index, value):
        if index != len(self.outcomes[phase]):
            raise StateError("Batch control receipts must follow their frozen order")
        if phase == "after":
            self.require_before()
        step = verified_checkpoint_receipt(self.plan, self.binding(phase), index, value)
        reject_model_credential(self.protocol.model, value, "batch control evidence")
        self.outcomes[phase].append(step.receipt.outcome)


def read_batch_controls(journal, registration):
    progress = BatchControlProgress(registration)
    rows = journal.ledger.db.execute(
        "SELECT phase,case_index,content FROM batch_control_receipts WHERE run_id=? "
        "ORDER BY CASE phase WHEN 'before' THEN 0 ELSE 1 END,case_index",
        (registration.roster.run_id,),
    )
    for row in rows:
        progress.record(row["phase"], row["case_index"], journal.ledger.blob(row["content"]))
    return progress


def require_batch_dispatch(journal, registration):
    if registration.control_context is not None:
        journal.ledger.verify()
        read_batch_controls(journal, registration).require_before()
        validate_host(registration.control_context)


def _completed_judgments(journal, registration):
    ledger = journal.ledger
    run_id = registration.roster.run_id
    imported_row = ledger.db.execute(
        "SELECT content FROM batch_result_imports WHERE run_id=?", (run_id,)
    ).fetchone()
    if imported_row is None:
        return None
    imported = BatchImportedResults.model_validate_json(canonical(ledger.blob(imported_row[0])))
    expected = {slot.item.key for shard in imported.shards for slot in shard.items}
    judgments = dict(
        ledger.db.execute(
            "SELECT item_key,outcome FROM batch_judgment_steps WHERE run_id=? AND stage='recorded'",
            (run_id,),
        )
    )
    if judgments.keys() != expected or not set(judgments.values()) <= SCORED_OUTCOMES:
        return None
    try:
        current = completed_batch_import(
            registration,
            (journal.results(run_id, shard.index) for shard in registration.roster.shards),
        )
    except ValueError:
        return None
    return judgments if current == imported else None


class BatchControls:
    """Run each predeclared control once per phase, checkpointing between invocations."""

    def __init__(self, journal, run_id, setup, controls, cache, *, docker="docker"):
        self.journal = journal
        self.ledger = journal.ledger
        self.registration = journal._registration(run_id)
        self.run_id = run_id
        self.controls = tuple(controls)
        progress = BatchControlProgress(self.registration)
        self.context = progress.context
        if canonical(self.context["setup"]) != canonical(setup.model_dump(mode="json")):
            raise StateError("Batch control setup differs from frozen context")
        if _roster(self.controls) != progress.plan.cases:
            raise StateError("Batch controls differ from the frozen roster")
        validate_host(self.context)
        tasks = setup.tasks if isinstance(setup, ProtectedCampaignSetup) else setup.tasks(cache)
        binding, self.evaluate = prepare_sentinel(setup, tasks, cache, docker=docker)
        if binding["judges"] != progress.plan.judges:
            raise StateError("Batch controls use a different judge")

    def step(self, phase):
        if phase not in {"before", "after"}:
            raise StateError("Unknown batch control phase")
        lock_path = self.ledger.path.with_name(self.ledger.path.name + ".sentinel-lock")
        with closing(sqlite3.connect(lock_path, isolation_level=None, timeout=0)) as lock:
            try:
                lock.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise
                return {"state": "stopped", "reason": "sentinel_phase_busy"}
            return self._check_one(phase)

    def _check_one(self, phase):
        with self.ledger.transaction():
            self.ledger.verify()
            progress = read_batch_controls(self.journal, self.registration)
            state = progress.state(phase)
            if state in {"passed", "failed"}:
                return {"state": state, "completed_controls": len(progress.outcomes[phase])}
            if (
                phase == "after"
                and state == "pending"
                and (
                    progress.state("before") != "passed"
                    or _completed_judgments(self.journal, self.registration) is None
                )
            ):
                raise StateError("After controls require all planned judgments and before controls")
        index = len(progress.outcomes[phase])
        validate_host(self.context)
        receipt = evaluate_sentinel_receipt(
            progress.protocol,
            progress.plan,
            self.evaluate,
            self.controls[index],
            index,
        )
        validate_host(self.context)
        step = SentinelCheckpointReceipt(
            **progress.binding(phase), case_index=index, receipt=receipt
        ).model_dump(mode="json")
        with self.ledger.transaction():
            # Late provider evidence may have arrived while the sandbox was running.
            if (
                phase == "after"
                and index == 0
                and (_completed_judgments(self.journal, self.registration) is None)
            ):
                raise StateError("After controls require all planned judgments and before controls")
            progress.record(phase, index, step)
            content = self.ledger._blob(step)
            self.ledger.db.execute(
                "INSERT INTO batch_control_receipts VALUES (?,?,?,?,?)",
                (self.run_id, phase, index, content, now()),
            )
            self.ledger._event(
                "batch_control_receipt",
                run_id=self.run_id,
                phase=phase,
                case_index=index,
                content=content,
            )
        return {"state": progress.state(phase), "completed_controls": index + 1}


def batch_score(journal, run_id):
    """Rebuild a guarded development score from one read-only ledger snapshot."""
    db = journal.ledger.db
    if db.in_transaction:
        return _score_snapshot(journal, run_id)
    db.execute("BEGIN")
    try:
        report = _score_snapshot(journal, run_id)
        db.execute("COMMIT")
        return report
    except BaseException:
        db.execute("ROLLBACK")
        raise


def _score_snapshot(journal, run_id):
    integrity = journal.ledger.verify()
    registration = journal._registration(run_id)
    protocol = registration.protocol.evaluation
    report = {
        "run_id": run_id,
        "chain_head": integrity["chain_head"],
        "registration_digest": registration.digest,
        "protocol_digest": registration.protocol.digest,
        "roster_digest": registration.roster.digest,
        "model": protocol.model.model,
        "track": protocol.track,
        "batch_route": registration.protocol.generation.route,
        "planned": len(protocol.task_keys) * protocol.repeats,
        "score_status": "unscored",
        "pass_at_1": None,
        "publication_eligible": False,
    }
    if registration.control_context is None:
        return {**report, "score_blockers": ["control_plan_missing"]}
    progress = read_batch_controls(journal, registration)
    states = {phase: progress.state(phase) for phase in ("before", "after")}
    blocked = [f"{phase}_controls_{state}" for phase, state in states.items() if state != "passed"]
    if protocol.analysis_digest != source_manifest()["digest"]:
        blocked.append("analysis_source_mismatch")
    if registration.protocol.generation.model_metadata_policy is not None:
        metadata = [
            {"shard": shard.index, **read_batch_metadata(journal, registration, shard.index)}
            for shard in registration.roster.shards
        ]
        report["provider_metadata"] = metadata
        report["metadata_verification_scope"] = "provider_reported_metadata"
        if any(info["state"] == "changed" for info in metadata):
            blocked.append("provider_model_metadata_changed")
        if any(info["state"] == "unresolved" for info in metadata):
            blocked.append("provider_model_metadata_unresolved")
    judgments = _completed_judgments(journal, registration)
    if judgments is None:
        blocked.append("batch_judgments_incomplete_or_unresolved")
    report.update(control_plan_digest=progress.plan.digest, controls=states, score_blockers=blocked)
    if not blocked:
        passes = Counter(
            item.task_key
            for shard in registration.roster.shards
            for item in shard.items
            if judgments[item.key] == "pass"
        )
        report.update(
            score_status="development_only",
            pass_at_1=sum(outcome == "pass" for outcome in judgments.values()) / len(judgments),
            per_task=[
                {"task_key": key, "passes": passes[key], "samples": protocol.repeats}
                for key in protocol.task_keys
            ],
        )
    return report
