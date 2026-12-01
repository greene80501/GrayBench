"""Join the pinned Quantum Leap Hard release to GrayBench's saved verdicts."""

import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

MODEL = "Gemini 3.6 Flash"
RELEASE = "1c4a349094524b15e99171fa57c10a05d09e3f71"
INPUTS = {
    "published-run.json": "daf7867787e1c784ddd453848c3173144c4af08a91995ece21e676b720bf8140",
    "published-problem-content.json": "29623997a1cee388c00242ff7f2123766ea9aa638880292e948d5a4e9639d8cd",
    "comparison-judgments.jsonl": "a772c0cce690a1c4933f20032dff937f58085ff1c0e64ee4f143653e69e2f19d",
}
LIVE_SERVICE_TASKS = {43, 97, 98, 122, 129, 133, 134, 146}
ALLOWED_OUTCOMES = {"pass", "fail", "candidate_error", "timeout"}
COMPARED_FLAGS = ("passed", "syntax_valid", "runtime_error")


def read_inputs(directory):
    result = {}
    for name, anchor in INPUTS.items():
        data = (directory / name).read_bytes()
        if sha256(data).hexdigest() != anchor:
            raise ValueError(f"File hash differs for {name}")
        result[name] = data
    return result


def log_cause(log, paper_pass):
    if paper_pass:
        return "paper_pass"
    if not log:
        return "missing_log"
    if log in {
        "Runtime error: No module named 'qiskit_ibm_runtime'",
        "Test execution error: No module named 'qiskit_ibm_runtime'",
    }:
        return "ibm_runtime_missing"
    if re.match(
        r"^Runtime error: cannot import name '[^']+' from 'qiskit.providers.fake_provider'",
        log,
    ):
        return "fake_backend_import_failure"
    if (
        log.startswith("Test execution error:")
        and "'qiskit_qasm3_import' library is required" in log
    ):
        return "qasm_importer_missing"
    if log == "Test execution error: name 'circ_to_gate' is not defined":
        return "circ_to_gate_undefined"
    if log.startswith("Assertion failed:"):
        return "paper_assertion_failure"
    return "other_log"


def audit(directory):
    raw = read_inputs(directory)
    published = json.loads(raw["published-run.json"])["raw_task_results"]
    content = json.loads(raw["published-problem-content.json"])["models"][MODEL]
    rows = [json.loads(line) for line in raw["comparison-judgments.jsonl"].splitlines()]
    tasks = {f"qiskitHumanEval/{i}" for i in range(151)}
    offline = tasks - {f"qiskitHumanEval/{i}" for i in LIVE_SERVICE_TASKS}
    if set(published) != tasks or set(content) != tasks:
        raise ValueError(
            "The published artifacts must have matching complete task rosters"
        )
    labels = {}
    for task in sorted(tasks):
        if len(published[task]) != 5 or len(content[task]) != 5:
            raise ValueError(f"Expected five published samples for {task}")
        for index, (label, saved) in enumerate(
            zip(published[task], content[task], strict=True)
        ):
            if any(
                type(label[key]) is not bool or saved[key] is not label[key]
                for key in COMPARED_FLAGS
            ):
                raise ValueError(
                    f"Published sample flags differ for {task} sample {index}"
                )
            labels[f"hard/{task}", index] = saved

    expected = {(f"hard/{task}", index) for task in offline for index in range(5)}
    seen = set()
    disagreements = []
    counts = Counter()
    graybench_passes = paper_offline_passes = 0
    for row in rows:
        key = row["task"], row["sample"]
        if (
            key not in expected
            or key in seen
            or row["graybench_outcome"] not in ALLOWED_OUTCOMES
        ):
            raise ValueError(f"Unexpected offline judgment at {key}")
        seen.add(key)
        saved = labels[key]
        if (
            saved["passed"] is not row["paper_pass"]
            or sha256(saved["code"].encode()).hexdigest() != row["code_sha256"]
        ):
            raise ValueError(f"Saved answer or its label changed at {key}")
        paper_pass = saved["passed"]
        local_pass = row["graybench_outcome"] == "pass"
        paper_offline_passes += paper_pass
        graybench_passes += local_pass
        if paper_pass == local_pass:
            continue
        log = saved.get("logs")
        cause = log_cause(log, paper_pass)
        counts[cause] += 1
        disagreements.append(
            {
                "task": row["task"],
                "sample": row["sample"],
                "completion_sha256": row["code_sha256"],
                "judgment_evidence_sha256": row["judgment_evidence_sha256"],
                "paper_pass": paper_pass,
                "graybench_outcome": row["graybench_outcome"],
                "same_prompt_entry_point_test_ignoring_assertion_messages": row[
                    "same_prompt_entry_point_test_ignoring_assertion_messages"
                ],
                "published_log_class": cause,
                "published_log_sha256": sha256(log.encode()).hexdigest()
                if log
                else None,
            }
        )
    if seen != expected:
        raise ValueError("The offline judgment roster is incomplete")
    return {
        "schema": "quantum-leap-hard-saved-answer-log-audit-v1",
        "model": MODEL,
        "paper_artifact_commit": RELEASE,
        "input_sha256": INPUTS,
        "paper_full_attempts": len(labels),
        "paper_full_passes": sum(value["passed"] for value in labels.values()),
        "shared_attempts": len(seen),
        "paper_shared_passes": paper_offline_passes,
        "graybench_shared_passes": graybench_passes,
        "disagreement_log_counts": counts,
        "disagreements": disagreements,
        "provider_requests": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = json.dumps(
        audit(args.input_directory), sort_keys=True, separators=(",", ":")
    )
    with args.output.open("xb") as output:
        output.write(report.encode())
    print(sha256(report.encode()).hexdigest())
