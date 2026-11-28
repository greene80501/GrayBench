"""Verify the saved Task 14 host experiment without running its controls."""

import argparse
import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path

from graybench.identity import canonical

HERE = Path(__file__).resolve().parent


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(directory, cache, python):
    path = HERE.parents[1] / "task14_sampling_controls.py"
    spec = importlib.util.spec_from_file_location("task14_controls", path)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    raw = (directory / "plan.json").read_bytes()
    plan = probe.make_plan(cache, python)
    require(raw == canonical(plan), "Plan, sources or raw runtime provenance differ")

    report_raw = (directory / "report.json").read_bytes()
    report = json.loads(report_raw)
    require(report_raw == canonical(report), "Report is not the canonical capture")
    require(report["plan_sha256"] == hashlib.sha256(raw).hexdigest(), "Report plan binding differs")
    require(
        report["python"] == "3.12.14"
        and report["packages"]
        == {"qiskit": "2.4.2", "qiskit-aer": "0.17.0", "qiskit-ibm-runtime": "0.45.0"},
        "Recorded sampler environment differs",
    )
    require(
        report["runtime_qualified"] is False
        and report["release_eligible"] is False
        and report["model_generations"] == 0,
        "Host experiment limits differ",
    )
    declared = [
        (case["suite"], case["id"], arm, case["expected"])
        for case in plan["cases"]
        for arm in plan["arms"]
    ]
    require(len(declared) == len(report["rows"]) == 56, "Incomplete control roster")
    outcomes = Counter()
    for expected, row in zip(declared, report["rows"], strict=True):
        actual = tuple(row[key] for key in ("suite", "id", "arm", "outcome"))
        require(actual == expected, f"Observed control differs: {expected!r}")
        if row["outcome"] == "pass":
            samples = row["samples"]
            require(
                type(samples) is list and len(samples) == 100 and set(samples) <= {"00", "11"},
                f"Invalid recorded samples: {expected!r}",
            )
        else:
            require("samples" not in row, f"Rejected request has samples: {expected!r}")
        outcomes[row["outcome"]] += 1
    for direct, graph in zip(report["rows"][::2], report["rows"][1::2], strict=True):
        require(direct.get("samples") == graph.get("samples"), "Graph samples differ from direct")
    return dict(outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("sampler_python", type=Path)
    parser.add_argument("--directory", type=Path, default=HERE)
    args = parser.parse_args()
    print(json.dumps(verify(args.directory, args.cache, args.sampler_python), sort_keys=True))


if __name__ == "__main__":
    main()
