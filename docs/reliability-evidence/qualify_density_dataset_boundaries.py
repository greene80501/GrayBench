"""Exercise list-size and per-matrix requirements for the pinned density datasets."""

import argparse
import json
from collections import Counter
from pathlib import Path

from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import TASK_CONDITIONS, MixedTaskJudge, task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.protected_two_qubit_controls import two_qubit_probes
from graybench.provenance import source_manifest

IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
CONDITIONS = (
    Path(__file__).resolve().parents[2]
    / "engine/examples/qhe-protected-development-conditions.json"
)
TASKS = (137, 138, 144)
BELL = [
    [[0.5, 0], [0, 0], [0, 0], [0.5, 0]],
    [[0, 0], [0, 0], [0, 0], [0, 0]],
    [[0, 0], [0, 0], [0, 0], [0, 0]],
    [[0.5, 0], [0, 0], [0, 0], [0.5, 0]],
]


def diagonal(*weights):
    return [[[value if i == j else 0, 0] for j in range(4)] for i, value in enumerate(weights)]


PRODUCT = diagonal(1, 0, 0, 0)
CLASSICAL = diagonal(0.5, 0, 0, 0.5)
DECISIVE_CALL = {137: "epsilon-0.5", 138: "epsilon-1", 144: "dataset"}


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[1])
    count = 10 if number == 144 else 32
    good = PRODUCT if number == 144 else BELL
    bad, condition = {
        137: (PRODUCT, "epsilon == 0.5"),
        138: (CLASSICAL, "epsilon == 1"),
        144: (BELL, "True"),
    }[number]
    signature = f"def {source.public.entry_point}({'epsilon' if number != 144 else ''}):\n"
    return (
        Probe(
            "maximum-size",
            "pass",
            "Accept the inclusive upper list size.",
            signature + f"    return [{good!r}] * {count}\n",
        ),
        Probe(
            "over-maximum-size",
            "candidate_error",
            "Reject a dataset beyond the upper size.",
            signature + f"    return [{good!r}] * {count + 1}\n",
        ),
        Probe(
            "wrong-last-matrix",
            "fail",
            "A violating final matrix invalidates the dataset.",
            signature
            + f"    return [{good!r}] * {count - 1} + [{bad!r} if {condition} else {good!r}]\n",
        ),
        *two_qubit_probes(source),
    )


def conditions(cache):
    pinned = tuple(load_suite(suite, cache) for suite in ("normal", "hard"))
    sources = tuple(tasks[number] for tasks in pinned for number in TASKS)
    configured = TASK_CONDITIONS.validate_json(CONDITIONS.read_bytes())
    judge = MixedTaskJudge(
        {task_key(source): configured[task_key(source)] for source in sources},
        image=IMAGE,
        extraction="unique_entrypoint_fence_v6",
    )
    revisions = {task_key(source): judge.revise(source) for source in sources}
    return sources, revisions, judge


def verify(cache, evidence):
    sources, revisions, judge = conditions(cache)
    report = inspect_oracle_review(evidence, cache)
    rows = report["controls"]
    expected = {
        f"{task_key(source)}/{probe.name}": {
            "task_digest": source.digest,
            "expectation": probe.expectation,
            "rationale": probe.rationale,
            "completion": probe.completion,
        }
        for source in sources
        for probe in probes(source)
    }
    judges = {key: judge.configuration(value)[1] for key, value in revisions.items()}
    if (
        not report["source_matches_running_source"]
        or report["unexpected_outcomes"]
        or set(expected) != {row["case_key"] for row in rows}
        or any(
            identity(expected[row["case_key"]]) != row["case_digest"]
            or identity(judges[row["task_key"]]) != row["judge_digest"]
            or not row["judge_predeclared"]
            for row in rows
        )
    ):
        raise ValueError(
            "Control roster, current judge or verdict differs from the frozen witnesses"
        )

    # A failing last-element control must reach the intended numeric oracle.
    # Neither rejecting during transport nor rejecting an earlier matrix qualifies it.
    decisive = {}
    with evidence.open("rb") as stream:
        for line in stream:
            event = json.loads(line)["event"]
            if event["kind"] != "result" or not event["task_key"].endswith("/wrong-last-matrix"):
                continue
            key = event["task_key"].rsplit("/", 1)[0]
            number = int(key.rsplit("/", 1)[1])
            results = event["evidence"]["judgment"]["case_results"]
            failures = [result for result in results if not result["passed"]]
            if len(failures) != 1:
                raise ValueError("Expected exactly one failing metric case")
            failed = failures[0]
            checks = failed["checks"]
            if (
                failed["case_id"] != DECISIVE_CALL[number]
                or len(checks) != (10 if number == 144 else 32)
                or [check["passed"] for check in checks] != [True] * (len(checks) - 1) + [False]
                or "metric" not in checks[-1]
                or checks[-1].get("unresolved", False)
            ):
                raise ValueError("Last-matrix failure lacks its intended metric evidence")
            decisive[key] = {
                "case_id": failed["case_id"],
                "earlier_accepted_matrices": len(checks) - 1,
                "rejected_metric": checks[-1]["metric"],
                "judgment_digest": identity(event["evidence"]["judgment"]),
            }
    if set(decisive) != set(revisions):
        raise ValueError("Missing last-matrix witness")
    return {
        "schema": "graybench_density_dataset_boundaries_v1",
        "source_digest": source_manifest()["digest"],
        "evaluator_image": IMAGE,
        "control_log_sha256": report["file_sha256"],
        "control_chain_head": report["chain_head"],
        "controls": len(rows),
        "outcomes": dict(Counter(row["actual"] for row in rows)),
        "decisive_last_matrix_checks": decisive,
        "provider_requests": 0,
        "independent_review": False,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    if args.mode == "run":
        sources, revisions, judge = conditions(args.cache)

        class BoundJudge:
            def evaluate(self, source, completion):
                return judge.evaluate(revisions[task_key(source)], completion)

        run_review(
            sources,
            BoundJudge(),
            args.evidence,
            probes_for=probes,
            declared_judges={
                key: judge.configuration(value)[1] for key, value in revisions.items()
            },
        )
    print(canonical(verify(args.cache, args.evidence)).decode())


if __name__ == "__main__":
    main()
