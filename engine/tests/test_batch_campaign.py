"""Bind a batched response to the exact pinned evaluator and durable judgment."""

import json
import os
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

from graybench.batch_journal import BatchJournal
from graybench.batch_plan import build_batch_roster
from graybench.contracts import BatchGenerationCondition, BatchProtocol, ModelSpec
from graybench.datasets import load_suite
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.providers import adapter
from graybench.transport import Transport

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")


def test_import_admits_all_slots_atomically_and_replays_after_restart(ledger, tmp_path):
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
    task = load_suite(suite, cache)[0]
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
        evaluation_recipe="qhe0-size-domain-v1",
        extraction="unique_entrypoint_fence_v4",
    )


@pytest.mark.skipif(not CACHE or not IMAGE, reason="Pinned evaluator image and dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("track", ("native", "protected", "protected-value"))
def test_imported_batch_runs_real_pinned_judges(ledger, suite, track, tmp_path):
    from graybench.batch_campaign import BatchGrader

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
    journal.register(protocol, roster, requests)
    create = journal.claim_creation(RUN_ID, 0)
    journal.record_acceptance(
        RUN_ID, 0, method="POST", path=create.path, http_status=200, body=gemini_ack(shard)
    )
    terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED"))
    candidates = (
        "from qiskit import QuantumCircuit\n"
        "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits)\n",
        "from qiskit import QuantumCircuit\n"
        "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits + 1)\n",
    )
    if track == "protected-value":
        from loopback_campaign_support import answer

        candidates = (answer(suite, True), answer(suite, False))
    rows = []
    for item, candidate in zip(shard.items, candidates, strict=True):
        row = gemini_row(item.key)
        row["response"]["candidates"][0]["content"]["parts"] = [{"text": candidate}]
        rows.append(row)
    terminal["response"]["inlinedResponses"] = rows[::-1]
    with httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, content=canonical(terminal)))
    ) as http:
        journal.poll(RUN_ID, 0, Transport(model, client=http))
    journal.import_results(RUN_ID)
    first = BatchGrader(journal, RUN_ID, setup, cache).step()
    assert first["outcome"] == "pass"
    with closing(Ledger(ledger.path)) as reopened:
        resumed = BatchGrader(BatchJournal(reopened), RUN_ID, setup, cache)
        second = resumed.step()
        assert second["outcome"] == "fail"
        assert resumed.step() == {"state": "judgments_complete"}
    assert first["item_key"] == shard.items[0].key
    assert second["item_key"] == shard.items[1].key
    assert ledger.verify()["events"] == 9
    package = tmp_path / "graded"
    exported = export_ledger_bundle(ledger.path, package)
    assert exported["batch_judgments"] == 2
    assert (
        verify_ledger_bundle(package, expected_manifest_digest=exported["manifest_sha256"])[
            "batch_judgments"
        ]
        == 2
    )
