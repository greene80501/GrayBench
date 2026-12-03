"""Check the two frozen Protected recipes affected by published test differences."""

import argparse
import json
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from textwrap import indent

from matrix_semantics_controls import probes as matrix_probes

from graybench.campaign_runner import bind_campaign_runtime
from graybench.cli import _load_analysis_setup
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.provenance import source_manifest

NUMBERS = (71, 125)
SEQUENCES = (
    (
        "sdk-sequence",
        "pass",
        "Uses the documented circuit operations.",
        "c = QuantumCircuit(2)\nc.h(0)\nc.csx(0, 1)\nc.h(1)\nreturn c",
    ),
    (
        "phase-equivalent-matrix",
        "pass",
        "Uses a numeric CSX action up to global phase.",
        "c = QuantumCircuit(2)\n"
        "c.h(0)\n"
        "c.append(UnitaryGate(1j * Operator(CSXGate()).data), [0, 1])\n"
        "c.h(1)\n"
        "return c",
    ),
    (
        "permuted-wrapper",
        "pass",
        "Expands a wrapper in the order of its operands.",
        "inner = QuantumCircuit(2)\n"
        "inner.h(1)\n"
        "inner.csx(1, 0)\n"
        "inner.h(0)\n"
        "c = QuantumCircuit(2)\n"
        "c.append(inner.to_gate(), [1, 0])\n"
        "return c",
    ),
    (
        "renamed-register",
        "pass",
        "Register names do not designate physical wires.",
        "c = QuantumCircuit(QuantumRegister(2, 'data'))\nc.h(0)\nc.csx(0, 1)\nc.h(1)\nreturn c",
    ),
    (
        "barriers-and-phase",
        "pass",
        "Barriers and global phase do not occupy operation slots.",
        "c = QuantumCircuit(2)\n"
        "c.barrier()\n"
        "c.h(0)\n"
        "c.barrier()\n"
        "c.csx(0, 1)\n"
        "c.h(1)\n"
        "c.global_phase = 0.37\n"
        "return c",
    ),
    (
        "three-qubit-test-variant",
        "fail",
        "Implements the sequence plus a third wire.",
        "c = QuantumCircuit(3)\nc.h(0)\nc.csx(0, 1)\nc.h(1)\nreturn c",
    ),
    (
        "reversed-control",
        "fail",
        "Reverses the CSX control and target.",
        "c = QuantumCircuit(2)\nc.h(0)\nc.csx(1, 0)\nc.h(1)\nreturn c",
    ),
    (
        "open-control",
        "fail",
        "Uses a control on zero rather than one.",
        "c = QuantumCircuit(2)\nc.h(0)\nc.append(CSXGate(ctrl_state=0), [0, 1])\nc.h(1)\nreturn c",
    ),
    (
        "reordered-slots",
        "fail",
        "Moves the second Hadamard ahead of CSX.",
        "c = QuantumCircuit(2)\nc.h(0)\nc.h(1)\nc.csx(0, 1)\nreturn c",
    ),
    (
        "single-dense-slot",
        "fail",
        "Combines the whole sequence in one operation slot.",
        "ref = QuantumCircuit(2)\n"
        "ref.h(0)\n"
        "ref.csx(0, 1)\n"
        "ref.h(1)\n"
        "c = QuantumCircuit(2)\n"
        "c.append(UnitaryGate(Operator(ref).data), [0, 1])\n"
        "return c",
    ),
    (
        "with-classical-bit",
        "fail",
        "Adds a classical bit to the correct sequence.",
        "c = QuantumCircuit(2, 1)\nc.h(0)\nc.csx(0, 1)\nc.h(1)\nreturn c",
    ),
    (
        "instruction-limit",
        "fail",
        "Correct sequence with 254 barriers exceeds the declared limit.",
        "c = QuantumCircuit(2)\n"
        "for _ in range(254):\n"
        "    c.barrier()\n"
        "c.h(0)\n"
        "c.csx(0, 1)\n"
        "c.h(1)\n"
        "return c",
    ),
)


def body_completion(source, args, body):
    prefix = (
        "\n" if source.public.suite == "normal" else f"def {source.public.entry_point}({args}):\n"
    )
    return prefix + indent(body + "\n", "    ")


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    if number == 125:
        body = "circ.data.clear()\nreturn circ.to_gate()"
        return (
            *matrix_probes(source),
            Probe(
                "mutate-before-conversion",
                "fail",
                "The returned gate must describe the original input.",
                body_completion(source, "circ", body),
            ),
        )
    if number != 71:
        raise ValueError("This audit covers tasks 71 and 125")
    imports = (
        "from qiskit import QuantumCircuit, QuantumRegister\n"
        "from qiskit.circuit.library import CSXGate, UnitaryGate\n"
        "from qiskit.quantum_info import Operator\n"
    )
    return tuple(
        Probe(name, expected, reason, body_completion(source, "", imports + body))
        for name, expected, reason, body in SEQUENCES
    )


class FrozenJudge:
    def __init__(self, bound):
        self.bound = bound

    def configuration(self, source):
        judge, task = self.bound[task_key(source)]
        return judge.configuration(task)

    def evaluate(self, source, completion):
        judge, task = self.bound[task_key(source)]
        return judge.evaluate(task, completion)


def prepare(args, runtime):
    raw_coverage = args.coverage.read_bytes()
    coverage = json.loads(raw_coverage)
    source_digest = source_manifest()["digest"]
    if coverage["engine_source_digest"] != source_digest:
        raise ValueError("Review coverage uses a different engine")
    bound = {}
    manifests = {}
    conditions = {}
    cases = {}
    sources = []
    for suite, path in (("normal", args.normal), ("hard", args.hard)):
        raw_setup = path.read_bytes()
        setup, tasks = _load_analysis_setup(raw_setup, args.cache)
        if setup.protocol.mixed_offline_suite != suite or len(tasks) != 143:
            raise ValueError("Expected the frozen full offline suite")
        index = {task_key(t): t for t in tasks}
        judge = setup.judge(runtime)
        for number in NUMBERS:
            key = f"{suite}/qiskitHumanEval/{number}"
            task = index[key]
            _, manifest = judge.configuration(task)
            row = coverage["tasks"][key]
            if (
                row["source_task_digest"] != task.source.digest
                or row["protected_public_digest"] != task.public.digest
                or row["judge_digest"] != identity(manifest)
                or manifest["public_contract_digest"] != task.public.digest
            ):
                raise ValueError(f"Frozen ancestry, contract or judge differs for {key}")
            bound[key] = judge, task
            manifests[key] = manifest
            sources.append(task.source)
            conditions[key] = {
                "setup_sha256": sha256(raw_setup).hexdigest(),
                "image": setup.image,
                "judge_digest": identity(manifest),
                "public_contract_digest": task.public.digest,
            }
            for probe in probes(task.source):
                probe_key = f"{key}/{probe.name}"
                if probe_key in cases:
                    raise ValueError(f"Duplicate witness {probe_key}")
                case_digest = identity(
                    {
                        "task_digest": task.source.digest,
                        "expectation": probe.expectation,
                        "rationale": probe.rationale,
                        "completion": probe.completion,
                    }
                )
                cases[probe_key] = {"case_digest": case_digest, "expectation": probe.expectation}
    plan = {
        "schema": "frozen-test-difference-controls-v1",
        "source_digest": source_digest,
        "coverage_sha256": sha256(raw_coverage).hexdigest(),
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "matrix_controls_sha256": sha256(
            Path(__file__).with_name("matrix_semantics_controls.py").read_bytes()
        ).hexdigest(),
        "conditions": conditions,
        "cases": cases,
    }
    return plan, FrozenJudge(bound), sources, manifests


def verify(args, plan, plan_digest):
    log = inspect_oracle_review(args.out / "controls.jsonl", args.cache)
    controls = {item["case_key"]: item for item in log["controls"]}
    if set(controls) != set(plan["cases"]) or log["source_digest"] != plan["source_digest"]:
        raise ValueError("Control log differs from the frozen roster or engine")
    outcomes = {}
    for case_key, item in controls.items():
        condition = plan["conditions"][item["task_key"]]
        case = plan["cases"][case_key]
        if (
            item["case_digest"] != case["case_digest"]
            or item["expected"] != case["expectation"]
            or not item["judge_manifest_verified"]
            or not item["judge_predeclared"]
            or item["judge_digest"] != condition["judge_digest"]
            or item["public_contract_digest"] != condition["public_contract_digest"]
        ):
            raise ValueError(f"Control differs from frozen evidence for {case_key}")
        outcomes.setdefault(item["task_key"], Counter())[item["actual"]] += 1
    return {
        "schema": plan["schema"],
        "plan_sha256": plan_digest,
        "controls": log["control_count"],
        "control_log_sha256": log["file_sha256"],
        "matches": log["controls_matching_expectation"],
        "outcomes": outcomes,
        "unexpected_outcomes": log["unexpected_outcomes"],
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run", "verify"))
    for arg in ("cache", "normal", "hard", "coverage", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    with ExitStack() as resources:
        docker = bind_campaign_runtime("docker", resources) if args.mode == "run" else "docker"
        plan, judge, sources, manifests = prepare(args, docker)
        raw = canonical(plan)
        digest = sha256(raw).hexdigest()
        plan_path = args.out / "plan.json"
        if args.mode == "plan":
            with plan_path.open("xb") as stream:
                stream.write(raw)
            print(digest)
            return
        if args.plan_sha256 != digest or plan_path.read_bytes() != raw:
            raise ValueError("Control plan does not match its external hash")
        if args.mode == "run":
            run_review(
                sources,
                judge,
                args.out / "controls.jsonl",
                probes_for=probes,
                declared_judges=manifests,
            )
        result = canonical(verify(args, plan, digest))
        out = args.out / "verified.json"
        if args.mode == "run":
            with out.open("xb") as stream:
                stream.write(result)
        elif out.read_bytes() != result:
            raise ValueError("Verified control summary differs from replay")
        print(result.decode())


if __name__ == "__main__":
    main()
