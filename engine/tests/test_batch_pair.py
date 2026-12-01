"""Verify paired batch plans against two independently sealed ledgers."""

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

import httpx
import pytest
from test_batch_campaign import frozen_judge
from test_batch_cli import run_cli as batch_cli_fixture
from test_batch_journal import gemini_ack
from test_batch_metadata import gemini_metadata
from test_batch_poll import gemini_status
from test_batch_results import gemini_row

from graybench.batch_campaign import BatchGrader
from graybench.batch_controls import BatchControls
from graybench.batch_journal import BatchJournal
from graybench.batch_metadata import observe_batch_model
from graybench.batch_plan import build_batch_roster
from graybench.campaign_sentinel import (
    SENTINEL_CHECKPOINTED,
    SENTINEL_CLAIMED,
    SentinelControl,
    make_sentinel_plan,
    prepare_sentinel,
)
from graybench.campaign_setup import execution_context
from graybench.contracts import (
    BATCH_MODEL_METADATA,
    BatchGenerationCondition,
    BatchProtocol,
    ModelSpec,
)
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import DATABASE, export_ledger_bundle
from graybench.providers import adapter
from graybench.transport import Transport

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
KEY_ENV = "GRAYBENCH_TEST_PAIR_KEY"
LEFT = "a" * 32
RIGHT = "b" * 32
run_cli = batch_cli_fixture
CODES = (
    "from qiskit import QuantumCircuit\n"
    "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits)\n",
    "from qiskit import QuantumCircuit\n"
    "def create_quantum_circuit(n_qubits):\n    return QuantumCircuit(n_qubits + 1)\n",
)


def register_pair_side(
    book, run, model_name, cache, *, altered=False, peer=None, method=SENTINEL_CHECKPOINTED
):
    model = ModelSpec(
        adapter="gemini",
        model=model_name,
        base_url="https://generativelanguage.googleapis.com/v1beta",
        credential_env=KEY_ENV,
        credential_scope_id="gemini/pair-fixture",
    )
    frozen = frozen_judge("hard", "native", model, cache)
    tasks = frozen.tasks(cache)
    binding, _ = prepare_sentinel(frozen, tasks, cache)
    controls = tuple(
        SentinelControl(
            case_id=expected,
            task_key=frozen.protocol.task_keys[0],
            expected=expected,
            completion=code + ("\n# alternate frozen control" if altered else ""),
        )
        for expected, code in zip(("pass", "fail"), CODES, strict=True)
    )
    plan = make_sentinel_plan(frozen, binding, controls, method=method)
    protocol = BatchProtocol(
        evaluation=frozen.protocol,
        generation=BatchGenerationCondition(
            route="gemini-inline-v1", model_metadata_policy=BATCH_MODEL_METADATA
        ),
    )
    requests = {
        frozen.protocol.task_keys[0]: adapter("gemini").prepare(model, tasks[0].public, None)
    }
    roster = build_batch_roster(protocol, requests, run_id=run)
    book.register(
        protocol,
        roster,
        requests,
        control_context={
            **execution_context(frozen),
            "sentinel_plan": plan.model_dump(mode="json"),
        },
        peer_run_id=peer if peer is not None else (RIGHT if run == LEFT else LEFT),
    )
    return frozen, controls, tasks, roster.shards[0]


def finish_pair_side(journal, run, side, cache, candidate):
    setup, controls, _tasks, shard = side
    model = setup.protocol.model
    job_id = "batches/" + model.model
    ack = json.loads(gemini_ack(shard, job_id=job_id))
    ack["metadata"]["model"] = "models/" + model.model
    terminal = json.loads(gemini_status(shard, state="BATCH_STATE_SUCCEEDED", job_id=job_id))
    terminal["metadata"]["model"] = ack["metadata"]["model"]
    rows = []
    for item in reversed(shard.items):
        row = gemini_row(item.key)
        row["response"]["modelVersion"] = model.model
        row["response"]["candidates"][0]["content"]["parts"] = [{"text": candidate}]
        rows.append(row)
    terminal["response"]["inlinedResponses"] = rows

    def provider(request):
        if request.method == "POST":
            return httpx.Response(200, content=canonical(ack))
        if "/models/" in request.url.path:
            return httpx.Response(
                200,
                content=canonical(
                    {
                        **gemini_metadata(),
                        "name": "models/" + model.model,
                    }
                ),
            )
        return httpx.Response(200, content=canonical(terminal))

    sentinel = BatchControls(journal, run, setup, controls, cache)
    assert sentinel.step("before")["state"] == "in_progress"
    assert sentinel.step("before")["state"] == "passed"
    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        transport = Transport(model, client=client)
        observe_batch_model(journal, run, 0, "before", transport)
        assert journal.submit(run, 0, transport)["state"] == "accepted"
        assert journal.poll(run, 0, transport)["terminal"]
        assert (
            observe_batch_model(journal, run, 0, "after", transport)["state"] == "stable_observed"
        )
    grader = BatchGrader(journal, run, setup, cache)
    grader.step()
    grader.step()
    assert grader.step()["state"] == "judgments_complete"
    assert sentinel.step("after")["state"] == "in_progress"
    assert sentinel.step("after")["state"] == "passed"


@pytest.mark.skipif(not CACHE or not IMAGE, reason="Pinned evaluator image and dataset required")
def test_paired_batches_require_the_same_control_method(tmp_path):
    from graybench.batch_pair import make_batch_pair_plan

    cache = Path(CACHE)
    with (
        closing(Ledger(tmp_path / "left.sqlite")) as left,
        closing(Ledger(tmp_path / "right.sqlite")) as right,
    ):
        a, b = BatchJournal(left), BatchJournal(right)
        _, _, tasks, _ = register_pair_side(a, LEFT, "model-left", cache)
        register_pair_side(b, RIGHT, "model-right", cache, method=SENTINEL_CLAIMED)
        with pytest.raises(StateError, match="same frozen control method"):
            make_batch_pair_plan(
                a, LEFT, b, RIGHT, tasks, seed=17, configuration_comparison="fixed-profile"
            )


@pytest.mark.skipif(not CACHE or not IMAGE, reason="Pinned evaluator image and dataset required")
def test_reversed_pairs_cannot_split_the_commitments(tmp_path):
    from graybench.batch_pair import commit_batch_pair, make_batch_pair_plan

    cache = Path(CACHE)
    paths = tmp_path / "left.sqlite", tmp_path / "right.sqlite"
    with closing(Ledger(paths[0])) as left, closing(Ledger(paths[1])) as right:
        a, b = BatchJournal(left), BatchJournal(right)
        _, _, tasks, _ = register_pair_side(a, LEFT, "model-left", cache)
        register_pair_side(b, RIGHT, "model-right", cache)
        settings = dict(seed=5, configuration_comparison="same declared settings", resamples=1000)
        forward = make_batch_pair_plan(a, LEFT, b, RIGHT, tasks, **settings)
        reverse = make_batch_pair_plan(b, RIGHT, a, LEFT, tasks, **settings)
    start = Barrier(2, timeout=10)

    def commit(plan, left_path, right_path):
        with closing(Ledger(left_path)) as left, closing(Ledger(right_path)) as right:
            start.wait()
            a, b = BatchJournal(left), BatchJournal(right)
            try:
                result = commit_batch_pair(plan, a, b, tasks=tasks)
            except StateError as exc:
                assert "already committed" in str(exc)
                return None
            assert commit_batch_pair(plan, a, b, tasks=tasks) == result
            return result["plan_digest"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = pool.submit(commit, forward, *paths), pool.submit(commit, reverse, *reversed(paths))
        results = [job.result(timeout=45) for job in jobs]
    assert results in ([forward.digest, None], [None, reverse.digest])
    for path in paths:
        with closing(Ledger(path, readonly=True)) as ledger:
            assert ledger.verify()["events"] == 3


@pytest.mark.skipif(not CACHE or not IMAGE, reason="Pinned evaluator image and dataset required")
def test_pair_replays_complete_results_but_withholds_an_incomplete_peer(
    tmp_path, monkeypatch, run_cli
):
    from graybench.batch_pair import (
        BatchPairPlan,
        commit_batch_pair,
        compare_batch_bundles,
        make_batch_pair_plan,
    )

    monkeypatch.setenv(KEY_ENV, "fixture-key-for-two-batches")
    cache = Path(CACHE)
    with (
        closing(Ledger(tmp_path / "left.sqlite")) as left,
        closing(Ledger(tmp_path / "right.sqlite")) as right,
        closing(Ledger(tmp_path / "different.sqlite")) as different,
        closing(Ledger(tmp_path / "wrong-peer.sqlite")) as wrong_peer,
    ):
        journals = BatchJournal(left), BatchJournal(right)
        a = register_pair_side(journals[0], LEFT, "model-left", cache)
        b = register_pair_side(journals[1], RIGHT, "model-right", cache)
        wrong = BatchJournal(wrong_peer)
        register_pair_side(wrong, RIGHT, "model-right", cache, peer="c" * 32)
        with pytest.raises(StateError, match="intended peer"):
            make_batch_pair_plan(
                journals[0],
                LEFT,
                wrong,
                RIGHT,
                a[2],
                seed=5,
                configuration_comparison="same declared settings",
            )
        alternate = BatchJournal(different)
        register_pair_side(alternate, RIGHT, "model-right", cache, altered=True)
        with pytest.raises(StateError, match="control roster"):
            make_batch_pair_plan(
                journals[0],
                LEFT,
                alternate,
                RIGHT,
                a[2],
                seed=5,
                configuration_comparison="same declared settings",
                resamples=1000,
            )
        plan_path = tmp_path / "pair-plan.json"
        planned = run_cli(
            "batch",
            "pair-plan",
            left.path,
            LEFT,
            right.path,
            RIGHT,
            cache,
            plan_path,
            "--seed",
            5,
            "--configuration-comparison",
            "same declared settings",
            "--resamples",
            1000,
        )
        plan = BatchPairPlan.model_validate_json(plan_path.read_bytes())
        assert planned["plan_digest"] == plan.digest
        original_event = right._event

        def interrupted(kind, **data):
            original_event(kind, **data)
            for path in (left.path, right.path):
                lock_path = path.with_name(path.name + ".batch-pair-lock")
                with closing(sqlite3.connect(lock_path, timeout=0)) as contender:
                    with pytest.raises(sqlite3.OperationalError, match="locked"):
                        contender.execute("BEGIN IMMEDIATE")
            # Even after the peer's INSERT, its uncommitted row cannot authorize dispatch.
            with pytest.raises(StateError, match="both batch pair commitments"):
                journals[0].claim_creation(LEFT, 0)
            raise OSError("fixture interrupted second commit")

        with monkeypatch.context() as failing:
            failing.setattr(right, "_event", interrupted)
            from graybench import batch_controls, batch_metadata

            failing.setattr(batch_controls, "require_batch_dispatch", lambda *args: None)
            failing.setattr(batch_metadata, "require_batch_metadata_before", lambda *args: None)
            with pytest.raises(OSError, match="interrupted second commit"):
                commit_batch_pair(plan, *journals, tasks=a[2])
            failing.setattr(right, "_event", original_event)
            with pytest.raises(StateError, match="both batch pair commitments"):
                journals[1].claim_creation(RIGHT, 0)
        assert left.verify()["events"] == 2
        assert right.verify()["events"] == 1
        assert (
            run_cli("batch", "pair-commit", plan_path, left.path, right.path, cache)["state"]
            == "committed"
        )
        same = commit_batch_pair(plan, *journals, tasks=a[2])
        assert same["plan_digest"] == plan.digest
        assert left.verify()["events"] == right.verify()["events"] == 3
        alternative = make_batch_pair_plan(
            journals[0],
            LEFT,
            journals[1],
            RIGHT,
            a[2],
            seed=8,
            configuration_comparison="same declared settings",
            resamples=1000,
        )
        with pytest.raises(StateError, match="already committed"):
            commit_batch_pair(alternative, *journals, tasks=a[2])
        finish_pair_side(journals[0], LEFT, a, cache, CODES[0])
        with pytest.raises(StateError, match="before either run"):
            make_batch_pair_plan(
                journals[0],
                LEFT,
                journals[1],
                RIGHT,
                a[2],
                seed=7,
                configuration_comparison="late plan must fail",
            )
        left_path, partial_path = tmp_path / "left-bundle", tmp_path / "partial-bundle"
        left_anchor = export_ledger_bundle(left.path, left_path)["manifest_sha256"]
        partial_anchor = export_ledger_bundle(right.path, partial_path)["manifest_sha256"]
        incomplete = compare_batch_bundles(
            plan, left_path, left_anchor, partial_path, partial_anchor, tasks=a[2]
        )
        assert incomplete["status"] == "unscored"
        assert incomplete["comparison"] is None
        assert all(run["pass_at_1"] is None for run in incomplete["runs"])
        finish_pair_side(journals[1], RIGHT, b, cache, CODES[1])
        right_path = tmp_path / "right-bundle"
        right_anchor = export_ledger_bundle(right.path, right_path)["manifest_sha256"]
        monkeypatch.delenv(KEY_ENV)
        with pytest.raises(ValueError, match="external anchor"):
            compare_batch_bundles(plan, left_path, "0" * 64, right_path, right_anchor, tasks=a[2])
        for missing_left, missing_right in ((None, right_anchor), (left_anchor, None)):
            with pytest.raises(ValueError, match="external anchor"):
                compare_batch_bundles(
                    plan, left_path, missing_left, right_path, missing_right, tasks=a[2]
                )
        report_path = tmp_path / "report.json"
        report = run_cli(
            "batch",
            "compare",
            plan_path,
            left_path,
            right_path,
            cache,
            report_path,
            "--left-manifest-sha256",
            left_anchor,
            "--right-manifest-sha256",
            right_anchor,
        )
        assert report == json.loads(report_path.read_bytes())
        assert report["status"] == "development_only" and not report["publication_eligible"]
        assert report["comparison"]["left_minus_right"] == 1.0
        assert report["comparison"]["interval"] is None
        assert report["fixed_task_generation"]["interval"] is None
        assert [run["pass_at_1"] for run in report["runs"]] == [1.0, 0.0]

        def tasks_from_verified_copy(book):
            assert book.path != left_path / DATABASE
            (left_path / DATABASE).write_bytes(b"original archive changed after verification")
            return a[2]

        assert (
            compare_batch_bundles(
                plan,
                left_path,
                left_anchor,
                right_path,
                right_anchor,
                load_tasks=tasks_from_verified_copy,
            )
            == report
        )
