"""Verify scores on all offline tasks with the same question and entry point."""

import argparse
import json
from collections import Counter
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
    score,
    task_id,
    verdict,
)
from audit_published_task_alignment import alignment
from audit_published_test_revision import plan, verify, write

from graybench.identity import identity


def audit(archive, cache, worker, changed_tests, assertion_messages):
    after, replay_plans = {}, {}
    for relation, directory in (
        ("other_code_changed", changed_tests),
        ("assertion_messages_only", assertion_messages),
    ):
        frozen, payloads = plan(archive, cache, worker, relation)
        report, outcomes = verify(directory, frozen, payloads)
        require(not after.keys() & outcomes.keys(), "Replay cohorts overlap")
        after.update(outcomes)
        replay_plans[relation] = report["plan_sha256"]

    evidence = Evidence(archive)
    comparisons = {}
    remaining = set(after)
    for suite, expected_count in zip(SUITES, (635, 665), strict=True):
        roster = [
            row
            for row in alignment(evidence, cache, suite)
            if row["number"] in OFFLINE_IDS and row["same_task_text"] and row["same_entry_point"]
        ]
        tasks = dataset(evidence, suite)
        replies = evidence.json(f"source/{suite}-answers.json")["models"]["Gemini 3.6 Flash"]
        manifest = evidence.json("source/manifest.json")
        (anchor,) = (r for r in manifest["files"] if r["path"] == f"{suite}-answers.json")
        require(
            evidence.hashes[f"source/{suite}-answers.json"] == anchor["sha256"],
            "Released candidates differ",
        )
        counts = Counter()
        by_relation = Counter()
        changed = set()
        for entry in roster:
            number, relation = entry["number"], entry["test_relation"]
            key = task_id(number)
            task = public_task(suite, tasks[key])
            require(len(replies[key]) == 5, f"Wrong sample count: {suite}/{key}")
            for sample, candidate in enumerate(replies[key]):
                stem = f"{suite}-{number:03d}-{sample}"
                released = verdict(
                    evidence,
                    f"archived/gemini/verdicts/{stem}.json",
                    task,
                    suite,
                    tasks[key]["test"],
                    candidate["code"],
                    None,
                    sample=sample,
                )
                require(
                    released["historical_pass"] is candidate["passed"],
                    f"Published label differs: {stem}",
                )
                before = released["status"] == "pass"
                if relation == "exact_bytes":
                    require(stem not in after, f"Exact test has an unexpected replay: {stem}")
                    pinned = before
                else:
                    remaining.remove(stem)
                    pinned = after[stem] == "pass"
                counts["samples"] += 1
                counts["paper_label_passes"] += candidate["passed"]
                counts["released_test_passes"] += before
                counts["pinned_test_passes"] += pinned
                counts["pinned_gains"] += pinned and not before
                counts["pinned_losses"] += before and not pinned
                by_relation[relation] += 1
                if before != pinned:
                    changed.add(key)
        require(counts["samples"] == expected_count, f"Matched cohort incomplete: {suite}")
        comparisons[suite] = {
            "task_count": len(roster),
            "historical_paper": score(counts["paper_label_passes"], expected_count),
            "same_runtime_released_tests": score(counts["released_test_passes"], expected_count),
            "same_runtime_pinned_tests": score(counts["pinned_test_passes"], expected_count),
            "pinned_gains": counts["pinned_gains"],
            "pinned_losses": counts["pinned_losses"],
            "replies_by_test_relation": by_relation,
            "tasks_with_changed_pass": sorted(changed),
        }
    require(not remaining, "Unexpected replay cases in the matched cohort")
    return {
        "schema": "graybench_published_qhe_exact_prompt_comparison_v1",
        "published_revision": RELEASE,
        "evaluator_image": IMAGE,
        "native_worker_sha256": WORKER_SHA256,
        "replay_plan_sha256": replay_plans,
        "input_receipts_sha256": identity(evidence.hashes),
        "suites": comparisons,
        "publication_eligible": False,
        "provider_requests": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("worker", type=Path)
    parser.add_argument("changed_tests", type=Path)
    parser.add_argument("assertion_messages", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    summary = audit(
        args.archive, args.cache, args.worker, args.changed_tests, args.assertion_messages
    )
    if args.check:
        require(json.loads(args.output.read_bytes()) == summary, "Matched cohort receipt differs")
        print(digest(json.dumps(summary, indent=2, sort_keys=True) + "\n"))
    else:
        print(write(args.output, summary))


if __name__ == "__main__":
    main()
