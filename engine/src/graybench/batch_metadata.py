"""Capture provider-reported model metadata around each batch job."""

import sqlite3
from contextlib import closing, contextmanager

from graybench.batch_evidence import BatchRead, verify_batch_read
from graybench.contracts import Observation
from graybench.identity import canonical
from graybench.ledger import StateError, now
from graybench.model_discovery import discovery_identity
from graybench.providers import adapter, model_metadata_path, prepared_discovery
from graybench.transport import parse_provider_json


def batch_metadata_path(registration, index):
    if registration.protocol.generation.model_metadata_policy is None:
        raise StateError("This batch has no frozen model metadata policy")
    model = registration.protocol.evaluation.model
    path = model_metadata_path(model)
    operations, headers, credentials = prepared_discovery(model, adapter(model.adapter))
    request = registration.requests[registration.shard(index).items[0].task_key]
    if (
        operations != (("GET", path, None),)
        or headers != request.public_headers
        or not credentials
        or credentials != request.credential_header_names
    ):
        raise StateError("Batch metadata read differs from the frozen provider request")
    return path


@contextmanager
def batch_metadata_lock(ledger, registration, index):
    if registration.protocol.generation.model_metadata_policy is None:
        yield
        return
    registration.shard(index)
    name = f"{ledger.path.name}.{registration.roster.run_id}.{index}.model-lock"
    with closing(
        sqlite3.connect(ledger.path.with_name(name), timeout=0, isolation_level=None)
    ) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            raise StateError("Batch shard metadata or creation is already in progress") from exc
        yield


def _metadata_identity(registration, index, capture):
    path = batch_metadata_path(registration, index)
    raw = verify_batch_read(registration, index, path, capture)
    if capture.http_status != 200 or raw is None or "error" in capture.evidence:
        return None
    try:
        value = parse_provider_json(raw)
        canonical(value)
        observed = Observation(name=path, status="observed", value=value, evidence=capture.evidence)
        result = discovery_identity(registration.protocol.evaluation.model, [observed])
    except (ValueError, TypeError, RecursionError):
        return None
    return result["digest"] if result["status"] == "observed" else None


class BatchMetadataProgress:
    """Project the first usable observation per phase from ordered HTTP captures."""

    def __init__(self, registration, index):
        self.registration = registration
        self.index = index
        self.counts = {"before": 0, "after": 0}
        self.identities = {"before": None, "after": None}
        self.terminal_receipt = None

    def read(self, phase, ordinal, value, digest, terminal_receipt):
        if ordinal != self.counts[phase] + 1 or self.identities[phase] is not None:
            raise StateError("Batch metadata observation is out of order")
        if phase == "after":
            self.require_before()
            if terminal_receipt is None or self.terminal_receipt not in (None, terminal_receipt):
                raise StateError("Batch after metadata differs from its terminal receipt")
            self.terminal_receipt = terminal_receipt
        elif terminal_receipt is not None:
            raise StateError("Batch before metadata cannot refer to a terminal receipt")
        capture = BatchRead.model_validate(value)
        if digest != _metadata_identity(self.registration, self.index, capture):
            raise StateError("Batch metadata identity differs from the saved HTTP response")
        self.counts[phase] = ordinal
        self.identities[phase] = digest

    def require_before(self):
        if self.identities["before"] is None:
            raise StateError("Batch creation requires observed before model metadata")

    def status(self, terminal_receipt):
        before, after = self.identities["before"], self.identities["after"]
        state = "unresolved"
        if before is not None and after is not None and terminal_receipt == self.terminal_receipt:
            state = "stable_observed" if before == after else "changed"
        return {
            "state": state,
            **{
                phase: (
                    "observed"
                    if self.identities[phase] is not None
                    else "unavailable"
                    if self.counts[phase]
                    else "pending"
                )
                for phase in self.counts
            },
            "before_identity": before,
            "after_identity": after,
            "terminal_receipt": self.terminal_receipt,
        }


def _progress(journal, registration, index):
    result = BatchMetadataProgress(registration, index)
    rows = journal.ledger.db.execute(
        "SELECT phase,ordinal,terminal_receipt,content,identity_digest "
        "FROM batch_model_observations WHERE run_id=? AND shard_index=? "
        "ORDER BY CASE phase WHEN 'before' THEN 0 ELSE 1 END,ordinal",
        (registration.roster.run_id, index),
    )
    for row in rows:
        result.read(
            row["phase"],
            row["ordinal"],
            journal.ledger.blob(row["content"]),
            row["identity_digest"],
            row["terminal_receipt"],
        )
    return result


def require_batch_metadata_before(journal, registration, index):
    if registration.protocol.generation.model_metadata_policy is not None:
        _progress(journal, registration, index).require_before()


def read_batch_metadata(journal, registration, index):
    terminal = journal.status(registration.roster.run_id, index).get("terminal_receipt")
    return _progress(journal, registration, index).status(terminal)


def observe_batch_model(journal, run_id, index, phase, transport):
    """Perform a bounded authenticated GET in a frozen job phase."""
    if phase not in {"before", "after"}:
        raise StateError("Unknown batch model metadata phase")
    registration = journal._registration(run_id)
    path = batch_metadata_path(registration, index)
    ledger = journal.ledger
    with batch_metadata_lock(ledger, registration, index):
        ledger.verify()
        terminal = None
        if phase == "before":
            if journal._step(run_id, index, "claimed") is not None:
                raise StateError("Before model metadata must precede batch creation")
        else:
            terminal = journal.status(run_id, index).get("terminal_receipt")
            if terminal is None:
                raise StateError("After model metadata requires a consistent terminal receipt")
        progress = _progress(journal, registration, index)
        if progress.identities[phase] is not None:
            return progress.status(terminal)
        if phase == "after":
            progress.require_before()
        capture = journal._read(registration, index, path, transport)
        digest = _metadata_identity(registration, index, capture)
        with ledger.transaction():
            ordinal = progress.counts[phase] + 1
            value = capture.model_dump(mode="json")
            progress.read(phase, ordinal, value, digest, terminal)
            content = ledger._blob(value)
            ledger.db.execute(
                "INSERT INTO batch_model_observations VALUES (?,?,?,?,?,?,?,?)",
                (run_id, index, phase, ordinal, terminal, content, digest, now()),
            )
            ledger._event(
                "batch_model_observed",
                run_id=run_id,
                shard_index=index,
                phase=phase,
                ordinal=ordinal,
                content=content,
            )
        return read_batch_metadata(journal, registration, index)
