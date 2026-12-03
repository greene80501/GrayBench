"""Batch metadata is tied to each actual job and its verified terminal receipt."""

from contextlib import closing

import httpx
import pytest
from test_batch_journal import gemini_ack
from test_batch_plan import ROUTES, RUN_ID, batch_contract, frozen_inputs
from test_batch_poll import gemini_status

from graybench.batch_journal import BatchJournal
from graybench.batch_plan import build_batch_roster
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.transport import Transport


def gemini_metadata(version="fixture-snapshot"):
    return {
        "name": "models/test-model",
        "version": version,
        "inputTokenLimit": 1024,
        "outputTokenLimit": 512,
        "supportedGenerationMethods": ["generateContent", "batchGenerateContent"],
    }


def test_batch_requires_metadata_before_create_and_keeps_terminal_drift(
    ledger, tmp_path, monkeypatch
):
    from graybench.batch_metadata import (
        batch_metadata_lock,
        observe_batch_model,
        read_batch_metadata,
    )
    from graybench.contracts import BATCH_MODEL_METADATA

    scope = "GRAYBENCH_TEST_BATCH_OBSERVATION_KEY"
    token = "credential-fixture-for-read-only-metadata"
    monkeypatch.setenv(scope, token)
    provider, origin, route = ROUTES[1]
    evaluation, requests = frozen_inputs(
        provider,
        origin,
        tasks=1,
        repeats=1,
        credential_env=scope,
        credential_scope_id="gemini/observation-fixture",
    )
    protocol = batch_contract(evaluation, route, model_metadata_policy=BATCH_MODEL_METADATA)
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    (shard,) = roster.shards
    calls = []
    versions = iter(
        (
            (503, b"unavailable"),
            (200, canonical(gemini_metadata())),
            (200, canonical(gemini_metadata("changed-snapshot"))),
        )
    )

    def service(request):
        path = request.url.path
        assert request.headers["x-goog-api-key"] == token
        calls.append((request.method, path))
        if path == "/v1beta/models/test-model":
            status, body = next(versions)
        elif request.method == "POST":
            status, body = 200, gemini_ack(shard)
        else:
            status, body = 200, gemini_status(shard, state="BATCH_STATE_SUCCEEDED")
        return httpx.Response(status, stream=httpx.ByteStream(body))

    with httpx.Client(transport=httpx.MockTransport(service)) as client:
        transport = Transport(evaluation.model, client=client)
        with pytest.raises(StateError, match="before model metadata"):
            journal.submit(RUN_ID, 0, transport)
        with pytest.raises(StateError, match="terminal"):
            observe_batch_model(journal, RUN_ID, 0, "after", transport)
        assert calls == []
        assert (
            observe_batch_model(journal, RUN_ID, 0, "before", transport)["before"] == "unavailable"
        )
        with pytest.raises(StateError, match="before model metadata"):
            journal.submit(RUN_ID, 0, transport)
        assert observe_batch_model(journal, RUN_ID, 0, "before", transport)["before"] == "observed"
        assert observe_batch_model(journal, RUN_ID, 0, "before", transport)["before"] == "observed"
        with batch_metadata_lock(ledger, journal._registration(RUN_ID), 0):
            with pytest.raises(StateError, match="already in progress"):
                journal.submit(RUN_ID, 0, transport)
        assert journal.submit(RUN_ID, 0, transport)["state"] == "accepted"
        with pytest.raises(StateError, match="precede"):
            observe_batch_model(journal, RUN_ID, 0, "before", transport)
        assert journal.poll(RUN_ID, 0, transport)["terminal"]
        with closing(Ledger(ledger.path)) as restarted:
            resumed = BatchJournal(restarted)
            observed = observe_batch_model(resumed, RUN_ID, 0, "after", transport)
            assert observed["state"] == "changed"
            assert observed["before_identity"] != observed["after_identity"]
            assert observe_batch_model(resumed, RUN_ID, 0, "after", transport) == observed
    assert calls == [
        ("GET", "/v1beta/models/test-model"),
        ("GET", "/v1beta/models/test-model"),
        ("POST", "/v1beta/models/test-model:batchGenerateContent"),
        ("GET", "/v1beta/batches/test-operation"),
        ("GET", "/v1beta/models/test-model"),
    ]
    package = tmp_path / "bundle"
    saved = export_ledger_bundle(ledger.path, package)
    assert (
        verify_ledger_bundle(package, expected_manifest_digest=saved["manifest_sha256"])[
            "integrity"
        ]
        == "verified"
    )
    with closing(Ledger(package / "ledger.sqlite", readonly=True)) as archived:
        reader = BatchJournal(archived)
        assert read_batch_metadata(reader, reader._registration(RUN_ID), 0) == observed
    assert token.encode() not in (package / "ledger.sqlite").read_bytes()
