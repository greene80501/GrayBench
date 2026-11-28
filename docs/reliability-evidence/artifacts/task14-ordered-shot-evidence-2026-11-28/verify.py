"""Replay four exported Task 14 judgments against their frozen source."""

import argparse
import json
from pathlib import Path

from graybench.campaign_setup import build_setup
from graybench.contracts import Generation, ModelSpec, Protocol
from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.judgment_evidence import campaign_judgment_binding
from graybench.provenance import source_manifest
from graybench.task14_revision import CAPTURED_TRACK

HERE = Path(__file__).resolve().parent


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def verify(report_path, cache):
    raw = report_path.read_bytes()
    report = json.loads(raw)
    require(raw == canonical(report), "Report bytes are not canonical")
    require(
        report["schema"] == "graybench_task14_ordered_shot_host_v1"
        and report["recipe"] == CAPTURED_TRACK
        and report["engine_source_digest"] == source_manifest()["digest"],
        "Report recipe or source differs",
    )
    require(
        report["docker_qualified"] is False
        and report["model_generations"] == 0
        and report["independent_task_admission"] is False
        and report["release_eligible"] is False,
        "Report exceeds the host experiment's claims",
    )
    require(
        report["environment"]
        == {
            "python": "3.12.14",
            "qiskit": "2.4.2",
            "aer": "0.17.0",
            "ibm_runtime": "0.45.0",
            "platform": "Windows",
        },
        "Unexpected recorded sampler environment",
    )
    expected = {
        (suite, control): outcome
        for suite in ("normal", "hard")
        for control, outcome in (("reference", "pass"), ("wrong_relative_phase", "fail"))
    }
    model = ModelSpec(adapter="ollama", model="test-model", base_url="http://localhost:11434")
    total_shots = 0
    for case in report["cases"]:
        suite = case["suite"]
        outcome = expected.pop((suite, case["control"]))
        require(case["outcome"] == outcome, "Authored control outcome differs")
        task = load_suite(suite, cache)[14]
        setup = build_setup(
            "staged ordered shots",
            model,
            (task,),
            "sha256:" + "a" * 64,
            evaluation_recipe=CAPTURED_TRACK,
        )
        protocol = Protocol.model_validate_json(canonical(case["protocol"]))
        require(
            protocol == setup.protocol and protocol.digest == case["protocol_digest"],
            "Frozen campaign differs",
        )
        completion = setup.judge().revise(task).canonical_solution
        if outcome == "fail":
            completion = completion.replace("    return", "    circuit.z(1)\n    return")
        require(case["completion"] == completion, "Authored answer differs")
        generation = Generation(
            text=completion,
            returned_model=model.model,
            response_id=None,
            finish_reason="stop",
            usage={},
        )
        require(
            campaign_judgment_binding(
                protocol,
                protocol.task_keys[0],
                identity(generation.model_dump(mode="json")),
                outcome,
                case["judgment"],
                completion=completion,
            )
            == "bound",
            "Judgment lacks its frozen binding",
        )
        inner = case["judgment"]["judgment"]["inner"]
        total_shots += len(inner.get("trusted_observation", {}).get("samples", ()))
    require(not expected and total_shots == 200, "Incomplete reported outcomes or samples")
    return {"cases": len(report["cases"]), "ordered_shots": total_shots}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--report", type=Path, default=HERE / "report.json")
    args = parser.parse_args()
    print(json.dumps(verify(args.report, args.cache), sort_keys=True))


if __name__ == "__main__":
    main()
