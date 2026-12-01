"""Claude batch inputs, job identity, result import, and read-only recovery."""

from contextlib import closing

import httpx
import pytest
from provider_fixtures import fixture_settings
from test_batch_plan import RUN_ID, batch_contract, frozen_inputs

from graybench.batch_evidence import AnthropicRecoveryRead
from graybench.batch_journal import BatchJournal
from graybench.batch_metadata import observe_batch_model
from graybench.batch_plan import batch_payload, build_batch_roster
from graybench.contracts import BATCH_MODEL_METADATA
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError, now
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.transport import Transport

ROUTE = "anthropic-messages-v1"
ORIGIN = "https://api.anthropic.com/v1"
CREATE_PATH = "/v1/messages/batches"
JOB_ID = "msgbatch_verifiable"
JOB_PATH = f"{CREATE_PATH}/{JOB_ID}"
OUTPUT_PATH = f"{JOB_PATH}/results"
MODEL_PATH = "/v1/models/test-model"
ENV = "GRAYBENCH_TEST_ANTHROPIC_BATCH_KEY"
SECRET = "fixture-credential-for-claude-batches"


def claude_job(count, state="in_progress", **changes):
    ended = state == "ended"
    return {
        "id": JOB_ID,
        "type": "message_batch",
        "processing_status": state,
        "created_at": "2026-11-30T20:00:00Z",
        "expires_at": "2026-12-01T20:00:00Z",
        "ended_at": "2026-11-30T20:02:00Z" if ended else None,
        "cancel_initiated_at": None,
        "archived_at": None,
        "request_counts": {
            "processing": 0 if ended else count,
            "succeeded": count if ended else 0,
            "errored": 0,
            "canceled": 0,
            "expired": 0,
        },
        "results_url": "https://api.anthropic.com" + OUTPUT_PATH if ended else None,
        **changes,
    }


def claude_metadata():
    return {
        "id": "test-model",
        "type": "model",
        "created_at": "2025-10-01T00:00:00Z",
        "display_name": "Fixture Claude",
        "max_tokens": 4096,
    }


def claude_row(key, code="def answer(x): return x", *, model="test-model"):
    return {
        "custom_id": key,
        "result": {
            "type": "succeeded",
            "message": {
                "id": "msg_fixture_" + key,
                "model": model,
                "type": "message",
                "role": "assistant",
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": code}],
                "usage": {"input_tokens": 41, "output_tokens": 8},
            },
        },
    }


def jsonl(rows):
    return b"".join(canonical(row) + b"\n" for row in rows)


def register(ledger, monkeypatch, **limits):
    monkeypatch.setenv(ENV, SECRET)
    evaluation, requests = frozen_inputs(
        "anthropic-messages",
        ORIGIN,
        tasks=2,
        repeats=2,
        settings=fixture_settings("anthropic-messages"),
        credential_env=ENV,
        credential_scope_id="anthropic/workspace/batch-fixture",
    )
    protocol = batch_contract(
        evaluation, ROUTE, model_metadata_policy=BATCH_MODEL_METADATA, **limits
    )
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    journal = BatchJournal(ledger)
    journal.register(protocol, roster, requests)
    return journal, protocol, roster, requests


def test_anthropic_batch_freezes_exact_json_and_uses_the_real_utf8_byte_limit(ledger, monkeypatch):
    _, protocol, roster, requests = register(ledger, monkeypatch, max_input_bytes=510)
    assert len(roster.shards) > 1
    for shard in roster.shards:
        expected = canonical(
            {
                "requests": [
                    {"custom_id": item.key, "params": requests[item.task_key].body}
                    for item in shard.items
                ]
            }
        )
        actual = batch_payload(protocol, roster, requests, shard_index=shard.index)
        assert actual == expected
        assert len(actual) == shard.input_bytes <= 510
        assert "π".encode() in actual


def test_anthropic_batch_submits_once_and_imports_reordered_answers(ledger, monkeypatch, tmp_path):
    journal, protocol, roster, requests = register(ledger, monkeypatch)
    (shard,) = roster.shards
    calls = []
    rows = [
        claude_row(item.key, f"def answer(x): return x + {i}") for i, item in enumerate(shard.items)
    ]
    payload = batch_payload(protocol, roster, requests, shard_index=0)

    def service(request):
        calls.append((request.method, request.url.path))
        assert request.headers["x-api-key"] == SECRET
        assert request.headers["anthropic-version"] == "2026-10-21"
        if request.url.path == MODEL_PATH:
            return httpx.Response(200, json=claude_metadata())
        if request.method == "POST":
            assert request.url.path == CREATE_PATH and request.content == payload
            return httpx.Response(200, json=claude_job(len(rows)))
        if request.url.path == JOB_PATH:
            state = "in_progress" if calls.count(("GET", JOB_PATH)) == 1 else "ended"
            return httpx.Response(200, json=claude_job(len(rows), state))
        assert request.url.path == OUTPUT_PATH
        return httpx.Response(200, content=jsonl(reversed(rows)))

    with httpx.Client(transport=httpx.MockTransport(service)) as client:
        transport = Transport(protocol.evaluation.model, client)
        with pytest.raises(StateError, match="before model metadata"):
            journal.submit(RUN_ID, 0, transport)
        assert observe_batch_model(journal, RUN_ID, 0, "before", transport)["before"] == "observed"
        assert journal.submit(RUN_ID, 0, transport)["job_id"] == JOB_ID
        with pytest.raises(StateError, match="already claimed"):
            journal.submit(RUN_ID, 0, transport)
        assert journal.poll(RUN_ID, 0, transport)["provider_state"] == "in_progress"
        assert journal.poll(RUN_ID, 0, transport)["provider_state"] == "ended"
        assert (
            observe_batch_model(journal, RUN_ID, 0, "after", transport)["state"]
            == "stable_observed"
        )
        assert journal.results(RUN_ID, 0).unavailable_files == ("output",)
        result = journal.fetch_result_files(RUN_ID, 0, transport)
        assert result.complete and result.file_receipts.keys() == {"output"}
        assert result == journal.fetch_result_files(RUN_ID, 0, transport)
    assert calls == [
        ("GET", MODEL_PATH),
        ("POST", CREATE_PATH),
        ("GET", JOB_PATH),
        ("GET", JOB_PATH),
        ("GET", MODEL_PATH),
        ("GET", OUTPUT_PATH),
    ]
    imported = journal.import_results(RUN_ID)
    assert tuple(slot.item for slot in result.items) == shard.items
    assert [slot.generation.text for slot in result.items] == [
        r["result"]["message"]["content"][0]["text"] for r in rows
    ]
    assert all(
        SECRET.encode() not in row[0] for row in ledger.db.execute("SELECT content FROM blobs")
    )
    with closing(Ledger(ledger.path, readonly=True)) as restarted:
        assert restarted.verify()["integrity"] == "verified"
        assert BatchJournal(restarted).results(RUN_ID, 0) == imported.shards[0]
    manifest = export_ledger_bundle(ledger.path, tmp_path / "evidence")
    assert (
        verify_ledger_bundle(
            tmp_path / "evidence", expected_manifest_digest=manifest["manifest_sha256"]
        )["integrity"]
        == "verified"
    )


@pytest.mark.parametrize(
    "update",
    [
        {"results_url": None},
        {"results_url": "https://another.example/v1/messages/batches/msgbatch_verifiable/results"},
        {"results_url": f"https://api.anthropic.com{CREATE_PATH}/msgbatch_other/results"},
        {"id": "msgbatch_other"},
        {"processing_status": "in_progress", "results_url": None, "ended_at": None},
        {
            "request_counts": {
                "processing": 0,
                "succeeded": 5,
                "errored": 0,
                "canceled": 0,
                "expired": 0,
            }
        },
        {
            "request_counts": {
                "processing": True,
                "succeeded": 3,
                "errored": 0,
                "canceled": 0,
                "expired": 0,
            }
        },
    ],
)
def test_anthropic_poll_refuses_unbound_results_and_counts(ledger, monkeypatch, update):
    journal, protocol, _, _ = register(ledger, monkeypatch)
    calls = []

    def service(request):
        calls.append(request.url.path)
        if request.url.path == MODEL_PATH:
            document = claude_metadata()
        elif request.method == "POST":
            document = claude_job(4)
        else:
            assert request.url.path == JOB_PATH
            document = claude_job(4, "ended", **update)
        return httpx.Response(200, json=document)

    with httpx.Client(transport=httpx.MockTransport(service)) as client:
        transport = Transport(protocol.evaluation.model, client)
        observe_batch_model(journal, RUN_ID, 0, "before", transport)
        assert journal.submit(RUN_ID, 0, transport)["state"] == "accepted"
        bad = journal.poll(RUN_ID, 0, transport)
        assert bad["last_poll"]["kind"] == "invalid_receipt" and not bad["terminal"]
        with pytest.raises(StateError, match="terminal receipt"):
            journal.fetch_result_files(RUN_ID, 0, transport)
    assert calls == [MODEL_PATH, CREATE_PATH, JOB_PATH]
    assert ledger.verify()["integrity"] == "verified"


@pytest.mark.parametrize(
    "failure", ["errored", "canceled", "expired", "duplicate", "model_mismatch", "bad_counts"]
)
def test_anthropic_batch_cannot_import_partial_or_inconsistent_results(
    ledger, monkeypatch, failure
):
    journal, protocol, roster, _ = register(ledger, monkeypatch)
    rows = [claude_row(item.key) for item in roster.shards[0].items]
    terminal = claude_job(4, "ended")
    if failure in {"errored", "canceled", "expired"}:
        rows[0]["result"] = {"type": failure}
        if failure == "errored":
            rows[0]["result"]["error"] = {
                "type": "error",
                "error": {"type": "invalid_request_error", "message": "fixture"},
            }
        terminal["request_counts"].update({"succeeded": 3, failure: 1})
    elif failure == "duplicate":
        rows[1] = rows[0]
    elif failure == "model_mismatch":
        rows[0]["result"]["message"]["model"] = "different-model"
    else:
        terminal["request_counts"].update(succeeded=3, expired=1)

    def service(request):
        if request.url.path == MODEL_PATH:
            return httpx.Response(200, json=claude_metadata())
        if request.method == "POST":
            return httpx.Response(200, json=claude_job(4))
        if request.url.path == JOB_PATH:
            return httpx.Response(200, json=terminal)
        assert request.url.path == OUTPUT_PATH
        return httpx.Response(200, content=jsonl(rows))

    with httpx.Client(transport=httpx.MockTransport(service)) as client:
        transport = Transport(protocol.evaluation.model, client)
        observe_batch_model(journal, RUN_ID, 0, "before", transport)
        journal.submit(RUN_ID, 0, transport)
        journal.poll(RUN_ID, 0, transport)
        result = journal.fetch_result_files(RUN_ID, 0, transport)
    if failure in {"errored", "canceled", "expired"}:
        assert result.items[0].state == "provider_error"
        assert result.items[0].provider_error["type"] == failure
        assert not result.counts_disagree
    elif failure == "bad_counts":
        assert result.counts_disagree and all(slot.state == "returned" for slot in result.items)
    else:
        assert result.items[0].state == failure
    assert not result.complete
    with pytest.raises(StateError, match="complete frozen result roster"):
        journal.import_results(RUN_ID)
    assert ledger.verify()["integrity"] == "verified"


def test_anthropic_recovery_requires_exact_result_ids_and_resumes_without_new_submission(
    ledger,
    monkeypatch,
    tmp_path,
):
    journal, protocol, roster, _ = register(ledger, monkeypatch)
    calls = []
    rows = [claude_row(item.key) for item in roster.shards[0].items]
    unrelated_id = "msgbatch_unrelated"
    unrelated_path = f"{CREATE_PATH}/{unrelated_id}"

    def service(request):
        path = request.url.path
        calls.append((request.method, path))
        if path == MODEL_PATH:
            return httpx.Response(200, json=claude_metadata())
        if request.method == "POST":
            raise httpx.ReadTimeout("response lost after delivery", request=request)
        if path == unrelated_path:
            return httpx.Response(
                200,
                json=claude_job(
                    4,
                    "ended",
                    id=unrelated_id,
                    results_url="https://api.anthropic.com" + unrelated_path + "/results",
                ),
            )
        if path == unrelated_path + "/results":
            return httpx.Response(
                200, content=jsonl([claude_row(f"unrelated-{i}") for i in range(4)])
            )
        if path == JOB_PATH:
            state = "in_progress" if calls.count(("GET", JOB_PATH)) == 1 else "ended"
            return httpx.Response(200, json=claude_job(4, state))
        assert path == OUTPUT_PATH
        return httpx.Response(200, content=jsonl(reversed(rows)))

    with httpx.Client(transport=httpx.MockTransport(service)) as client:
        transport = Transport(protocol.evaluation.model, client)
        observe_batch_model(journal, RUN_ID, 0, "before", transport)
        assert journal.submit(RUN_ID, 0, transport)["state"] == "submission_unconfirmed"
        with pytest.raises(StateError, match="already claimed"):
            journal.submit(RUN_ID, 0, transport)
        with pytest.raises(StateError, match="captured provider request"):
            journal.record_acceptance(
                RUN_ID,
                0,
                method="GET",
                path=JOB_PATH.removeprefix("/v1"),
                http_status=200,
                body=canonical(claude_job(4, "ended")),
            )
        assert (
            journal.recover(RUN_ID, 0, unrelated_id, transport)["state"] == "submission_unconfirmed"
        )
        assert journal.recover(RUN_ID, 0, JOB_ID, transport)["state"] == "submission_unconfirmed"
        with closing(Ledger(ledger.path)) as restarted:
            resumed = BatchJournal(restarted)
            completed = resumed.recover(RUN_ID, 0, JOB_ID, transport)
            assert completed["state"] == "accepted" and completed["terminal"]
            assert resumed.poll(RUN_ID, 0, transport) == completed
            assert resumed.fetch_result_files(RUN_ID, 0, transport).complete
            assert resumed.import_results(RUN_ID).shards[0].complete
            assert restarted.verify()["integrity"] == "verified"
    assert calls.count(("POST", CREATE_PATH)) == 1
    assert calls.count(("GET", OUTPUT_PATH)) == 1
    assert calls.count(("GET", JOB_PATH)) == 2
    assert journal.results(RUN_ID, 0).complete
    manifest = export_ledger_bundle(ledger.path, tmp_path / "recovered")
    assert (
        verify_ledger_bundle(
            tmp_path / "recovered", expected_manifest_digest=manifest["manifest_sha256"]
        )["integrity"]
        == "verified"
    )


@pytest.mark.parametrize(
    "conflict", ["body", "counts", "malformed_file", "archived_counts", "archive_only"]
)
def test_interleaved_same_job_recoveries_cannot_hide_conflicting_results(
    ledger,
    monkeypatch,
    conflict,
):
    journal, protocol, roster, _ = register(ledger, monkeypatch)
    original_rows = [claude_row(item.key) for item in roster.shards[0].items]
    alternate_rows = original_rows.copy()
    alternate = claude_job(4, "ended")
    if conflict == "body":
        alternate_rows[0] = claude_row(roster.shards[0].items[0].key, "def answer(x): return 99")
    elif conflict in {"counts", "archived_counts"}:
        alternate_rows[0] = {
            "custom_id": roster.shards[0].items[0].key,
            "result": {"type": "expired"},
        }
        alternate["request_counts"].update(succeeded=3, expired=1)
    if conflict in {"archived_counts", "archive_only"}:
        alternate.update(archived_at="2026-12-30T20:00:00Z", results_url=None)

    def first(request):
        if request.url.path == JOB_PATH:
            return httpx.Response(200, json=claude_job(4, "ended"))
        assert request.url.path == OUTPUT_PATH and request.method == "GET"
        return httpx.Response(200, content=jsonl(original_rows))

    def second(request):
        if request.url.path == MODEL_PATH:
            return httpx.Response(200, json=claude_metadata())
        if request.method == "POST":
            raise httpx.ReadTimeout("response lost after delivery", request=request)
        archive = conflict in {"archived_counts", "archive_only"}
        if request.url.path == JOB_PATH and not archive:
            return httpx.Response(200, json=alternate)
        assert request.url.path == (JOB_PATH if archive else OUTPUT_PATH)
        # The other process adopts the same job while this result read is in flight.
        with (
            closing(Ledger(ledger.path)) as separate,
            httpx.Client(transport=httpx.MockTransport(first)) as client,
        ):
            competing = BatchJournal(separate)
            transport = Transport(protocol.evaluation.model, client)
            assert competing.recover(RUN_ID, 0, JOB_ID, transport)["terminal"]
        if archive:
            return httpx.Response(200, json=alternate)
        output = b"{\n" if conflict == "malformed_file" else jsonl(alternate_rows)
        return httpx.Response(200, content=output)

    with httpx.Client(transport=httpx.MockTransport(second)) as client:
        transport = Transport(protocol.evaluation.model, client)
        observe_batch_model(journal, RUN_ID, 0, "before", transport)
        assert journal.submit(RUN_ID, 0, transport)["state"] == "submission_unconfirmed"
        final = journal.recover(RUN_ID, 0, JOB_ID, transport)
    if conflict == "archive_only":
        assert not final.get("terminal_conflict")
        assert journal.import_results(RUN_ID).shards[0].complete
        assert ledger.verify()["integrity"] == "verified"
        return
    if conflict in {"counts", "archived_counts"}:
        assert final["terminal_conflict"] and "terminal_receipt" not in final
    else:
        assert journal.results(RUN_ID, 0).conflicting_files == ("output",)
    assert ledger.verify()["integrity"] == "verified"
    with pytest.raises(StateError):
        journal.import_results(RUN_ID)


def test_replay_rejects_recovery_captures_without_projections_after_import(ledger, monkeypatch):
    journal, protocol, roster, _ = register(ledger, monkeypatch)
    rows = [claude_row(item.key) for item in roster.shards[0].items]

    def serve(request):
        if request.url.path == MODEL_PATH:
            return httpx.Response(200, json=claude_metadata())
        if request.method == "POST":
            raise httpx.ReadTimeout("response lost after delivery", request=request)
        if request.url.path == JOB_PATH:
            return httpx.Response(200, json=claude_job(4, "ended"))
        assert request.url.path == OUTPUT_PATH
        return httpx.Response(200, content=jsonl(rows))

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        transport = Transport(protocol.evaluation.model, client)
        observe_batch_model(journal, RUN_ID, 0, "before", transport)
        assert journal.submit(RUN_ID, 0, transport)["state"] == "submission_unconfirmed"
        assert journal.recover(RUN_ID, 0, JOB_ID, transport)["terminal"]
        journal.import_results(RUN_ID)
        assert ledger.verify()["integrity"] == "verified"
        rows[0] = claude_row(roster.shards[0].items[0].key, "def answer(x): return 99")
        registration = journal._registration(RUN_ID)
        artifact = AnthropicRecoveryRead(
            job=journal._read(registration, 0, JOB_PATH.removeprefix("/v1"), transport),
            results=journal._read(
                registration, 0, OUTPUT_PATH.removeprefix("/v1"), transport, json_lines=True
            ),
        )

    # Keep valid hash/event bindings but omit the status and result file projections.
    with ledger.transaction():
        content = ledger._blob(artifact.model_dump(mode="json"))
        ledger.db.execute(
            "INSERT INTO batch_recovery_reads VALUES (?,?,?,?,?,?,?)",
            (RUN_ID, 0, 2, JOB_ID, JOB_ID, content, now()),
        )
        ledger._event(
            "batch_recovery_read", run_id=RUN_ID, shard_index=0, ordinal=2, content=content
        )
    with pytest.raises(StateError, match="Anthropic recovery"):
        ledger.verify()
