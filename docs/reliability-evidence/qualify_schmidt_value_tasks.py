"""Bind current Schmidt-decomposition controls to both frozen Protected judges."""

import argparse
import hashlib
import json
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.campaign_setup import CampaignSetup
from graybench.datasets import KNOWN_FINDINGS
from graybench.evaluation_campaign import prepare_judge
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.protected_oracle_review import protected_probes
from graybench.protected_semantic_judge import TASK139_ORACLE_V2
from graybench.provenance import source_manifest

TASK = "qiskitHumanEval/139"
CORRECT = ("numpy-svd", "qiskit-schmidt")
CLAUSES = (
    (
        "term-count",
        "Return a nonempty list of at most min(2**len(qargs_B), 2**(4-len(qargs_B))) objects",
        CORRECT,
        ("empty-terms", "excess-terms"),
    ),
    (
        "term-keys",
        "exactly the keys weight, a, b",
        CORRECT,
        ("missing-subsystem",),
    ),
    (
        "coefficient",
        "weight is a strictly positive real Schmidt coefficient",
        (*CORRECT, "unit-rounding"),
        ("zero-weight", "bad-weight"),
    ),
    (
        "subsystem-vectors",
        "normalized, mutually orthogonal subsystem vectors",
        (*CORRECT, "degenerate-rotation"),
        ("nonunit-vector", "nonorthogonal"),
    ),
    (
        "subsystem-order",
        "B subsystem uses sorted qargs_B, even when the input list is unsorted",
        CORRECT,
        ("wrong-b-order",),
    ),
    (
        "reconstruction",
        "weighted tensor products must reconstruct the state up to global phase",
        (*CORRECT, "global-phase"),
        ("omitted-term", "fixed-zero"),
    ),
    (
        "decomposition-freedoms",
        "Term order, phases, and valid rotations of degenerate Schmidt subspaces are allowed.",
        (*CORRECT, "reordered-terms", "global-phase", "degenerate-rotation"),
        ("nonorthogonal",),
    ),
)


def probes_for(source):
    base = protected_probes(source, oracle=TASK139_ORACLE_V2)
    ordinary = next(probe.completion for probe in base if probe.name == "numpy-svd")
    prefix = ordinary.removesuffix("    return answer\n")
    if prefix == ordinary:
        raise ValueError("Expected the independent SVD control to end with its return")
    exercises = (
        (
            "unit-rounding",
            "pass",
            "Allow one-ULP rounding above one for a unit Schmidt coefficient",
            "    if len(answer) == 1:\n"
            "        import math\n"
            "        answer[0]['weight'] = math.nextafter(1.0, math.inf)\n",
        ),
        (
            "excess-terms",
            "fail",
            "A one-versus-three partition permits at most two terms",
            "    if len(qargs_B) != 2:\n        answer.extend([answer[0]] * (3 - len(answer)))\n",
        ),
        (
            "missing-subsystem",
            "candidate_error",
            "Omit the required B vector from the first term",
            "    del answer[0]['b']\n",
        ),
        (
            "zero-weight",
            "fail",
            "A submitted coefficient must be strictly positive",
            "    answer[0]['weight'] = 0.0\n",
        ),
        (
            "nonunit-vector",
            "fail",
            "Preserve subsystem direction but reduce its norm",
            "    answer[0]['a'] = [[r / 2, i / 2] for r, i in answer[0]['a']]\n",
        ),
    )
    return base + tuple(
        Probe(name, outcome, rationale, prefix + mutation + "    return answer\n")
        for name, outcome, rationale, mutation in exercises
    )


def freeze(cache, paths):
    source_digest = source_manifest()["digest"]
    bindings = {}
    for suite, path in zip(("normal", "hard"), paths, strict=True):
        setup = CampaignSetup.model_validate_json(path.read_bytes())
        tasks = setup.tasks(cache)
        key = f"{suite}/{TASK}"
        (target,) = (task for task in tasks if task_key(task) == key)
        if (
            target.revised.oracle != TASK139_ORACLE_V2
            or setup.protocol.generation_code_digest != source_digest
            or len(target.revised.cases) != 240
        ):
            raise ValueError("Expected the current frozen Task 139 v2 judge")
        bindings[key] = (setup, tasks, target, setup.judge().configuration(target)[1])
    return bindings


def requirement_map(bindings, probes):
    tasks, findings = {}, {}
    for key, (_, _, task, _) in bindings.items():
        cases = [case.case_id for case in task.revised.cases]
        outcomes = {probe.name: probe.expectation for probe in probes[key]}
        clauses = []
        for label, clause, alternatives, rejections in CLAUSES:
            if clause not in task.public.prompt or any(
                outcomes[name] != "pass" for name in alternatives
            ):
                raise ValueError(f"Requirement differs on {key}/{label}")
            clauses.append(
                {
                    "requirement_id": label,
                    "public_clause": clause,
                    "oracle_cases": cases,
                    "alternatives": alternatives,
                    "rejections": {name: outcomes[name] for name in rejections},
                }
            )
        tasks[key] = clauses
        findings[key] = {
            hashlib.sha256(finding.encode()).hexdigest(): ("reconstruction", "term-count")
            for finding in KNOWN_FINDINGS.get(139, ())
        }
    return {"schema_version": "1", "tasks": tasks, "finding_requirements": findings}


def run(cache, bindings, probes, evidence):
    with ExitStack() as stack:
        runtime = bind_campaign_runtime("docker", stack)
        evaluators, manifests = {}, {}
        sources = []
        for key, (setup, tasks, target, manifest) in bindings.items():
            reason = unavailable_runtime(setup, runtime)
            if reason:
                raise ValueError(f"Frozen Docker runtime unavailable: {reason}")
            binding, evaluator = prepare_judge(setup, tasks, cache, docker=runtime)
            if binding["judges"][key] != identity(manifest):
                raise ValueError(f"Judge binding differs on {key}")
            evaluators[key] = evaluator
            manifests[key] = manifest
            sources.append(target.source)

        class BoundJudge:
            def evaluate(self, source, completion):
                key = task_key(source)
                return evaluators[key](key, completion)

        run_review(
            sources,
            BoundJudge(),
            evidence,
            probes_for=lambda source: probes[task_key(source)],
            declared_judges=manifests,
        )


def verify(cache, bindings, probes, evidence):
    report = inspect_oracle_review(evidence, cache)
    expected = {
        f"{key}/{probe.name}": identity(
            {
                "task_digest": task.source.digest,
                "expectation": probe.expectation,
                "rationale": probe.rationale,
                "completion": probe.completion,
            }
        )
        for key, (_, _, task, _) in bindings.items()
        for probe in probes[key]
    }
    manifests = {key: identity(value[3]) for key, value in bindings.items()}
    if (
        not report["source_matches_running_source"]
        or report["unexpected_outcomes"]
        or expected != {row["case_key"]: row["case_digest"] for row in report["controls"]}
        or any(
            not row["judge_predeclared"] or row["judge_digest"] != manifests[row["task_key"]]
            for row in report["controls"]
        )
    ):
        raise ValueError("Control log differs from the frozen controls or judges")

    probes_seen = {}
    reasons = {
        "excess-terms": "invalid_term_count",
        "nonunit-vector": "nonunit_vector",
        "zero-weight": "invalid_term",
        "nonorthogonal": "nonorthogonal_a",
        "bad-weight": "invalid_weights",
    }
    for line in evidence.read_bytes().splitlines():
        event = json.loads(line)["event"]
        if event["kind"] != "result":
            continue
        key, probe = event["task_key"].rsplit("/", 1)
        if probe not in {*reasons, "unit-rounding"}:
            continue
        trial = event["evidence"]["judgment"]
        cases = trial["case_results"]
        if len(cases) != 240:
            raise ValueError(f"Incomplete witness cases: {key}/{probe}")
        if probe == "unit-rounding":
            exercised = sum(case["weight_norm"] > 1.0 for case in cases)
            if exercised == 0 or any(not case["passed"] for case in cases):
                raise ValueError(f"Rounding witness did not reach its boundary: {key}")
        else:
            exercised = sum(case.get("reason") == reasons[probe] for case in cases)
            if exercised == 0:
                raise ValueError(f"Control missed its semantic condition: {key}/{probe}")
        probes_seen[f"{key}/{probe}"] = {
            "case_count": len(cases),
            "cases_exercising_condition": exercised,
            "judgment_sha256": identity(trial),
        }
    if len(probes_seen) != 2 * (len(reasons) + 1):
        raise ValueError("Missing decisive witness receipts")
    return {
        "schema": "graybench_current_schmidt_controls_v1",
        "source_digest": report["source_digest"],
        "control_log_sha256": report["file_sha256"],
        "judges": manifests,
        "outcomes": Counter(row["actual"] for row in report["controls"]),
        "controls": len(expected),
        "cases_per_semantic_judgment": 240,
        "witnesses": probes_seen,
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("normal", type=Path)
    parser.add_argument("hard", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--write-requirements", type=Path)
    args = parser.parse_args()
    bindings = freeze(args.cache, (args.normal, args.hard))
    probes = {key: probes_for(value[2].source) for key, value in bindings.items()}
    requirements = canonical(requirement_map(bindings, probes))
    if args.mode == "run":
        run(args.cache, bindings, probes, args.evidence)
    report = verify(args.cache, bindings, probes, args.evidence)
    if args.write_requirements:
        with args.write_requirements.open("xb") as file:
            file.write(requirements)
    report["requirements_sha256"] = hashlib.sha256(requirements).hexdigest()
    print(canonical(report).decode())


if __name__ == "__main__":
    main()
