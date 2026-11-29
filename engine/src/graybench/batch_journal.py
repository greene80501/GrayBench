"""Commit batch creation intent once and retain the verified job ID for recovery."""

from hashlib import sha256

from graybench.batch_evidence import (
    BatchAcceptance,
    BatchCreateRequest,
    BatchCreationClaim,
    BatchPoll,
    BatchRegistration,
    bind_creation,
    bound_batch_id,
    inspect_batch_poll,
    poll_path,
)
from graybench.contracts import MAX_BATCH_RECEIPT_BYTES
from graybench.ledger import Ledger, StateError, now
from graybench.providers import adapter
from graybench.transport import Transport, _escaped_json_contains_credential


class BatchJournal:
    def __init__(self, ledger: Ledger):
        self.ledger = ledger

    def register(self, protocol, roster, requests) -> None:
        registration = BatchRegistration(protocol=protocol, roster=roster, requests=requests)
        registration.verify_roster()
        run_id = roster.run_id
        with self.ledger.transaction():
            if self.ledger.db.execute("SELECT 1 FROM runs WHERE id=?", (run_id,)).fetchone():
                raise StateError("Batch roster cannot reuse a synchronous run ID")
            prior = self.ledger.db.execute(
                "SELECT content FROM batch_registrations WHERE run_id=?", (run_id,)
            ).fetchone()
            if prior is not None:
                if prior["content"] != registration.digest:
                    raise StateError("Batch run ID is already bound to a different roster")
                return
            content = self.ledger._blob(registration.model_dump(mode="json"))
            self.ledger.db.execute(
                "INSERT INTO batch_registrations VALUES (?,?,?)", (run_id, content, now())
            )
            self.ledger._event("batch_registered", run_id=run_id, content=content)

    def _registration(self, run_id: str) -> BatchRegistration:
        row = self.ledger.db.execute(
            "SELECT r.content, b.content AS registry FROM batch_registrations r "
            "JOIN blobs b ON r.content=b.digest WHERE r.run_id=?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise StateError("Batch roster is not registered")
        registration = BatchRegistration.model_validate_json(row["registry"])
        if registration.digest != row["content"] or registration.roster.run_id != run_id:
            raise StateError("Batch registration digest or run identity differs")
        return registration

    def _step(self, run_id, index, stage):
        return self.ledger.db.execute(
            "SELECT * FROM batch_job_steps WHERE run_id=? AND shard_index=? AND stage=?",
            (run_id, index, stage),
        ).fetchone()

    def _append(self, run_id, index, stage, artifact, job_id=None):
        content = self.ledger._blob(artifact.model_dump(mode="json"))
        self.ledger.db.execute(
            "INSERT INTO batch_job_steps VALUES (?,?,?,?,?,?)",
            (run_id, index, stage, content, job_id, now()),
        )
        self.ledger._event(
            f"batch_creation_{stage}", run_id=run_id, shard_index=index, content=content
        )

    def claim_creation(
        self,
        run_id: str,
        index: int,
        *,
        input_file_id: str | None = None,
        verified_file_bytes: bytes | None = None,
    ) -> BatchCreateRequest:
        """Return a create request only after exclusive intent commits."""
        if verified_file_bytes is not None and type(verified_file_bytes) is not bytes:
            raise StateError("Verified uploaded file evidence must be exact bytes")
        readback = (
            sha256(verified_file_bytes).hexdigest() if verified_file_bytes is not None else None
        )
        with self.ledger.transaction():
            registration = self._registration(run_id)
            registration.shard(index)
            if self._step(run_id, index, "claimed") is not None:
                raise StateError("Batch creation is already claimed")
            try:
                create, claim = bind_creation(
                    registration, index, input_file_id=input_file_id, file_read_sha256=readback
                )
            except ValueError as exc:
                raise StateError(str(exc)) from exc
            self._append(run_id, index, "claimed", claim)
        return create

    def record_acceptance(
        self,
        run_id: str,
        index: int,
        *,
        method: str,
        path: str,
        http_status: int,
        body: bytes,
    ) -> None:
        """Bind the operation from a direct creation or read-only job response."""
        if type(body) is not bytes or len(body) > MAX_BATCH_RECEIPT_BYTES:
            raise StateError("Invalid batch acceptance body")
        try:
            acceptance = BatchAcceptance(
                method=method, path=path, http_status=http_status, body=body.decode("utf-8")
            )
        except ValueError as exc:
            raise StateError("Invalid batch acceptance receipt") from exc
        with self.ledger.transaction():
            registration = self._registration(run_id)
            registration.shard(index)
            claimed = self._step(run_id, index, "claimed")
            if claimed is None:
                raise StateError("Batch acceptance requires a prior creation claim")
            claim = BatchCreationClaim.model_validate(self.ledger.blob(claimed["content"]))
            try:
                job_id = bound_batch_id(registration, index, claim, acceptance)
            except ValueError as exc:
                raise StateError(str(exc)) from exc
            prior = self._step(run_id, index, "accepted")
            if prior is not None:
                if prior["content"] != acceptance.digest:
                    raise StateError("Batch acceptance receipt is already recorded")
                return
            if self.ledger.db.execute(
                "SELECT 1 FROM batch_job_steps WHERE provider_job_id=?", (job_id,)
            ).fetchone():
                raise StateError("Provider batch ID is already registered")
            self._append(run_id, index, "accepted", acceptance, job_id)

    def poll(self, run_id: str, index: int, transport: Transport) -> dict:
        """Perform one bounded GET on the accepted job and retain its capture."""
        registration = self._registration(run_id)
        current = self.status(run_id, index)
        if current["state"] != "accepted":
            raise StateError("Batch polling requires an accepted job ID")
        model = registration.protocol.evaluation.model
        if transport.spec != model:
            raise StateError("Polling transport differs from the frozen model")
        if transport.max_response_bytes != registration.protocol.generation.max_response_bytes:
            raise StateError("Polling transport differs from the frozen batch response limit")
        if current.get("terminal"):
            return current

        shard = registration.shard(index)
        request = registration.requests[shard.items[0].task_key]
        if (
            request.public_headers is None
            or request.credential_header_names is None
            or request.adapter_code_digest is None
        ):
            raise StateError("Batch polling requires frozen request headers and adapter code")
        http_status, evidence = transport._exchange(
            "GET",
            current["poll_path"],
            None,
            adapter(model.adapter),
            request.public_headers,
            request.credential_header_names,
            request.adapter_code_digest,
        )
        raw = evidence["response_body"]
        if raw is not None and (
            sha256(raw.encode("utf-8")).hexdigest() != evidence.get("decoded_body_sha256")
            or _escaped_json_contains_credential(raw, transport.secret)
        ):
            evidence.update(
                response_body=None,
                error_type="CredentialEcho",
                error="Batch poll response contained a credential",
            )
        capture = BatchPoll(http_status=http_status, evidence=evidence)
        with self.ledger.transaction():
            claimed = self._step(run_id, index, "claimed")
            if claimed is None:
                raise StateError("Batch poll lacks its frozen creation claim")
            claim = BatchCreationClaim.model_validate(self.ledger.blob(claimed["content"]))
            observation = inspect_batch_poll(registration, index, claim, current["job_id"], capture)
            ordinal = self.ledger.db.execute(
                "SELECT COALESCE(max(ordinal),0)+1 FROM batch_polls "
                "WHERE run_id=? AND shard_index=?",
                (run_id, index),
            ).fetchone()[0]
            content = self.ledger._blob(capture.model_dump(mode="json"))
            projection = self.ledger._blob(observation.model_dump(mode="json"))
            self.ledger.db.execute(
                "INSERT INTO batch_polls VALUES (?,?,?,?,?,?)",
                (run_id, index, ordinal, content, projection, now()),
            )
            self.ledger._event(
                "batch_polled", run_id=run_id, shard_index=index, ordinal=ordinal, content=content
            )
        return self.status(run_id, index)

    def terminal_poll(self, run_id: str, index: int) -> BatchPoll:
        """Retrieve the first compatible terminal capture for result verification."""
        status = self.status(run_id, index)
        receipt = status.get("terminal_receipt")
        if not receipt:
            raise StateError("Batch does not have a consistent terminal receipt")
        return BatchPoll.model_validate(self.ledger.blob(receipt))

    def _poll_status(self, run_id: str, index: int) -> dict:
        # Read-only historical ledgers may predate this table.
        table = self.ledger.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_polls'"
        ).fetchone()
        if table is None:
            return {}
        rows = self.ledger.db.execute(
            "SELECT content,observation FROM batch_polls "
            "WHERE run_id=? AND shard_index=? ORDER BY ordinal",
            (run_id, index),
        ).fetchall()
        if not rows:
            return {}
        latest = None
        terminal = {}
        for row in rows:
            observation = self.ledger.blob(row["observation"])
            if observation["kind"] == "observed":
                latest = observation
            if observation["terminal"]:
                terminal.setdefault(row["observation"], (row["content"], observation))
        state = {
            "provider_state": latest["provider_state"] if latest is not None else None,
            "terminal": bool(terminal),
            "poll_count": len(rows),
            "last_poll": self.ledger.blob(rows[-1]["observation"]),
        }
        if len(terminal) > 1:
            state.update(provider_state=None, terminal_conflict=True)
        elif terminal:
            receipt, observed = next(iter(terminal.values()))
            state.update(provider_state=observed["provider_state"], terminal_receipt=receipt)
        return state

    def status(self, run_id: str, index: int) -> dict:
        registration = self._registration(run_id)
        registration.shard(index)
        rows = self.ledger.db.execute(
            "SELECT stage, provider_job_id FROM batch_job_steps WHERE run_id=? AND shard_index=?",
            (run_id, index),
        )
        steps = dict(rows)
        if "accepted" in steps:
            job_id = steps["accepted"]
            return {
                "state": "accepted",
                "job_id": job_id,
                "poll_path": poll_path(registration, job_id),
                **self._poll_status(run_id, index),
            }
        return {"state": "submission_unconfirmed" if "claimed" in steps else "ready"}
