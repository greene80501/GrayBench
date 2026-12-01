"""Bind authored task 9 and 112 controls to the frozen Protected Normal and Hard recipes."""

import argparse
import json
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

from audit_published_test_differences import FrozenJudge, body_completion, verify
from graybench.campaign_runner import bind_campaign_runtime
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import Probe, run_review
from graybench.provenance import source_manifest

from graybench.cli import _load_analysis_setup

MANUAL_SU2 = """from qiskit import QuantumCircuit
from qiskit.circuit import ParameterVector
p = ParameterVector('theta', 12)
circuit = QuantumCircuit(3)
for start in (0, 6):
    for wire in range(3):
        circuit.ry(p[start + wire], wire)
        circuit.rz(p[start + 3 + wire] / 2, wire)
        circuit.rz(p[start + 3 + wire] / 2, wire)
    if start == 0:
        circuit.barrier()
        circuit.h(2)
        circuit.cz(1, 2)
        circuit.h(2)
        circuit.cx(0, 1)
        circuit.barrier()
return circuit"""

DENSE_PAULI = """import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Pauli
width = len(pauli_strings[0])
circuit = QuantumCircuit(width)
eye = np.eye(1 << width)
for label, time in zip(pauli_strings, times, strict=True):
    action = np.cos(time) * eye - 1j * np.sin(time) * Pauli(label).to_matrix()
    circuit.unitary(action, range(width))
return circuit"""

PAULI_SYNTHESIS = """from qiskit import QuantumCircuit
from qiskit.circuit.library import PauliEvolutionGate
from qiskit.quantum_info import SparsePauliOp
from qiskit.synthesis import LieTrotter
circuit = QuantumCircuit(len(pauli_strings[0]))
for label, time in zip(pauli_strings, times, strict=True):
    gate = PauliEvolutionGate(SparsePauliOp(label), time)
    circuit.compose(LieTrotter(reps=reps).synthesize(gate), inplace=True)
return circuit"""


def change(body, old, new):
    if old not in body:
        raise ValueError("Expected mutation target is missing")
    return body.replace(old, new, 1)


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    if number == 9:
        args = ""
        accepted = (
            (
                "sdk-builder",
                "Uses the documented functional Qiskit constructor.",
                (
                    "from qiskit.circuit.library import efficient_su2\n"
                    "return efficient_su2(3, reps=1, insert_barriers=True)"
                ),
            ),
            (
                "manual-layers",
                "Uses split RZ rotations and expands the CX action through CZ.",
                MANUAL_SU2,
            ),
        )
        rejected = (
            (
                "extra-wire",
                "Returns four rather than three qubits.",
                "QuantumCircuit(3)",
                "QuantumCircuit(4)",
            ),
            (
                "classical-wire",
                "Adds a classical bit.",
                "QuantumCircuit(3)",
                "QuantumCircuit(3, 1)",
            ),
            (
                "wrong-axis",
                "Changes the first layer's RY operations to RX.",
                "circuit.ry(p[start + wire], wire)",
                (
                    "rotate = circuit.rx if start == 0 else circuit.ry\n"
                    "        rotate(p[start + wire], wire)"
                ),
            ),
            (
                "permuted-parameters",
                "Changes the first-layer mapping while retaining the whole parameter vector.",
                "p[start + wire]",
                "p[(wire + 1) % 3 if start == 0 else start + wire]",
            ),
            (
                "reverse-cx-order",
                "Reverses the two noncommuting controlled-X operations.",
                (
                    "circuit.h(2)\n        circuit.cz(1, 2)\n"
                    "        circuit.h(2)\n        circuit.cx(0, 1)"
                ),
                "circuit.cx(0, 1)\n        circuit.cx(1, 2)",
            ),
            (
                "partial-barrier",
                "Places a barrier on only two wires.",
                "circuit.barrier()",
                "circuit.barrier(0, 1)",
            ),
        )
        body = MANUAL_SU2
    elif number == 112:
        args = "pauli_strings, times, reps"
        accepted = (
            (
                "dense-pauli",
                "Constructs the single-term action as a numeric unitary.",
                DENSE_PAULI,
            ),
            (
                "synthesized-pauli",
                "Applies separate synthesized Pauli evolutions with the requested reps.",
                PAULI_SYNTHESIS,
            ),
        )
        rejected = (
            (
                "reverse-order",
                "Applies noncommuting terms in reverse order.",
                "zip(pauli_strings, times, strict=True)",
                "reversed(list(zip(pauli_strings, times, strict=True)))",
            ),
            (
                "reverse-label",
                "Reverses the wire order in the Pauli labels.",
                "Pauli(label)",
                "Pauli(label[::-1])",
            ),
            (
                "drop-identity-phase",
                "Drops the global phase contributed by an identity term.",
                "    action =",
                "    if set(label) == {'I'}:\n        continue\n    action =",
            ),
            ("wrong-sign", "Uses exp(+i*time*P).", " - 1j *", " + 1j *"),
            (
                "classical-wire",
                "Adds a classical bit.",
                "QuantumCircuit(width)",
                "QuantumCircuit(width, 1)",
            ),
            ("missing-circuit", "Returns no circuit.", "return circuit", "return None"),
        )
        body = DENSE_PAULI
    else:
        raise ValueError(f"No controls for task {number}")
    return (
        *(
            Probe(name, "pass", reason, body_completion(source, args, code))
            for name, reason, code in accepted
        ),
        *(
            Probe(name, "fail", reason, body_completion(source, args, change(body, old, new)))
            for name, reason, old, new in rejected
        ),
    )


REQUIREMENTS = {
    9: (
        (
            "circuit-width",
            "Return a three-qubit EfficientSU2 QuantumCircuit",
            "manual-layers",
            "extra-wire",
        ),
        ("classical-width", "with zero classical bits", "manual-layers", "classical-wire"),
        (
            "rotation-axis",
            "has RY(parameters[0:3]) then RZ(parameters[3:6])",
            "manual-layers",
            "wrong-axis",
        ),
        (
            "parameter-order",
            "Use twelve parameters in circuit.parameters order, with arbitrary names.",
            "manual-layers",
            "permuted-parameters",
        ),
        (
            "cx-order",
            "The middle layer applies CX(1, 2) then CX(0, 1).",
            "manual-layers",
            "reverse-cx-order",
        ),
        (
            "barrier-width",
            "Put a top-level barrier spanning all three qubits at each of the two layer boundaries",
            "manual-layers",
            "partial-barrier",
        ),
    ),
    112: (
        (
            "circuit-result",
            "Return a bound QuantumCircuit",
            "synthesized-pauli",
            "missing-circuit",
        ),
        ("term-order", "in list order", "synthesized-pauli", "reverse-order"),
        (
            "qubit-order",
            "with the rightmost letter acting on qubit zero",
            "dense-pauli",
            "reverse-label",
        ),
        (
            "phase",
            "Preserve the entire unitary including global phase.",
            "dense-pauli",
            "drop-identity-phase",
        ),
        (
            "evolution-sign",
            "For each pair apply exp(-i*time*P)",
            "synthesized-pauli",
            "wrong-sign",
        ),
        (
            "classical-width",
            "Return that width with zero classical bits.",
            "dense-pauli",
            "classical-wire",
        ),
    ),
}


def prepare(args, docker, requirement_definitions, probes_for, schema, script):
    coverage_bytes = args.coverage.read_bytes()
    coverage = json.loads(coverage_bytes)
    source_digest = source_manifest()["digest"]
    if coverage["engine_source_digest"] != source_digest:
        raise ValueError("Run with the engine source from the frozen coverage file")
    bound, sources, manifests, conditions, cases, requirements = {}, [], {}, {}, {}, {}
    for suite, path in (("normal", args.normal), ("hard", args.hard)):
        raw_setup = path.read_bytes()
        setup, tasks = _load_analysis_setup(raw_setup, args.cache)
        if setup.protocol.mixed_offline_suite != suite or len(tasks) != 143:
            raise ValueError(f"Expected the full offline {suite} cohort")
        indexed = {task_key(task): task for task in tasks}
        judge = setup.judge(docker)
        for number, clauses in requirement_definitions.items():
            key = f"{suite}/qiskitHumanEval/{number}"
            task = indexed[key]
            _, manifest = judge.configuration(task)
            row = coverage["tasks"][key]
            if (
                row["source_task_digest"] != task.source.digest
                or row["protected_public_digest"] != task.public.digest
                or row["judge_digest"] != identity(manifest)
                or manifest["public_contract_digest"] != task.public.digest
            ):
                raise ValueError(
                    f"Judge or public prompt differs from the frozen coverage for {key}"
                )
            bound[key] = judge, task
            sources.append(task.source)
            manifests[key] = manifest
            conditions[key] = {
                "judge_digest": row["judge_digest"],
                "public_contract_digest": task.public.digest,
                "setup_sha256": sha256(raw_setup).hexdigest(),
            }
            requirements[key] = [
                {
                    "requirement_id": name,
                    "public_clause": clause,
                    "alternatives": [alternative],
                    "mutants": [mutant],
                }
                for name, clause, alternative, mutant in clauses
            ]
            if any(clause not in task.public.prompt for _, clause, _, _ in clauses):
                raise ValueError(f"Unknown public clause for {key}")
            for probe in probes_for(task.source):
                case_key = f"{key}/{probe.name}"
                if case_key in cases:
                    raise ValueError(f"Duplicate witness {case_key}")
                case_digest = identity(
                    {
                        "task_digest": task.source.digest,
                        "expectation": probe.expectation,
                        "rationale": probe.rationale,
                        "completion": probe.completion,
                    }
                )
                cases[case_key] = {
                    "case_digest": case_digest,
                    "expectation": probe.expectation,
                }
    requirements_bytes = canonical({"schema_version": "1", "tasks": requirements})
    plan = {
        "schema": schema,
        "source_digest": source_digest,
        "coverage_sha256": sha256(coverage_bytes).hexdigest(),
        "script_sha256": sha256(script.read_bytes()).hexdigest(),
        "support_sha256": sha256(
            Path(__file__).with_name("audit_published_test_differences.py").read_bytes()
        ).hexdigest(),
        "requirements_sha256": sha256(requirements_bytes).hexdigest(),
        "conditions": conditions,
        "cases": cases,
    }
    if script != Path(__file__):
        plan["framework_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    return plan, requirements_bytes, FrozenJudge(bound), sources, manifests


def write_new(path, content):
    with path.open("xb") as stream:
        stream.write(content)


def main(
    *,
    requirement_definitions=REQUIREMENTS,
    probes_for=probes,
    schema="frozen-circuit-synthesis-controls-v1",
    script=Path(__file__),
    description=__doc__,
):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("mode", choices=("plan", "run", "verify"))
    for arg in ("cache", "normal", "hard", "coverage", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    with ExitStack() as resources:
        docker = bind_campaign_runtime("docker", resources) if args.mode == "run" else "docker"
        plan, requirements, judge, sources, manifests = prepare(
            args, docker, requirement_definitions, probes_for, schema, script
        )
        plan_bytes = canonical(plan)
        digest = sha256(plan_bytes).hexdigest()
        plan_path = args.out / "plan.json"
        requirements_path = args.out / "requirements.json"
        if args.mode == "plan":
            write_new(plan_path, plan_bytes)
            write_new(requirements_path, requirements)
            print(digest)
            return
        if (
            args.plan_sha256 != digest
            or plan_path.read_bytes() != plan_bytes
            or requirements_path.read_bytes() != requirements
        ):
            raise ValueError("Control plan or requirement map differs from its frozen bytes")
        if args.mode == "run":
            run_review(
                sources,
                judge,
                args.out / "controls.jsonl",
                probes_for=probes_for,
                declared_judges=manifests,
            )
        report = canonical(verify(args, plan, digest))
        destination = args.out / "verified.json"
        if args.mode == "run":
            write_new(destination, report)
        elif destination.read_bytes() != report:
            raise ValueError("Verified control summary differs from replay")
        print(report.decode())


if __name__ == "__main__":
    main()
