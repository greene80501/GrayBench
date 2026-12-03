"""Prove that a batch create uses the frozen request and cannot run twice."""

from contextlib import closing

import httpx
import pytest
from test_batch_journal import gemini_ack
from test_batch_plan import ROUTES, RUN_ID, batch_contract, frozen_inputs
from test_batch_poll import gemini_status

from graybench.batch_journal import BatchJournal
from graybench.batch_plan import batch_payload, build_batch_roster
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.transport import Transport

TEST_KEY = "fixture-key-for-batch-transport-01234"
TEST_ENV = "GRAYBENCH_TEST_BATCH_SUBMISSION_KEY"
RESPONSE_LIMIT = 1024


@pytest.fixture
def registered_gemini(ledger, monkeypatch):
    monkeypatch.setenv(TEST_ENV, TEST_KEY)
    provider, origin, route = ROUTES[1]
    evaluation, requests = frozen_inputs(
        provider,
        origin,
        tasks=1,
        repeats=2,
        credential_env=TEST_ENV,
        credential_scope_id="gemini/fixture-project",
    )
    protocol = batch_contract(evaluation, route, max_response_bytes=RESPONSE_LIMIT)
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    return journal, roster, protocol, requests


def test_submit_sends_exact_frozen_body_after_claim_then_recovers_from_ledger(
    ledger, registered_gemini, tmp_path
):
    journal, roster, protocol, requests = registered_gemini
    expected = batch_payload(protocol, roster, requests, shard_index=0)
    model = protocol.evaluation.model
    received = []

    def provider(request):
        assert request.headers["x-goog-api-key"] == TEST_KEY
        received.append((request.method, request.content))
        if request.method == "GET":
            assert str(request.url) == model.base_url + "/batches/test-operation"
            assert request.content == b""
            running = gemini_status(roster.shards[0], state="BATCH_STATE_RUNNING")
            return httpx.Response(200, stream=httpx.ByteStream(running))
        assert request.method == "POST"
        assert str(request.url) == model.base_url + "/models/test-model:batchGenerateContent"
        assert request.content == expected
        with closing(Ledger(ledger.path, readonly=True)) as reader:
            assert BatchJournal(reader).status(RUN_ID, 0)["state"] == "submission_unconfirmed"
        return httpx.Response(200, stream=httpx.ByteStream(gemini_ack(roster.shards[0])))

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        transport = Transport(model, client=http, max_response_bytes=RESPONSE_LIMIT)
        result = journal.submit(RUN_ID, 0, transport)
        assert result["state"] == "accepted"
        assert result["job_id"] == "batches/test-operation"
        with closing(Ledger(ledger.path)) as reopened:
            resumed = BatchJournal(reopened)
            assert resumed.status(RUN_ID, 0) == result
            with pytest.raises(StateError, match="already claimed"):
                resumed.submit(RUN_ID, 0, transport)
            assert resumed.poll(RUN_ID, 0, transport)["provider_state"] == "BATCH_STATE_RUNNING"
    assert received == [("POST", expected), ("GET", b"")]
    stored = journal.creation_capture(RUN_ID, 0)
    assert stored.http_status == 200
    assert stored.evidence["credential_scope_id"] == model.credential_scope_id
    assert stored.evidence["auth_header_names"] == ["x-goog-api-key"]
    assert stored.evidence["response_body"] == gemini_ack(roster.shards[0]).decode()
    assert TEST_KEY not in stored.model_dump_json()
    package = tmp_path / "sealed"
    result = export_ledger_bundle(ledger.path, package)
    assert (
        verify_ledger_bundle(package, expected_manifest_digest=result["manifest_sha256"])[
            "integrity"
        ]
        == "verified"
    )


@pytest.mark.parametrize(
    "mode", ("timeout", "invalid_success", "http_error", "credential_echo", "oversize")
)
def test_failed_submit_keeps_raw_evidence_and_reserves_creation(ledger, registered_gemini, mode):
    journal, roster, protocol, _ = registered_gemini
    outbound = []

    def provider(request):
        outbound.append(request.method)
        if mode == "timeout":
            raise httpx.ReadTimeout("lost acknowledgment", request=request)
        if mode == "invalid_success":
            body = gemini_ack(roster.shards[0].model_copy(update={"name": "another-job"}))
            return httpx.Response(200, stream=httpx.ByteStream(body))
        if mode == "credential_echo":
            return httpx.Response(200, stream=httpx.ByteStream(TEST_KEY.encode()))
        if mode == "oversize":
            return httpx.Response(200, stream=httpx.ByteStream(b"a" * (RESPONSE_LIMIT + 1)))
        return httpx.Response(503, stream=httpx.ByteStream(b'{"error":"service unavailable"}'))

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        transport = Transport(
            protocol.evaluation.model, client=http, max_response_bytes=RESPONSE_LIMIT
        )
        assert journal.submit(RUN_ID, 0, transport)["state"] == "submission_unconfirmed"
        with closing(Ledger(ledger.path)) as reopened:
            resumed = BatchJournal(reopened)
            assert resumed.status(RUN_ID, 0)["state"] == "submission_unconfirmed"
            with pytest.raises(StateError, match="already claimed"):
                resumed.submit(RUN_ID, 0, transport)
            with pytest.raises(StateError, match="accepted job"):
                resumed.poll(RUN_ID, 0, transport)
    assert outbound == ["POST"]
    captured = journal.creation_capture(RUN_ID, 0)
    if mode == "timeout":
        assert captured.http_status is None
        assert captured.evidence["error_type"] == "ReadTimeout"
    elif mode == "credential_echo":
        assert captured.evidence["error_type"] == "CredentialEcho"
        assert captured.evidence["response_body"] is None
    elif mode == "oversize":
        assert "frozen encoded byte limit" in captured.evidence["error"]
        assert captured.evidence["response_body"] is None
    else:
        assert captured.http_status == (200 if mode == "invalid_success" else 503)
        assert captured.evidence["response_body"]
    assert TEST_KEY not in captured.model_dump_json()
    assert ledger.verify()["events"] == 3


def test_late_post_disagreement_with_recovered_job_blocks_polling(ledger, registered_gemini):
    journal, roster, protocol, _ = registered_gemini
    shard = roster.shards[0]

    def provider(request):
        assert request.method == "POST"
        with closing(Ledger(ledger.path)) as other:
            BatchJournal(other).record_acceptance(
                RUN_ID,
                0,
                method="GET",
                path="/batches/recovered",
                http_status=200,
                body=gemini_ack(shard, job_id="batches/recovered"),
            )
        return httpx.Response(200, stream=httpx.ByteStream(gemini_ack(shard)))

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        transport = Transport(
            protocol.evaluation.model, client=http, max_response_bytes=RESPONSE_LIMIT
        )
        assert journal.submit(RUN_ID, 0, transport)["state"] == "submission_conflict"
        with pytest.raises(StateError, match="accepted job"):
            journal.poll(RUN_ID, 0, transport)
        with pytest.raises(StateError, match="complete"):
            journal.import_results(RUN_ID)
    assert (
        journal.creation_capture(RUN_ID, 0).evidence["response_body"] == gemini_ack(shard).decode()
    )
    assert ledger.verify()["events"] == 4


def test_submission_validates_transport_before_claiming(ledger, registered_gemini):
    journal, _, protocol, _ = registered_gemini

    def provider(_request):
        pytest.fail("An unbound transport reached the provider")

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        model = protocol.evaluation.model
        mismatched = model.model_copy(update={"model": "different-model"})
        with pytest.raises(StateError, match="frozen model"):
            journal.submit(
                RUN_ID,
                0,
                Transport(mismatched, client=http, max_response_bytes=RESPONSE_LIMIT),
            )
        with pytest.raises(StateError, match="frozen batch response limit"):
            journal.submit(RUN_ID, 0, Transport(model, client=http))
    assert journal.status(RUN_ID, 0)["state"] == "ready"
    assert ledger.verify()["events"] == 1
