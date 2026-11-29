import hashlib
import json
import os
import sys
from contextlib import closing
from pathlib import Path

import pytest

from graybench import cli, reference_scan
from graybench.campaign_setup import build_setup, execution_context
from graybench.contracts import Generation
from graybench.datasets import load_suite
from graybench.evaluation_campaign import JudgmentRunner
from graybench.identity import canonical, identity
from graybench.judge import Judgment
from graybench.judgment_evidence import completion_binding
from graybench.ledger import Ledger, StateError
from graybench.providers import adapter
from graybench.upstream import UpstreamJudge
from graybench.upstream_evidence import capture_judgment

IMAGE = "sha256:" + "a" * 64


@pytest.fixture
def saved_run(model, tmp_path, monkeypatch, capsys, fixture_docker_endpoint):
    cached = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cached:
        pytest.skip("Exact pinned cache required")
    cache = Path(cached)
    database, setup_file, plan_file, evidence_file = (
        tmp_path / name for name in ("source.sqlite", "target.json", "plan.json", "verdicts.jsonl")
    )
    calls = []

    def evaluate(judge, task, text):
        if judge.extraction == "unique_entrypoint_fence_v3":
            assert judge.docker.endpoint == fixture_docker_endpoint
            assert judge.docker.config.is_dir()
        calls.append(text)
        _, manifest = judge.configuration(task)
        outcome = (
            "candidate_error"
            if text == ""
            else "pass"
            if judge.extraction == "unique_entrypoint_fence_v3"
            else "fail"
        )
        message, artifact = capture_judgment(
            canonical({"kind": "judgment", "outcome": outcome, "evidence": {}}) + b"\n",
            limit=manifest["output_limit"],
        )
        return Judgment(
            outcome,
            identity(manifest),
            {
                "manifest": manifest,
                **completion_binding(text),
                "termination_source": "trusted_judgment",
                "trusted_judgment": message,
                "trusted_judgment_artifact": artifact,
            },
        )

    def forbidden(*args, **kwargs):
        pytest.fail("Archive workflow must not create a provider transport")

    monkeypatch.setattr(UpstreamJudge, "evaluate", evaluate)
    monkeypatch.setattr(cli, "Transport", forbidden)

    def seed(suite, number, returned):
        task = load_suite(suite, cache)[number]
        old = build_setup("recorded", model, (task,), IMAGE, repeats=2)
        req = adapter(model.adapter).prepare(model, task.public, None)
        with closing(Ledger(database)) as ledger:
            run = ledger.create_run(old.protocol, execution_context(old))
            for replicate, row in enumerate(ledger.samples(run)):
                aid = ledger.begin_attempt(row["id"], req)
                if replicate >= returned:
                    ledger.finish_attempt(aid, "ambiguous", {"why": "fixture"})
                    continue
                text = "" if replicate else task.canonical_solution
                generation = Generation(
                    text=text,
                    returned_model=model.model,
                    response_id=None,
                    finish_reason="stop",
                    usage={},
                )
                ledger.finish_attempt(aid, "returned", {}, 200, generation)
            runner = JudgmentRunner(ledger, run, (task,), old.judge())
            for _ in range(returned):
                assert runner.step()["state"] == "judged"
            ledger.verify()
        calls.clear()
        return task, run

    def target(task, *, recipe=None):
        setup = build_setup(
            "replacement judge",
            model,
            (task,),
            IMAGE,
            repeats=2,
            extraction="unique_entrypoint_fence_v3",
            evaluation_recipe=recipe,
        )
        setup_file.write_bytes(canonical(setup.model_dump(mode="json")))
        return setup

    def invoke(command, *args):
        monkeypatch.setattr(sys, "argv", ["graybench", command, *map(str, args)])
        cli.main()
        return json.loads(capsys.readouterr().out)

    return seed, target, invoke, calls, (database, cache, setup_file, plan_file, evidence_file)


@pytest.mark.parametrize("suite,complete", [("normal", True), ("hard", False)])
def test_archive_rejudgment_preserves_slots_and_original_bytes(
    saved_run, suite, complete, monkeypatch
):
    seed, target, invoke, calls, paths = saved_run
    db, cache, setup_path, plan_path, evidence = paths
    task, run = seed(suite, 0, 2 if complete else 1)
    target(task)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    planned = invoke("saved-answer-plan", db, run, setup_path, cache, plan_path)
    assert planned["planned_samples"] == 2
    assert planned["returned_samples"] == (2 if complete else 1)
    assert not calls
    assert canonical(task.canonical_solution)[1:-1] not in plan_path.read_bytes()
    runtime_stop = {"state": "stopped", "reason": "frozen_judge_image_unavailable"}
    monkeypatch.setattr(
        "graybench.saved_answer_judging.unavailable_runtime", lambda *_: runtime_stop
    )
    assert invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence) == runtime_stop
    assert not evidence.exists() and not calls

    with monkeypatch.context() as patch:
        source = reference_scan.source_manifest()
        patch.setattr(reference_scan, "source_manifest", lambda: {**source, "digest": "b" * 64})
        patch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
        with pytest.raises(ValueError, match="source differs from the frozen plan"):
            invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)
    assert not evidence.exists() and not calls

    monkeypatch.setattr("graybench.saved_answer_judging.unavailable_runtime", lambda *_: None)
    verdicts = invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)
    assert calls == ([task.canonical_solution, ""] if complete else [task.canonical_solution])
    assert verdicts["verdict_transitions"]["fail -> pass"] == 1
    assert verdicts["outcome_counts"]["pass"] == 1
    assert verdicts["saved_answer_pass_fraction"] == (0.5 if complete else None)
    assert verdicts["publication_eligible"] is False
    with pytest.raises(FileExistsError):
        invoke("saved-answer-run", db, plan_path, setup_path, cache, evidence)

    monkeypatch.setattr(
        "graybench.saved_answer_judging.unavailable_runtime", lambda *_: runtime_stop
    )
    assert invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence) == verdicts
    assert len(calls) == (2 if complete else 1)
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before

    original_evidence = evidence.read_bytes()
    partial = b"".join(original_evidence.splitlines(keepends=True)[:2])
    evidence.write_bytes(partial)
    stopped = invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence)
    assert not stopped["evidence_complete"]
    assert stopped["pending_sample"] and stopped["judged_samples"] == 0
    assert stopped["saved_answer_pass_fraction"] is None

    # Rehash the changed stream, so verdict verification has to check the raw answer binding.
    records = [json.loads(line) for line in original_evidence.splitlines()]
    first_verdict = next(row["event"] for row in records if row["event"]["kind"] == "result")
    first_verdict["evidence"]["completion_sha256"] = "b" * 64
    previous = "0" * 64
    for row in records:
        row.pop("digest")
        row["previous"] = previous
        previous = row["digest"] = identity(row)
    evidence.write_bytes(b"".join(canonical(row) + b"\n" for row in records))
    with pytest.raises(ValueError, match="Judged completion differs"):
        invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence)

    evidence.write_bytes(original_evidence)
    with closing(Ledger(db)) as ledger:
        ledger.create_run(ledger.protocol(run), ledger.context(run))
    with pytest.raises(StateError, match="differs from the frozen saved-answer plan"):
        invoke("saved-answer-verify", db, plan_path, setup_path, cache, evidence)


@pytest.mark.parametrize("returned", [0, 2])
def test_archive_rejudgment_rejects_a_revised_public_request(saved_run, returned):
    seed, target, invoke, calls, paths = saved_run
    db, cache, setup_path, plan_path, _ = paths
    task, run = seed("normal", 6, returned)
    target(task, recipe="qhe6-basis-preparation-graph-v1")
    with pytest.raises(StateError, match="archived request"):
        invoke("saved-answer-plan", db, run, setup_path, cache, plan_path)
    assert not plan_path.exists() and not calls
