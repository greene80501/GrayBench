"""Bind a batched response to the exact pinned evaluator and durable judgment."""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event

import httpx
import pytest
from test_batch_journal import gemini_ack
from test_batch_plan import ROUTES, RUN_ID
from test_batch_poll import gemini_status
from test_batch_results import finish_gemini, gemini_row, planned

from graybench import cli
from graybench.batch_journal import BatchJournal
from graybench.batch_plan import build_batch_roster
from graybench.contracts import BatchGenerationCondition, BatchProtocol, ModelSpec
from graybench.datasets import load_suite
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.ledger_evidence import event_records, verify_records
from graybench.providers import adapter
from graybench.transport import Transport

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")


def test_import_admits_all_slots_atomically_and_replays_after_restart(ledger, tmp_path):
    from graybench.batch_controls import batch_score

    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=2)
    shard = roster.shards[0]
    finish_gemini(
        journal,
        shard,
        protocol.evaluation.model,
        [gemini_row(shard.items[1].key, refused=True), gemini_row(shard.items[0].key)],
    )
    imported = journal.import_results(RUN_ID)
    assert imported.roster_digest == roster.digest
    assert imported.shards[0] == journal.results(RUN_ID, 0)
    assert batch_score(journal, RUN_ID)["score_blockers"] == ["control_plan_missing"]
    assert ledger.db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0
    assert ledger.verify()["events"] == 5
    with closing(Ledger(ledger.path)) as reopened:
        resumed = BatchJournal(reopened)
        assert resumed.import_results(RUN_ID) == imported
        assert reopened.verify()["events"] == 5
    output = tmp_path / "bundle"
    saved = export_ledger_bundle(ledger.path, output)
    assert (
        verify_ledger_bundle(output, expected_manifest_digest=saved["manifest_sha256"])["integrity"]
        == "verified"
    )


def test_import_refuses_a_partial_roster_without_mutation(ledger):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=2)
    shard = roster.shards[0]
    finish_gemini(journal, shard, protocol.evaluation.model, [gemini_row(shard.items[0].key)])
    with pytest.raises(StateError, match="complete"):
        journal.import_results(RUN_ID)
    assert ledger.verify()["events"] == 4
    assert ledger.db.execute("SELECT count(*) FROM batch_result_imports").fetchone()[0] == 0


def test_interrupted_import_rolls_back_its_row_and_event(ledger, monkeypatch):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=1)
    (shard,) = roster.shards
    finish_gemini(journal, shard, protocol.evaluation.model, [gemini_row(shard.items[0].key)])
    event = ledger._event

    def interrupted(kind, **data):
        event(kind, **data)
        raise OSError("interrupted before commit")

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "_event", interrupted)
        with pytest.raises(OSError, match="interrupted before commit"):
            journal.import_results(RUN_ID)

    assert ledger.verify()["events"] == 4
    assert ledger.db.execute("SELECT count(*) FROM batch_result_imports").fetchone()[0] == 0
    assert journal.import_results(RUN_ID).roster_digest == roster.digest
    assert ledger.verify()["events"] == 5


def test_late_conflicting_provider_read_cannot_replace_existing_import(ledger):
    journal, roster, protocol, _ = planned(ledger, ROUTES[1], repeats=1)
    (shard,) = roster.shards
    model = protocol.evaluation.model
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=gemini_ack(shard)
    )
    terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
    key = shard.items[0].key
    ready, release = Event(), Event()

    def response(row):
        return httpx.Response(
            200,
            content=canonical(
                {**terminal, "response": {**terminal["response"], "inlinedResponses": [row]}}
            ),
        )

    def slower_terminal(_request):
        ready.set()
        assert release.wait(10)
        return response(gemini_row(key, refused=True))

    def slow_poll():
        with (
            closing(Ledger(ledger.path)) as reopened,
            httpx.Client(transport=httpx.MockTransport(slower_terminal)) as client,
        ):
            BatchJournal(reopened).poll(RUN_ID, 0, Transport(model, client=client))

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(slow_poll)
        try:
            assert ready.wait(10)
            with httpx.Client(
                transport=httpx.MockTransport(lambda _request: response(gemini_row(key)))
            ) as client:
                journal.poll(RUN_ID, 0, Transport(model, client=client))
            imported = journal.import_results(RUN_ID)
        finally:
            release.set()
        pending.result(timeout=10)

    assert journal.status(RUN_ID, 0)["terminal_conflict"]
    with pytest.raises(StateError, match="complete"):
        journal.import_results(RUN_ID)
    saved = ledger.db.execute("SELECT content FROM batch_result_imports").fetchone()[0]
    assert saved == imported.digest
    assert ledger.verify()["events"] == 6


def frozen_judge(suite, track, model, cache):
    from graybench.campaign_setup import build_setup
    from graybench.native_campaign import build_native_setup
    from graybench.native_cohort import freeze_native_cohort, suite_keys, task_key
    from graybench.protected_campaign import build_protected_setup, freeze_protected_cohort
    from graybench.protected_task2 import task2_value_task

    if track == "protected-value":
        pinned = load_suite(suite, cache)[2]
        task = task2_value_task(pinned)
        cohort = freeze_protected_cohort(
            (task,),
            cache=cache,
            suite=suite,
            image=IMAGE,
            label="Pinned value-only batch grading control",
            excluded={
                key: "outside this control" for key in suite_keys(suite) - {task_key(pinned)}
            },
        )
        return build_protected_setup(
            "batch-protected-value", model, cohort, (task,), cache=cache, repeats=2
        )
    task_number = 34 if track == "protected-sampler" else 0
    task = load_suite(suite, cache)[task_number]
    if track == "native":
        cohort = freeze_native_cohort(
            (task,),
            cache=cache,
            suite=suite,
            population="custom_development",
            image=IMAGE,
            extraction="unique_entrypoint_fence_v4",
            label="Pinned batch grading control",
            excluded={key: "outside this control" for key in suite_keys(suite) - {task_key(task)}},
        )
        return build_native_setup("batch-native", model, cohort, (task,), cache=cache, repeats=2)
    return build_setup(
        "batch-protected",
        model,
        (task,),
        IMAGE,
        repeats=2,
        evaluation_recipe=(
            "qhe34-trusted-algiers-bell-batch-graph-v1"
            if track == "protected-sampler"
            else "qhe0-size-domain-v1"
        ),
        extraction="unique_entrypoint_fence_v4",
        protocol_version="3.3",
    )


@pytest.mark.skipif(not CACHE or not IMAGE, reason="Pinned evaluator image and dataset required")
@pytest.mark.parametrize(
    ("suite", "track", "failed_phase", "interrupted_phase"),
    [
        pytest.param(suite, track, None, None, id=f"{track}-{suite}")
        for suite in ("normal", "hard")
        for track in ("native", "protected", "protected-value")
    ]
    + [
        pytest.param("hard", "protected-sampler", None, None, id="protected-sampler-hard"),
        pytest.param("normal", "native", "before", None, id="failed-before"),
        pytest.param("normal", "native", "after", None, id="failed-after"),
        pytest.param("normal", "native", None, "before", id="interrupted-before"),
        pytest.param("normal", "native", None, "after", id="interrupted-after"),
        pytest.param("normal", "native", None, "late-conflict", id="late-result-conflict"),
    ],
)
def test_imported_batch_runs_real_pinned_judges(
    ledger, suite, track, failed_phase, interrupted_phase, tmp_path, monkeypatch, capsys
):
    from graybench.batch_campaign import BatchGrader
    from graybench.batch_controls import BatchControls, batch_score
    from graybench.campaign_sentinel import (
        SENTINEL_CHECKPOINTED,
        SentinelControl,
        make_sentinel_plan,
        prepare_sentinel,
    )
    from graybench.campaign_setup import execution_context

    cache = Path(CACHE)
    model = ModelSpec(
        adapter="gemini",
        model="test-model",
        base_url="https://generativelanguage.googleapis.com/v1beta",
    )
    setup = frozen_judge(suite, track, model, cache)
    if track == "protected-value":
        (task,) = setup.tasks
        public = task.contract.public
    else:
        (task,) = setup.tasks(cache)
        public = task.public
    protocol = BatchProtocol(
        evaluation=setup.protocol, generation=BatchGenerationCondition(route="gemini-inline-v1")
    )
    requests = {setup.protocol.task_keys[0]: adapter("gemini").prepare(model, public, None)}
    roster = build_batch_roster(protocol, requests, run_id=RUN_ID)
    shard = roster.shards[0]
    journal = BatchJournal(ledger)
    candidates = (
        "from qiskit import QuantumCircuit\n"
        "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits)\n",
        "from qiskit import QuantumCircuit\n"
        "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits + 1)\n",
    )
    if track == "protected-value":
        from loopback_campaign_support import answer

        candidates = (answer(suite, True), answer(suite, False))
    if track == "protected-sampler":
        candidates = (
            task.canonical_solution,
            f"def {public.entry_point}(sample=None):\n    return {{}}\n",
        )
    binding, _evaluate = prepare_sentinel(setup, (task,), cache)
    expected_outcomes = ("fail", "pass") if failed_phase == "before" else ("pass", "fail")
    controls = tuple(
        SentinelControl(
            case_id=expected,
            task_key=setup.protocol.task_keys[0],
            expected=expected,
            completion=text,
        )
        for expected, text in zip(expected_outcomes, candidates, strict=True)
    )
    method = "campaign-reference-sentinel-v4" if interrupted_phase else SENTINEL_CHECKPOINTED
    plan = make_sentinel_plan(setup, binding, controls, method=method)
    context = {**execution_context(setup), "sentinel_plan": plan.model_dump(mode="json")}
    journal.register(protocol, roster, requests, control_context=context)
    with pytest.raises(StateError, match="before control"):
        journal.claim_creation(RUN_ID, 0)
    assert batch_score(journal, RUN_ID)["pass_at_1"] is None
    runner = BatchControls(journal, RUN_ID, setup, controls, cache)

    def assert_preserved_interruption(phase):
        def interrupt(_control):
            raise KeyboardInterrupt

        runner.evaluate = interrupt
        with pytest.raises(KeyboardInterrupt):
            runner.step(phase)
        with closing(Ledger(ledger.path)) as reopened:
            resumed_journal = BatchJournal(reopened)
            resumed = BatchControls(resumed_journal, RUN_ID, setup, controls, cache)
            resumed.evaluate = lambda _: pytest.fail("repeated control")
            stopped = resumed.step(phase)
            assert stopped["reason"] == "unresolved_control"
            score = batch_score(resumed_journal, RUN_ID)
            assert f"{phase}_controls_unresolved" in score["score_blockers"]
            assert score["pass_at_1"] is None
            if phase == "before":
                with pytest.raises(StateError, match="before control"):
                    resumed_journal.claim_creation(RUN_ID, 0)
            claim = reopened.db.execute(
                "SELECT content FROM batch_control_claims WHERE run_id=? AND phase=? "
                "AND case_index=1",
                (RUN_ID, phase),
            ).fetchone()[0]
            for alias in ("1", 1.0, True):
                event = {
                    "kind": "batch_control_claimed",
                    "run_id": RUN_ID,
                    "phase": phase,
                    "case_index": alias,
                    "content": claim,
                }
                with pytest.raises(ValueError, match="integer case index"):
                    event_records(reopened.db, event)
            events = [
                reopened.blob(row[0])
                for row in reopened.db.execute("SELECT payload FROM events ORDER BY seq")
            ]
            embedded_claim = events[-1]["records"]["batch_control_claims"][0]
            embedded_claim["case_index"] = float(embedded_claim["case_index"])
            with pytest.raises(ValueError, match="Event row binding mismatch"):
                verify_records(reopened.db, events)
        bundle = tmp_path / "interrupted-batch"
        archive = export_ledger_bundle(ledger.path, bundle)
        assert verify_ledger_bundle(bundle)["manifest_sha256"] == archive["manifest_sha256"]
        with closing(Ledger(bundle / "ledger.sqlite", readonly=True)) as replay:
            assert batch_score(BatchJournal(replay), RUN_ID) == score
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "graybench",
                "batch",
                "control",
                str(ledger.path),
                RUN_ID,
                str(tmp_path / "unavailable-cache"),
                str(tmp_path / "unavailable-controls.json"),
                "--phase",
                phase,
                "--docker",
                str(tmp_path / "unavailable-docker"),
            ],
        )
        cli.main()
        assert json.loads(capsys.readouterr().out)["reason"] == "unresolved_control"

    if interrupted_phase == "before":
        assert runner.step("before")["state"] == "in_progress"
        assert_preserved_interruption("before")
        return
    assert runner.step("before")["state"] == "in_progress"
    before = runner.step("before")
    if failed_phase == "before":
        assert before["state"] == "failed"
        with pytest.raises(StateError, match="before control"):
            journal.claim_creation(RUN_ID, 0)
        assert "before_controls_failed" in batch_score(journal, RUN_ID)["score_blockers"]
        assert ledger.verify()["events"] == 3
        return
    assert before["state"] == "passed"
    with pytest.raises(StateError, match="all planned judgments"):
        runner.step("after")
    terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
    rows = []
    for item, candidate in zip(shard.items, candidates, strict=True):
        row = gemini_row(item.key)
        row["response"]["candidates"][0]["content"]["parts"] = [{"text": candidate}]
        rows.append(row)
    terminal["response"]["inlinedResponses"] = rows[::-1]

    def provider(request):
        payload = gemini_ack(shard) if request.method == "POST" else canonical(terminal)
        return httpx.Response(200, content=payload)

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        transport = Transport(model, client=http)
        assert journal.submit(RUN_ID, 0, transport)["state"] == "accepted"
        journal.poll(RUN_ID, 0, transport)
    journal.import_results(RUN_ID)
    first = BatchGrader(journal, RUN_ID, setup, cache).step()
    assert first["outcome"] == "pass"
    with closing(Ledger(ledger.path)) as reopened:
        resumed = BatchGrader(BatchJournal(reopened), RUN_ID, setup, cache)
        second = resumed.step()
        assert second["outcome"] == "fail"
        assert resumed.step() == {"state": "judgments_complete"}
    assert batch_score(journal, RUN_ID)["pass_at_1"] is None
    if interrupted_phase == "after":
        assert runner.step("after")["state"] == "in_progress"
        assert_preserved_interruption("after")
        return
    if interrupted_phase == "late-conflict":
        evaluate = runner.evaluate

        def evaluate_then_conflict(control):
            verdict = evaluate(control)
            changed = json.loads(canonical(terminal))
            changed["response"]["inlinedResponses"][0]["response"]["candidates"][0]["content"][
                "parts"
            ] = [{"text": candidates[0]}]
            with httpx.Client(
                transport=httpx.MockTransport(
                    lambda _: httpx.Response(200, content=canonical(changed))
                )
            ) as client:
                job = journal.status(RUN_ID, 0)
                # Finish a provider read that started before the first terminal receipt.
                capture = journal._read(
                    runner.registration, 0, job["poll_path"], Transport(model, client=client)
                )
                with ledger.transaction():
                    journal._record_poll(runner.registration, 0, job["job_id"], capture)
            return verdict

        runner.evaluate = evaluate_then_conflict
        assert runner.step("after")["state"] == "in_progress"
        assert journal.status(RUN_ID, 0)["terminal_conflict"]
        runner.evaluate = evaluate
        assert runner.step("after")["state"] == "passed"
        score = batch_score(journal, RUN_ID)
        assert score["pass_at_1"] is None
        assert score["score_blockers"] == ["batch_judgments_incomplete_or_unresolved"]
        bundle = tmp_path / "late-conflict-batch"
        archive = export_ledger_bundle(ledger.path, bundle)
        assert verify_ledger_bundle(bundle)["manifest_sha256"] == archive["manifest_sha256"]
        with closing(Ledger(bundle / "ledger.sqlite", readonly=True)) as replay:
            assert batch_score(BatchJournal(replay), RUN_ID) == score
        return
    if failed_phase == "after":

        def unavailable(_control):
            raise RuntimeError("fixture judge unavailable after grading")

        runner.evaluate = unavailable
    assert runner.step("after")["state"] == "in_progress"
    with closing(Ledger(ledger.path)) as reopened:
        resumed_journal = BatchJournal(reopened)
        runner = BatchControls(resumed_journal, RUN_ID, setup, controls, cache)
        after = runner.step("after")
        score = batch_score(resumed_journal, RUN_ID)
        if failed_phase == "after":
            assert after["state"] == "failed"
            assert "after_controls_failed" in score["score_blockers"]
            assert score["pass_at_1"] is None
        else:
            assert after["state"] == "passed"
            assert score["pass_at_1"] == 0.5
            assert score["score_status"] == "development_only"
            assert score["controls"] == {"before": "passed", "after": "passed"}
        assert score["control_plan_digest"] == plan.digest
        assert not score["publication_eligible"]
    assert first["item_key"] == shard.items[0].key
    assert second["item_key"] == shard.items[1].key
    assert ledger.verify()["events"] == 14
    package = tmp_path / "graded"
    exported = export_ledger_bundle(ledger.path, package)
    assert exported["batch_judgments"] == 2
    with closing(Ledger(package / "ledger.sqlite", readonly=True)) as archived:
        assert batch_score(BatchJournal(archived), RUN_ID) == score
    assert (
        verify_ledger_bundle(package, expected_manifest_digest=exported["manifest_sha256"])[
            "batch_judgments"
        ]
        == 2
    )
