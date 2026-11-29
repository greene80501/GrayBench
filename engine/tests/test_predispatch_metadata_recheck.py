"""Retain gateway outages and require fresh identity evidence before dispatch."""

import json
from contextlib import closing

import httpx
import pytest

from graybench.campaign import GenerationRunner
from graybench.contracts import ModelObservationTiming, ModelSpec, Protocol
from graybench.ledger import Ledger, StateError
from graybench.model_discovery import discovery_identity, observe_run
from graybench.provenance import source_manifest
from graybench.providers import OpenAIChat
from graybench.transport import Transport


def _plan(protocol, task, *, enabled=True):
    model = ModelSpec(
        adapter="openai-chat", model="test-model", base_url="https://provider.example/v1"
    )
    request = OpenAIChat().prepare(model, task, None)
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
    return Protocol.model_validate_json(json.dumps(plan)), request


def _host(calls, *statuses):
    metadata = iter(statuses)

    def handle(request):
        calls.append(request.method)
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
