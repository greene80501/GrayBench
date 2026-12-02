"""Qualify the complete BB84 input domain under each frozen Protected judge."""

import argparse
import json
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from itertools import product
from pathlib import Path

from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.campaign_setup import CampaignSetup
from graybench.datasets import KNOWN_FINDINGS
from graybench.evaluation_campaign import prepare_judge
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.protected_oracle_review import protected_probes
from graybench.protected_semantic_judge import TASK62_ORACLE_V2
from graybench.provenance import source_manifest

TASK_ID = "qiskitHumanEval/62"
SUITES = ("normal", "hard")
CASE_COUNT = 1364
CONTROLS_PER_LOG = 4
ALTERNATIVES = ("analytic-bb84", "qiskit-bb84")
CLAUSES = (
    (
        "amplitude-shape",
        "return the ideal BB84 sender state as a list of [real, imaginary] amplitude pairs",
        ALTERNATIVES,
        ("wrong-width-bb84",),
    ),
    (
        "state-and-basis",
        "basis[i]=0 uses Z and basis[i]=1 uses X; state[i]=0 or 1 selects |0> "
        "or |1> in Z and |+> or |-> in X.",
        ALTERNATIVES,
        (
            "fixed-zero-bb84",
            "ignored-state-bb84",
            "ignored-basis-bb84",
            "wrong-x-sign-bb84",
            "omitted-input-bb84",
        ),
    ),
    (
        "wire-order",
        "in Qiskit's little-endian statevector order",
        ALTERNATIVES,
        ("reversed-order-bb84",),
    ),
    (
        "finite-components",
        "Each component must be finite and in [-1,1].",
        ALTERNATIVES,
        ("nonfinite-bb84",),
    ),
    (
        "norm",
        "Norm and phase-aligned amplitudes are checked with absolute tolerance 1e-10 "
        "and zero relative tolerance.",
        ALTERNATIVES,
        ("wrong-norm-bb84",),
    ),
    (
        "global-phase",
        "Global phase is allowed.",
        (*ALTERNATIVES, "global-phase-bb84"),
        ("wrong-x-sign-bb84",),
    ),
)


def probes_for(source):
    original = protected_probes(source, oracle=TASK62_ORACLE_V2)
    analytic = next(probe.completion for probe in original if probe.name == "analytic-bb84")
    body, separator, _ = analytic.partition("    return ")
    if not separator:
        raise ValueError("Independent BB84 control is missing its return")
    return original + (
        Probe(
            "wrong-width-bb84",
            "fail",
            "A two-amplitude vector is insufficient for a multi-qubit state",
            body + "    return [[amplitude, 0.0] for amplitude in vector[:2]]\n",
        ),
        Probe(
            "wrong-norm-bb84",
            "fail",
            "Correct amplitude directions with half the required magnitudes",
            body + "    return [[amplitude / 2, 0.0] for amplitude in vector]\n",
        ),
        Probe(
            "nonfinite-bb84",
            "candidate_error",
            "A nonfinite component cannot represent the requested state",
            body + "    return [[float('inf'), 0.0]] + [[a, 0.0] for a in vector[1:]]\n",
        ),
    )


def freeze(cache, setups, suite):
    setup = CampaignSetup.model_validate_json(setups.read_bytes())
    tasks = setup.tasks(cache)
    key = f"{suite}/{TASK_ID}"
    (target,) = (task for task in tasks if task_key(task) == key)
    expected = {
        (state, basis)
        for width in range(1, 6)
        for state in product((0, 1), repeat=width)
        for basis in product((0, 1), repeat=width)
    }
    actual = {tuple(tuple(arg) for arg in case.call.args) for case in target.revised.cases}
    if (
        target.revised.oracle != TASK62_ORACLE_V2
        or setup.protocol.generation_code_digest != source_manifest()["digest"]
        or len(target.revised.cases) != len(actual)
        or len(actual) != CASE_COUNT
        or actual != expected
    ):
        raise ValueError("The frozen Protected judge does not cover the complete BB84 domain")
    _, manifest = setup.judge().configuration(target)
    return setup, tasks, target, manifest


def requirement_map(target, probes):
    key = task_key(target)
    cases = [case.case_id for case in target.revised.cases]
    expectations = {probe.name: probe.expectation for probe in probes}
    clauses = []
    for requirement, clause, alternatives, rejections in CLAUSES:
        if clause not in target.public.prompt or any(
            expectations[name] != "pass" for name in alternatives
        ):
            raise ValueError(f"Changed public requirement: {key}/{requirement}")
        clauses.append(
            {
                "requirement_id": requirement,
                "public_clause": clause,
                "oracle_cases": cases,
                "alternatives": alternatives,
                "rejections": {name: expectations[name] for name in rejections},
            }
        )
    findings = {
        sha256(finding.encode()).hexdigest(): ["state-and-basis"]
        for finding in KNOWN_FINDINGS.get(62, ())
    }
    return {"schema_version": "1", "tasks": {key: clauses}, "finding_requirements": {key: findings}}


def run(cache, binding, probes, output, suite):
    setup, tasks, target, manifest = binding
    key = task_key(target)
    with ExitStack() as stack:
        runtime = bind_campaign_runtime("docker", stack)
        if reason := unavailable_runtime(setup, runtime):
            raise ValueError(f"Frozen runtime unavailable: {reason}")
        bound, evaluate = prepare_judge(setup, tasks, cache, docker=runtime)
        if bound["judges"][key] != identity(manifest):
            raise ValueError("The campaign judge differs from the planned witness judge")

        class BoundJudge:
            def evaluate(self, source, completion):
                return evaluate(task_key(source), completion)

        for index, start in enumerate(range(0, len(probes), CONTROLS_PER_LOG)):
            chunk = probes[start : start + CONTROLS_PER_LOG]
            run_review(
                (target.source,),
                BoundJudge(),
                output / f"{suite}-{index}.jsonl",
                probes_for=lambda _source, chunk=chunk: chunk,
                declared_judges={key: manifest},
            )


def verify(cache, binding, probes, output, suite):
    _, _, task, manifest = binding
    key = task_key(task)
    judge_digest = identity(manifest)
    expected = {
        f"{key}/{probe.name}": identity(
            {
                "task_digest": task.source.digest,
                "expectation": probe.expectation,
                "rationale": probe.rationale,
                "completion": probe.completion,
            }
        )
        for probe in probes
    }
    seen, logs, outcomes, omitted, shapes = {}, {}, Counter(), [], []
    source = source_manifest()["digest"]
    for index in range((len(probes) + CONTROLS_PER_LOG - 1) // CONTROLS_PER_LOG):
        path = output / f"{suite}-{index}.jsonl"
        report = inspect_oracle_review(path, cache)
        if report["source_digest"] != source or report["unexpected_outcomes"]:
            raise ValueError(f"Unverified control result: {path.name}")
        logs[path.name] = report["file_sha256"]
        for row in report["controls"]:
            name = row["case_key"]
            if not row["judge_predeclared"] or row["judge_digest"] != judge_digest or name in seen:
                raise ValueError(f"Unbound or repeated control: {name}")
            seen[name] = row["case_digest"]
            outcomes[row["actual"]] += 1
        for line in path.read_bytes().splitlines():
            event = json.loads(line)["event"]
            if event["kind"] != "result":
                continue
            name = event["task_key"].rsplit("/", 1)[1]
            judgment = event["evidence"]["judgment"]
            if name == "omitted-input-bb84":
                omitted = [
                    case["case_id"] for case in judgment["case_results"] if not case["passed"]
                ]
            if name == "wrong-width-bb84":
                shapes = [
                    case["case_id"] for case in judgment["case_results"] if not case["passed"]
                ]
    if (
        seen != expected
        or omitted != ["width-4-state-1000-basis-0000"]
        or len(shapes) != CASE_COUNT - 4
        or any(case.startswith("width-1-") for case in shapes)
    ):
        raise ValueError("The result did not match the full-domain witness plan")
    return {
        "schema": "graybench_current_bb84_control_suite_v1",
        "source_digest": source,
        "suite": suite,
        "judge_digest": judge_digest,
        "logs": logs,
        "cases_per_semantic_control": CASE_COUNT,
        "controls": len(seen),
        "outcomes": outcomes,
        "specific_omitted_input_detected": True,
        "width_rejections": len(shapes),
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("plan", "run", "verify"))
    cli.add_argument("suite", choices=SUITES)
    for field in ("cache", "setup", "output"):
        cli.add_argument(field, type=Path)
    args = cli.parse_args()
    binding = freeze(args.cache, args.setup, args.suite)
    target = binding[2]
    probes = probes_for(target.source)
    requirements = canonical(requirement_map(target, probes))
    design = canonical(
        {
            "suite": args.suite,
            "source_digest": source_manifest()["digest"],
            "judge_digest": identity(binding[3]),
            "requirements_sha256": sha256(requirements).hexdigest(),
            "probes": [
                {
                    "name": probe.name,
                    "expected": probe.expectation,
                    "completion_sha256": sha256(probe.completion.encode()).hexdigest(),
                }
                for probe in probes
            ],
        }
    )
    if args.mode == "plan":
        args.output.mkdir(parents=True)
        with (args.output / "requirements.json").open("xb") as handle:
            handle.write(requirements)
        with (args.output / "plan.json").open("xb") as handle:
            handle.write(design)
        print(
            json.dumps(
                {
                    "controls": len(probes),
                    "cases_per_semantic_control": CASE_COUNT,
                    "judge_digest": identity(binding[3]),
                }
            ),
            flush=True,
        )
        return
    if (args.output / "requirements.json").read_bytes() != requirements or (
        args.output / "plan.json"
    ).read_bytes() != design:
        raise ValueError("Requirements or controls differ from the frozen plan")
    if args.mode == "run":
        run(args.cache, binding, probes, args.output, args.suite)
    report = verify(args.cache, binding, probes, args.output, args.suite)
    report["requirements_sha256"] = sha256(requirements).hexdigest()
    report["plan_sha256"] = sha256(design).hexdigest()
    print(canonical(report).decode())


if __name__ == "__main__":
    main()
