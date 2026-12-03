"""Durable job claims and acknowledgments are replayed from the ledger."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest
from test_batch_plan import ROUTES, RUN_ID, batch_contract, frozen_inputs

from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle


def registered(ledger, route):
    from graybench.batch_journal import BatchJournal
    from graybench.batch_plan import build_batch_roster

    provider, origin, transport = route
    evaluation, requests = frozen_inputs(provider, origin, tasks=1, repeats=1)
    protocol = batch_contract(evaluation, transport)
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    return journal, roster, protocol, requests


def gemini_ack(shard, *, job_id="batches/test-operation"):
    return canonical(
        {
            "name": job_id,
            "metadata": {
                "name": job_id,
                "displayName": shard.name,
                "model": "models/test-model",
                "state": "BATCH_STATE_PENDING",
            },
        }
    )


def test_restart_keeps_uncertain_creation_closed_and_recovers_an_exact_job(ledger):
    from graybench.batch_journal import BatchJournal

    journal, roster, _, _ = registered(ledger, ROUTES[1])
    create = journal.claim_creation(RUN_ID, 0)
    assert create.path == "/models/test-model:batchGenerateContent"
    assert b"GenerateContent" not in create.body
    shard = roster.shards[0]
    with closing(Ledger(ledger.path)) as reopened:
        resumed = BatchJournal(reopened)
        assert resumed.status(RUN_ID, 0) == {"state": "submission_unconfirmed"}
        with pytest.raises(StateError, match="already claimed"):
            resumed.claim_creation(RUN_ID, 0)
        mismatched = gemini_ack(shard.model_copy(update={"name": "different job label"}))
        with pytest.raises(StateError, match="frozen batch"):
            resumed.record_acceptance(
                RUN_ID,
                0,
                method="GET",
                path="/batches/test-operation",
                http_status=200,
                body=mismatched,
            )
        assert resumed.status(RUN_ID, 0) == {"state": "submission_unconfirmed"}
        resumed.record_acceptance(
            RUN_ID,
            0,
            method="GET",
            path="/batches/test-operation",
            http_status=200,
            body=gemini_ack(shard),
        )
        assert resumed.status(RUN_ID, 0) == {
            "state": "accepted",
            "job_id": "batches/test-operation",
            "poll_path": "/batches/test-operation",
        }
        with pytest.raises(StateError, match="already claimed"):
            resumed.claim_creation(RUN_ID, 0)
        assert reopened.verify()["integrity"] == "verified"


def test_only_one_connection_can_claim_an_open_batch_slot(ledger):
    from graybench.batch_journal import BatchJournal

    registered(ledger, ROUTES[1])
    ready = Barrier(2)

    def claim():
        with closing(Ledger(ledger.path)) as other:
            ready.wait(timeout=10)
            try:
                BatchJournal(other).claim_creation(RUN_ID, 0)
            except StateError as exc:
                assert "already claimed" in str(exc)
                return False
            return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(claim), pool.submit(claim)]
        assert sorted(f.result(timeout=15) for f in futures) == [False, True]
    assert ledger.verify()["events"] == 2


def test_a_fresh_interpreter_recovers_the_job_without_a_second_claim(ledger):
    journal, roster, _, _ = registered(ledger, ROUTES[1])
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID,
        0,
        method="POST",
        path=create.path,
        http_status=200,
        body=gemini_ack(roster.shards[0]),
    )
    program = """import json
import sys
from pathlib import Path

from graybench.batch_journal import BatchJournal
from graybench.ledger import Ledger, StateError

ledger = Ledger(Path(sys.argv[1]))
journal = BatchJournal(ledger)
try:
    journal.claim_creation(sys.argv[2], 0)
except StateError as error:
    assert "already claimed" in str(error)
else:
    raise AssertionError("A second create request was returned")
print(json.dumps(journal.status(sys.argv[2], 0)))
ledger.close()
"""
    completed = subprocess.run(
        [sys.executable, "-c", program, str(ledger.path), RUN_ID],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert json.loads(completed.stdout)["poll_path"] == "/batches/test-operation"
    assert ledger.verify()["events"] == 3


def test_openai_creation_binds_an_exact_uploaded_file_and_provider_receipt(ledger):
    from graybench.batch_plan import batch_payload

    journal, roster, protocol, requests = registered(ledger, ROUTES[0])
    shard = roster.shards[0]
    input_file = batch_payload(protocol, roster, requests, shard_index=0)
    with pytest.raises(StateError, match="uploaded file"):
        journal.claim_creation(
            RUN_ID, 0, input_file_id="file-gb-test", verified_file_bytes=input_file + b" "
        )
    assert journal.status(RUN_ID, 0) == {"state": "ready"}
    created = journal.claim_creation(
        RUN_ID, 0, input_file_id="file-gb-test", verified_file_bytes=input_file
    )
    expected = {
        "completion_window": "24h",
        "endpoint": "/v1/chat/completions",
        "input_file_id": "file-gb-test",
        "metadata": {"graybench_job": shard.name, "input_sha256": shard.input_sha256},
    }
    assert created.path == "/batches"
    assert created.body == canonical(expected)
    ack = {
        **expected,
        "input_file_id": "file-other",
        "object": "batch",
        "id": "batch_gbtest",
        "status": "validating",
    }
    with pytest.raises(StateError, match="frozen batch"):
        journal.record_acceptance(
            RUN_ID, 0, method="POST", path="/batches", http_status=200, body=canonical(ack)
        )
    ack["input_file_id"] = "file-gb-test"
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path="/batches", http_status=200, body=canonical(ack)
    )
    assert journal.status(RUN_ID, 0)["poll_path"] == "/batches/batch_gbtest"


def test_batch_bundle_replays_job_rows_and_refuses_unbound_steps(ledger, tmp_path):
    journal, roster, _, _ = registered(ledger, ROUTES[1])
    journal.claim_creation(RUN_ID, 0)
    body = gemini_ack(roster.shards[0])
    journal.record_acceptance(
        RUN_ID,
        0,
        method="POST",
        path="/models/test-model:batchGenerateContent",
        http_status=200,
        body=body,
    )
    directory = tmp_path / "evidence"
    saved = export_ledger_bundle(ledger.path, directory)
    replayed = verify_ledger_bundle(directory, expected_manifest_digest=saved["manifest_sha256"])
    assert replayed["integrity"] == "verified"
    assert replayed["batch_rosters"] == 1
    with ledger.transaction():
        evidence = ledger._blob({"orphan": True})
        ledger.db.execute(
            "INSERT INTO batch_job_steps VALUES (?, ?, ?, ?, ?, ?)",
            (RUN_ID, 99, "claimed", evidence, None, "2026-11-29T00:00:00+00:00"),
        )
    with pytest.raises(StateError, match="Missing or duplicate event binding"):
        ledger.verify()


def test_batch_journal_cannot_claim_a_synchronous_run_id(ledger):
    from graybench.batch_journal import BatchJournal
    from graybench.batch_plan import build_batch_roster

    provider, origin, transport = ROUTES[1]
    evaluation, requests = frozen_inputs(provider, origin, tasks=1, repeats=1)
    run_id = ledger.create_run(evaluation)
    protocol = batch_contract(evaluation, transport)
    roster = build_batch_roster(protocol, requests, run_id=run_id)
    with pytest.raises(StateError, match="synchronous run"):
        BatchJournal(ledger).register(protocol, roster, requests)
    assert ledger.verify()["events"] == 1


def test_receipt_never_persists_an_escaped_credential(ledger, task, monkeypatch):
    from graybench.batch_journal import BatchJournal
    from graybench.batch_plan import build_batch_roster
    from graybench.providers import adapter

    secret = "synthetic-batch-receipt-test-key"
    monkeypatch.setenv("GRAYBENCH_BATCH_TEST_KEY", secret)
    provider, origin, route = ROUTES[1]
    evaluation, _ = frozen_inputs(provider, origin, tasks=1, repeats=1)
    model = evaluation.model.model_copy(
        update={
            "credential_env": "GRAYBENCH_BATCH_TEST_KEY",
            "credential_scope_id": "gemini/test-project",
        }
    )
    key = evaluation.task_keys[0]
    request = adapter(provider).prepare(model, task, None)
    evaluation = evaluation.model_copy(
        update={"model": model, "request_digests": {key: request.digest}}
    )
    protocol = batch_contract(evaluation, route)
    requests = {key: request}
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    create = journal.claim_creation(RUN_ID, 0)
    escaped = "".join(f"\\u{ord(ch):04x}" for ch in secret)
    raw = gemini_ack(roster.shards[0])[:-1] + (',"echo":"' + escaped + '"}').encode()
    assert secret.encode() not in raw
    with pytest.raises(StateError, match="credential"):
        journal.record_acceptance(
            RUN_ID, 0, method="POST", path=create.path, http_status=200, body=raw
        )
    assert journal.status(RUN_ID, 0) == {"state": "submission_unconfirmed"}
    assert ledger.verify()["events"] == 2
