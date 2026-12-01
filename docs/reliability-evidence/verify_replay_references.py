"""Reproduce a saved-answer comparison and verify bracketing reference checks."""

import argparse
import json
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import compare_saved_answers

from graybench.bundle_signature import read_regular_file
from graybench.campaign_sentinel import CHECKPOINTED_METHODS, plan_from_context, sentinel_host
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import verified_ledger_bundle_snapshot
from graybench.reference_scan import inspect_reference_scan
from graybench.saved_answer_judging import MAX_EVENT_BYTES

COHORT_FIELDS = (
    "track",
    "task_keys",
    "task_conditions_digest",
    "dataset_digest",
    "judge_digest",
    "runtime_digest",
    "extraction",
    "analysis_digest",
)


def timestamp(text):
    observed = datetime.fromisoformat(text)
    if observed.utcoffset() is None:
        raise StateError("Reference and replay clocks must include a UTC offset")
    return observed.astimezone(UTC)


def reference_bundle(directory, run, anchor):
    """Verify a complete checkpointed reference run in a sealed copy."""
    with (
        verified_ledger_bundle_snapshot(Path(directory), expected_manifest_digest=anchor) as (
            db,
            verified,
        ),
        closing(Ledger(db, readonly=True)) as ledger,
    ):
        protocol = ledger.protocol(run)
        context = ledger.context(run)
        plan = plan_from_context(protocol, context)
        state = ledger.sentinel_status(run)
        if (
            plan is None
            or plan.method not in CHECKPOINTED_METHODS
            or state["before"] != "passed"
            or state["progress"]["before"] != len(plan.cases)
        ):
            raise StateError("A reference run has incomplete or failed controls")
        marks = dict(
            ledger.db.execute(
                "SELECT mark,recorded_at FROM run_sentinel_events"
                " WHERE run_id=? AND phase='before'",
                (run,),
            )
        )
        if set(marks) != {"start", "result"}:
            raise StateError("Reference run does not bind start and result records")
        start, finish = (timestamp(marks[mark]) for mark in ("start", "result"))
        if start > finish:
            raise StateError("Reference clocks are out of order")
        for table, column in (
            ("run_sentinel_case_claims", "created_at"),
            ("run_sentinel_receipts", "recorded_at"),
        ):
            entries = ledger.db.execute(
                f"SELECT {column} FROM {table} WHERE run_id=? AND phase='before'",
                (run,),
            )
            if any(not start <= timestamp(value) <= finish for (value,) in entries):
                raise StateError("Reference case clock falls outside its run")
        return {
            "run_id": run,
            "manifest_sha256": anchor,
            "ledger_chain_head": verified["chain_head"],
            "sentinel_plan_digest": plan.digest,
            "control_report_digest": state["reports"]["before"],
            "host_contract_digest": sentinel_host(protocol, context),
            "controls": len(plan.cases),
            "cohort": {key: getattr(protocol, key) for key in COHORT_FIELDS},
            "start_utc": start.isoformat(),
            "complete_utc": finish.isoformat(),
        }


def replay_window(path, expected_sha, before, after):
    earliest = timestamp(before["complete_utc"])
    latest = timestamp(after["start_utc"])
    start = previous = None

    def event_time(event):
        nonlocal start, previous
        at = timestamp(event["created_at"] if event["kind"] == "header" else event["at"])
        if not earliest < at < latest or (previous is not None and at < previous):
            raise StateError(
                "Saved-answer replay clocks are outside the reference window or out of order"
            )
        if start is None:
            start = at
        previous = at

    scan = inspect_reference_scan(
        path, check_event=event_time, max_event_bytes=MAX_EVENT_BYTES, allow_resume=True
    )
    if not scan["complete"] or scan["file_sha256"] != expected_sha:
        raise StateError("Replay chronology differs from the verified comparison")
    return {
        "evidence_sha256": expected_sha,
        "start_utc": start.isoformat(),
        "complete_utc": previous.isoformat(),
    }


def verify(args):
    raw_plan = read_regular_file(
        args.pair, limit=32 * 1024**2, label="Frozen replay comparison plan"
    )
    if sha256(raw_plan).hexdigest() != args.plan_sha256:
        raise StateError("Frozen replay comparison plan differs from its external SHA-256")
    before, after = (reference_bundle(*item) for item in (args.before, args.after))
    if before["run_id"] == after["run_id"]:
        raise StateError("Pre and post checks require distinct reference runs")
    for key in ("sentinel_plan_digest", "host_contract_digest", "cohort"):
        if before[key] != after[key]:
            raise StateError("Reference runs differ in " + key)
    if timestamp(before["complete_utc"]) >= timestamp(after["start_utc"]):
        raise StateError("Saved-answer replays are outside the reference window")
    with TemporaryDirectory(prefix="graybench-paired-reference-") as temporary:
        plan = Path(temporary) / "plan.json"
        report = Path(temporary) / "paired-report.json"
        plan.write_bytes(raw_plan)
        compare_saved_answers.main(
            [
                "verify",
                *map(
                    str,
                    [
                        args.cache,
                        plan,
                        report,
                        args.left_plan,
                        args.left_setup,
                        args.right_plan,
                        args.right_setup,
                        args.left_archive,
                        args.left_log,
                        args.right_archive,
                        args.right_log,
                    ],
                ),
                "--plan-sha256",
                args.plan_sha256,
            ]
        )
        raw_report = report.read_bytes()
    comparison = json.loads(raw_report)
    if comparison["status"] != "development_only":
        raise StateError("Both saved-answer replays must have complete scorable evidence")
    evaluation = json.loads(raw_plan)["evaluation"]
    for side in ("left", "right"):
        if canonical(before["cohort"]) != canonical(
            {
                key: evaluation[side][key] if key in evaluation[side] else None
                for key in COHORT_FIELDS
            }
        ):
            raise StateError(f"Reference judge or cohort differs from the {side} replay")
    windows = [
        replay_window(path, run["evidence_sha256"], before, after)
        for path, run in zip((args.left_log, args.right_log), comparison["runs"], strict=True)
    ]
    return {
        "method": "saved-answer-reference-window-v1",
        "status": "development_only",
        "publication_eligible": False,
        "comparison_sha256": sha256(raw_report).hexdigest(),
        "ordering_evidence": "local ledger and replay clocks",
        "comparison": comparison,
        "references": {"before": before, "after": after},
        "replay_windows": windows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "pair", "output"):
        parser.add_argument(name, type=Path)
    for side in ("left", "right"):
        parser.add_argument(f"{side}_plan", type=Path)
        parser.add_argument(f"{side}_setup", type=Path)
    for side in ("left", "right"):
        parser.add_argument(f"{side}_archive", type=Path)
        parser.add_argument(f"{side}_log", type=Path)
    parser.add_argument("--plan-sha256", required=True)
    for phase in ("before", "after"):
        parser.add_argument(
            f"--{phase}", nargs=3, required=True, metavar=("BUNDLE", "RUN", "SHA256")
        )
    args = parser.parse_args(argv)
    result = verify(args)
    with args.output.open("xb") as file:
        file.write(canonical(result) + b"\n")


if __name__ == "__main__":
    main()
