"""Compare the released Qiskit tasks with GrayBench's pinned task records."""

import argparse
import ast
import json
from pathlib import Path

from audit_published_replication import (
    ALL_IDS,
    OFFLINE_IDS,
    RELEASE,
    SOURCE_MANIFEST_SHA256,
    SUITES,
    Evidence,
    dataset,
    digest,
    require,
    task_id,
)

from graybench.datasets import load_suite
from graybench.identity import identity
from graybench.qhe_population import PINS

TEST_RELATIONS = ("exact_bytes", "same_ast", "assertion_messages_only", "other_code_changed")


class RemoveAssertionMessages(ast.NodeTransformer):
    def visit_Assert(self, node: ast.Assert) -> ast.Assert:
        node.msg = None
        return node


def test_relation(released: str, pinned: str) -> str:
    if released == pinned:
        return "exact_bytes"
    left, right = ast.parse(released), ast.parse(pinned)
    if ast.dump(left) == ast.dump(right):
        return "same_ast"
    normalizer = RemoveAssertionMessages()
    if ast.dump(normalizer.visit(left)) == ast.dump(normalizer.visit(right)):
        return "assertion_messages_only"
    return "other_code_changed"


def alignment(evidence, cache, suite):
    manifest = evidence.json("source/manifest.json")
    require(
        evidence.hashes["source/manifest.json"] == SOURCE_MANIFEST_SHA256
        and manifest["revision"] == RELEASE,
        "Published release manifest differs",
    )
    filename = f"{suite}-tasks.json"
    (record,) = (item for item in manifest["files"] if item["path"] == filename)
    released = dataset(evidence, suite)
    require(
        evidence.hashes[f"source/{filename}"] == record["sha256"],
        f"Published task file differs: {filename}",
    )
    pinned_rows = load_suite(suite, cache)
    pinned = {row.public.task_id: row for row in pinned_rows}
    require(
        len(pinned) == len(pinned_rows) and pinned.keys() == released.keys(),
        f"Task rosters differ: {suite}",
    )
    rows = []
    for number in sorted(ALL_IDS):
        upstream, local = released[task_id(number)], pinned[task_id(number)]
        rows.append(
            {
                "number": number,
                "same_task_text": upstream["prompt"] == local.public.prompt,
                "same_entry_point": upstream["entry_point"] == local.public.entry_point,
                "test_relation": test_relation(upstream["test"], local.upstream_test),
            }
        )
    return rows


def cohort(rows):
    matched = [row for row in rows if row["same_task_text"] and row["same_entry_point"]]
    return {
        "task_count": len(rows),
        "same_task_text": sum(row["same_task_text"] for row in rows),
        "same_entry_point": sum(row["same_entry_point"] for row in rows),
        "same_task_text_and_entry_point": len(matched),
        "test_relations": {
            relation: sum(row["test_relation"] == relation for row in rows)
            for relation in TEST_RELATIONS
        },
        "test_relations_with_same_task_text_and_entry_point": {
            relation: sum(row["test_relation"] == relation for row in matched)
            for relation in TEST_RELATIONS
        },
        "other_test_code_changed_ids": [
            row["number"] for row in rows if row["test_relation"] == "other_code_changed"
        ],
        "other_test_code_changed_ids_with_same_task_text_and_entry_point": [
            row["number"] for row in matched if row["test_relation"] == "other_code_changed"
        ],
    }


def audit(root, cache):
    evidence = Evidence(root)
    suites = {}
    for suite in SUITES:
        rows = alignment(evidence, cache, suite)
        suites[suite] = {
            "all": cohort(rows),
            "offline": cohort([row for row in rows if row["number"] in OFFLINE_IDS]),
            "alignment_sha256": identity(rows),
            "pinned_dataset": PINS[suite],
        }
    return {
        "schema": "graybench_published_qhe_task_alignment_v1",
        "published_revision": RELEASE,
        "published_input_sha256": evidence.hashes,
        "suites": suites,
        "provider_requests": 0,
        "candidate_executions": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raw = json.dumps(audit(args.archive, args.cache), sort_keys=True, indent=2) + "\n"
    if args.check:
        require(args.receipt.read_text(encoding="utf-8") == raw, "Alignment receipt differs")
    else:
        with args.receipt.open("xb") as output:
            output.write(raw.encode())
    print(digest(raw))


if __name__ == "__main__":
    main()
