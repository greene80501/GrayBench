"""Inventory published Qiskit HumanEval test shapes and recorded error categories."""

import argparse
import json
from collections import Counter
from pathlib import Path

from audit_published_replication import (
    ALL_IDS,
    OFFLINE_IDS,
    RELEASE,
    SOURCE_MANIFEST_SHA256,
    SUITES,
    Evidence,
    public_task,
    require,
    task_id,
)
from graybench.datasets import JudgeTask
from graybench.identity import identity
from qhe_test_shape_inventory import inspect_task


def read_published(evidence, files, name):
    data = evidence.json(name)
    require(evidence.hashes[name] == files[name], f"Published file differs: {name}")
    return data


def recorded_category(row):
    passed, log = row["passed"], row["logs"]
    require(type(passed) is bool and isinstance(log, str), "Invalid published result")
    if passed:
        return "pass"
    if log.startswith(("Assertion failed:", "Test execution error:")):
        return "explicit_test_error"
    if log.startswith("Syntax error:"):
        return "syntax_error"
    if log.startswith("Runtime error:"):
        detail = log.removeprefix("Runtime error:").strip()
        if detail.startswith(("No module named ", "cannot import name ")):
            return "runtime_import_error"
        return "runtime_other_error"
    if log.startswith("Entry point ") and log.endswith(" not found in generated code"):
        return "entry_point_missing"
    return "other_nonpass"


def audit(source):
    evidence = Evidence(source)
    manifest = evidence.json("manifest.json")
    require(
        evidence.hashes["manifest.json"] == SOURCE_MANIFEST_SHA256
        and manifest["revision"] == RELEASE,
        "Published source manifest differs",
    )
    files = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
    suites = {}
    for suite in SUITES:
        tasks = read_published(evidence, files, f"{suite}-tasks.json")
        answers = read_published(evidence, files, f"{suite}-answers.json")["models"]
        task_keys = {row["task_id"] for row in tasks}
        require(
            len(tasks) == len(ALL_IDS) and task_keys == {task_id(i) for i in ALL_IDS},
            f"Unexpected test roster: {suite}",
        )
        shapes = []
        for row in tasks:
            task = JudgeTask(
                public=public_task(suite, row),
                canonical_solution=row["canonical_solution"],
                upstream_test=row["test"],
                upstream_difficulty=row["difficulty_scale"],
            )
            shapes.append(inspect_task(task))
        by_model = {}
        all_answers = Counter()
        shared = Counter()
        pass_logs = Counter()
        all_logs_with_test_marker = 0
        for model, roster in sorted(answers.items()):
            require(roster.keys() == task_keys, f"Unexpected answer roster: {model}")
            require(
                all(len(rows) == 5 for rows in roster.values()),
                f"Unexpected sample count: {model}",
            )
            outcome, offline_outcome = Counter(), Counter()
            for key, rows in roster.items():
                number = int(key.rsplit("/", 1)[-1])
                for row in rows:
                    label = recorded_category(row)
                    outcome[label] += 1
                    if number in OFFLINE_IDS:
                        offline_outcome[label] += 1
                    log = row["logs"]
                    all_logs_with_test_marker += any(
                        name in log for name in ("Assertion failed:", "Test execution error:")
                    )
                    if label == "pass":
                        pass_logs["single_true_array" if log == "[\n  true\n]" else "other"] += 1
            by_model[model] = {
                "all": dict(outcome),
                "graybench_shared_ids": dict(offline_outcome),
            }
            all_answers.update(outcome)
            shared.update(offline_outcome)
        suites[suite] = {
            "task_count": len(tasks),
            "model_count": len(answers),
            "top_level_check_calls": dict(Counter(
                str(row["top_level_check_calls"]) for row in shapes
            )),
            "expected_test_shapes": sum(row["expected_shape"] for row in shapes),
            "task_and_test_shape_digest": identity(shapes),
            "all_answers": dict(all_answers),
            "shared_id_answers": dict(shared),
            "logs_with_explicit_test_error_marker": all_logs_with_test_marker,
            "pass_log_forms": dict(pass_logs),
            "models": by_model,
        }
    require(suites["normal"]["models"].keys() == suites["hard"]["models"].keys(),
            "Published model sets differ")
    return {
        "analysis": "Static test shape and released log categories",
        "release_commit": RELEASE,
        "input_files": evidence.hashes,
        "suites": suites,
        "invocation_inferred_from_logs": False,
        "candidate_executions": 0,
        "provider_calls": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raw = (json.dumps(audit(args.source), indent=2, sort_keys=True) + "\n").encode("utf-8")
    if args.check:
        require(raw == args.receipt.read_bytes(), "Published test log audit differs")
        print("Verified the published Qiskit HumanEval log audit.")
    else:
        with args.receipt.open("xb") as output:
            output.write(raw)


if __name__ == "__main__":
    main()
