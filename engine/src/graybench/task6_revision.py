"""An explicit computational basis preparation condition for QHE task 6."""

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge

TRACK = "qhe6-basis-preparation-graph-v1"
NORMAL_HEADER = "from qiskit import QuantumCircuit\n\n\ndef create_state_prep(num_qubits):\n"
ORIGINAL_REQUIREMENT = "Return a QuantumCircuit that prepares the state |1> on an n-qubit register."
ORIGINAL_CHECK = (
    "def check(candidate):\n"
    "    from qiskit.quantum_info import Statevector\n\n"
    "    candidate_circuit = candidate(num_qubits=5)\n"
    '    assert isinstance(candidate_circuit, QuantumCircuit), f"Expected QuantumCircuit instance, '
    'got {type(candidate_circuit).__name__}"\n'
    '    assert candidate_circuit.num_qubits == 5, f"Expected 5 qubits, '
    'got {candidate_circuit.num_qubits}"\n'
    "    candidate_sv = Statevector.from_instruction(candidate_circuit)\n"
    '    refrence_sv = Statevector.from_label("1".zfill(candidate_sv.num_qubits))\n'
    '    assert candidate_sv.equiv(refrence_sv), "Quantum states or operators are not equivalent"\n'
)
SOURCE_RECORDS = {
    "normal": {
        "digest": "a45eb9a20bc835c52bd0b1b2ad0c9076ce9ed7dc6d3955a834bc2a182fa9442b",
        "prompt": NORMAL_HEADER + '    """ ' + ORIGINAL_REQUIREMENT + '\n    """',
        "test": ORIGINAL_CHECK,
    },
    "hard": {
        "digest": "a89602e466b65bb6da942f8e4d5acc3b3a50950d3d1636f6315c26022bb9c45d",
        "prompt": ORIGINAL_REQUIREMENT
        + "\nYou must implement this using a function named `create_state_prep` with the following "
        "arguments: num_qubits.",
        "test": "from qiskit import QuantumCircuit\n"
        + ORIGINAL_CHECK
        + "\ncheck(create_state_prep)",
    },
}

CALL_WIDTHS = (1, 5, 2, 6, 4, 3, 1, 5)
OUTPUT_BYTES = 16 * 1024 * 1024
QISKIT_VERSION = "2.4.2"
REQUIREMENT = (
    "For an integer num_qubits from 1 through 6, return a Qiskit QuantumCircuit on "
    "exactly num_qubits qubits and no classical bits or unbound parameters. From the all-zero "
    "input, prepare the computational basis state with basis index 1 in Qiskit's little-endian "
    "ordering. Its qubit 0 is in |1> and all other qubits are in |0>. Use instructions supported "
    f"with Qiskit {QISKIT_VERSION} density-matrix evolution. The allowed primitives are numeric "
    "unitary gates, barriers, resets, Initialize and numeric trace-preserving Kraus instructions. "
    "Generic Gate, ControlledGate and Instruction circuit definitions are expanded. A gate "
    "definition may expand only to unitary gates and barriers. Initialize and generic definitions "
    "may expand through at most 16 definition levels. Each returned circuit has a combined "
    "limit of 1024 visited instruction entries and Kraus matrices. Global phase is "
    "unrestricted and must be finite. The final "
    "density matrix must match the target entry by entry at absolute tolerance 1e-10 and zero "
    "relative tolerance. The same tolerance applies to gate unitarity and Kraus trace "
    "preservation. The circuit may be tested repeatedly with different widths in one "
    "session. Circuit and register names do not affect scoring within the registered name "
    "bounds (UTF-8 encodable, up to 256 characters). The condition uses the "
    "registered data-only Qiskit graph representation with 16 MiB message/state limits "
    "and 16 MiB cumulative protocol output per process including startup messages. The graph has "
    "100000 node/edge limits, 512 KiB array/matrix limits and depth 128."
)

CHECK = f"""def prepared_density(circuit):
    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, ControlledGate, Gate, Instruction, Reset
    from qiskit.circuit.library import Initialize
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import DensityMatrix, Operator

    dimensions = (2,) * circuit.num_qubits
    density = DensityMatrix.from_int(0, dimensions)
    visited = 0
    tolerance = 1e-10

    def numeric_matrix(matrix, size):
        try:
            array = np.asarray(matrix)
        except (TypeError, ValueError, OverflowError) as error:
            raise AssertionError('Invalid numeric operation data') from error
        assert array.dtype.kind in 'iufc', 'Non-numeric operation matrix'
        array = array.astype(complex, copy=False)
        assert array.shape == (size, size) and np.isfinite(array).all(), 'Invalid operation data'
        assert (np.abs(array) <= 1 + tolerance).all(), 'Nonunitary gate or invalid channel'
        return array

    def expand(body, mapping, depth, gates_only=False):
        nonlocal visited, density
        assert depth <= 16, 'Preparation definition depth exceeds declared bound'
        assert isinstance(body, QuantumCircuit), 'Invalid preparation definition'
        assert body.num_qubits == len(mapping), 'Invalid definition width'
        assert not body.num_clbits, 'Classical bits are outside the preparation contract'
        assert not body.parameters, 'Unbound parameters'
        assert np.isfinite(float(body.global_phase)), 'Nonfinite global phase'
        for item in body.data:
            visited += 1
            assert visited <= 1024, 'Preparation exceeds declared instruction bound'
            op = item.operation
            assert isinstance(op, Instruction), 'Expected a Qiskit instruction'
            assert not item.clbits and not op.num_clbits, 'Classical preparation operation'
            assert getattr(op, 'condition', None) is None, 'Classical control'
            wires = [mapping[body.find_bit(bit).index] for bit in item.qubits]
            assert len(wires) == op.num_qubits and len(set(wires)) == len(wires), (
                'Invalid qubit operands'
            )
            if isinstance(op, Barrier):
                continue
            if isinstance(op, Reset):
                assert not gates_only, 'Nonunitary operation in a gate definition'
                assert len(wires) == 1, 'Reset needs one qubit'
                density = density.reset(wires)
            elif op.base_class in (Gate, ControlledGate, Instruction, Initialize):
                definition = op.definition
                if definition is not None:
                    expand(definition, wires, depth + 1, gates_only or isinstance(op, Gate))
                else:
                    assert op.base_class is Instruction and op.name == 'kraus', (
                        'Unsupported preparation instruction without a circuit definition'
                    )
                    assert not gates_only, 'Nonunitary operation in a gate definition'
                    size = 2**len(wires)
                    visited += len(op.params)
                    assert visited <= 1024, 'Preparation exceeds declared instruction bound'
                    matrices = [numeric_matrix(value, size) for value in op.params]
                    assert matrices, 'Empty Kraus instruction'
                    total = sum(matrix.conj().T @ matrix for matrix in matrices)
                    assert np.allclose(total, np.eye(size), atol=tolerance, rtol=0), (
                        'Kraus instruction is not trace preserving'
                    )
                    # Apply each K rho K^dagger without constructing a full superoperator.
                    state = sum(
                        density.evolve(Operator(matrix), qargs=wires).data
                        for matrix in matrices
                    )
                    density = DensityMatrix(state, dims=dimensions)
            else:
                assert isinstance(op, Gate), 'Unsupported preparation instruction'
                size = 2**len(wires)
                try:
                    matrix = numeric_matrix(Operator(op).data, size)
                except (QiskitError, TypeError, ValueError, FloatingPointError) as error:
                    raise AssertionError('Invalid numeric gate') from error
                assert np.allclose(
                    matrix.conj().T @ matrix, np.eye(size), atol=tolerance, rtol=0
                ), 'Nonunitary gate'
                if wires:
                    density = density.evolve(Operator(matrix), qargs=wires)

    expand(circuit, tuple(range(circuit.num_qubits)), 0)
    return density.data


def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.exceptions import QiskitError

    if version('qiskit') != {QISKIT_VERSION!r}:
        raise RuntimeError('Expected Qiskit {QISKIT_VERSION} for Task 6 density evolution')

    for width in {CALL_WIDTHS!r}:
        circuit = candidate(num_qubits=width)
        assert isinstance(circuit, QuantumCircuit), 'Expected a QuantumCircuit'
        assert circuit.num_qubits == width, f'Incorrect circuit width at {{width}}'
        try:
            actual = prepared_density(circuit)
        except QiskitError as error:
            raise AssertionError('Invalid instruction for deterministic preparation') from error
        target = np.zeros((2**width, 2**width), dtype=complex)
        target[1, 1] = 1
        assert actual.shape == target.shape, 'Incorrect density shape'
        assert np.isfinite(actual).all(), 'Nonfinite density entries'
        assert np.allclose(actual, target, atol=1e-10, rtol=0), (
            f'Incorrect prepared basis state at width {{width}}'
        )
"""


def revised_task(task):
    suite = task.public.suite
    if suite not in SOURCE_RECORDS:
        raise ValueError("Expected the exact pinned Task 6 source")
    pinned = SOURCE_RECORDS[suite]
    source = task.model_copy(
        update={
            "public": task.public.model_copy(update={"prompt": pinned["prompt"]}),
            "upstream_test": pinned["test"],
        }
    )
    if source.digest != pinned["digest"]:
        raise ValueError("Expected the exact pinned Task 6 source")
    prompt = (
        NORMAL_HEADER + '    """' + REQUIREMENT + '"""\n'
        if suite == "normal"
        else REQUIREMENT + " Implement create_state_prep(num_qubits) in Python."
    )
    revision = source.model_copy(
        update={
            "public": source.public.model_copy(update={"prompt": prompt}),
            "upstream_test": CHECK,
        }
    )
    if task.digest not in (source.digest, revision.digest):
        raise ValueError("Expected the exact pinned Task 6 source or its exact revision")
    return revision


class BasisPreparationJudge:
    def __init__(self, **kwargs):
        if kwargs.pop("protocol", 4) != 4:
            raise ValueError("Task 6 requires graph protocol 4")
        if kwargs.pop("graph_transport", "delta-v1") != "delta-v1":
            raise ValueError("Task 6 requires delta graph transport")
        if kwargs.pop("graph_batch", "none") != "none":
            raise ValueError("Task 6 requires individual calls")
        if kwargs.pop("trusted_observation_policy", None) is not None:
            raise ValueError("Task 6 uses the density judgment without additional observations")
        if kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES or kwargs.pop(
            "graph_state_limit", None
        ) not in (None, OUTPUT_BYTES):
            raise ValueError("Task 6 requires its frozen graph byte bounds")
        limits = GraphLimits(message_bytes=OUTPUT_BYTES, depth=128)
        if kwargs.pop("graph_limits", limits) != limits:
            raise ValueError("Task 6 requires its frozen graph resource limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            output_limit=OUTPUT_BYTES,
            graph_limits=limits,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task)

    def configuration(self, task):
        if task.digest != revised_task(task).digest:
            raise ValueError("Revise Task 6 before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": TRACK,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[task.public.suite]["digest"],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": REQUIREMENT,
            "oracle": "Independent basis index 1 projector; deterministic Qiskit density evolution",
            "qiskit_version": QISKIT_VERSION,
            "call_widths": list(CALL_WIDTHS),
            "inner": inner,
            "release_eligible": False,
            "limitations": [
                "Requires registered circuit representations and pinned SDK density evolution",
                "Finite call histories exercise all declared widths",
                "Isolated controls, resource calibration and independent admission are pending",
            ],
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
