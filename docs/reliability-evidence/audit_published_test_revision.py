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


def write(file, data):
    raw = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    with file.open("xb") as handle:
        handle.write(raw)
    return sha256(raw).hexdigest()


def plan(archive, cache, worker):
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
            and row["test_relation"] == "other_code_changed"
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
    require(
        Counter(row["suite"] for row in entries.values()) == {"normal": 40, "hard": 55},
        "Unexpected cohort",
    )
    frozen = {
        "schema": "graybench_task_revision_diagnostic_plan_v1",
        "published_revision": RELEASE,
        "evaluator_image": IMAGE,
        "worker_sha256": WORKER_SHA256,
        "input_receipts": evidence.hashes,
        "cases": entries,
        "selection": (
            "Offline tasks with matching prompt and entry point "
            "and changed test AST after clearing Assert.msg"
        ),
        "provider_requests": 0,
    }
    return frozen, payloads


def verify_receipts(stage, frozen, plan_sha, payloads):
    receipts = stage / "replay"
    require(
        {path.name for path in receipts.glob("*.json")}
        == {f"{stem}.json" for stem in frozen["cases"]},
        "Paired verdict roster differs",
    )
    groups = {}
    for suite in SUITES:
        transitions, outcomes, changed_tasks = Counter(), Counter(), set()
        for stem, row in frozen["cases"].items():
            if row["suite"] != suite:
                continue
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
                        worker_result.get("completed") is True
                        and after in {"pass", "fail", "candidate_error"}
                    )
                ),
                f"Unexpected worker outcome: {stem}",
            )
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


def replay_case(receipts, plan_sha, payloads, stem, row, worker):
    result = (
        run_worker(worker, payloads[stem])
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
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("worker", type=Path, help="Pinned Native worker, with exact LF bytes")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    worker = args.worker.resolve()
    frozen, payloads = plan(args.archive, args.cache, worker)
    plan_file = args.output / "plan.json"
    summary = args.output / "summary.json"
    if args.mode == "run":
        args.output.mkdir(parents=True)
        plan_sha = write(plan_file, frozen)
        print(f"Frozen {len(frozen['cases'])} reply slots, plan {plan_sha}", flush=True)
        receipts = args.output / "replay"
        receipts.mkdir()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [
                pool.submit(replay_case, receipts, plan_sha, payloads, stem, row, worker)
                for stem, row in frozen["cases"].items()
            ]
            for job in jobs:
                job.result()
        report = verify_receipts(args.output, frozen, plan_sha, payloads)
        write(summary, report)
    else:
        raw_plan = plan_file.read_bytes()
        expected = (json.dumps(frozen, indent=2, sort_keys=True) + "\n").encode()
        require(raw_plan == expected, "Frozen plan differs")
        plan_sha = sha256(raw_plan).hexdigest()
        report = verify_receipts(args.output, frozen, plan_sha, payloads)
        require(json.loads(summary.read_bytes()) == report, "Summary differs")
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
