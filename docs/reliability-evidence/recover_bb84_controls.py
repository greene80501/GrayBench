"""Recover infrastructure-interrupted BB84 controls against their frozen plan."""

import argparse
import json
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

from qualify_bb84_value_tasks import (
    CASE_COUNT,
    CONTROLS_PER_LOG,
    SUITES,
    freeze,
    probes_for,
    requirement_map,
)

from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.evaluation_campaign import prepare_judge
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import inspect_oracle_review, run_review
from graybench.provenance import source_manifest


def observed(cache, path, binding, expected):
    _, _, target, manifest = binding
    report = inspect_oracle_review(path, cache)
    raw = path.read_bytes()
    if (
        report["source_digest"] != source_manifest()["digest"]
        or report["file_sha256"] != sha256(raw).hexdigest()
    ):
        raise ValueError(
            f"Control log differs from the frozen engine or verified bytes: {path.name}"
        )
    key = task_key(target)
    found = {}
    for row in report["controls"]:
        name = row["case_key"].rsplit("/", 1)[1]
        if (
            row["task_key"] != key
            or name not in expected
            or name in found
            or row["case_digest"] != expected[name]
            or not row["judge_predeclared"]
            or not row["judge_manifest_verified"]
            or row["judge_digest"] != identity(manifest)
        ):
            raise ValueError(f"Unbound or repeated BB84 control: {row['case_key']}")
        found[name] = row
    details = {}
    for line in raw.splitlines():
        event = json.loads(line)["event"]
        if event["kind"] == "result":
            name = event["task_key"].rsplit("/", 1)[1]
            details[name] = event["evidence"]["judgment"]
    return found, details, report["file_sha256"]


def prior_controls(cache, binding, output, suite, probes, expected):
    setup, _, target, manifest = binding
    design = json.loads((output / "plan.json").read_bytes())
    requirements = canonical(requirement_map(target, probes))
    roster = [
        {
            "name": probe.name,
            "expected": probe.expectation,
            "completion_sha256": sha256(probe.completion.encode()).hexdigest(),
        }
        for probe in probes
    ]
    if (
        design["suite"] != suite
        or design["source_digest"] != setup.protocol.generation_code_digest
        or design["judge_digest"] != identity(manifest)
        or design["requirements_sha256"] != sha256(requirements).hexdigest()
        or (output / "requirements.json").read_bytes() != requirements
        or design["probes"] != roster
    ):
        raise ValueError("The recovery requires the original frozen BB84 roster")
    statuses, evidence, hashes = {}, {}, {}
    for index, start in enumerate(range(0, len(probes), CONTROLS_PER_LOG)):
        path = output / f"{suite}-{index}.jsonl"
        rows, data, hashes[path.name] = observed(cache, path, binding, expected)
        reserved = {probe.name for probe in probes[start : start + CONTROLS_PER_LOG]}
        if set(rows) != reserved or statuses.keys() & rows.keys():
            raise ValueError(f"Control log differs from the reserved batch: {path.name}")
        statuses.update(rows)
        evidence.update(data)
    retry = tuple(
        probe for probe in probes if statuses[probe.name]["actual"] == "infrastructure_error"
    )
    if not retry:
        raise ValueError("The original controls have no infrastructure interruption")
    for name, row in statuses.items():
        if row["actual"] not in (row["expected"], "infrastructure_error"):
            raise ValueError(f"Semantic discrepancy requires review: {task_key(target)}/{name}")
    return statuses, evidence, hashes, retry


def execute(cache, binding, controls, log):
    setup, tasks, target, manifest = binding
    key = task_key(target)
    with ExitStack() as stack:
        runtime = bind_campaign_runtime("docker", stack)
        if reason := unavailable_runtime(setup, runtime):
            raise ValueError(f"Frozen runtime unavailable: {reason}")
        bound, evaluate = prepare_judge(setup, tasks, cache, docker=runtime)
        if bound["judges"][key] != identity(manifest):
            raise ValueError("The recovery judge differs from the original BB84 judge")

        class BoundJudge:
            def evaluate(self, source, completion):
                return evaluate(task_key(source), completion)

        run_review(
            (target.source,),
            BoundJudge(),
            log,
            probes_for=lambda _source: controls,
            declared_judges={key: manifest},
        )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("run", "verify"))
    cli.add_argument("suite", choices=SUITES)
    for field in ("cache", "setup", "original", "recovery_log"):
        cli.add_argument(field, type=Path)
    args = cli.parse_args()
    binding = freeze(args.cache, args.setup, args.suite)
    target = binding[2]
    probes = probes_for(target.source)
    expected = {
        probe.name: identity(
            {
                "task_digest": target.source.digest,
                "expectation": probe.expectation,
                "rationale": probe.rationale,
                "completion": probe.completion,
            }
        )
        for probe in probes
    }
    original, evidence, hashes, selected = prior_controls(
        args.cache, binding, args.original, args.suite, probes, expected
    )
    selection = {
        probe.name: {
            "case_digest": expected[probe.name],
            "original_outcome": original[probe.name]["actual"],
            "original_execution": {
                "reason": evidence[probe.name]["candidate_execution"]["reason"],
                "calls_recorded": len(evidence[probe.name]["candidate_execution"]["case_receipts"]),
            },
        }
        for probe in selected
    }
    if args.mode == "run":
        print(json.dumps({"scheduled_recovery_controls": sorted(selection)}), flush=True)
        execute(args.cache, binding, selected, args.recovery_log)
    rows, data, recovery_sha = observed(args.cache, args.recovery_log, binding, expected)
    if set(rows) != set(selection) or any(
        row["actual"] != row["expected"] for row in rows.values()
    ):
        raise ValueError("The recovery did not verify all reserved infrastructure interruptions")
    evidence.update(data)
    original.update(rows)
    omitted = [
        row["case_id"]
        for row in evidence["omitted-input-bb84"]["case_results"]
        if not row["passed"]
    ]
    shapes = [
        row["case_id"] for row in evidence["wrong-width-bb84"]["case_results"] if not row["passed"]
    ]
    if (
        omitted != ["width-4-state-1000-basis-0000"]
        or len(shapes) != CASE_COUNT - 4
        or any(case.startswith("width-1-") for case in shapes)
    ):
        raise ValueError("Full-domain BB84 witnesses changed")
    print(
        canonical(
            {
                "schema": "graybench_bb84_infrastructure_recovery_v1",
                "suite": args.suite,
                "source_digest": source_manifest()["digest"],
                "judge_digest": identity(binding[3]),
                "original_log_sha256s": hashes,
                "recovery_log_sha256": recovery_sha,
                "recovered_controls": selection,
                "verified_controls": len(original),
                "outcomes": Counter(row["actual"] for row in original.values()),
                "cases_per_semantic_control": CASE_COUNT,
                "width_rejections": len(shapes),
                "provider_requests": 0,
                "publication_eligible": False,
            }
        ).decode()
    )


if __name__ == "__main__":
    main()
