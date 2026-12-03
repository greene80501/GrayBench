"""Qualify both sides of the public physical and encoding limits in the density judges."""

import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.provenance import source_manifest
from qualify_density_dataset_boundaries import BELL, IMAGE, PRODUCT, conditions

BELOW = 5e-13
ABOVE = 2e-12
PHYSICAL_REASONS = {
    "trace-outside": "density_trace",
    "imaginary-diagonal-outside": "density_hermiticity",
    "conjugacy-outside": "density_hermiticity",
    "eigenvalue-outside": "density_negative_eigenvalue",
}
BASE_REQUIREMENTS = Path(__file__).with_name("two-qubit-density-value-requirements.json")


def probe_set(source):
    concurrence = source.public.task_id.endswith("/144")
    base = PRODUCT if concurrence else BELL
    count = 10 if concurrence else 1
    argument = "" if concurrence else "epsilon"
    signature = f"def {source.public.entry_point}({argument}):\n"

    def probe(name, expected, detail, expression):
        return Probe(name, expected, detail, signature + f"    return {expression}\n")

    def matrix_probe(name, outcome, reason, matrix):
        return probe(name, outcome, reason, f"[{matrix!r}] * {count}")

    matrix_tuple = tuple(tuple(tuple(component) for component in row) for row in base)
    yield probe(
        "tuple-array",
        "pass",
        "The same physical matrix encoded as tuples.",
        f"({matrix_tuple!r},) * {count}",
    )
    boolean = deepcopy(base)
    boolean[0][0][1] = False
    yield matrix_probe(
        "boolean-component", "candidate_error", "Boolean replacing an integer zero.", boolean
    )
    out_of_range = deepcopy(base)
    out_of_range[0][0][0] = 2.125
    yield matrix_probe(
        "range-component", "candidate_error", "A component outside the public range.", out_of_range
    )
    nonfinite = (
        f"[[[complex_value[0], float('nan') if i == j == 0 else complex_value[1]] "
        f"for j, complex_value in enumerate(row)] for i, row in enumerate({base!r})]"
    )
    yield probe(
        "nonfinite-component",
        "candidate_error",
        "A nonfinite imaginary component.",
        f"[{nonfinite}] * {count}",
    )
    for size, delta, outcome in (("inside", BELOW, "pass"), ("outside", ABOVE, "fail")):
        trace = deepcopy(base)
        for i in range(4):
            trace[i][i][0] *= 1 + delta
        imaginary_diagonal = deepcopy(base)
        imaginary_diagonal[0][0][1] = delta
        conjugacy = deepcopy(base)
        conjugacy[0][3][1] = delta
        eigenvalue = deepcopy(base)
        eigenvalue[1][1][0] = -delta
        eigenvalue[2][2][0] = delta
        yield matrix_probe(
            f"trace-{size}",
            outcome,
            f"Trace error {delta} with state unchanged after normalization.",
            trace,
        )
        yield matrix_probe(
            f"imaginary-diagonal-{size}",
            outcome,
            f"Imaginary diagonal {delta} with real trace unchanged.",
            imaginary_diagonal,
        )
        yield matrix_probe(
            f"conjugacy-{size}",
            outcome,
            f"Off-diagonal conjugacy error {delta} with diagonal unchanged.",
            conjugacy,
        )
        yield matrix_probe(
            f"eigenvalue-{size}",
            outcome,
            f"Minimum eigenvalue {-delta} with trace one.",
            eigenvalue,
        )


def verify(cache, evidence):
    sources, revisions, judge = conditions(cache)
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
        for probe in probe_set(source)
    }
    judges = {key: identity(judge.configuration(task)[1]) for key, task in revisions.items()}
    if (
        not report["source_matches_running_source"]
        or report["unexpected_outcomes"]
        or expected != {row["case_key"]: row["case_digest"] for row in report["controls"]}
        or any(
            not row["judge_predeclared"] or row["judge_digest"] != judges[row["task_key"]]
            for row in report["controls"]
        )
    ):
        raise ValueError("Physical-limit log differs from the frozen witnesses")

    verified_reasons = {}
    with evidence.open("rb") as stream:
        for line in stream:
            event = json.loads(line)["event"]
            if event["kind"] != "result":
                continue
            key, name = event["task_key"].rsplit("/", 1)
            reason = PHYSICAL_REASONS.get(name)
            if reason is None:
                continue
            result = event["evidence"]["judgment"]
            cases = result["case_results"]
            expected_ids = [case.case_id for case in revisions[key].revised.cases]
            if [case["case_id"] for case in cases] != expected_ids or any(
                case["passed"]
                or not case["checks"]
                or any(check != {"passed": False, "reason": reason} for check in case["checks"])
                for case in cases
            ):
                raise ValueError(f"Wrong physical rejection observed for {event['task_key']}")
            verified_reasons[event["task_key"]] = {
                "reason": reason,
                "calls": len(cases),
                "judgment_digest": identity(result),
            }
    if set(verified_reasons) != {f"{key}/{name}" for key in revisions for name in PHYSICAL_REASONS}:
        raise ValueError("Missing physical-limit rejection")
    return {
        "schema": "graybench_density_physical_limits_v1",
        "engine_source_digest": source_manifest()["digest"],
        "evaluator_image": IMAGE,
        "control_log_sha256": report["file_sha256"],
        "control_chain_head": report["chain_head"],
        "judge_digests": judges,
        "outcomes": dict(Counter(row["actual"] for row in report["controls"])),
        "physical_rejections": verified_reasons,
        "provider_requests": 0,
        "publication_eligible": False,
    }


def write_requirements(cache, output):
    _, revisions, _ = conditions(cache)
    mapping = json.loads(BASE_REQUIREMENTS.read_bytes())
    for key, revision in revisions.items():
        case_ids = [case.case_id for case in revision.revised.cases]
        earlier = mapping["tasks"][key]
        preceding = {
            row["requirement_id"]: row
            for row in earlier
            if row["requirement_id"] in {"trace", "conjugacy", "positive-semidefinite"}
        }
        carried = [row for row in earlier if row["requirement_id"] not in preceding]
        physical_witnesses = ("trace", "imaginary-diagonal", "conjugacy")
        updates = (
            (
                "numeric-encoding",
                "Each complex number is a [real, imaginary] pair of finite int or float "
                "components in [-2, 2]. Python lists and tuples are scored as arrays. "
                "Booleans are invalid.",
                ["tuple-array"],
                {
                    name: "candidate_error"
                    for name in ("boolean-component", "range-component", "nonfinite-component")
                },
                (),
            ),
            (
                "trace-and-hermiticity",
                "The real trace, diagonal imaginary parts and off-diagonal conjugacy are "
                "checked with absolute tolerance 1e-12 per applicable component.",
                [f"{name}-inside" for name in physical_witnesses],
                {f"{name}-outside": "fail" for name in physical_witnesses},
                ("trace", "conjugacy"),
            ),
            (
                "positive-semidefinite",
                "the minimum eigenvalue must be at least -1e-12.",
                ["eigenvalue-inside"],
                {"eigenvalue-outside": "fail"},
                ("positive-semidefinite",),
            ),
        )
        for label, clause, accepted, rejected, reuse in updates:
            for name in reuse:
                if name in preceding:
                    accepted.extend(preceding[name]["alternatives"])
                    rejected.update(preceding[name]["rejections"])
            carried.append(
                {
                    "requirement_id": label,
                    "public_clause": clause,
                    "oracle_cases": case_ids,
                    "alternatives": list(dict.fromkeys(accepted)),
                    "rejections": rejected,
                }
            )
        mapping["tasks"][key] = carried
    with output.open("xb") as stream:
        stream.write(canonical(mapping))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--write-requirements", type=Path)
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
            probes_for=probe_set,
            declared_judges={key: judge.configuration(task)[1] for key, task in revisions.items()},
        )
    report = verify(args.cache, args.evidence)
    if args.write_requirements is not None:
        write_requirements(args.cache, args.write_requirements)
    print(canonical(report).decode())


if __name__ == "__main__":
    main()
