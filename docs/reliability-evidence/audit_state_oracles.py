"""Check the four larger Protected value rosters against independent host fixtures."""

import argparse
import json
import math
from collections import Counter
from functools import partial
from hashlib import sha256
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit
from qiskit import __version__ as qiskit_version
from qiskit.quantum_info import Pauli, Statevector, schmidt_decomposition
from scipy.linalg import expm

from graybench.evolution_value import TASK116_ORACLE, check_evolution_matrix
from graybench.identity import canonical, identity
from graybench.protected_semantic_judge import (
    TASK20_ORACLE,
    TASK20_ORACLE_V2,
    TASK62_ORACLE,
    TASK62_ORACLE_V2,
    TASK139_ORACLE,
    TASK139_ORACLE_V2,
    TASK139_RESULT_LIMIT_V2,
    _task20_ghz_value,
    _task62_bb84_value,
    _task139_schmidt_value,
)
from graybench.provenance import source_manifest

FAMILIES = (20, 62, 116, 139)


def pairs(vector):
    return [[float(v.real), float(v.imag)] for v in vector]


def ghz(layout):
    circuit = QuantumCircuit(7)
    circuit.h(layout[0])
    for wire in layout[1:]:
        circuit.cx(layout[0], wire)
    return Statevector(circuit).data


def ghz_controls(layout):
    ideal = ghz(layout)
    changed = [*layout[:2], next(wire for wire in range(7) if wire not in layout)]
    return {
        "qiskit-ghz": (pairs(ideal), True),
        "global-phase": (pairs(1j * ideal), True),
        "wrong-layout": (pairs(ghz(changed)), False),
        "wrong-length": (pairs(ideal[:-1]), False),
        "wrong-norm": (pairs(ideal * 0.5), False),
    }


def bb84(state, basis):
    circuit = QuantumCircuit(len(state))
    for index, (bit, axis) in enumerate(zip(state, basis, strict=True)):
        if bit:
            circuit.x(index)
        if axis:
            circuit.h(index)
    return Statevector(circuit).data


def bb84_controls(state, basis):
    ideal = bb84(state, basis)
    zero = [0] * len(state)
    target = state == [1, 0, 0, 0] and basis == [0, 0, 0, 0]
    pairs_by_wire = list(zip(state, basis, strict=True))
    return {
        "qiskit-bb84": (pairs(ideal), True),
        "global-phase": (pairs(1j * ideal), True),
        "ignore-basis": (pairs(bb84(state, zero)), not any(basis)),
        "ignore-state": (pairs(bb84(zero, basis)), not any(state)),
        "reverse-wire-order": (
            pairs(bb84(state[::-1], basis[::-1])),
            pairs_by_wire == pairs_by_wire[::-1],
        ),
        "flip-x-eigenvalue": (
            pairs(bb84([bit ^ axis for bit, axis in pairs_by_wire], basis)),
            not any(basis),
        ),
        "single-missing-input": (
            pairs(bb84(zero, basis) if target else ideal),
            not target,
        ),
    }


def evolution_controls(label, angle):
    pauli = Pauli(label).to_matrix()
    ideal = expm(-1j * angle * pauli)
    size = ideal.shape[0]

    def value(matrix):
        return [pairs(row) for row in matrix]

    return {
        "scipy-matrix-exponential": (value(ideal), True),
        "reverse-time": (value(expm(1j * angle * pauli)), angle == 0),
        "reverse-tensor": (
            value(expm(-1j * angle * Pauli(label[::-1]).to_matrix())),
            angle == 0 or label == label[::-1],
        ),
        "extra-global-phase": (value(1j * ideal), False),
        "omit-all-identity-phase": (
            value(np.eye(size)) if set(label) == {"I"} else value(ideal),
            angle == 0 or set(label) != {"I"},
        ),
        "nonsquare": (value(ideal[:, :-1]), False),
        "non-finite-entry": (
            [
                [[math.nan, 0] if j == 0 else [0, 0] for j in range(size)]
                for _ in range(size)
            ],
            False,
        ),
    }


def schmidt_controls(raw_state, partition):
    psi = Statevector([complex(*z) for z in raw_state])
    coefficients = schmidt_decomposition(psi, partition)
    terms = [(float(w), a.data, b.data) for w, a, b in coefficients]

    def value(records):
        return [{"weight": w, "a": pairs(a), "b": pairs(b)} for w, a, b in records]

    w, a, b = terms[0]
    a_basis = np.eye(len(a), dtype=complex)
    half = 1 / math.sqrt(2)
    outcomes = {
        "qiskit-schmidt": (value(terms), True),
        "phase-and-term-order": (
            value([(wt, 1j * va, vb) for wt, va, vb in reversed(terms)]),
            True,
        ),
        "empty-result": ([], False),
        "nonunit-subsystem-vector": (value([(w, a * 0.5, b), *terms[1:]]), False),
        "wrong-weight-normalization": (value([(w * 0.5, a, b), *terms[1:]]), False),
        "nonorthogonal-a": (value([(half, a, b), (half, a, b)]), False),
        "nonorthogonal-b": (
            value([(half, a_basis[0], b), (half, a_basis[1], b)]),
            False,
        ),
    }
    if len(partition) > 1:
        local = QuantumCircuit(len(partition))
        local.swap(0, len(partition) - 1)
        full = QuantumCircuit(4)
        first, last = min(partition), max(partition)
        full.swap(first, last)
        expected = psi.equiv(psi.evolve(full), atol=1e-8, rtol=0)
        outcomes["swap-b-wire-order"] = (
            value(
                [(wt, va, Statevector(vb).evolve(local).data) for wt, va, vb in terms]
            ),
            bool(expected),
        )
    if len(terms) > 1 and abs(w - terms[1][0]) <= 1e-12:
        u, a2, b2 = terms[1]
        rotated = [
            (w, (a + a2) * half, (b + b2) * half),
            (u, (a - a2) * half, (b - b2) * half),
            *terms[2:],
        ]
        outcomes["degenerate-basis-rotation"] = (value(rotated), True)
    return outcomes


GENERATORS = dict(
    zip(
        FAMILIES,
        (ghz_controls, bb84_controls, evolution_controls, schmidt_controls),
        strict=True,
    )
)
ORACLES = {
    20: {TASK20_ORACLE: _task20_ghz_value, TASK20_ORACLE_V2: _task20_ghz_value},
    62: {TASK62_ORACLE: _task62_bb84_value, TASK62_ORACLE_V2: _task62_bb84_value},
    116: {TASK116_ORACLE: check_evolution_matrix},
    139: {
        TASK139_ORACLE: _task139_schmidt_value,
        TASK139_ORACLE_V2: partial(_task139_schmidt_value, result_limit=TASK139_RESULT_LIMIT_V2),
    },
}


def prepare(roster_path, coverage_path):
    raw_roster, raw_coverage = roster_path.read_bytes(), coverage_path.read_bytes()
    roster, coverage = json.loads(raw_roster), json.loads(raw_coverage)
    source = source_manifest()["digest"]
    if (
        roster["source_digest"] != source
        or coverage["engine_source_digest"] != source
        or roster["coverage_sha256"] != sha256(raw_coverage).hexdigest()
        or qiskit_version != "2.4.2"
    ):
        raise ValueError("The case roster, current engine and pinned Qiskit must match")
    scopes = {}
    for row in roster["tasks"]:
        key = row["source_key"]
        number = int(key.rsplit("/", 1)[1])
        if number not in FAMILIES:
            continue
        declared = row["judge_manifest"]
        published = coverage["tasks"][key]
        if declared.get("oracle") not in ORACLES[number]:
            raise ValueError(f"Unexpected frozen oracle for {key}")
        if declared["source_task_digest"] != published["source_task_digest"] or (
            identity(declared) != row["protected_judge_digest"]
            or published["judge_digest"] != row["protected_judge_digest"]
        ):
            raise ValueError(f"Changed judge or task binding for {key}")
        cases = []
        for r in row["cases"]:
            data = {"case_id": r["case_id"], "call": r["call"]}
            if identity(data) != r["digest"]:
                raise ValueError(f"Changed private case for {key}")
            cases.append(data)
        if identity(cases) != declared["private_case_digest"]:
            raise ValueError(f"Changed ordered private cases for {key}")
        scopes[key] = row
    if len(scopes) != 8 or sum(len(r["cases"]) for r in scopes.values()) != 3788:
        raise ValueError("The full four-family Normal and Hard roster is required")
    plan = {
        "method": "analytic-protected-state-and-operator-audit-v1",
        "engine_source": source,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "scope": "trusted host-oracle checks with authored values",
        "qiskit": qiskit_version,
        "roster_sha256": sha256(raw_roster).hexdigest(),
        "coverage_sha256": sha256(raw_coverage).hexdigest(),
        "tasks": {
            k: {
                "judge": r["protected_judge_digest"],
                "oracle": r["judge_manifest"]["oracle"],
                "cases": len(r["cases"]),
            }
            for k, r in scopes.items()
        },
    }
    return plan, scopes


def run(scopes):
    report = {}
    for key, task in scopes.items():
        number = int(key.rsplit("/", 1)[1])
        oracle = ORACLES[number][task["judge_manifest"]["oracle"]]
        outcomes, failures = {}, Counter()
        maxima = {}
        for case in task["cases"]:
            args = case["call"]["args"]
            if case["call"]["kwargs"]:
                raise ValueError("Unexpected keyword arguments in trusted case")
            for name, (value, expected) in GENERATORS[number](*args).items():
                result = oracle(*args, value)
                if result["passed"] is not expected:
                    raise ValueError(
                        f"{key} {case['case_id']} {name} differs from the reference: {result}"
                    )
                signs = outcomes.setdefault(name, {"accepted": [], "rejected": []})
                signs["accepted" if expected else "rejected"].append(case["digest"])
                if result.get("reason"):
                    failures[f"{name}/{result['reason']}"] += 1
                if expected:
                    err = result.get("max_aligned_error", result.get("max_entry_error"))
                    if err is not None:
                        maxima[name] = max(maxima.get(name, 0), err)
        report[key] = {
            "judge_digest": task["protected_judge_digest"],
            "case_count": len(task["cases"]),
            "outcomes": outcomes,
            "failure_reasons": failures,
            "passing_error_max": maxima,
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "run"))
    for part in ("roster", "coverage", "plan"):
        parser.add_argument(part, type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    plan, scopes = prepare(args.roster, args.coverage)
    raw = canonical(plan)
    digest = sha256(raw).hexdigest()
    if args.command == "plan":
        with args.plan.open("xb") as out:
            out.write(raw)
        print(digest)
        return
    if (
        args.output is None
        or args.plan_sha256 != digest
        or args.plan.read_bytes() != raw
    ):
        parser.error(
            "Supply the exact frozen plan and its SHA-256, and a new output path"
        )
    rows = run(scopes)
    report = {
        "method": plan["method"],
        "scope": plan["scope"],
        "plan_sha256": digest,
        "tasks": rows,
        "provider_requests": 0,
        "independent_review": False,
        "publication_eligible": False,
    }
    with args.output.open("xb") as out:
        out.write(canonical(report))
    print(
        json.dumps(
            {
                "tasks": len(rows),
                "oracle_checks": sum(
                    len(ids)
                    for r in rows.values()
                    for variants in r["outcomes"].values()
                    for ids in variants.values()
                ),
                "sha256": sha256(args.output.read_bytes()).hexdigest(),
            }
        )
    )


if __name__ == "__main__":
    main()
