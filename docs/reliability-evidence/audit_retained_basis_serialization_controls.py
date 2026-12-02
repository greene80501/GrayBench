"""Replay retained bitwise, QASM conversion and Bloch coverage controls."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from audit_circuit_synthesis_controls import main
from graybench.identity import canonical
from graybench.oracle_review import Probe


BITWISE = "bitwise-host-proof-20261128"
QASM = "circuit-artifacts-proof-final-20261128"
BLOCH = "affine-circuit-value-workers-proof-final-20261128"

SELECTION = {
    53: (BITWISE, "xor", "preserve a and b and update t to t XOR (a XOR b)", "wrapped", "wrong"),
    54: (BITWISE, "and", "preserve a and b and update t to t XOR (a AND b)", "wrapped", "wrong"),
    55: (BITWISE, "or", "preserve a and b and update t to t XOR (a OR b)", "wrapped", "wrong"),
    56: (BITWISE, "not", "complements all eight bits of the input in place", "wrapped", "wrong"),
    81: (QASM, "input-program", "With source, import that program and return a corresponding Qiskit QuantumCircuit",
         "equivalent-registers", "fixed-circuit"),
    111: (BLOCH, "independent-angles", "as the parameters vary independently over the reals",
          "mixed-rational", "rank-deficient"),
}


def digest(raw):
    return sha256(raw).hexdigest()


def historical_record(report, folder, name):
    if folder == BITWISE:
        return report["protected"][name]["event"]["outcome"]
    if folder == QASM:
        return report["controls"][name]["outcome"]["outcome"]
    return report["results"][name]["event"]["outcome"]


def stage_archive(root, destination):
    archives, cases = {}, {}
    for number, (folder, _, _, positive, negative) in SELECTION.items():
        base = root / folder
        plan_raw, report_raw = ((base / name).read_bytes() for name in ("plan.json", "report.json"))
        plan, report = json.loads(plan_raw), json.loads(report_raw)
        if (
            report.get("plan_digest", report.get("plan_sha256")) not in (digest(plan_raw), digest(canonical(plan)))
            or report["model_api_calls"] != 0
        ):
            raise ValueError(f"Historical report does not bind the plan for {folder}")
        archives[folder] = {"plan_sha256": digest(plan_raw), "report_sha256": digest(report_raw)}
        for suite in ("normal", "hard"):
            key = f"{suite}/qiskitHumanEval/{number}"
            cases[key] = {}
            for role, expected in ((positive, "pass"), (negative, "fail")):
                name = f"{suite}-{number}-{role}"
                row = plan["controls"][name]
                retained = (base / name / "candidate/candidate.py").read_bytes()
                if (
                    row.get("expected", row.get("expected_outcome", row.get("outcome"))) != expected
                    or historical_record(report, folder, name) != expected
                    or digest(retained) not in (row.get("candidate_sha256"), row.get("answer_sha256"),
                                                row.get("extracted_sha256"))
                ):
                    raise ValueError(f"Historical answer or verdict differs for {name}")
                cases[key][role] = {
                    "folder": folder, "completion": retained.decode("utf-8"), "sha256": digest(retained),
                    "source_task_digest": row["source_task_digest"], "outcome": expected,
                }
    with destination.open("xb") as stream:
        stream.write(canonical({"archives": archives, "cases": cases}))


def replay():
    archive = json.loads(Path(__file__).with_name("retained-basis-serialization-controls.json").read_bytes())

    def probes(source):
        number = int(source.public.task_id.rsplit("/", 1)[1])
        key = f"{source.public.suite}/{source.public.task_id}"
        folder, _, _, positive, negative = SELECTION[number]
        cases = archive["cases"][key]
        if set(cases) != {positive, negative}:
            raise ValueError(f"Unexpected archived controls for {key}")
        for name, expected in ((positive, "pass"), (negative, "fail")):
            row = cases[name]
            code = row["completion"]
            if (
                row["folder"] != folder
                or row["source_task_digest"] != source.digest
                or row["outcome"] != expected
                or digest(code.encode()) != row["sha256"]
            ):
                raise ValueError(f"Archived candidate does not bind {key}/{name}")
            yield Probe(name, expected, f"Retained {folder} control for {key}/{name}", code)

    main(
        requirement_definitions={number: (row[1:],) for number, row in SELECTION.items()},
        probes_for=probes,
        schema="frozen-retained-basis-serialization-controls-v1",
        description=__doc__,
        script=Path(__file__),
    )


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "stage":
        stage_archive(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        replay()
