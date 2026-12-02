"""Replay authored Task 140 boundaries against both pinned oracle versions."""

import argparse
import json
import math
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import TASK_CONDITIONS, MixedTaskJudge, task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.probability_values import TASK140_ORACLE
from graybench.probability_values_v2 import TASK140_ORACLE_V2
from graybench.protected_oracle_review import protected_probes
from graybench.provenance import source_manifest

IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
CONDITIONS = (
    Path(__file__).resolve().parents[2]
    / "engine/examples/qhe-protected-development-conditions.json"
)


def boundary_probes(current):
    prefix = "def shannon_entropy_data(epsilon):\n"
    inside = 0.06250000000099999
    outside = math.nextafter(inside, math.inf)
    return (
        Probe(
            "tiny-positive-margin",
            "pass" if current else "fail",
            "A small third probability raises entropy above one bit.",
            prefix
            + "    p = [0.5, 0.5, 2**-60] + [0]*13 if epsilon == 1 else [1/16]*16\n"
            + "    return [p]*10\n",
        ),
        Probe(
            "mass-inside",
            "pass" if current else "fail",
            "The exact mass error is within 1e-12.",
            prefix + f"    return [[{inside!r}] + [1/16]*15]*10\n",
        ),
        Probe(
            "mass-outside",
            "fail",
            "An adjacent representable component puts the exact mass outside tolerance.",
            prefix + f"    return [[{outside!r}] + [1/16]*15]*10\n",
        ),
        Probe(
            "nonuniform-equality",
            "fail",
            "A nonuniform normalized distribution has exactly 3.5 bits of Shannon entropy.",
            prefix
            + "    p = [1/8]*4 + [1/16]*8 + [0]*4 if epsilon == 3.5 else [1/16]*16\n"
            + "    return [p]*10\n",
        ),
    )


def frozen(cache, current):
    tasks = tuple(load_suite(suite, cache)[140] for suite in ("normal", "hard"))
    conditions = TASK_CONDITIONS.validate_json(CONDITIONS.read_bytes())
    oracle = TASK140_ORACLE_V2 if current else TASK140_ORACLE
    selected = {}
    for task in tasks:
        key = task_key(task)
        if conditions[key].oracle != TASK140_ORACLE_V2:
            raise ValueError("The current plan must select the exact entropy judge")
        selected[key] = conditions[key].model_copy(update={"oracle": oracle})
    judge = MixedTaskJudge(selected, image=IMAGE, extraction="unique_entrypoint_fence_v6")
    routed = {task_key(task): judge.revise(task) for task in tasks}
    controls = {task_key(task): boundary_probes(current) for task in tasks}
    if current:
        for task in tasks:
            controls[task_key(task)] += protected_probes(task, oracle=oracle)
    return tasks, judge, routed, controls


def verify(cache, evidence, current, frozen_plan):
    tasks, judge, routed, controls = frozen_plan
    report = inspect_oracle_review(evidence, cache)
    expected = {
        f"{task_key(task)}/{probe.name}": identity(
            {
                "task_digest": task.digest,
                "expectation": probe.expectation,
                "rationale": probe.rationale,
                "completion": probe.completion,
            }
        )
        for task in tasks
        for probe in controls[task_key(task)]
    }
    manifests = {key: judge.configuration(task)[1] for key, task in routed.items()}
    digests = {key: identity(manifest) for key, manifest in manifests.items()}
    if (
        report["unexpected_outcomes"]
        or not report["source_matches_running_source"]
        or expected != {row["case_key"]: row["case_digest"] for row in report["controls"]}
        or any(
            not row["judge_predeclared"] or row["judge_digest"] != digests[row["task_key"]]
            for row in report["controls"]
        )
    ):
        raise ValueError("Task 140 receipts differ from the frozen probes")

    boundary = {}
    with evidence.open("rb") as stream:
        for line in stream:
            event = json.loads(line)["event"]
            if event["kind"] != "result":
                continue
            key, name = event["task_key"].rsplit("/", 1)
            if name not in {probe.name for probe in boundary_probes(current)}:
                continue
            judgment = event["evidence"]["judgment"]
            results = judgment["case_results"]
            call = "threshold-3.5" if name == "nonuniform-equality" else "threshold-1"
            case = next(row for row in results if row["case_id"] == call)
            misses = [row["case_id"] for row in results if not row["passed"]]
            if name in {"nonuniform-equality", "tiny-positive-margin"} and misses != (
                [] if current and name == "tiny-positive-margin" else [call]
            ):
                raise ValueError(f"A different call decided {event['task_key']}")
            observations = case["vector_checks"]
            if len(observations) != 10 or any(check != observations[0] for check in observations):
                raise ValueError("Task 140 boundary controls must agree on all ten vectors")
            observed = observations[0]
            if current and name.startswith("mass-"):
                inside = abs(Fraction(observed["mass_error"])) <= Fraction(1, 10**12)
                if inside != (name == "mass-inside"):
                    raise ValueError("The mass fixture does not straddle the exact tolerance")
            if current and name == "tiny-positive-margin":
                if Decimal(observed["entropy_bounds_bits"][0]) <= 1:
                    raise ValueError("The saved entropy bound does not prove a strict pass")
            if current and name == "nonuniform-equality":
                if list(map(Decimal, observed["entropy_bounds_bits"])) != [Decimal("3.5")] * 2:
                    raise ValueError("The saved entropy bound does not show exact equality")
            boundary[f"{key}/{name}"] = {
                "verdict": event["outcome"],
                "call": call,
                "vector_check": observed,
                "completion_sha256": judgment["completion_sha256"],
            }
    if len(boundary) != 8:
        raise ValueError("Missing Task 140 paired boundary evidence")
    return {
        "source_digest": source_manifest()["digest"],
        "evaluator_image": IMAGE,
        "oracle": TASK140_ORACLE_V2 if current else TASK140_ORACLE,
        "judge_digests": digests,
        "private_case_digests": {
            key: manifest["private_case_digest"] for key, manifest in manifests.items()
        },
        "control_log_sha256": report["file_sha256"],
        "outcomes": dict(Counter(row["actual"] for row in report["controls"])),
        "boundary": boundary,
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("version", choices=("v1", "v2"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    current = args.version == "v2"
    plan = frozen(args.cache, current)
    if args.mode == "run":
        sources, judge, routed, controls = plan

        class BoundJudge:
            def evaluate(self, source, completion):
                return judge.evaluate(routed[task_key(source)], completion)

        run_review(
            sources,
            BoundJudge(),
            args.evidence,
            probes_for=lambda task: controls[task_key(task)],
            declared_judges={key: judge.configuration(task)[1] for key, task in routed.items()},
        )
    print(canonical(verify(args.cache, args.evidence, current, plan)).decode())


if __name__ == "__main__":
    main()
