"""Retain gateway outages and require fresh identity evidence before dispatch."""

import json
from contextlib import closing
from datetime import datetime, timedelta

import httpx
import pytest

import graybench.ledger as ledger_module
from graybench.campaign import GenerationRunner
from graybench.contracts import ModelObservationTiming, ModelSpec, Protocol
from graybench.ledger import Ledger, StateError
from graybench.model_discovery import discovery_identity, observe_run
from graybench.provenance import source_manifest
from graybench.providers import Gemini, OpenAIChat
from graybench.transport import Transport


def _plan(protocol, task, *, enabled=True, post_enabled=False, provider=OpenAIChat):
    model = ModelSpec(
        adapter=provider.name, model="test-model", base_url="https://provider.example/v1"
    )
    request = provider().prepare(model, task, None)
    plan = protocol.model_dump(mode="json")
    plan.update(
        schema_version="3.3",
        model=model.model_dump(mode="json"),
        request_digests={protocol.task_keys[0]: request.digest},
        generation_code_digest=source_manifest()["digest"],
        model_observation_timing=ModelObservationTiming().model_dump(mode="json"),
    )
    if enabled:
        plan["predispatch_metadata_policy"] = "read_only_gateway_recheck_v1"
    if post_enabled:
        plan["postdispatch_metadata_policy"] = "read_only_gateway_recheck_v1"
    return Protocol.model_validate_json(json.dumps(plan)), request


def _host(calls, *statuses, on_request=None):
    metadata = iter(statuses)

    def handle(request):
        calls.append(request.method)
        if on_request is not None:
            on_request(request)
        if request.method == "POST":
            assert request.url.path == "/v1/chat/completions"
            return httpx.Response(
                200,
                json={
                    "id": "sample-1",
                    "model": "test-model",
                    "choices": [
                        {
                            "message": {"role": "assistant", "content": "def answer(x): return x"},
                            "finish_reason": "stop",
                        }
                    ],
                },
            )
        assert request.method == "GET" and request.url.path == "/v1/models/test-model"
        expected = next(metadata)
        if type(expected) is int:
            return httpx.Response(expected)
        return httpx.Response(
            200, json={"id": "test-model", "object": "model", "created": 1, "owned_by": expected}
        )

    return httpx.Client(transport=httpx.MockTransport(handle))


def _step(book, run, plan, request, client):
    return GenerationRunner(
        book, run, {plan.task_keys[0]: request}, Transport(plan.model, client=client)
    ).step()


def test_gateway_recheck_persists_failure_then_dispatches_once(ledger, protocol, task):
    plan, request = _plan(protocol, task)
    run = ledger.create_run(plan)
    calls = []
    with _host(calls, 504, "fixture", "fixture") as client:
        assert _step(ledger, run, plan, request, client)["delivery"] == "returned"
    assert calls == ["GET", "GET", "POST", "GET"]
    links = ledger.db.execute(
        "SELECT phase,observation_id FROM attempt_observations ORDER BY phase"
    ).fetchall()
    assert [tuple(row) for row in links] == [("post", 3), ("pre", 2)]
    assert ledger.discovery_status(run)["predispatch_gateway_failures"] == 1
    assert ledger.verify()["integrity"] == "verified"


def test_post_metadata_503_is_preserved_before_one_live_recheck(ledger, protocol, task):
    plan, request = _plan(protocol, task, post_enabled=True)
    run = ledger.create_run(plan)
    calls = []

    def check_first_receipt(_request):
        if calls == ["GET", "POST", "GET", "GET"]:
            attempt_id, content, _recorded_at = ledger.db.execute(
                "SELECT * FROM post_metadata_gateway_failures"
            ).fetchone()
            initial = ledger.blob(content)
            assert initial["observations"][0]["evidence"]["http_status"] == 503
            delivery = ledger.db.execute(
                "SELECT kind FROM deliveries WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            assert delivery[0] == "returned"
            assert ledger.verify()["integrity"] == "verified"

    with _host(calls, "fixture", 503, "fixture", on_request=check_first_receipt) as client:
        assert _step(ledger, run, plan, request, client)["delivery"] == "returned"
    assert calls == ["GET", "POST", "GET", "GET"]
    assert ledger.discovery_status(run)["status"] == "stable_observed"
    assert ledger.discovery_status(run)["postdispatch_gateway_failures"] == 1
    assert ledger.attempt_observation_status(run)["status"] == "complete"
    assert ledger.db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 1
    assert ledger.verify()["integrity"] == "verified"


def test_gemini_post_metadata_error_resolves_without_another_generation(ledger, protocol, task):
    plan, request = _plan(protocol, task, post_enabled=True, provider=Gemini)
    run = ledger.create_run(plan)
    calls = []

    def handle(incoming):
        calls.append(incoming.method)
        if incoming.method == "POST":
            assert incoming.url.path == "/v1/models/test-model:generateContent"
            return httpx.Response(
                200,
                json={
                    "modelVersion": "test-model",
                    "candidates": [
                        {
                            "content": {"role": "model", "parts": [{"text": "def answer(x): ..."}]},
                            "finishReason": "STOP",
                        }
                    ],
                },
            )
        assert incoming.url.path == "/v1/models/test-model"
        if calls == ["GET", "POST", "GET"]:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "name": "models/test-model",
                "version": "001",
                "inputTokenLimit": 1024,
                "outputTokenLimit": 1024,
                "supportedGenerationMethods": ["generateContent"],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert _step(ledger, run, plan, request, client)["delivery"] == "returned"
    assert calls == ["GET", "POST", "GET", "GET"]
    assert ledger.discovery_status(run)["postdispatch_gateway_failures"] == 1
    assert ledger.discovery_status(run)["status"] == "stable_observed"
    assert ledger.verify()["integrity"] == "verified"


@pytest.mark.parametrize(
    ("post_responses", "requests", "rechecks", "reason"),
    [
        ((401,), ["GET", "POST", "GET"], 0, "identity unavailable"),
        ((503, 503), ["GET", "POST", "GET", "GET"], 1, "identity unavailable"),
        ((503, "changed"), ["GET", "POST", "GET", "GET"], 1, "discovery identity changed"),
    ],
)
def test_post_metadata_failure_or_drift_still_stops(
    ledger, protocol, task, post_responses, requests, rechecks, reason
):
    plan, request = _plan(protocol, task, post_enabled=True)
    run = ledger.create_run(plan)
    calls = []
    with _host(calls, "fixture", *post_responses) as client:
        assert _step(ledger, run, plan, request, client)["reason"] == "model_discovery_unresolved"
    assert calls == requests
    assert ledger.discovery_status(run)["reason"] == reason
    count = ledger.db.execute("SELECT count(*) FROM post_metadata_gateway_failures").fetchone()[0]
    assert count == rechecks
    assert ledger.summary(run)["returned_samples"] == 1
    assert ledger.verify()["integrity"] == "verified"


@pytest.mark.parametrize("late_on_first_lookup", [True, False])
def test_post_metadata_recovery_respects_frozen_window(
    ledger, protocol, task, monkeypatch, late_on_first_lookup
):
    plan, request = _plan(protocol, task, post_enabled=True)
    run = ledger.create_run(plan)
    calls = []
    late_at = 3 if late_on_first_lookup else 4

    def advance_past_deadline(_request):
        if len(calls) == late_at:
            delivered = ledger.db.execute("SELECT finished_at FROM deliveries").fetchone()[0]
            late = datetime.fromisoformat(delivered) + timedelta(seconds=121)
            monkeypatch.setattr(ledger_module, "now", lambda: late.isoformat())

    with _host(calls, "fixture", 503, "fixture", on_request=advance_past_deadline) as client:
        result = _step(ledger, run, plan, request, client)
    reason = "model_observation_timing_violation"
    if late_on_first_lookup:
        reason = "model_discovery_unresolved"
    assert result["reason"] == reason
    assert calls == ["GET", "POST"] + ["GET"] * (late_at - 2)
    assert ledger.attempt_observation_status(run)["status"] == "timing_violation"
    assert ledger.verify()["integrity"] == "verified"


def test_interrupted_post_retry_retains_get_and_prevents_generation_replay(
    tmp_path, protocol, task
):
    plan, request = _plan(protocol, task, post_enabled=True)
    path = tmp_path / "post-interrupted.sqlite"
    calls = []

    def interrupt_retry(_request):
        if calls == ["GET", "POST", "GET", "GET"]:
            raise KeyboardInterrupt

    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(plan)
        with _host(calls, "fixture", 503, on_request=interrupt_retry) as client:
            with pytest.raises(KeyboardInterrupt):
                _step(ledger, run, plan, request, client)
    with closing(Ledger(path, readonly=True)) as ledger:
        assert ledger.discovery_status(run)["postdispatch_gateway_failures"] == 1
        assert ledger.attempt_observation_status(run)["status"] == "missing_post"
        assert ledger.summary(run)["returned_samples"] == 1
        assert ledger.verify()["integrity"] == "verified"
    with closing(Ledger(path)) as ledger, _host(calls) as client:
        result = _step(ledger, run, plan, request, client)
        assert result["reason"] == "model_post_observation_missing"
    assert calls == ["GET", "POST", "GET", "GET"]


def test_live_post_token_cannot_reenter_an_interrupted_recheck(ledger, protocol, task):
    plan, request = _plan(protocol, task, post_enabled=True)
    run = ledger.create_run(plan)
    sample = ledger.samples(run)[0]["id"]
    calls = []

    def interrupt_retry(_request):
        if calls == ["GET", "POST", "GET", "GET"]:
            raise KeyboardInterrupt

    with _host(calls, "fixture", 503, "fixture", on_request=interrupt_retry) as client:
        transport = Transport(plan.model, client=client)
        pre = observe_run(ledger, run, transport)
        attempt = ledger.begin_attempt(sample, request, pre_observation_id=pre["observation_id"])
        delivery = transport.generate(request, OpenAIChat())
        post_token = ledger.finish_attempt(
            attempt, delivery.kind, delivery.evidence, delivery.status, delivery.generation
        )
        with pytest.raises(KeyboardInterrupt):
            observe_run(ledger, run, transport, attempt_id=attempt, post_token=post_token)
        with pytest.raises(StateError, match="recheck already authorized"):
            observe_run(ledger, run, transport, attempt_id=attempt, post_token=post_token)
    assert calls == ["GET", "POST", "GET", "GET"]
    assert ledger.attempt_observation_status(run)["status"] == "missing_post"
    assert ledger.verify()["integrity"] == "verified"


def test_post_retry_does_not_issue_get_if_failure_commit_crosses_deadline(
    ledger, protocol, task, monkeypatch
):
    plan, request = _plan(protocol, task, post_enabled=True)
    run = ledger.create_run(plan)
    original_event = ledger._event

    def advance_clock_during_failure_commit(kind, **event):
        original_event(kind, **event)
        if kind == "post_metadata_gateway_failure":
            delivered = ledger.db.execute("SELECT finished_at FROM deliveries").fetchone()[0]
            late = datetime.fromisoformat(delivered) + timedelta(seconds=121)
            monkeypatch.setattr(ledger_module, "now", lambda: late.isoformat())

    monkeypatch.setattr(ledger, "_event", advance_clock_during_failure_commit)
    calls = []
    with _host(calls, "fixture", 503, "fixture") as client:
        result = _step(ledger, run, plan, request, client)
    assert calls == ["GET", "POST", "GET"]
    assert result["reason"] == "model_discovery_unresolved"
    assert ledger.discovery_status(run)["postdispatch_gateway_failures"] == 1
    assert ledger.verify()["integrity"] == "verified"


def test_post_retry_clock_rollback_is_preserved_and_blocks_scoring(
    ledger, protocol, task, monkeypatch
):
    plan, request = _plan(protocol, task, post_enabled=True)
    run = ledger.create_run(plan)
    calls = []

    def change_clock(_request):
        if len(calls) in (3, 4):
            delivered = ledger.db.execute("SELECT finished_at FROM deliveries").fetchone()[0]
            observed = datetime.fromisoformat(delivered) + timedelta(seconds=5 - len(calls))
            monkeypatch.setattr(ledger_module, "now", lambda: observed.isoformat())

    with _host(calls, "fixture", 503, "fixture", on_request=change_clock) as client:
        result = _step(ledger, run, plan, request, client)
    assert calls == ["GET", "POST", "GET", "GET"]
    assert result["reason"] == "model_observation_timing_violation"
    violations = ledger.attempt_observation_status(run)["timing_violations"]
    assert [(v["phase"], v["gap_seconds"]) for v in violations] == [("post_recheck", -1.0)]
    assert ledger.verify()["integrity"] == "verified"


def test_historical_readonly_ledger_has_no_post_metadata_table(tmp_path, protocol, task):
    plan, request = _plan(protocol, task)
    path = tmp_path / "historical.sqlite"
    calls = []
    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(plan)
        with _host(calls, "fixture", "fixture") as client:
            assert _step(ledger, run, plan, request, client)["delivery"] == "returned"
        ledger.db.execute("DROP TABLE post_metadata_gateway_failures")
    original = path.read_bytes()
    with closing(Ledger(path, readonly=True)) as ledger:
        assert ledger.protocol(run).digest == plan.digest
        assert ledger.discovery_status(run)["status"] == "stable_observed"
        assert ledger.verify()["integrity"] == "verified"
    assert path.read_bytes() == original


def test_preflight_gateway_outage_can_resume_after_reopen(tmp_path, protocol, task):
    plan, request = _plan(protocol, task)
    path = tmp_path / "campaign.sqlite"
    calls = []
    with closing(Ledger(path)) as ledger:
        run = ledger.create_run(plan)
        with _host(calls, 502, 503) as client:
            assert _step(ledger, run, plan, request, client) == {
                "state": "stopped",
                "reason": "predispatch_metadata_unavailable",
            }
        assert calls == ["GET", "GET"]
        sample = ledger.samples(run)[0]["id"]
        with pytest.raises(StateError, match="pre-dispatch model observation"):
            ledger.begin_attempt(sample, request, pre_observation_id=2)
        assert ledger.db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0
    with closing(Ledger(path)) as ledger:
        with _host(calls, "fixture", "fixture") as client:
            assert _step(ledger, run, plan, request, client)["delivery"] == "returned"
        assert ledger.discovery_status(run)["predispatch_gateway_failures"] == 2
        assert ledger.verify()["integrity"] == "verified"
    assert calls == ["GET", "GET", "GET", "POST", "GET"]


@pytest.mark.parametrize(
    ("enabled", "statuses", "wire"),
    [
        (False, (504,), ["GET"]),
        (True, (401,), ["GET"]),
        (True, ("fixture", 504), ["GET", "POST", "GET"]),
    ],
)
def test_historical_hard_errors_and_post_lookup_remain_unresolved(
    ledger, protocol, task, enabled, statuses, wire
):
    plan, request = _plan(protocol, task, enabled=enabled)
    run = ledger.create_run(plan)
    calls = []
    with _host(calls, *statuses) as client:
        assert _step(ledger, run, plan, request, client)["reason"] == "model_discovery_unresolved"
    assert calls == wire
    assert ledger.discovery_status(run)["status"] == "unresolved"
    assert ledger.verify()["integrity"] == "verified"


def test_recheck_cannot_hide_observed_model_drift(ledger, protocol, task):
    plan, request = _plan(protocol, task)
    run = ledger.create_run(plan)
    calls = []
    with _host(calls, "initial", 504, "changed") as client:
        assert observe_run(ledger, run, Transport(plan.model, client=client))["status"] == (
            "stable_observed"
        )
        assert _step(ledger, run, plan, request, client)["reason"] == "model_discovery_unresolved"
    assert calls == ["GET", "GET", "GET"]
    assert ledger.discovery_status(run)["reason"] == "discovery identity changed"
    assert ledger.db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("field", "value"), [("method", "POST"), ("decoded_body_sha256", "f" * 64)]
)
def test_unverified_gateway_evidence_cannot_enable_recheck(ledger, protocol, task, field, value):
    plan, request = _plan(protocol, task)
    run = ledger.create_run(plan)
    calls = []
    with _host(calls, 504) as client:
        observations = Transport(plan.model, client=client).discover(OpenAIChat())
        observation = observations[0].model_dump(mode="json")
        observation["evidence"][field] = value
        record = {
            "model_spec_digest": plan.model.digest,
            "observations": [observation],
            "identity": discovery_identity(plan.model, observations),
        }
        assert ledger.record_model_observation(run, record)["status"] == "unresolved"
        assert _step(ledger, run, plan, request, client)["reason"] == "model_discovery_unresolved"
    assert calls == ["GET"]
    assert ledger.db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0
