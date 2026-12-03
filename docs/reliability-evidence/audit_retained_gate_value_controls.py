"""Replay byte-verified archived Qiskit controls against the current Protected recipes."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from audit_circuit_synthesis_controls import main
from graybench.identity import canonical
from graybench.oracle_review import Probe


ARCHIVES = {
    "fixed": "fixed-gate-host-proof-pauli-20261128",
    "basis": "controlled-basis-proof-final-20261128",
    "sequence": "circuit-sequences-host-proof-20261128",
    "value": "quantum-output-host-proof-final-20261128",
}

# Every row names text in the current public contract and the two historical
# authored cases used to exercise it.
REQUIREMENTS = {
    4: (
        ("matrix-action", "Create a circuit implementing the matrix", "nested-phase", "wrong-action"),
        ("unitary-count", "Use exactly one two-qubit Qiskit UnitaryGate", "nested-phase", "wrong-structure"),
    ),
    5: (("basis-index", "computational basis state of index 1", "alternative", "wrong"),),
    10: (("expanded-basis", "use only one-qubit unitary gates, closed-control CX gates", "alternative", "wrong"),),
    17: (
        ("preserve-input-action", "the same width and complete operator", "alternative", "wrong"),
        ("unrolled-basis", "using only direct standard Qiskit CX, ID, RZ, SX, X and U gates", "alternative", "uncorrected-basis"),
    ),
    39: (("equal-complex-amplitudes", "equal complex amplitudes", "alternative", "wrong"),),
    42: (("operator-entries", "Compare all complex matrix entries", "alternative", "wrong"),),
    44: (("tensor-action", "The entire circuit action is graded.", "alternative", "wrong"),),
    57: (("swap-action", "Implement SWAP between qubits 0 and 1", "redundant-pair", "wrong-action"),),
    58: (("controlled-h-action", "controlled-H with qubit 0 controlling qubit 1", "redundant-pair", "wrong-action"),),
    59: (("controlled-z-action", "Implement controlled-Z between qubits 0 and 1", "redundant-pair", "wrong-action"),),
    60: (
        ("controlled-y-action", "controlled-Y with qubit 0 controlling qubit 1", "nested-phase", "wrong-action"),
        ("cx-count", "using exactly one standard CX", "nested-phase", "wrong-structure"),
    ),
    69: (("ordered-controls", "each specified operation occupies one slot in this order", "alternative", "wrong"),),
    70: (("fredkin-placement", "Fredkin with control 0 and swap targets 1 and 2", "alternative", "wrong"),),
    83: (("concurrence", "Compare the real concurrence at absolute tolerance", "alternative", "wrong"),),
    84: (
        ("inactive-control", "The control-zero block must be identity.", "alternative", "wrong"),
        ("nontrivial-active-control", "not a scalar multiple of identity", "alternative", "trivial-target"),
    ),
    87: (("sequence-length", "each specified operation occupies one slot in this order", "alternative", "wrong"),),
    89: (("both-controls", "exactly when qubits 0 and 1 are both one", "alternative", "wrong"),),
    90: (("target-placement", "X on qubit 1 and H on qubit 2", "alternative", "wrong"),),
    92: (("phase-sensitive-state", "StabilizerState for the phi-plus Bell state", "alternative", "wrong"),),
    105: (("dihedral-action", "The affine basis map and relative phases must match", "alternative", "wrong"),),
    106: (("composition-action", "Apply the first circuit and then the second", "alternative", "wrong"),),
    107: (("scalar-dimension", "single input and output subsystems must each have dimension 2", "alternative", "wrong"),),
    118: (
        ("spectator-identity", "identity on any spectator qubits", "alternative", "wrong"),
        ("literal-c3sx", "exactly one literal top-level Qiskit C3SXGate", "alternative", "matrix-only"),
    ),
}

FAMILIES = {
    "fixed": (4, 57, 58, 59, 60),
    "basis": (10, 17, 84, 89, 90, 118),
    "sequence": (44, 69, 70, 87),
    "value": (5, 39, 42, 83, 92, 105, 106, 107),
}


def digest(data):
    return sha256(data).hexdigest()


def variants(number):
    result = {}
    for _, _, positive, negative in REQUIREMENTS[number]:
        result[positive] = "pass"
        result[negative] = "fail"
    return result


def stage_archive(root, destination):
    assert {number for numbers in FAMILIES.values() for number in numbers} == set(REQUIREMENTS)
    archives, cases = {}, {}
    for group, folder in ARCHIVES.items():
        base = root / folder
        plan_raw, report_raw = ((base / name).read_bytes() for name in ("plan.json", "report.json"))
        plan, report = json.loads(plan_raw), json.loads(report_raw)
        observed = report.get("results", report.get("controls"))
        plan_digest = report.get("plan_digest", report.get("plan_sha256"))
        if plan_digest not in (digest(plan_raw), digest(canonical(plan))) or report["model_api_calls"] != 0:
            raise ValueError(f"Historical report fails plan binding for {group}")
        archives[group] = {
            "folder": folder,
            "plan_sha256": digest(plan_raw),
            "report_sha256": digest(report_raw),
        }
        for suite in ("normal", "hard"):
            for number in FAMILIES[group]:
                key = f"{suite}/qiskitHumanEval/{number}"
                cases[key] = {}
                for name, expected in variants(number).items():
                    control_id = f"{suite}-{number}-{name}"
                    entry = plan["controls"][control_id]
                    prior = observed[control_id]
                    protected = prior.get("protected", prior.get("terminal"))
                    code = (base / control_id / "candidate/candidate.py").read_bytes()
                    code_digest = digest(code)
                    historical_hashes = {entry.get(field) for field in
                                         ("candidate_sha256", "answer_sha256", "extracted_sha256")}
                    if protected["outcome"] != expected or code_digest not in historical_hashes:
                        raise ValueError(f"Historical candidate or verdict differs for {control_id}")
                    cases[key][name] = {
                        "group": group, "completion": code.decode("utf-8"), "completion_sha256": code_digest,
                        "source_task_digest": entry["source_task_digest"], "expected_outcome": expected,
                    }
    with destination.open("xb") as output:
        output.write(canonical({"archives": archives, "cases": cases}))


def replay():
    archive = json.loads(Path(__file__).with_name("retained-gate-value-controls.json").read_bytes())

    def probes(source):
        number = int(source.public.task_id.rsplit("/", 1)[-1])
        key = f"{source.public.suite}/{source.public.task_id}"
        witness = archive["cases"][key]
        if set(witness) != set(variants(number)):
            raise ValueError(f"Archived control selection differs for {key}")
        for name, expected in variants(number).items():
            row = witness[name]
            code = row["completion"]
            if (
                row["source_task_digest"] != source.digest
                or row["expected_outcome"] != expected
                or digest(code.encode()) != row["completion_sha256"]
                or number not in FAMILIES[row["group"]]
            ):
                raise ValueError(f"Archived candidate does not bind the source task for {key}/{name}")
            rationale = f"Archived {row['group']} control {key}/{name}"
            yield Probe(name, expected, rationale, code)

    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-retained-gate-value-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "stage":
        stage_archive(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        replay()
