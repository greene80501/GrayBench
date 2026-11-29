"""Replayable bindings from a paired batch roster to a provider job."""

import re
from hashlib import sha256
from typing import Literal, NamedTuple
from urllib.parse import quote

from pydantic import Field

from graybench.batch_plan import BatchRoster, batch_payload, build_batch_roster
from graybench.contracts import BatchProtocol, Contract, PreparedRequest, reject_model_credential
from graybench.identity import canonical
from graybench.transport import parse_provider_json

BATCH_TABLES = ("batch_registrations", "batch_job_steps")
BATCH_EVENTS = {
    "batch_registered",
    "batch_creation_claimed",
    "batch_creation_accepted",
}
MAX_JOB_RECEIPT_BYTES = 64 * 1024 * 1024


class BatchRegistration(Contract):
    protocol: BatchProtocol
    roster: BatchRoster
    requests: dict[str, PreparedRequest]

    def verify_roster(self) -> None:
        expected = build_batch_roster(self.protocol, self.requests, run_id=self.roster.run_id)
        if self.roster != expected:
            raise ValueError("Batch registration differs from the frozen roster")

    def shard(self, index):
        if type(index) is not int or not 0 <= index < len(self.roster.shards):
            raise ValueError("Unknown batch shard")
        return self.roster.shards[index]


class BatchCreateRequest(NamedTuple):
    path: str
    body: bytes


class BatchCreationClaim(Contract):
    path: str
    body_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    body_bytes: int = Field(gt=0)
    input_file_id: str | None
    file_read_sha256: str | None


class BatchAcceptance(Contract):
    method: Literal["POST", "GET"]
    path: str
    http_status: int = Field(ge=200, lt=300)
    body: str = Field(min_length=1, max_length=MAX_JOB_RECEIPT_BYTES)


def bind_creation(
    registration: BatchRegistration,
    index: int,
    *,
    input_file_id: str | None,
    file_read_sha256: str | None,
) -> tuple[BatchCreateRequest, BatchCreationClaim]:
    shard = registration.shard(index)
    protocol = registration.protocol
    if protocol.generation.route == "openai-chat-jsonl-v1":
        if (
            not isinstance(input_file_id, str)
            or not re.fullmatch(r"file-[A-Za-z0-9_-]{1,200}", input_file_id)
            or file_read_sha256 != shard.input_sha256
        ):
            raise ValueError("OpenAI creation requires a verified uploaded file")
        path = "/batches"
        body = canonical(
            {
                "completion_window": "24h",
                "endpoint": "/v1/chat/completions",
                "input_file_id": input_file_id,
                "metadata": {"graybench_job": shard.name, "input_sha256": shard.input_sha256},
            }
        )
    else:
        if input_file_id is not None or file_read_sha256 is not None:
            raise ValueError("Gemini inline submissions use the frozen input body")
        model_name = quote(protocol.evaluation.model.model.removeprefix("models/"), safe="")
        path = f"/models/{model_name}:batchGenerateContent"
        body = batch_payload(
            protocol, registration.roster, registration.requests, shard_index=index
        )
    return (
        BatchCreateRequest(path, body),
        BatchCreationClaim(
            path=path,
            body_bytes=len(body),
            body_sha256=sha256(body).hexdigest(),
            input_file_id=input_file_id,
            file_read_sha256=file_read_sha256,
        ),
    )


def poll_path(registration: BatchRegistration, job_id: str) -> str:
    openai = registration.protocol.generation.route == "openai-chat-jsonl-v1"
    pattern = r"batch_[A-Za-z0-9_-]{1,200}" if openai else r"batches/[A-Za-z0-9_-]{1,200}"
    if type(job_id) is not str or not re.fullmatch(pattern, job_id):
        raise ValueError("Malformed provider batch ID")
    return f"/batches/{job_id}" if openai else f"/{job_id}"


def bound_batch_id(
    registration: BatchRegistration,
    index: int,
    claim: BatchCreationClaim,
    acceptance: BatchAcceptance,
) -> str:
    """Validate a direct POST acknowledgment or a recovered job GET."""
    raw = acceptance.body.encode("utf-8")
    if len(raw) > MAX_JOB_RECEIPT_BYTES:
        raise ValueError("Provider receipt exceeds the batch limit")
    model_spec = registration.protocol.evaluation.model
    reject_model_credential(model_spec, acceptance.body, "batch receipt")
    try:
        value = parse_provider_json(acceptance.body)
    except (ValueError, RecursionError):
        raise ValueError("Invalid batch receipt JSON") from None
    reject_model_credential(model_spec, value, "batch receipt")
    if type(value) is not dict or type(value.get("metadata")) is not dict:
        raise ValueError("Invalid batch receipt")
    shard = registration.shard(index)
    metadata = value["metadata"]
    protocol = registration.protocol
    if protocol.generation.route == "openai-chat-jsonl-v1":
        job_id = value.get("id")
        if (
            value.get("object") != "batch"
            or value.get("input_file_id") != claim.input_file_id
            or value.get("endpoint") != "/v1/chat/completions"
            or value.get("completion_window") != "24h"
            or metadata.get("graybench_job") != shard.name
            or metadata.get("input_sha256") != shard.input_sha256
        ):
            raise ValueError("OpenAI receipt does not match the frozen batch")
    else:
        job_id = value.get("name")
        model = protocol.evaluation.model.model.removeprefix("models/")
        if (
            metadata.get("name") != job_id
            or metadata.get("displayName") != shard.name
            or metadata.get("model") != f"models/{model}"
        ):
            raise ValueError("Gemini receipt does not match the frozen batch")
    status_path = poll_path(registration, job_id)
    expected_path = claim.path if acceptance.method == "POST" else status_path
    if acceptance.path != expected_path:
        raise ValueError("Provider receipt path does not match the frozen batch")
    return job_id


class BatchReplay:
    """Check lifecycle order when the shared ledger replays its event chain."""

    def __init__(self, db):
        self.db = db
        self.registrations = {}
        self.claims = {}
        self.accepted = set()
        self.job_ids = set()

    def _artifact(self, content):
        artifact = self.db.execute(
            "SELECT content FROM blobs WHERE digest=?", (content,)
        ).fetchone()
        if artifact is None:
            raise ValueError("Missing batch artifact")
        return artifact[0]

    def record(self, event, records):
        run_id = event["run_id"]
        kind = event["kind"]
        if kind == "batch_registered":
            record = records["batch_registrations"][0]
            registration = BatchRegistration.model_validate_json(self._artifact(record["content"]))
            if run_id in self.registrations or run_id != registration.roster.run_id:
                raise ValueError("Invalid batch registration order or identity")
            registration.verify_roster()
            self.registrations[run_id] = registration
            return

        index = event["shard_index"]
        key = (run_id, index)
        registration = self.registrations.get(run_id)
        if registration is None:
            raise ValueError("Batch step precedes roster registration")
        row = records["batch_job_steps"][0]
        payload = self._artifact(row["content"])
        if kind == "batch_creation_claimed":
            if key in self.claims:
                raise ValueError("Batch job has a duplicate submission claim")
            claim = BatchCreationClaim.model_validate_json(payload)
            _, expected = bind_creation(
                registration,
                index,
                input_file_id=claim.input_file_id,
                file_read_sha256=claim.file_read_sha256,
            )
            if claim != expected or row["provider_job_id"] is not None:
                raise ValueError("Batch creation claim differs from the frozen request")
            self.claims[key] = claim
            return

        if key not in self.claims or key in self.accepted:
            raise ValueError("Batch acceptance lacks a unique prior creation claim")
        acceptance = BatchAcceptance.model_validate_json(payload)
        job_id = bound_batch_id(registration, index, self.claims[key], acceptance)
        if job_id != row["provider_job_id"]:
            raise ValueError("Batch acceptance differs from its recorded provider job")
        if job_id in self.job_ids:
            raise ValueError("Provider batch ID is bound to multiple jobs")
        self.accepted.add(key)
        self.job_ids.add(job_id)
