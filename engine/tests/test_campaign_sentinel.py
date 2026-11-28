import json
import os
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pytest
from loopback_campaign_support import AuthoredRunner, answer, endpoint

from graybench import campaign_runner, cli
from graybench.campaign_sentinel import SentinelControl, make_sentinel_plan, run_sentinel
from graybench.campaign_setup import build_setup, execution_context
from graybench.contracts import ModelSpec
from graybench.datasets import JudgeTask, load_suite
from graybench.evaluation_campaign import cohort_identities
from graybench.identity import canonical, identity
from graybench.judgment_evidence import completion_binding
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.protected_campaign import (
    ProtectedCampaignSetup,
    build_protected_setup,
    freeze_protected_cohort,
)
from graybench.protected_semantic_judge import ProtectedSemanticJudge
from graybench.protected_task2 import task2_value_task
from graybench.protected_value_runner import ValueExecution
from graybench.providers import adapter
from graybench.run_abandonment import abandon_run, plan_abandonment
from graybench.upstream_evidence import capture_judgment

IMAGE = "sha256:" + "a" * 64


@dataclass(frozen=True)
class Result:
    outcome: str
    judge_digest: str
    evidence: dict


@pytest.fixture
def guarded(model, task, ledger):
    task = JudgeTask(
        public=task,
        canonical_solution="private",
        upstream_test="def check(candidate): pass",
        upstream_difficulty="fixture",
    )
    key = f"{task.public.suite}/{task.public.task_id}"
    setup = build_setup("sentinel-fixture", model, (task,), IMAGE, protocol_version="3.3")
    judge = setup.judge()
    manifest = judge.configuration(task)[1]
    control = SentinelControl(
        case_id="known-reference",
        task_key=key,
        expected="pass",
        completion=f"def {task.public.entry_point}():\n    return 1\n",
    )
    plan = make_sentinel_plan(setup, cohort_identities((task,), judge), (control,))
    context = {**execution_context(setup), "sentinel_plan": plan.model_dump(mode="json")}
    run = ledger.create_run(setup.protocol, context)
    return setup, plan, control, run, manifest


def result(control, manifest, outcome):
    message, artifact = capture_judgment(
        canonical({"kind": "judgment", "outcome": outcome, "evidence": {}}) + b"\n",
        limit=manifest["output_limit"],
    )
    return Result(
        outcome,
        identity(manifest),
        {
            "manifest": manifest,
            **completion_binding(control.completion),
            "termination_source": "trusted_judgment",
            "trusted_judgment": message,
            "trusted_judgment_artifact": artifact,
        },
    )


def test_preflight_is_a_durable_gate_and_receipt(ledger, guarded, task):
    setup, plan, control, run, manifest = guarded
    summary = ledger.summary(run)
    assert summary["score_blockers"][-1] == "sentinel_before_pending"
    assert (
        plan.cases[0].completion_sha256
        == completion_binding(control.completion)["completion_sha256"]
    )
    assert control.completion not in str(ledger.context(run))
    sample = ledger.samples(run)[0]["id"]
    request = adapter(setup.protocol.model.adapter).prepare(setup.protocol.model, task, None)
    with pytest.raises(StateError, match="sentinel_before_pending"):
        ledger.begin_attempt(sample, request)
    with pytest.raises(StateError, match="all planned judgments"):
        run_sentinel(
            ledger, run, "after", (control,), lambda record: result(record, manifest, "pass")
        )
    assert not ledger.db.in_transaction
    with pytest.raises(StateError, match="frozen control roster"):
        run_sentinel(
            ledger,
            run,
            "before",
            (control.model_copy(update={"completion": "def other(): pass"}),),
            lambda record: result(record, manifest, "pass"),
        )
    assert ledger.sentinel_status(run)["before"] == "pending"

    def check(record):
        assert ledger.sentinel_status(run)["before"] == "started"
        return result(record, manifest, "pass")

    assert run_sentinel(ledger, run, "before", (control,), check)["state"] == "passed"
    assert ledger.sentinel_status(run)["before"] == "passed"
    assert "run_sentinel_events" in ledger.verify()["row_bindings"]["tables"]
    with pytest.raises(StateError, match="already claimed"):
        run_sentinel(ledger, run, "before", (control,), check)


@pytest.mark.parametrize("failure", ["mismatch", "exception", "interruption"])
def test_failed_or_interrupted_preflight_keeps_dispatch_closed(ledger, guarded, failure):
    setup, _, control, run, manifest = guarded

    def check(record):
        if failure == "interruption":
            raise KeyboardInterrupt
        if failure == "exception":
            raise RuntimeError("local test exception")
        return result(record, manifest, "fail")

    if failure == "interruption":
        with pytest.raises(KeyboardInterrupt):
            run_sentinel(ledger, run, "before", (control,), check)
        assert ledger.sentinel_status(run)["before"] == "started"
        blocker = "sentinel_before_started"
    else:
        assert run_sentinel(ledger, run, "before", (control,), check)["state"] == "failed"
        blocker = "sentinel_before_failed"
    assert blocker in ledger.summary(run)["score_blockers"]
    assert ledger.summary(run)["pass_at_1"] is None
    assert ledger.verify()["integrity"] == "verified"


def test_replay_requires_a_durable_phase_claim(ledger, guarded):
    _, plan, control, run, manifest = guarded
    judgment = result(control, manifest, "pass")
    batch = {
        "plan_digest": plan.digest,
        "host_contract_digest": identity(ledger.context(run)["host_contract"]),
        "run_id": run,
        "phase": "before",
        "receipts": [
            {
                "case_id": control.case_id,
                "completion": control.completion,
                "outcome": judgment.outcome,
                "judge_digest": judgment.judge_digest,
                "evidence": judgment.evidence,
            }
        ],
    }
    with ledger.transaction():
        digest = ledger._blob(batch)
        ledger.db.execute(
            "INSERT INTO run_sentinel_events VALUES (?,?,?,?,?)",
            (run, "before", "result", "2026-11-28T00:00:00+00:00", digest),
        )
        ledger._event("sentinel_phase", run_id=run, phase="before", mark="result", content=digest)
    with pytest.raises(StateError, match="prior durable phase claim"):
        ledger.verify()


def test_quarantined_campaign_can_be_abandoned_without_revealing_scores(ledger, guarded):
    _, _, control, run, manifest = guarded
    run_sentinel(ledger, run, "before", (control,), lambda case: result(case, manifest, "fail"))
    plan = plan_abandonment(ledger, run, reason="Failed reference check", workers_stopped=True)
    assert plan.snapshot["passes"] is None
    assert abandon_run(ledger, plan)["state"] == "abandoned"
    assert ledger.verify()["integrity"] == "verified"


def test_loaded_credential_cannot_enter_a_sentinel_case_id(guarded, monkeypatch):
    setup, plan, control, _, _ = guarded
    secret = "testing-synthetic-token-not-a-provider-key"
    monkeypatch.setenv("GRAYBENCH_TEST_SENTINEL_CREDENTIAL", secret)
    model = setup.protocol.model.model_copy(
        update={"credential_env": "GRAYBENCH_TEST_SENTINEL_CREDENTIAL"}
    )
    setup = setup.model_copy(
        update={"protocol": setup.protocol.model_copy(update={"model": model})}
    )
    with pytest.raises(ValueError, match="sentinel control"):
        make_sentinel_plan(
            setup, {"judges": plan.judges}, (control.model_copy(update={"case_id": secret}),)
        )


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_native_cli_binds_its_pinned_reference_without_dispatch(
    suite, tmp_path, monkeypatch, capsys
):
    cache_text = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache_text:
        pytest.skip("Exact pinned cache required")
    cache = Path(cache_text)
    model_path, setup_path, controls_path, plan_path, database = (
        tmp_path / name
        for name in ("model.json", "setup.json", "controls.json", "phase.json", "native.sqlite")
    )
    model = ModelSpec(adapter="ollama", model="fixture", base_url="http://127.0.0.1:11434")
    model_path.write_bytes(canonical(model.model_dump(mode="json")))
    task = load_suite(suite, cache)[0]
    key = f"{suite}/{task.public.task_id}"
    control = SentinelControl(
        case_id="canonical", task_key=key, expected="pass", completion=task.canonical_solution
    )
    controls_path.write_bytes(canonical([control.model_dump(mode="json")]))

    def invoke(command, *args):
        monkeypatch.setattr(sys, "argv", ["graybench", command, *map(str, args)])
        cli.main()
        return json.loads(capsys.readouterr().out)

    invoke(
        "native-plan",
        model_path,
        cache,
        setup_path,
        "--name",
        "native-sentinel",
        "--label",
        "native pinned fixture",
        "--suite",
        suite,
        "--population",
        "custom_development",
        "--task",
        key,
        "--image",
        IMAGE,
    )
    plan = invoke("sentinel-plan", setup_path, cache, controls_path, plan_path)
    run = invoke("native-create", setup_path, cache, database, "--sentinel-plan", plan_path)[
        "run_id"
    ]
    with closing(Ledger(database, readonly=True)) as book:
        status = book.summary(run)["sentinels"]
        assert status["plan_digest"] == plan["plan_digest"]
        assert status["before"] == "pending"
        assert not book.db.execute("SELECT 1 FROM attempts").fetchone()


@pytest.mark.parametrize("suite", ["normal", "hard"])
@pytest.mark.parametrize("after_ok", [True, False])
def test_guarded_cli_loopback_seals_or_withholds_the_score(
    suite, after_ok, tmp_path, monkeypatch, capsys
):
    cache_text = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache_text:
        pytest.skip("Exact pinned cache required")
    cache = Path(cache_text)
    available, runtime_ok = [False], [True]

    class FixtureRunner(AuthoredRunner):
        def execute(self, contract, completion, calls):
            if not runtime_ok[0]:
                return ValueExecution(
                    "infrastructure_error", (), {"reason": "fixture runtime failure"}
                )
            return super().execute(contract, completion, calls)

    monkeypatch.setattr(
        ProtectedCampaignSetup,
        "judge",
        lambda self, docker="docker": ProtectedSemanticJudge(FixtureRunner()),
    )

    def runtime(*_args):
        return None if available[0] else {"state": "stopped", "reason": "fixture_image_unavailable"}

    monkeypatch.setattr(cli, "unavailable_runtime", runtime)
    monkeypatch.setattr(campaign_runner, "unavailable_runtime", runtime)

    def invoke(command, *args):
        monkeypatch.setattr(sys, "argv", ["graybench", command, *map(str, args)])
        cli.main()
        return json.loads(capsys.readouterr().out)

    source = load_suite(suite, cache)[2]
    task = task2_value_task(source)
    cohort = freeze_protected_cohort(
        (task,),
        cache=cache,
        suite=suite,
        image=FixtureRunner.image,
        label="sentinel wire fixture",
        excluded={
            f"{suite}/qiskitHumanEval/{index}": "out_of_scope_development"
            for index in range(151)
            if index != 2
        },
    )
    key = f"{suite}/{task.contract.public.task_id}"
    controls = [
        {
            "case_id": "reference" if correct else "orthogonal",
            "task_key": key,
            "expected": "pass" if correct else "fail",
            "completion": answer(suite, correct),
        }
        for correct in (True, False)
    ]
    spec_path, plan_path, control_path, db_path = (
        tmp_path / name for name in ("setup.json", "sentinels.json", "controls.json", "run.sqlite")
    )
    control_path.write_bytes(canonical(controls))

    with endpoint("ollama", suite, "returned") as (url, generation_path, wire):
        model = ModelSpec(adapter="ollama", model="fixture", base_url=url)
        setup = build_protected_setup("sentinel fixture", model, cohort, (task,), cache=cache)
        spec_path.write_bytes(canonical(setup.model_dump(mode="json")))
        plan = invoke("sentinel-plan", spec_path, cache, control_path, plan_path)
        run = invoke("protected-create", spec_path, cache, db_path, "--sentinel-plan", plan_path)[
            "run_id"
        ]
        assert plan["controls"] == 2 and not wire
        assert all(
            canonical(control["completion"])[1:-1] not in plan_path.read_bytes()
            for control in controls
        )
        assert invoke("campaign-run", db_path, run, cache)["reason"] == "sentinel_before_pending"
        before = ("sentinel-check", db_path, run, cache, control_path, "--phase", "before")
        assert invoke(*before)["reason"] == "fixture_image_unavailable"
        assert not wire
        available[0] = True
        assert invoke(*before)["state"] == "passed"
        assert not wire
        ordinary = invoke("campaign-run", db_path, run, cache)
        assert ordinary["reason"] == "sentinel_after_pending"
        assert ordinary["summary"]["pass_at_1"] is None
        assert ordinary["summary"]["passes"] is None
        assert ordinary["summary"]["outcome_counts"] is None
        assert ordinary["summary"]["per_task"] is None
        assert ordinary["summary"]["judged_samples"] == 1
        requests = [record for record in wire if record["path"] == generation_path]
        assert len(requests) == 1
        assert json.loads(requests[0]["body"])["messages"] == [
            {"role": "user", "content": task.contract.public.prompt}
        ]
        reads = len(wire)
        runtime_ok[0] = after_ok
        after = invoke("sentinel-check", db_path, run, cache, control_path, "--phase", "after")
        assert after["state"] == ("passed" if after_ok else "failed")
        assert len(wire) == reads

    with closing(Ledger(db_path, readonly=True)) as book:
        summary = book.summary(run)
        assert summary["pass_at_1"] == (1.0 if after_ok else None)
        assert summary["passes"] == (1 if after_ok else None)
        assert summary["judged_samples"] == 1
        assert summary["publication_eligible"] is False
        assert summary["sentinels"]["reports"]["after"] == after["report_digest"]
        assert "run_sentinel_events" in book.verify()["row_bindings"]["tables"]
        assert book.db.execute("SELECT outcome FROM judgments").fetchone()[0] == "pass"
    bundle = tmp_path / "bundle"
    exported = export_ledger_bundle(db_path, bundle)
    assert verify_ledger_bundle(bundle)["manifest_sha256"] == exported["manifest_sha256"]
