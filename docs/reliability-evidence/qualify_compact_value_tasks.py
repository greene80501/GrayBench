"""Bind Bell and one-qubit value controls to the current Protected task cards."""

import argparse
import ast
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from audit_value_requirements import CLAUSES, extra_probes
from graybench.datasets import KNOWN_FINDINGS, load_suite
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import TASK_CONDITIONS, MixedTaskJudge, task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.protected_oracle_review import protected_probes
from graybench.provenance import source_manifest
from qualify_density_dataset_boundaries import CONDITIONS, IMAGE

TASKS = (2, 136, 142, 143)
FINDING_CLAUSES = {
    2: ("bell-state-and-phase",),
    142: ("density-shape", "purity-threshold"),
    143: ("pair-shape",),
}
ENTROPY_CLAUSES = (
    (
        "density-shape",
        "exactly ten one-qubit density matrices",
        ("pure",),
        ("two-qubit", "too-few"),
    ),
    (
        "density-trace",
        "The real trace differs from one by at most 1e-12.",
        ("pure", "adaptive"),
        ("bad-trace",),
    ),
    (
        "density-hermiticity",
        "Diagonal imaginary parts and differences between off-diagonal conjugates are "
        "at most 1e-12 per component.",
        ("pure",),
        ("non-hermitian",),
    ),
    (
        "density-positive",
        "The resulting minimum eigenvalue is at least -1e-12.",
        ("pure", "adaptive"),
        ("negative-eigenvalue",),
    ),
    (
        "strict-entropy",
        "Every matrix has von Neumann entropy in bits strictly below epsilon.",
        ("adaptive", "reused-return-buffer"),
        ("tolerance-blind", "entropy-boundary"),
    ),
)


def probes_for(task):
    number = int(task.public.task_id.rsplit("/", 1)[1])
    base = protected_probes(task.source, oracle=task.revised.oracle)
    if number != 136:
        return base + extra_probes(number, task.public.entry_point)
    prefix = f"def {task.public.entry_point}(epsilon):\n    return "
    return base + (
        Probe(
            "too-few",
            "candidate_error",
            "Nine one-qubit density matrices.",
            prefix + "[[[[1,0],[0,0]],[[0,0],[0,0]]]] * 9\n",
        ),
        Probe(
            "bad-trace",
            "fail",
            "A positive matrix with trace below one.",
            prefix + "[[[[0.8,0],[0,0]],[[0,0],[0,0]]]] * 10\n",
        ),
        Probe(
            "negative-eigenvalue",
            "fail",
            "A Hermitian trace-one matrix with negative eigenvalue.",
            prefix + "[[[[1.25,0],[0,0]],[[0,0],[-0.25,0]]]] * 10\n",
        ),
    )


def freeze(cache):
    sources = tuple(
        pinned[number]
        for pinned in (load_suite("normal", cache), load_suite("hard", cache))
        for number in TASKS
    )
    settings = TASK_CONDITIONS.validate_json(CONDITIONS.read_bytes())
    filtered = {task_key(source): settings[task_key(source)] for source in sources}
    judge = MixedTaskJudge(filtered, image=IMAGE, extraction="unique_entrypoint_fence_v6")
    routed = {task_key(source): judge.revise(source) for source in sources}
    probes = {key: probes_for(task) for key, task in routed.items()}
    for key, task in routed.items():
        for probe in probes[key]:
            if not any(
                isinstance(node, ast.FunctionDef) and node.name == task.public.entry_point
                for node in ast.parse(probe.completion).body
            ):
                raise ValueError(f"Control {key}/{probe.name} misses the frozen entry point")
    return sources, judge, routed, probes


def requirement_map(routed, probes):
    tasks = {}
    finding_requirements = {}
    for key, item in routed.items():
        number = int(key.rsplit("/", 1)[1])
        clauses = ENTROPY_CLAUSES if number == 136 else CLAUSES[number]
        outcomes = {probe.name: probe.expectation for probe in probes[key]}
        cases = [case.case_id for case in item.revised.cases]
        tasks[key] = [
            {
                "requirement_id": label,
                "public_clause": clause,
                "oracle_cases": cases,
                "alternatives": alternatives,
                "rejections": {name: outcomes[name] for name in rejections},
            }
            for label, clause, alternatives, rejections in clauses
        ]
        finding_requirements[key] = {
            hashlib.sha256(text.encode()).hexdigest(): FINDING_CLAUSES[number]
            for text in KNOWN_FINDINGS.get(number, ())
        }
    return {"schema_version": "1", "tasks": tasks, "finding_requirements": finding_requirements}


def verify(cache, evidence, plan):
    sources, judge, routed, probes = plan
    report = inspect_oracle_review(evidence, cache)
    expected = {
        f"{task_key(source)}/{probe.name}": identity(
            {
                "task_digest": source.digest,
                "expectation": probe.expectation,
                "rationale": probe.rationale,
                "completion": probe.completion,
            }
        )
        for source in sources
        for probe in probes[task_key(source)]
    }
    digests = {key: identity(judge.configuration(task)[1]) for key, task in routed.items()}
    if (
        not report["source_matches_running_source"]
        or report["unexpected_outcomes"]
        or expected != {row["case_key"]: row["case_digest"] for row in report["controls"]}
        or any(
            not row["judge_predeclared"] or row["judge_digest"] != digests[row["task_key"]]
            for row in report["controls"]
        )
    ):
        raise ValueError("Value control log differs from its frozen cases or judges")

    threshold_witnesses = {}
    with evidence.open("rb") as stream:
        for line in stream:
            event = json.loads(line)["event"]
            if event["kind"] != "result":
                continue
            key, control = event["task_key"].rsplit("/", 1)
            if control not in {
                "entropy-boundary",
                "tolerance-blind",
                "above-half",
                "equality",
                "wrong-norm",
            }:
                continue
            result = event["evidence"]["judgment"]
            cases = result["case_results"]
            failed = [row["case_id"] for row in cases if not row["passed"]]
            if control == "entropy-boundary" and failed != ["epsilon-1"]:
                raise ValueError("Entropy equality failed on a different call")
            if control == "tolerance-blind" and failed != ["epsilon-1e-12", "epsilon-0.001"]:
                raise ValueError("The fixed matrix did not isolate the smaller tolerances")
            if control == "wrong-norm":
                row = cases[0]
                if not abs(row["norm"] - 1) > 1e-10 >= row["max_aligned_error"]:
                    raise ValueError("The Bell witness did not isolate the norm tolerance")
            if control in {"above-half", "equality"}:
                comparison = [Decimal(check["margin"]) for check in cases[0]["checks"]]
                if len(comparison) != 10 or any(
                    (value <= 0 if control == "above-half" else value != 0) for value in comparison
                ):
                    raise ValueError("The comparison margin does not match the intended boundary")
            threshold_witnesses[f"{key}/{control}"] = {
                "failed_calls": failed,
                "judgment_digest": identity(result),
            }
    if len(threshold_witnesses) != 10:
        raise ValueError("Missing a decisive threshold witness")
    return {
        "schema": "graybench_compact_value_controls_v1",
        "source_digest": source_manifest()["digest"],
        "image": IMAGE,
        "control_log_sha256": report["file_sha256"],
        "judge_digests": digests,
        "outcomes": dict(Counter(row["actual"] for row in report["controls"])),
        "threshold_witnesses": threshold_witnesses,
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--write-requirements", type=Path)
    args = parser.parse_args()
    plan = freeze(args.cache)
    sources, judge, routed, probes = plan
    if args.mode == "run":

        class BoundJudge:
            def evaluate(self, source, completion):
                return judge.evaluate(routed[task_key(source)], completion)

        run_review(
            sources,
            BoundJudge(),
            args.evidence,
            probes_for=lambda source: probes[task_key(source)],
            declared_judges={key: judge.configuration(task)[1] for key, task in routed.items()},
        )
    report = verify(args.cache, args.evidence, plan)
    if args.write_requirements:
        with args.write_requirements.open("xb") as file:
            file.write(canonical(requirement_map(routed, probes)))
    print(canonical(report).decode())


if __name__ == "__main__":
    main()
