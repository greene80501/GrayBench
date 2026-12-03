"""Replay the same Gemini answers with two frozen revisions of the Qiskit tests."""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from audit_published_replication import (
    IMAGE,
    OFFLINE_IDS,
    RELEASE,
    SUITES,
    WORKER_SHA256,
    Evidence,
    dataset,
    digest,
    public_task,
    require,
    task_id,
    verdict,
)
from audit_published_task_alignment import alignment
from audit_task125_namespace import run_worker

from graybench.datasets import load_suite
from graybench.identity import identity

TEST_COHORTS = {
    "other_code_changed": (
        {"normal": 40, "hard": 55},
        "and changed test AST after clearing Assert.msg",
    ),
    "assertion_messages_only": (
        {"normal": 540, "hard": 555},
        "and matching test AST only after clearing Assert.msg",
    ),
}


def write(file, data):
    raw = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    with file.open("xb") as handle:
        handle.write(raw)
    return sha256(raw).hexdigest()


def plan(archive, cache, worker, test_relation):
    evidence = Evidence(archive)
    archived = evidence.json("archived/gemini/condition.json")
    require(
        archived["image"] == IMAGE
        and archived["worker_sha256"] == WORKER_SHA256
        and archived["study_revision"] == RELEASE
        and archived["offline_ids"] == sorted(OFFLINE_IDS)
        and archived["exact_archived_candidate_and_tests"]
        and sha256(worker.read_bytes()).hexdigest() == WORKER_SHA256,
        "Replay worker or environment differs",
    )
    payloads, entries = {}, {}
    for suite in SUITES:
        audited = alignment(evidence, cache, suite)
        released_tasks = dataset(evidence, suite)
        pinned = {row.public.task_id: row for row in load_suite(suite, cache)}
        saved = evidence.json(f"source/{suite}-answers.json")["models"]["Gemini 3.6 Flash"]
        manifest = evidence.json("source/manifest.json")
        (anchor,) = (r for r in manifest["files"] if r["path"] == f"{suite}-answers.json")
        require(
            evidence.hashes[f"source/{suite}-answers.json"] == anchor["sha256"],
            "Released candidates differ",
        )
        selected = [
            row["number"]
            for row in audited
            if row["number"] in OFFLINE_IDS
            and row["same_task_text"]
            and row["same_entry_point"]
            and row["test_relation"] == test_relation
        ]
        for number in selected:
            key = task_id(number)
            row = released_tasks[key]
            candidates = saved[key]
            require(len(candidates) == 5, f"Wrong sample count: {suite}/{key}")
            for sample, candidate in enumerate(candidates):
                stem = f"{suite}-{number:03d}-{sample}"
                code = candidate["code"]
                baseline = verdict(
                    evidence,
                    f"archived/gemini/verdicts/{stem}.json",
                    public_task(suite, row),
                    suite,
                    row["test"],
                    code,
                    None,
                    sample=sample,
                )
                require(
                    baseline["historical_pass"] is candidate["passed"],
                    f"Saved published label differs: {stem}",
                )
                payload = {
                    "protocol": "qhe-native-worker-v1",
                    "suite": suite,
                    "code": code,
                    "public_prefix": "",
                    "entry_point": row["entry_point"],
                    "test": pinned[key].upstream_test,
                    "exception_policy": "test_exception_is_failure_v1",
                }
                entries[stem] = {
                    "suite": suite,
                    "task_id": key,
                    "sample": sample,
                    "published_status": baseline["status"],
                    "published_phase": baseline["phase"],
                    "published_payload_sha256": baseline.get("payload_sha256"),
                    "published_test_sha256": digest(row["test"]),
                    "pinned_test_sha256": digest(payload["test"]),
                    "candidate_sha256": digest(code),
                    "pinned_payload_sha256": identity(payload),
                    "empty": not code.strip(),
                }
                if code.strip():
                    payloads[stem] = payload
    counts, selection = TEST_COHORTS[test_relation]
    require(Counter(row["suite"] for row in entries.values()) == counts, "Unexpected cohort")
    frozen = {
        "schema": "graybench_task_revision_diagnostic_plan_v1",
        "published_revision": RELEASE,
        "evaluator_image": IMAGE,
        "worker_sha256": WORKER_SHA256,
        "input_receipts": evidence.hashes,
        "cases": entries,
        "selection": f"Offline tasks with matching prompt and entry point {selection}",
        "provider_requests": 0,
    }
    return frozen, payloads


def verified_outcomes(stage, frozen, plan_sha, *, require_complete=True):
    receipts = stage / "replay"
    observed = {path.stem for path in receipts.glob("*.json")}
    expected = set(frozen["cases"])
    require(
        observed <= expected and (not require_complete or observed == expected),
        "Paired verdict roster differs",
    )
    outcomes = {}
    for stem in sorted(observed):
        row = frozen["cases"][stem]
        receipt = json.loads((receipts / f"{stem}.json").read_bytes())
        require(
            receipt["manifest_sha256"] == plan_sha
            and receipt["stem"] == stem
            and receipt["payload_sha256"] == row["pinned_payload_sha256"],
            f"Receipt drift: {stem}",
        )
        worker_result = receipt["worker_verdict"]
        after = worker_result["status"]
        require(
            receipt["schema"] == "graybench_task_revision_diagnostic_receipt_v1"
            and (
                worker_result == {"status": "candidate_error", "phase": "empty"}
                if row["empty"]
                else (
                    worker_result == {"status": "timeout", "phase": "worker"}
                    or (
                        worker_result.get("completed") is True
                        and after in {"pass", "fail", "candidate_error"}
                    )
                )
            ),
            f"Unexpected worker outcome: {stem}",
        )
        outcomes[stem] = after
    return outcomes


def replay_summary(frozen, plan_sha, payloads, pinned_status):
    groups = {}
    for suite in SUITES:
        transitions, outcomes, changed_tasks = Counter(), Counter(), set()
        for stem, row in frozen["cases"].items():
            if row["suite"] != suite:
                continue
            after = pinned_status[stem]
            before = row["published_status"]
            outcomes[f"{before}->{after}"] += 1
            transitions[f"{before == 'pass'}->{after == 'pass'}"] += 1
            if (before == "pass") != (after == "pass"):
                changed_tasks.add(row["task_id"])
        groups[suite] = {
            "paired_pass_transitions": transitions,
            "status_transitions": outcomes,
            "tasks_with_changed_pass": sorted(changed_tasks),
        }
    return {
        "schema": "graybench_task_revision_diagnostic_v1",
        "plan_sha256": plan_sha,
        "cases": len(frozen["cases"]),
        "sandbox_executions": len(payloads),
        "groups": groups,
        "provider_requests": 0,
        "publication_eligible": False,
    }


def verified_plan_sha(stage, frozen):
    raw_plan = (stage / "plan.json").read_bytes()
    expected = (json.dumps(frozen, indent=2, sort_keys=True) + "\n").encode()
    require(raw_plan == expected, "Frozen plan differs")
    return sha256(raw_plan).hexdigest()


def verify(stage, frozen, payloads):
    plan_sha = verified_plan_sha(stage, frozen)
    pinned_status = verified_outcomes(stage, frozen, plan_sha)
    report = replay_summary(frozen, plan_sha, payloads, pinned_status)
    require(json.loads((stage / "summary.json").read_bytes()) == report, "Summary differs")
    return report, pinned_status


def replay_case(receipts, plan_sha, payloads, stem, row, worker):
    result = (
        run_worker(worker, payloads[stem], record_worker_timeout=True)
        if stem in payloads
        else {
            "status": "candidate_error",
            "phase": "empty",
        }
    )
    write(
        receipts / f"{stem}.json",
        {
            "schema": "graybench_task_revision_diagnostic_receipt_v1",
            "manifest_sha256": plan_sha,
            "stem": stem,
            "payload_sha256": row["pinned_payload_sha256"],
            "worker_verdict": result,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "resume", "verify"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("worker", type=Path, help="Pinned Native worker, with exact LF bytes")
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--test-relation", choices=tuple(TEST_COHORTS), default="other_code_changed"
    )
    args = parser.parse_args()
    worker = args.worker.resolve()
    frozen, payloads = plan(args.archive, args.cache, worker, args.test_relation)
    plan_file = args.output / "plan.json"
    summary = args.output / "summary.json"
    if args.mode in {"run", "resume"}:
        receipts = args.output / "replay"
        if args.mode == "run":
            args.output.mkdir(parents=True)
            plan_sha = write(plan_file, frozen)
            receipts.mkdir()
            present = {}
        else:
            require(not summary.exists() and receipts.is_dir(), "No incomplete replay to resume")
            plan_sha = verified_plan_sha(args.output, frozen)
            present = verified_outcomes(args.output, frozen, plan_sha, require_complete=False)
        remaining = frozen["cases"].keys() - present.keys()
        print(f"Running {len(remaining)} unjudged reply slots, plan {plan_sha}", flush=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [
                pool.submit(
                    replay_case, receipts, plan_sha, payloads, stem, frozen["cases"][stem], worker
                )
                for stem in sorted(remaining)
            ]
            for job in jobs:
                job.result()
        pinned_status = verified_outcomes(args.output, frozen, plan_sha)
        report = replay_summary(frozen, plan_sha, payloads, pinned_status)
        write(summary, report)
    else:
        report, _ = verify(args.output, frozen, payloads)
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
