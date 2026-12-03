"""Replay OpenAI Batch upload and readback evidence against the registered input."""

import re
from functools import cached_property
from hashlib import sha256

from graybench.batch_evidence import BatchRead, _verify_batch_exchange
from graybench.batch_plan import openai_upload
from graybench.transport import parse_provider_json


class OpenAIInputProgress:
    def __init__(self, registration, index):
        self.registration = registration
        self.index = index
        self.shard = registration.shard(index)
        self.steps = 0
        self.file_id = None
        self.verified = False
        self.conflict = False

    @cached_property
    def upload(self):
        return openai_upload(
            self.registration.protocol,
            self.registration.roster,
            self.registration.requests,
            self.index,
        )

    def claim(self) -> dict:
        return {
            "encoding": "graybench-openai-multipart-v1",
            "input": self.upload.descriptor,
            "content_type": self.upload.content_type,
            "content_bytes": len(self.upload.content),
            "content_sha256": sha256(self.upload.content).hexdigest(),
        }

    @property
    def path(self) -> str:
        if self.file_id is None:
            raise ValueError("OpenAI input read requires a bound file ID")
        return f"/files/{self.file_id}/content"

    def status(self) -> dict:
        if self.file_id is None:
            return {"state": "upload_unconfirmed" if self.steps else "ready"}
        return {
            "state": (
                "input_conflict"
                if self.conflict
                else "input_verified"
                if self.verified
                else "uploaded"
            ),
            "file_id": self.file_id,
        }

    def require_verified(self, file_id, digest) -> None:
        if (
            not self.verified
            or self.conflict
            or self.file_id != file_id
            or self.shard.input_sha256 != digest
        ):
            raise ValueError("OpenAI Batch submission requires a verified provider upload")

    def record(self, ordinal: int, stage: str, artifact: dict) -> None:
        if ordinal != self.steps + 1:
            raise ValueError("OpenAI input step order differs from its ledger")
        if stage == "claimed":
            if self.steps or artifact != self.claim():
                raise ValueError("OpenAI upload claim differs from its frozen multipart request")
        elif stage == "uploaded":
            if self.steps != 1:
                raise ValueError("OpenAI upload capture requires a unique prior claim")
            capture = BatchRead.model_validate(artifact)
            raw = _verify_batch_exchange(
                self.registration, self.index, "POST", "/files", None, capture, upload=self.upload
            )
            self.file_id = self._file_id(capture, raw)
        elif stage == "read":
            capture = BatchRead.model_validate(artifact)
            raw = _verify_batch_exchange(
                self.registration, self.index, "GET", self.path, None, capture
            )
            if capture.http_status == 200 and raw is not None and "error" not in capture.evidence:
                if sha256(raw.encode("utf-8")).hexdigest() == self.shard.input_sha256:
                    self.verified = True
                else:
                    self.conflict = True
        else:
            raise ValueError("Unknown OpenAI input step")
        self.steps = ordinal

    def _file_id(self, capture, raw) -> str | None:
        if (
            capture.http_status is None
            or not 200 <= capture.http_status < 300
            or raw is None
            or "error" in capture.evidence
        ):
            return None
        try:
            document = parse_provider_json(raw)
        except (ValueError, RecursionError):
            return None
        if not isinstance(document, dict):
            return None
        file_id = document.get("id")
        count = document.get("bytes")
        if (
            not isinstance(file_id, str)
            or not re.fullmatch(r"file-[A-Za-z0-9_-]{1,200}", file_id)
            or document.get("object") != "file"
            or document.get("purpose") != "batch"
            or document.get("filename") != self.upload.descriptor["filename"]
            or "bytes" not in document
            or (count is not None and (type(count) is not int or count != self.shard.input_bytes))
        ):
            return None
        return file_id
