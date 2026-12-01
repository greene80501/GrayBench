import hashlib
import json
from contextlib import closing
from pathlib import Path

import pytest
from test_campaign_sentinel import CHECKPOINTED, result
from test_saved_answer_judging import saved_run as saved_run

from graybench import saved_answer_judging
from graybench.campaign_sentinel import SentinelControl, make_sentinel_plan, run_sentinel
from graybench.campaign_setup import build_setup, execution_context
from graybench.evaluation_campaign import cohort_identities
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import export_ledger_bundle


def test_saved_pair_reference_verification_anchors_order_and_roster(saved_run, monkeypatch):
    monkeypatch.syspath_prepend(Path(__file__).parents[2] / "docs/reliability-evidence")
    import compare_saved_answers
    import verify_replay_references

    seed, target, invoke, calls, paths = saved_run
    database, cache, setup_file, left_plan, left_log = paths
    task, left_run = seed("hard", 0, 2)
    _, right_run = seed("hard", 0, 2)
    replay_setup = target(task)
    right_plan = left_plan.with_name("right-plan.json")
    right_log = left_log.with_name("right-log.jsonl")
    pair_plan = left_plan.with_name("pair-plan.json")
    for run, plan_file in ((left_run, left_plan), (right_run, right_plan)):
        invoke("saved-answer-plan", database, run, setup_file, cache, plan_file)
    compare_saved_answers.main(
        list(
            map(
                str,
                [
                    "plan",
                    cache,
                    pair_plan,
                    left_plan,
                    setup_file,
                    right_plan,
                    setup_file,
                    "--seed",
                    42,
                    "--configuration-comparison",
                    "fixture defaults",
                ],
            )
        )
    )
    digest = hashlib.sha256(pair_plan.read_bytes()).hexdigest()
    setup = build_setup(
        "reference-only",
        replay_setup.protocol.model,
        (task,),
        replay_setup.image,
        extraction=replay_setup.protocol.extraction,
        protocol_version="3.3",
    )
    alternate = build_setup(
        "wrong extraction",
        replay_setup.protocol.model,
        (task,),
        replay_setup.image,
        extraction="raw_or_single_python_fence_v1",
        protocol_version="3.3",
    )
    key = setup.protocol.task_keys[0]
    controls = (
        SentinelControl(case_id="correct", task_key=key, expected="pass", completion="reference"),
        SentinelControl(
            case_id="incorrect", task_key=key, expected="fail", completion="counterexample"
        ),
    )

    def reference(label, bound=setup):
        db = database.with_name(f"{label}.sqlite")
        bundle = db.with_suffix("")
        judge = bound.judge()
        _, manifest = judge.configuration(task)
        plan = make_sentinel_plan(
            bound, cohort_identities((task,), judge), controls, method=CHECKPOINTED
        )
        context = {**execution_context(bound), "sentinel_plan": plan.model_dump(mode="json")}
        with closing(Ledger(db)) as ledger:
            run = ledger.create_run(bound.protocol, context)
            report = run_sentinel(
                ledger,
                run,
                "before",
                controls,
                lambda ctrl: result(ctrl, manifest, ctrl.expected),
            )
            assert report["state"] == "passed"
        exported = export_ledger_bundle(db, bundle)
        return (bundle, run, exported["manifest_sha256"])

    prior = reference("before")
    wrong_prior = reference("wrong-before", alternate)
    monkeypatch.setattr(saved_answer_judging, "unavailable_runtime", lambda *_: None)
    for plan_file, log in ((left_plan, left_log), (right_plan, right_log)):
        invoke("saved-answer-run", database, plan_file, setup_file, cache, log)
    after = reference("after")
    wrong_after = reference("wrong-after", alternate)

    def run(destination, start, end):
        verify_replay_references.main(
            list(
                map(
                    str,
                    [
                        cache,
                        pair_plan,
                        destination,
                        left_plan,
                        setup_file,
                        right_plan,
                        setup_file,
                        database,
                        left_log,
                        database,
                        right_log,
                        "--plan-sha256",
                        digest,
                        "--before",
                        *start,
                        "--after",
                        *end,
                    ],
                )
            )
        )

    verified = pair_plan.with_name("verified-window.json")
    run(verified, prior, after)
    record = json.loads(verified.read_bytes())
    assert record["publication_eligible"] is False
    assert record["references"]["before"]["manifest_sha256"] == prior[2]
    assert record["references"]["after"]["manifest_sha256"] == after[2]
    assert (
        record["references"]["before"]["controls"] == record["references"]["after"]["controls"] == 2
    )
    assert [item["pass_at_1"] for item in record["comparison"]["runs"]] == [0.5, 0.5]
    assert len(calls) == 4

    invalid = verified.with_name("invalid-window.json")
    with pytest.raises(StateError, match="outside the reference window"):
        run(invalid, after, prior)
    assert not invalid.exists()
    with pytest.raises(StateError, match="distinct reference runs"):
        run(invalid, prior, prior)
    assert not invalid.exists()
    with pytest.raises(ValueError, match="external anchor"):
        run(invalid, prior, (after[0], after[1], "0" * 64))
    assert not invalid.exists()

    with pytest.raises(StateError, match="Reference judge or cohort differs"):
        run(invalid, wrong_prior, wrong_after)
    assert not invalid.exists()
