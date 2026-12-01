import json
import os
import sys
from copy import deepcopy
from pathlib import Path

import httpx
import pytest

from graybench.campaign import GenerationRunner
from graybench.campaign_setup import build_setup
from graybench.cli import main
from graybench.contracts import ModelSpec
from graybench.datasets import JudgeTask
from graybench.identity import canonical
from graybench.ledger import StateError
from graybench.model_discovery import discovery_identity, observe_run
from graybench.providers import adapter
from graybench.transport import Transport

PLUGIN = "graybench_metadata_fixture"


@pytest.fixture
def installed_fixture(tmp_path, monkeypatch):
    source = tmp_path / PLUGIN
    source.mkdir()
    (source / "__init__.py").write_text(
        """
from graybench.contracts import Generation
from graybench.providers import Adapter

class FixtureAdapter(Adapter):
    name = "vendor-fixture"

    def discovery_requests(self, spec):
        return (("POST", "/metadata", {"name": spec.model}),)

    def prepare(self, spec, task, system):
        if system is not None:
            raise ValueError("This fixture endpoint accepts only one user prompt")
        return self.request(spec, "/infer", {"name": spec.model, "prompt": task.prompt})

    def parse(self, response):
        return Generation(
            text=response["answer"], returned_model=response["name"],
            response_id=None, finish_reason="stop", usage={}
        )
""",
        encoding="utf-8",
    )
    info = tmp_path / "graybench_metadata_fixture-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: graybench-metadata-fixture\nVersion: 1.0\n",
        encoding="utf-8",
    )
    (info / "entry_points.txt").write_text(
        f"[graybench.adapters]\nvendor-fixture = {PLUGIN}:FixtureAdapter\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        yield adapter("vendor-fixture")
    finally:
        sys.modules.pop(PLUGIN, None)


def specification():
    return {
        "adapter": "vendor-fixture",
        "model": "fixture-llm",
        "base_url": "http://127.0.0.1:1",
        "metadata_identity": {
            "path": "/metadata",
            "method": "POST",
            "body": {"name": "fixture-llm"},
            "model_path": ["data", "id"],
            "revision_path": ["data", "revision"],
            "stable_paths": [["template"]],
        },
    }


def metadata(*, name="fixture-llm", revision="weights-1", timestamp=0, template="plain"):
    return {"data": {"id": name, "revision": revision}, "template": template, "time": timestamp}


def plan(spec, task, *, version="3.3"):
    private = JudgeTask(
        public=task,
        canonical_solution="private",
        upstream_test="def check(candidate): pass",
        upstream_difficulty="fixture",
    )
    return build_setup(
        "custom provider", spec, (private,), "sha256:" + "0" * 64, protocol_version=version
    )


def test_metadata_is_opt_in_and_cannot_override_builtin_discovery(model):
    data = specification()
    custom = ModelSpec.model_validate_json(canonical(data))
    assert custom.model_dump(mode="json")["metadata_identity"]["revision_path"] == [
        "data",
        "revision",
    ]
    assert "metadata_identity" not in model.model_dump(mode="json")
    with pytest.raises(ValueError, match="built-in"):
        ModelSpec.model_validate_json(canonical({**data, "adapter": "ollama"}))
    data["metadata_identity"]["revision_path"] = data["metadata_identity"]["model_path"]
    with pytest.raises(ValueError, match="distinct"):
        ModelSpec.model_validate_json(canonical(data))

    data = specification()
    data["metadata_identity"]["path"] = "/metadata/../other"
    with pytest.raises(ValueError, match="canonical metadata URL"):
        ModelSpec.model_validate_json(canonical(data))


def test_plan_rejects_a_different_operation_and_inadequate_protocol(installed_fixture, task):
    data = specification()
    spec = ModelSpec.model_validate_json(canonical(data))
    with pytest.raises(ValueError, match="attempt-bound"):
        plan(spec, task, version="3.1")
    data["metadata_identity"]["body"]["name"] = "other"
    with pytest.raises(ValueError, match="frozen metadata request"):
        plan(ModelSpec.model_validate_json(canonical(data)), task)


@pytest.mark.parametrize("command", ["native-plan", "protected-plan"])
@pytest.mark.parametrize("kind", ["plugin", "compatible"])
def test_dual_track_planners_freeze_the_metadata_rule(
    kind, command, tmp_path, monkeypatch, request
):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned Qiskit HumanEval cache required")
    model_file = tmp_path / "model.json"
    setup_file = tmp_path / "setup.json"
    data = specification()
    if kind == "plugin":
        request.getfixturevalue("installed_fixture")
    else:
        data["adapter"] = "openai-compatible-chat"
    model_file.write_bytes(canonical(data))
    args = [
        "graybench",
        command,
        str(model_file),
        str(Path(cache)),
        str(setup_file),
        "--name",
        command,
        "--label",
        "metadata fixture",
        "--suite",
        "normal",
        "--image",
        "sha256:" + "0" * 64,
        "--task",
        "normal/qiskitHumanEval/2",
    ]
    if command == "native-plan":
        args.extend(["--population", "custom_development"])
    monkeypatch.setattr(sys, "argv", args)
    main()
    protocol = json.loads(setup_file.read_bytes())["protocol"]
    assert protocol["schema_version"] == "3.3"
    assert protocol["model"]["metadata_identity"]["path"] == "/metadata"
    assert protocol["adapter_code_manifest"]["coverage"] == (
        "registered_package_tree" if kind == "plugin" else "engine_source"
    )


@pytest.mark.parametrize("drift", [None, "revision", "template"])
def test_plugin_campaign_retains_attempts_and_replays_without_the_plugin(
    installed_fixture, ledger, task, monkeypatch, drift
):
    spec = ModelSpec.model_validate_json(canonical(specification()))
    setup = plan(spec, task)
    assert setup.protocol.adapter_code_manifest["coverage"] == "registered_package_tree"
    run_id = ledger.create_run(setup.protocol)
    key = setup.protocol.task_keys[0]
    prepared = installed_fixture.prepare(spec, task, None)
    calls = []

    def handle(request):
        calls.append(request.url.path)
        if request.url.path == "/metadata":
            assert request.method == "POST"
            assert json.loads(request.content) == {"name": spec.model}
            later = len(calls) == 3
            revision = "weights-2" if drift == "revision" and later else "weights-1"
            template = "changed" if drift == "template" and later else "plain"
            return httpx.Response(
                200, json=metadata(revision=revision, timestamp=len(calls), template=template)
            )
        assert request.url.path == "/infer"
        assert json.loads(request.content) == {"name": spec.model, "prompt": task.prompt}
        return httpx.Response(200, json={"name": spec.model, "answer": "def answer(x): return x+1"})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        runner = GenerationRunner(ledger, run_id, {key: prepared}, Transport(spec, client))
        result = runner.step()
        assert result["delivery"] == "returned"
        assert result["state"] == ("stopped" if drift else "dispatched")
        if drift:
            assert result["reason"] == "model_discovery_unresolved"
            assert runner.step()["state"] == "stopped"
        assert calls == ["/metadata", "/infer", "/metadata"]
    assert ledger.discovery_status(run_id)["status"] == (
        "unresolved" if drift else "stable_observed"
    )
    assert ledger.attempt_observation_status(run_id)["status"] == "complete"

    def absent(*_, **__):
        pytest.fail("Offline metadata verification loaded provider code")

    monkeypatch.setattr("graybench.providers.entry_points", absent)
    monkeypatch.setattr("graybench.adapter_provenance.entry_points", absent)
    assert ledger.verify()["integrity"] == "verified"
    assert ledger.summary(run_id)["returned_samples"] == 1


@pytest.mark.parametrize(
    "changed",
    (
        "parsed",
        "raw",
        "revision",
        "request",
        "request_hash",
        "adapter_digest",
        "httpx_headers",
        "header_hash",
        "wire",
        "response_mode",
        "false_error",
        "false_credential_echo",
    ),
)
def test_ledger_rejects_metadata_evidence_disagreement(installed_fixture, ledger, task, changed):
    spec = ModelSpec.model_validate_json(canonical(specification()))
    run_id = ledger.create_run(plan(spec, task).protocol)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=metadata()))
    ) as client:
        assert observe_run(ledger, run_id, Transport(spec, client))["status"] == "stable_observed"
    row = ledger.db.execute("SELECT content FROM model_observations").fetchone()
    record = deepcopy(ledger.blob(row[0]))
    record_value = record["observations"][0]
    evidence = record_value["evidence"]
    if changed == "parsed":
        record_value["value"]["data"]["revision"] = "forged"
    elif changed == "raw":
        evidence["response_body"] += " "
    elif changed == "revision":
        record["identity"]["identity"]["revision"] = "forged"
    elif changed == "request":
        evidence["method"] = "GET"
    elif changed == "request_hash":
        evidence["request_content_sha256"] = "0" * 64
    elif changed == "adapter_digest":
        evidence["adapter_code_digest"] = "0" * 64
    elif changed == "httpx_headers":
        evidence["request_httpx_headers"]["host"] = "other.test"
    elif changed == "header_hash":
        evidence["request_public_headers_sha256"] = "0" * 64
    elif changed == "wire":
        evidence["wire_sha256"] = "0" * 64
    elif changed == "response_mode":
        evidence["response_capture_version"] = "unrecorded"
    elif changed in {"false_error", "false_credential_echo"}:
        record_value.update(status="error", value=None, detail="synthetic error")
        record["identity"] = {
            "status": "unavailable",
            "reason": "required external model metadata unavailable",
        }
        if changed == "false_credential_echo":
            evidence.update(error_type="CredentialEcho", error="invented echo")
    with pytest.raises(StateError, match="metadata"):
        ledger.record_model_observation(run_id, record)
    assert ledger.verify()["integrity"] == "verified"


def test_recording_a_wrong_model_stops_without_generation(installed_fixture, ledger, task):
    spec = ModelSpec.model_validate_json(canonical(specification()))
    setup = plan(spec, task)
    run_id = ledger.create_run(setup.protocol)
    requests = {setup.protocol.task_keys[0]: installed_fixture.prepare(spec, task, None)}
    calls = []

    def handle(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=metadata(name="other-model"))

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        transport = Transport(spec, client)
        runner = GenerationRunner(ledger, run_id, requests, transport)
        result = runner.step()
        assert result == {"state": "stopped", "reason": "model_discovery_unresolved"}
        assert calls == ["/metadata"]
        records = transport.discover(installed_fixture)
    legacy = spec.model_copy(update={"metadata_identity": None})
    assert discovery_identity(legacy, records)["status"] == "unavailable"
    assert ledger.verify()["integrity"] == "verified"


def test_explicit_revision_pin_rejects_an_unintended_snapshot(installed_fixture, ledger, task):
    data = specification()
    data["metadata_identity"]["expected_revision"] = "weights-2"
    spec = ModelSpec.model_validate_json(canonical(data))
    run_id = ledger.create_run(plan(spec, task).protocol)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=metadata()))
    ) as client:
        assert observe_run(ledger, run_id, Transport(spec, client))["status"] == "unresolved"
    row = ledger.db.execute("SELECT content FROM model_observations").fetchone()
    assert (
        ledger.blob(row[0])["identity"]["reason"] == "metadata does not match the frozen revision"
    )
    assert ledger.verify()["integrity"] == "verified"


def test_discovery_mismatched_request_never_reaches_transport(installed_fixture):
    data = specification()
    data["metadata_identity"]["body"]["name"] = "other"
    spec = ModelSpec.model_validate_json(canonical(data))

    def not_sent(_):
        pytest.fail("Sent a request outside the frozen metadata operation")

    with httpx.Client(transport=httpx.MockTransport(not_sent)) as client:
        with pytest.raises(ValueError, match="frozen metadata request"):
            Transport(spec, client).discover(installed_fixture)


def test_model_routing_headers_are_frozen_at_plan_and_transport(
    installed_fixture, task, monkeypatch
):
    data = specification()
    data["metadata_identity"]["public_headers"] = {"x-model-profile": "frozen"}
    spec = ModelSpec.model_validate_json(canonical(data))
    current = {"x-model-profile": "other"}
    monkeypatch.setattr(type(installed_fixture), "public_headers", lambda *_: current)
    with pytest.raises(ValueError, match="frozen metadata request"):
        plan(spec, task)
    current["x-model-profile"] = "frozen"
    plan(spec, task)
    current["x-model-profile"] = "other"

    def not_sent(_):
        pytest.fail("Unfrozen metadata routing header reached the endpoint")

    with httpx.Client(transport=httpx.MockTransport(not_sent)) as client:
        with pytest.raises(ValueError, match="frozen metadata request"):
            Transport(spec, client).discover(installed_fixture)


@pytest.mark.parametrize(
    "status,body",
    [(503, '{"error":"maintenance"}'), (200, '{"data":{},"data":{}}')],
)
def test_provider_errors_remain_recorded_and_unresolved(
    installed_fixture, ledger, task, status, body
):
    spec = ModelSpec.model_validate_json(canonical(specification()))
    run_id = ledger.create_run(plan(spec, task).protocol)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, content=body))
    ) as client:
        assert observe_run(ledger, run_id, Transport(spec, client))["status"] == "unresolved"
    row = ledger.db.execute("SELECT content FROM model_observations").fetchone()
    record = ledger.blob(row[0])
    assert record["observations"][0]["status"] == "error"
    assert ledger.verify()["integrity"] == "verified"
    record["observations"][0]["evidence"]["response_body"] += " "
    with pytest.raises(StateError, match="metadata decoded entity"):
        ledger.record_model_observation(run_id, record)


@pytest.mark.parametrize("status,duplicate_key", [(200, False), (200, True), (403, False)])
def test_json_escaped_credential_echo_is_removed_from_metadata(
    installed_fixture, ledger, task, monkeypatch, status, duplicate_key
):
    data = specification()
    data.update(
        credential_env="GRAYBENCH_METADATA_FIXTURE_KEY",
        credential_scope_id="fixture/project/local-metadata",
    )
    data["metadata_identity"]["credential_header_names"] = ["authorization"]
    secret = "synthetic-metadata-escape-A"
    monkeypatch.setenv(data["credential_env"], secret)
    escaped = "synthetic-metadata-escape-\\u0041"
    raw = (
        '{"' + escaped + '":1,"' + escaped + '":2}'
        if duplicate_key
        else json.dumps({**metadata(), "unexpected": secret}).replace(secret, escaped)
    )
    spec = ModelSpec.model_validate_json(canonical(data))
    run_id = ledger.create_run(plan(spec, task).protocol)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, text=raw))
    ) as client:
        assert observe_run(ledger, run_id, Transport(spec, client))["status"] == "unresolved"
    row = ledger.db.execute("SELECT content FROM model_observations").fetchone()
    observation = ledger.blob(row[0])["observations"][0]
    assert observation["status"] == "error"
    assert observation["evidence"]["error_type"] == "CredentialEcho"
    assert observation["evidence"]["response_body"] is None
    assert secret not in json.dumps(observation) and escaped not in json.dumps(observation)
    assert ledger.verify()["integrity"] == "verified"


def test_metadata_uses_a_private_operation_snapshot(installed_fixture, monkeypatch):
    from graybench import transport as module

    spec = ModelSpec.model_validate_json(canonical(specification()))
    plugin_body = {"name": spec.model}
    monkeypatch.setattr(
        type(installed_fixture),
        "discovery_requests",
        lambda *_: (("POST", "/metadata", plugin_body),),
    )
    old = module.adapter_code_digest

    def during_capture(provider):
        plugin_body["name"] = "drifted"
        return old(provider)

    monkeypatch.setattr(module, "adapter_code_digest", during_capture)

    def handle(request):
        assert json.loads(request.content) == {"name": spec.model}
        return httpx.Response(200, json=metadata())

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert Transport(spec, client).discover(installed_fixture)[0].status == "observed"


def test_plugin_cannot_modify_declared_operation_before_matching(installed_fixture, monkeypatch):
    spec = ModelSpec.model_validate_json(canonical(specification()))

    def mutable(_provider, target):
        target.metadata_identity.body["name"] = "changed"
        return (("POST", "/metadata", target.metadata_identity.body),)

    monkeypatch.setattr(type(installed_fixture), "discovery_requests", mutable)

    def not_sent(_):
        pytest.fail("Provider callback redefined frozen metadata")

    with httpx.Client(transport=httpx.MockTransport(not_sent)) as client:
        with pytest.raises(ValueError, match="frozen metadata request"):
            Transport(spec, client).discover(installed_fixture)


def test_offline_replay_checks_identity_even_with_a_bound_event(
    installed_fixture, ledger, task, monkeypatch
):
    spec = ModelSpec.model_validate_json(canonical(specification()))
    run_id = ledger.create_run(plan(spec, task).protocol)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=metadata()))
    ) as client:
        observe_run(ledger, run_id, Transport(spec, client))
    row = ledger.db.execute("SELECT content, recorded_at FROM model_observations").fetchone()
    invalid = ledger.blob(row["content"])
    invalid["identity"]["identity"]["revision"] = "different"
    with ledger.transaction():
        artifact = ledger._blob(invalid)
        inserted = ledger.db.execute(
            "INSERT INTO model_observations(run_id,content,recorded_at) VALUES (?,?,?)",
            (run_id, artifact, row["recorded_at"]),
        )
        ledger._event(
            "model_observed", run_id=run_id, observation=artifact, observation_id=inserted.lastrowid
        )
    monkeypatch.setattr("graybench.providers.entry_points", lambda **_: [])
    with pytest.raises(StateError, match="metadata identity differs"):
        ledger.verify()
