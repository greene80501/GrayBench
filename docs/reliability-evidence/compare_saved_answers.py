"""Compare complete saved-answer replays using their archived GrayBench engine."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path

from graybench.binary_comparison import load_binary_json
from graybench.bundle_signature import read_regular_file
from graybench.cli import _load_analysis_setup
from graybench.comparison import ComparisonPlan, family_bootstrap, frozen_public_tasks, make_plan
from graybench.identity import canonical
from graybench.ledger import StateError
from graybench.reference_scan import inspect_reference_scan
from graybench.saved_answer_judging import (
    MAX_EVENT_BYTES,
    SCORABLE,
    SavedAnswerPlan,
    _bind_saved_answers,
    _saved_answer_event_check,
)

METHOD = "saved-answer-family-comparison-v1"


def load_side(plan_path, setup_path, cache):
    plan = SavedAnswerPlan.model_validate_json(
        canonical(
            load_binary_json(read_regular_file(plan_path, limit=16 * 1024**2, label="Replay plan"))
        )
    )
    setup, tasks = _load_analysis_setup(
        read_regular_file(setup_path, limit=16 * 1024**2, label="Replay setup"), cache
    )
    if plan.target_setup_digest != setup.digest:
        raise StateError("Saved-answer plan differs from its destination setup")
    return plan, setup, tasks


def comparison_plan(left, right, **options):
    a, setup_a, tasks_a = left
    b, setup_b, tasks_b = right
    if a.source_run_id == b.source_run_id:
        raise StateError("Saved-answer comparison requires two distinct archived runs")
    if setup_a.protocol.task_keys != setup_b.protocol.task_keys:
        raise StateError("Both replays must use the same ordered task roster")
    frozen_public_tasks(setup_b.protocol, tasks_b)
    evaluation = make_plan(setup_a.protocol, setup_b.protocol, tasks_a, **options)
    if {a.engine_source_digest, b.engine_source_digest} != {evaluation.analysis_source}:
        raise StateError("Both replay plans must bind the frozen analysis engine")
    return {
        "method": METHOD,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "saved_answer_plans": [a.digest, b.digest],
        "evaluation": evaluation.model_dump(mode="json"),
    }


def verify_side(side, archive, evidence, cache):
    plan, setup, tasks = side
    with _bind_saved_answers(plan, archive, setup, tasks, cache) as (roster, read, judges, _):
        scan = inspect_reference_scan(
            evidence,
            check_event=_saved_answer_event_check(plan, roster, read, judges),
            max_event_bytes=MAX_EVENT_BYTES,
            allow_resume=True,
        )
    results = scan["results"]
    complete = (
        scan["complete"]
        and len(results) == len(roster) == len(plan.slots)
        and set(results.values()) <= SCORABLE
    )
    passes = Counter(roster[key].task_key for key, outcome in results.items() if outcome == "pass")
    return {
        "source_run_id": plan.source_run_id,
        "source_chain_head": plan.source_chain_head,
        "model": setup.protocol.model.model,
        "evidence_sha256": scan["file_sha256"],
        "evidence_chain_head": scan["chain_head"],
        "complete": complete,
        "planned_samples": len(plan.slots),
        "returned_samples": len(roster),
        "judged_samples": len(results),
        "pass_at_1": None,
    }, passes


def comparison_report(evaluation, plan_sha256, left, right):
    reports = [left[0], right[0]]
    result = {
        "method": METHOD,
        "plan_sha256": plan_sha256,
        "status": "unscored",
        "publication_eligible": False,
        "preregistration": "local_analysis_plan",
        "uncertainty_scope": "paired family resampling conditional on observed outcomes",
        "runs": reports,
        "comparison": None,
    }
    if not all(report["complete"] for report in reports):
        return result
    for report, passes in (left, right):
        report["pass_at_1"] = sum(passes.values()) / report["planned_samples"]
        report["per_task"] = [
            {"task_key": key, "passes": passes[key], "samples": evaluation.left.repeats}
            for key in evaluation.left.task_keys
        ]
    families = {}
    for key, family in sorted(evaluation.families.items()):
        row = families.setdefault(
            family,
            {"family": family, "samples": 0, "left_passes": 0, "right_passes": 0, "tasks": []},
        )
        row["tasks"].append(key)
        row["samples"] += evaluation.left.repeats
        row["left_passes"] += left[1][key]
        row["right_passes"] += right[1][key]
    rows = list(families.values())
    return {
        **result,
        "status": "development_only",
        "families": rows,
        "comparison": family_bootstrap(
            rows,
            seed=evaluation.seed,
            resamples=evaluation.resamples,
            confidence=evaluation.confidence,
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("plan", help="Freeze the replay pair and analysis settings")
    verify = commands.add_parser("verify", help="Verify both logs and compute a paired comparison")
    for command in (freeze, verify):
        command.add_argument("cache", type=Path)
        command.add_argument("pair", type=Path)
        if command is verify:
            command.add_argument("output", type=Path)
        for side in ("left", "right"):
            command.add_argument(f"{side}_plan", type=Path)
            command.add_argument(f"{side}_setup", type=Path)
    freeze.add_argument("--seed", type=int, required=True)
    freeze.add_argument("--configuration-comparison", required=True)
    freeze.add_argument("--resamples", type=int, default=10000)
    freeze.add_argument("--confidence", type=float, default=0.95)
    for side in ("left", "right"):
        verify.add_argument(f"{side}_archive", type=Path)
        verify.add_argument(f"{side}_log", type=Path)
    verify.add_argument("--plan-sha256", required=True)
    args = parser.parse_args(argv)
    left = load_side(args.left_plan, args.left_setup, args.cache)
    right = load_side(args.right_plan, args.right_setup, args.cache)
    options = ("seed", "configuration_comparison", "resamples", "confidence")
    if args.command == "plan":
        payload = comparison_plan(left, right, **{key: getattr(args, key) for key in options})
        with args.pair.open("xb") as stream:
            stream.write(canonical(payload))
        return
    raw = read_regular_file(args.pair, limit=32 * 1024**2, label="Frozen replay comparison plan")
    if sha256(raw).hexdigest() != args.plan_sha256:
        raise StateError("Frozen replay comparison plan differs from its external SHA-256")
    expected = load_binary_json(raw)
    evaluation = ComparisonPlan.model_validate_json(canonical(expected["evaluation"]))
    if raw != canonical(
        comparison_plan(left, right, **{key: getattr(evaluation, key) for key in options})
    ):
        raise StateError("Replay comparison differs from the frozen pair or analysis source")
    report = comparison_report(
        evaluation,
        args.plan_sha256,
        verify_side(left, args.left_archive, args.left_log, args.cache),
        verify_side(right, args.right_archive, args.right_log, args.cache),
    )
    with args.output.open("xb") as stream:
        stream.write(canonical(report) + b"\n")


if __name__ == "__main__":
    main()
