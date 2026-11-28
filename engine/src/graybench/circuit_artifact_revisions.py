"""Protected circuit drawing and bounded OpenQASM 2 conversion conditions."""

from textwrap import indent

from graybench.graph_limits import DENSE_GRAPH_PROFILE, GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge

ARTIFACT_RECIPES = {"qhe3-ghz-raster-graph-v1": 3, "qhe81-qasm2-bell-conversion-graph-v1": 81}
SOURCE_RECORDS = {
    (3, "normal"): (
        "450c1924eef3abab63a7b8b75b5e11ecfaeb51e78567f95272f9e15cd8064be4",
        "1d8e4b4decf2ea64a75c17a104a106faea3dd03ec2a8572fe4441501f7814f9c",
    ),
    (81, "normal"): (
        "3c33e642683a5c7f2bea1b77e4ce9c7d4426ecb5b55303d487b44b202eec55e7",
        "2ddbd2982546d322fbcc73007cd914ca4e60a9cfae2fbfddfa5960c5fb933620",
    ),
    (3, "hard"): (
        "563477ccc9bb288a000652c6f909350f07d7614e1351e9e67f089b4e5024928b",
        "2997344de9318408cdb5ecbe037a30ff5df392f5e0e25ea1f99b788d25d99015",
    ),
    (81, "hard"): (
        "a2f72e3709fdaad676c40f0308e539fc34690ed81427fb0f837a36e7c7457d2c",
        "8882aea8891c1b670e1d0015aa97243eafb4253ebc92371c7831a2970ad6c03e",
    ),
}
LIMIT = 16 * 1024 * 1024
LIMITS = GraphLimits(
    resource_profile=DENSE_GRAPH_PROFILE, message_bytes=LIMIT, array_bytes=4 * 1024**2, depth=64
)
SIGNATURES = {
    3: "def create_ghz(drawing=False):\n",
    81: "def convert_qasm_string_to_quantum_circuit(source: str | None = None):\n",
}
CONTRACTS = {
    3: (
        "Implement create_ghz(drawing=False). Construct a three-qubit, three-classical-bit "
        "circuit preparing (|000> + |111>)/sqrt(2) up to global phase from |000>. Measure "
        "each qubit exactly once into the classical bit of the same global index. "
        "Measurements are terminal on their own wires. Use bound finite unitary gates "
        "and barriers and up to 32 top-level instructions. Other instructions such as "
        "reset and classical control are excluded. Absent or false drawing returns the "
        "QuantumCircuit. True drawing returns a two-element tuple (circuit, raster), where "
        "raster is the actual height-by-width-by-4 uint8 NumPy array for that circuit's "
        "Matplotlib diagram. Use Matplotlib 3.10.1 and its rcParamsDefault in an rc_context. "
        "Call circuit.draw(output='mpl', style='iqp', fold=8, reverse_bits=False, "
        "with_layout=False, cregbundle=False), set the Figure dpi to 48, draw a "
        "FigureCanvasAgg for it, and return a copy of the RGBA buffer. Circuit register "
        "names, operation names and display labels may contain up to 32 ASCII letters, "
        "digits, underscores, spaces, periods, plus signs or hyphens. The raster must "
        "match a fresh render pixel for pixel and fit 4 MiB. Register and operation "
        "names must contain at least one non-space character."
    ),
    81: (
        "Implement convert_qasm_string_to_quantum_circuit(source=None). Without source, "
        "return a plain OpenQASM 2.0 source string for a two-qubit circuit preparing "
        "(|00> + |11>)/sqrt(2) from |00> up to global phase. With source, import that "
        "program and return a corresponding Qiskit QuantumCircuit, preserving quantum "
        "and classical register names and bit order, ordered gate names, numeric parameters, "
        "operands and gate action, including barriers. Source is ASCII, at most 4096 characters "
        "and 32 semicolon-terminated statements. It can contain line comments and "
        "one optional include of qelib1.inc. Use two total qubits and optionally up to "
        "two unused classical bits. Supplied programs can prepare any state in this subset. "
        "Register names have at most 24 letters, digits "
        "or underscores. Gates are the OpenQASM 2 built-ins U and CX or the standard "
        "operations declared by strict Qiskit's built-in qelib1.inc, with up to "
        "64 characters per gate. Barriers are allowed. Custom definitions, measurement, "
        "reset, classical control, and other includes are excluded. The grader imports "
        "the program in memory with Qiskit's strict OpenQASM 2 parser."
    ),
}
GRAPH_CONTRACT = (
    " Use graph-supported Qiskit 2.4.2 objects. The graph allows message, state and "
    "cumulative process output up to 16 MiB, depth 64, 100,000 nodes and edges, 4 MiB "
    "for arrays and 512 KiB for matrices. Explicit plain Gate and Instruction definitions "
    "are expanded to depth eight with at most 256 total instructions. Numeric comparisons "
    "use absolute tolerance 1e-10 and zero relative tolerance."
)
REFERENCES = {
    3: """qc = QuantumCircuit(3, 3)
qc.h(0)
qc.cx(0, 1)
qc.cx(0, 2)
qc.measure(range(3), range(3))
if not drawing:
    return qc
import matplotlib
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.pyplot import close
with matplotlib.rc_context(rc=matplotlib.rcParamsDefault):
    figure = qc.draw(output='mpl', style='iqp', fold=8, reverse_bits=False,
                     with_layout=False, cregbundle=False)
    figure.set_dpi(48)
    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    raster = np.asarray(canvas.buffer_rgba()).copy()
    close(figure)
return qc, raster
""",
    81: """from qiskit import qasm2
if source is None:
    return 'OPENQASM 2.0; include "qelib1.inc"; qreg q[2]; h q[0]; cx q[0], q[1];'
return qasm2.loads(source, include_path=(), strict=True)
""",
}
CIRCUIT_CHECK = """from importlib.metadata import version
import re

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit import Barrier, ControlledGate, Gate, Instruction, Measure
from qiskit.circuit.library import GlobalPhaseGate
from qiskit.exceptions import QiskitError
from qiskit.quantum_info import Operator

from graybench.graph_control_flow import native_instruction


def intrinsic_circuit(circuit):
    assert isinstance(circuit, QuantumCircuit), 'Expected a QuantumCircuit'
    _ = circuit.data
    data = circuit._data
    restored = data.copy_empty_like()
    restored.global_phase = data.global_phase
    for item in data:
        restored.append(native_instruction(item, restored))
    return QuantumCircuit._from_circuit_data(restored)


def gate_matrix(item, operation):
    if item.is_standard_gate():
        # Packed standard gates have a native matrix independent of their Python wrapper.
        return item.matrix
    return Operator(operation).data


def check_state(circuit, width, classical_widths, measurements):
    assert circuit.num_qubits == width, 'Incorrect qubit count'
    assert circuit.num_clbits in classical_widths, 'Incorrect classical measurement width'
    remaining = 256

    def expand(source, wires, clbits, depth=0):
        nonlocal remaining
        assert depth <= 8, 'Too many composite definitions'
        _ = source.data
        data = source._data
        intrinsic = data.copy_empty_like()
        assert (intrinsic.num_qubits, intrinsic.num_clbits) == (len(wires), len(clbits)), (
            'Invalid composite dimensions'
        )
        assert not QuantumCircuit._from_circuit_data(data).num_parameters, 'Unbound parameters'
        assert np.isfinite(float(data.global_phase)), 'Invalid global phase'
        remaining -= len(data)
        assert remaining >= 0, 'Too many expanded circuit instructions'
        qmap = dict(zip(intrinsic.qubits, wires, strict=True))
        cmap = dict(zip(intrinsic.clbits, clbits, strict=True))
        for item in data:
            operation = native_instruction(item, intrinsic).operation
            positions = tuple(qmap[bit] for bit in item.qubits)
            targets = tuple(cmap[bit] for bit in item.clbits)
            if operation.base_class is Barrier:
                continue
            if operation.base_class is GlobalPhaseGate:
                assert np.isfinite(float(operation.params[0])), 'Invalid global phase'
                continue
            if type(operation) in (Gate, Instruction):
                assert operation.definition is not None, 'Missing explicit instruction definition'
                yield from expand(operation.definition, positions, targets, depth + 1)
            else:
                yield item, operation, positions, targets

    actual = Operator(np.eye(1 << width))
    observed = {}
    for item, operation, wires, targets in expand(
        circuit, range(width), range(circuit.num_clbits),
    ):
        if operation.base_class is Measure:
            wire, = wires
            target, = targets
            assert wire not in observed and target not in observed.values(), 'Repeated measurement'
            observed[wire] = target
            continue
        assert isinstance(operation, Gate) and not targets, 'Expected finite unitary gate'
        assert not any(wire in observed for wire in wires), 'Expected terminal measurement'
        try:
            matrix = gate_matrix(item, operation)
        except (QiskitError, TypeError, ValueError) as error:
            raise AssertionError('Invalid numeric gate') from error
        dim = 1 << len(wires)
        assert (
            matrix is not None and matrix.shape == (dim, dim) and np.isfinite(matrix).all()
            and np.allclose(matrix.conj().T @ matrix, np.eye(dim), atol=1e-10, rtol=0)
        ), 'Expected finite numeric unitary'
        actual = actual.compose(Operator(matrix), qargs=wires)
    assert observed == measurements, 'Incorrect measurement mapping'
    target = np.zeros(1 << width)
    target[[0, -1]] = 1 / np.sqrt(2)
    state = actual.data[:, 0]
    overlap = np.vdot(target, state)
    assert abs(overlap) > 0 and np.allclose(
        state, target * overlap / abs(overlap), atol=1e-10, rtol=0,
    ), 'Incorrect prepared quantum state'
"""
GHZ_CHECK = """def checked_ghz(circuit):
    # Bound native rows before constructing the trusted drawing circuit.
    assert isinstance(circuit, QuantumCircuit), 'Expected a QuantumCircuit'
    _ = circuit.data
    assert len(circuit._data) <= 32, 'Expected at most 32 top-level instructions'
    clean = intrinsic_circuit(circuit)
    check_state(clean, 3, (3,), {0: 0, 1: 1, 2: 2})
    names = [register.name for register in [*clean.qregs, *clean.cregs]]
    labels = []
    for item in clean.data:
        operation = item.operation
        displayed = [operation]
        if isinstance(operation, ControlledGate) and operation.base_gate is not None:
            displayed.append(operation.base_gate)
        for gate in displayed:
            names.append(gate.name)
            if gate.label is not None:
                labels.append(gate.label)
    allowed = r'[a-zA-Z0-9_.+ -]{0,32}'
    assert all(name.strip() and re.fullmatch(allowed, name) for name in names) and all(
        re.fullmatch(allowed, label) for label in labels
    ), (
        'Expected bounded ASCII display labels'
    )
    return clean


def rgba(circuit):
    from matplotlib import rc_context, rcParamsDefault
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.pyplot import close

    with rc_context(rc=rcParamsDefault):
        figure = None
        try:
            figure = circuit.draw(
                output='mpl', style='iqp', fold=8, reverse_bits=False,
                with_layout=False, cregbundle=False,
            )
            figure.set_dpi(48)
            canvas = FigureCanvasAgg(figure)
            width, height = canvas.get_width_height()
            assert 0 < width * height * 4 <= 4 * 1024**2, 'Circuit exceeds its raster budget'
            canvas.draw()
            return np.asarray(canvas.buffer_rgba()).copy()
        except (QiskitError, ValueError) as error:
            raise AssertionError('Invalid circuit for the pinned raster renderer') from error
        finally:
            if figure is not None:
                close(figure)


def check(candidate):
    if version('qiskit') != '2.4.2' or version('matplotlib') != '3.10.1':
        raise RuntimeError('Expected pinned Qiskit and Matplotlib versions')
    checked_ghz(candidate())
    checked_ghz(candidate(drawing=False))
    answer = candidate(drawing=True)
    assert type(answer) is tuple and len(answer) == 2, 'Expected a (circuit, raster) tuple'
    circuit, raster = answer
    assert type(raster) is np.ndarray and raster.dtype == np.uint8, 'Expected an RGBA uint8 raster'
    expected = rgba(checked_ghz(circuit))
    assert raster.shape == expected.shape and np.array_equal(raster, expected), (
        'Returned raster differs from the supplied circuit drawing'
    )
"""
QASM_CHECK = """from qiskit import qasm2


QASM_HEADER = 'OPENQASM 2.0; include "qelib1.inc"; '
STANDARD = set(('U CX u3 u2 u1 cx id x y z h s sdg t tdg rx ry rz cz cy ch '
                'ccx crz cu1 cu3').split())
NAME = r'[a-zA-Z][a-zA-Z0-9_]{0,23}'
OPERAND = NAME + r'(?:\\s*\\[\\s*[01]\\s*\\])?'
DECLARATION = rf'(qreg|creg)\\s+({NAME})\\s*\\[\\s*([012])\\s*\\]'
OPERATION = (
    rf'([a-zA-Z][a-zA-Z0-9_]{{0,15}})'
    rf'(?:\\s*\\([a-zA-Z0-9.,+*/^()\\s-]{{0,64}}\\)\\s*|\\s+)'
    rf'{OPERAND}(?:\\s*,\\s*{OPERAND}){{0,2}}'
)


def parse_qasm(source):
    assert type(source) is str and 0 < len(source) <= 4096 and source.isascii(), (
        'Expected a bounded OpenQASM 2 source string'
    )
    cleaned = re.sub(r'//[^\\n]*', '', source)
    statements = [part.strip() for part in cleaned.split(';')]
    assert (
        2 <= len(statements) <= 33 and statements[-1] == ''
        and re.fullmatch(r'OPENQASM\\s+2\\.0', statements[0])
    ), 'Expected a bounded OpenQASM 2.0 program'
    sizes = {'qreg': 0, 'creg': 0}
    included = False
    for statement in statements[1:-1]:
        if re.match(r'include\\b', statement):
            assert not included and re.fullmatch(r'include\\s*"qelib1[.]inc"', statement), (
                'Only the built-in qelib1.inc include is supported'
            )
            included = True
            continue
        if re.match(r'(qreg|creg)\\b', statement):
            declaration = re.fullmatch(DECLARATION, statement)
            assert declaration is not None, 'Expected bounded register declarations'
            kind, _, size = declaration.groups()
            sizes[kind] += int(size)
            assert sizes[kind] <= 2, 'Expected bounded register totals'
            continue
        if re.match(r'barrier\\b', statement):
            assert re.fullmatch(rf'barrier\\s+{OPERAND}(?:\\s*,\\s*{OPERAND})*', statement), (
                'Unsupported QASM barrier operands'
            )
            continue
        operation = re.fullmatch(OPERATION, statement)
        assert operation is not None and operation[1] in STANDARD, 'Unsupported QASM operation'
    assert sizes['qreg'] == 2, 'Expected a bounded two-qubit program'
    try:
        parsed = qasm2.loads(source, include_path=(), strict=True)
    except (qasm2.QASM2ParseError, TypeError, ValueError, OverflowError) as error:
        raise AssertionError('Invalid OpenQASM 2 program') from error
    return intrinsic_circuit(parsed)


def registers(circuit):
    return (
        [(register.name, [circuit.find_bit(bit).index for bit in register])
         for register in circuit.qregs],
        [(register.name, [circuit.find_bit(bit).index for bit in register])
         for register in circuit.cregs],
    )


def rows(circuit):
    result = []
    for item in circuit._data:
        operation = item.operation
        params = item.params
        assert all(isinstance(value, (int, float, np.integer, np.floating)) for value in params), (
            'Incorrect QASM conversion parameters'
        )
        matrix = None
        if operation.base_class is not Barrier:
            assert isinstance(operation, Gate), 'Incorrect QASM conversion gate type'
            try:
                value = gate_matrix(item, operation)
                assert value is not None, 'Missing QASM conversion gate matrix'
                matrix = value.copy()
            except (QiskitError, TypeError, ValueError) as error:
                raise AssertionError('Invalid QASM conversion matrix') from error
        key = (
            item.name,
            tuple(circuit.find_bit(bit).index for bit in item.qubits),
            tuple(circuit.find_bit(bit).index for bit in item.clbits),
        )
        result.append((key, tuple(float(value) for value in params), matrix))
    return result


def conversion_record(circuit):
    assert not circuit.num_parameters, 'Unbound QASM conversion parameters'
    phase = float(circuit.global_phase)
    assert np.isfinite(phase), 'Invalid QASM conversion phase'
    return (registers(circuit), circuit.num_qubits, circuit.num_clbits), phase, rows(circuit)


def check(candidate):
    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected pinned Qiskit version')
    generated = candidate()
    original = parse_qasm(generated)
    check_state(original, 2, (0, 1, 2), {})
    controls = (
        QASM_HEADER + 'qreg q[2]; h q[1]; cx q[1], q[0];',
        QASM_HEADER + 'qreg left[1]; qreg right[1]; creg out[2]; '
        'u2(0, pi) left[0]; barrier left, right; CX left[0], right[0];',
        QASM_HEADER + 'qreg q[2]; creg unused[1]; h q[0]; cx q[0], q[1]; z q[0]; z q[1];',
        'OPENQASM 2.0; qreg alternate[2]; U(pi/2, 0, pi) alternate[0]; '
        'CX alternate[0], alternate[1];',
        QASM_HEADER + '// broadcast and split readout registers\\n'
        'qreg pair[2]; creg low[1]; creg high[1]; rx(pi/8) pair; rz(sin(pi/6)) pair[1];',
        'OPENQASM 2.0; qreg left[1]; qreg right[1]; '
        'U(0.4,-0.3,0.2) right; barrier right, left; CX right, left;',
    )
    try:
        supplied = [(source, parse_qasm(source)) for source in controls]
    except AssertionError as error:
        raise RuntimeError('Trusted QASM fixture failed its preflight') from error
    # Freeze graph-independent reference values before transferring a circuit to the judge.
    cases = [(source, conversion_record(parsed)) for source, parsed in
             [(generated, original), *supplied]]
    for source, (expected_layout, expected_phase, expected_rows) in cases:
        answer = candidate(source)
        assert isinstance(answer, QuantumCircuit), 'Expected QASM conversion to QuantumCircuit'
        assert len(answer.data) <= 96, 'QASM conversion exceeds its operation limit'
        actual = intrinsic_circuit(answer)
        actual_layout, actual_phase, actual_rows = conversion_record(actual)
        assert (
            actual_layout == expected_layout
            and len(actual_rows) == len(expected_rows)
            and np.isclose(actual_phase, expected_phase, atol=1e-10, rtol=0)
        ), 'Incorrect QASM conversion structure'
        for (key, params, result), (expected_key, expected_params, target) in zip(
            actual_rows, expected_rows, strict=True,
        ):
            assert key == expected_key, 'Incorrect QASM conversion gate or operands'
            assert len(params) == len(expected_params) and np.allclose(
                params, expected_params, atol=1e-10, rtol=0,
            ), (
                'Incorrect QASM conversion parameters'
            )
            if target is None:
                assert result is None, 'Incorrect QASM conversion barrier'
            else:
                assert result is not None and result.shape == target.shape and np.allclose(
                    result, target, atol=1e-10, rtol=0
                ), 'Incorrect QASM conversion gate action'
"""


def revised_task(task, number):
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = "from qiskit import QuantumCircuit\n" + SIGNATURES[number]
    contract = CONTRACTS[number] + GRAPH_CONTRACT
    body = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{contract}"""\n'
        solution = body
    else:
        prompt = contract
        solution = prefix + body
    checker = CIRCUIT_CHECK + "\n\n" + (GHZ_CHECK if number == 3 else QASM_CHECK)
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "canonical_solution": solution,
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"]
    del context["canonical_solution"]
    del context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.canonical_solution == solution
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned artifact task or its exact protected revision")


class CircuitArtifactJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number = ARTIFACT_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Artifact recipes require their frozen graph bounds")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=LIMITS,
            output_limit=LIMIT,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.number)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the artifact task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": CONTRACTS[self.number] + GRAPH_CONTRACT,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
