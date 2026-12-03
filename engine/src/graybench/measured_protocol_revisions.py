"""Protected conditions for measured Qiskit circuits and instructions."""

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.rotation_revisions import OUTPUT_BYTES, ROTATION_GRAPH_LIMITS
from graybench.upstream import UpstreamJudge

MEASURED_RECIPES = {
    "qhe52-superdense-protocol-graph-v1": (52, "send_bits", "bitstring: str", "bitstring"),
    "qhe64-simon-period-distribution-graph-v1": (64, "simons_algorithm", "s: str", "s"),
    "qhe67-chsh-measurement-graph-v1": (67, "chsh_circuit", "alice: int, bob: int", "alice, bob"),
    "qhe91-bell-measurement-instruction-graph-v1": (91, "convert_circuit_to_instruction", "", ""),
}
SOURCE_RECORDS = {
    (52, "normal"): (
        "0771931eb7af230bd71c17f55cb88759906b04dc7a40b5d489ae647cc2b69522",
        "9173f1b2e387292c2221713e9180698b653b086beee5b03a2f3166c506ca01cf",
    ),
    (64, "normal"): (
        "26eebfa8355e7aa6209e56f1405bed8c9c2aeca7550c6d0e870e5aa945d02983",
        "6957b455366187e6457025aa5365e58df9b92171234437f09d1d3970dafe6041",
    ),
    (67, "normal"): (
        "ee577e37b331af10d17226b088db635f127aba0e7a787e7b70f385b7d616797c",
        "06f7cf3546466659a0e38287b4856a6883de45103e849c0d51b716449a4053f7",
    ),
    (91, "normal"): (
        "71f4358ac14fe8783f5b70c78068865e0c3b533134bfa151ea782f5f1801523c",
        "4926cbd77501c01daeecc1bc76e80d2eeadaa27c1188d6f443bf0747665be170",
    ),
    (52, "hard"): (
        "feaf4d3b7fdb8cd15e069808135a79b5138015096d9406b45c1926c88d011d0e",
        "4ebd0fe85cc2190327616fa7694b116f5c9094ecfce6e37d5621f0171240e28c",
    ),
    (64, "hard"): (
        "b45599f8e4692369fde3ec85d2e9f18928461fca0353ce94d37ccbdcea0e3d51",
        "4d9f1fa64dd716fb26ad5b1f0388ffe0bad7ed4f7c34f2674438a5b497622874",
    ),
    (67, "hard"): (
        "7635eabbfce8a862f76343ee7b088745dceb1fdc798538f4a2cbb53e3eacc4e6",
        "97a8b7115e2df68d158fc057e23017e059dacedf773c904e46580c492a33491c",
    ),
    (91, "hard"): (
        "8eb40d3ef6d3e04beba32893d5c5e9282559aaf991e0496a7c4f76788ac4a59c",
        "ea2803d28cbd30e58bfc99e8c84310f51e91f7287fdafbba014a4d38b5ac1a3c",
    ),
}
REQUIREMENTS = {
    52: (
        "Return a two-qubit, two-classical-bit superdense coding circuit for any two-bit "
        "string bitstring. Qubit 0 belongs to the sender and qubit 1 to the receiver. "
        "Prepare the shared phi-plus Bell state. Encode the rightmost bit with Z and the "
        "leftmost bit with X on qubit 0, or an equivalent sender-only unitary on the "
        "shared state. Decode the complete four-state Bell basis to the corresponding "
        "binary message values and measure each qubit to the classical bit of the same "
        "index. Each expanded encoding gate must act as identity on the receiver, "
        "up to global phase. The expanded operations must admit this preparation, encoding and "
        "decoding in order. Barriers marking the stages are optional."
    ),
    64: (
        "Return a Simon circuit for a one- to four-bit string s, including the all-zero "
        "case. Use 2*n qubits with the n input qubits first, the n target qubits last and "
        "the rightmost bit of s corresponding to qubit 0. Prepare the input with H on "
        "each input wire, apply an oracle preserving x and XORing f(x) into the target "
        "for every target basis state, and apply H on the input wires again. For all "
        "x and x_prime, f(x) equals f(x_prime) exactly when x XOR x_prime is zero or "
        "the integer represented by s. For all-zero s this means f is injective. "
        "Measure each input qubit into the same-index bit of the sole n-bit classical "
        "register named c. The unmeasured action must implement this full transform up to "
        "global phase. Measurement is uniform on strings with dot product zero modulo "
        "two against s, with all strings possible when s is zero."
    ),
    67: (
        "Return a two-qubit, two-classical-bit CHSH circuit for setting bits alice and "
        "bob. Prepare the shared phi-plus Bell state. After preparation, operate "
        "locally on each qubit, with each expanded gate acting as a product of single-qubit "
        "unitaries. Alice uses qubit 0 with Y rotation angle 0 or -pi/2 "
        "for settings 0 or 1. Bob uses qubit 1 with angle -pi/4 or +pi/4 for settings "
        "0 or 1. Equivalent local measurement bases are allowed. Measure each qubit "
        "into the same-index classical bit. The local observables and the exact "
        "joint distribution are checked for every pair of settings."
    ),
    91: (
        "Return a plain Qiskit Instruction named bell_instruction with an explicit "
        "two-qubit, two-classical-bit circuit definition. Its gates must prepare the "
        "phi-plus Bell state from |00> up to global phase, then measure each qubit "
        "into the same-index classical bit."
    ),
}
MEASURED_RULE = (
    " Use graph-supported Qiskit 2.4.2 objects, finite numeric unitary gates and "
    "computational-basis measurements. No unbound parameters, reset or classical control. "
    "Measurements must be terminal on their own wires, each measured wire and destination "
    "used exactly once. Operations on disjoint wires may be interleaved. Finite global phases "
    "and barriers are allowed. Plain Gate and Instruction definitions are expanded in operand "
    "order, to depth eight with at most 256 instructions including wrappers and barriers. "
    "Numeric comparisons use absolute tolerance 1e-10 and zero relative tolerance. The "
    "graph message, state and cumulative process output limits are 1 MiB. "
    f"The graph allows {ROTATION_GRAPH_LIMITS.depth} levels, "
    f"{ROTATION_GRAPH_LIMITS.nodes:,} nodes, {ROTATION_GRAPH_LIMITS.edges:,} edges "
    f"and {ROTATION_GRAPH_LIMITS.array_bytes // 1024} KiB each for array and matrix storage."
)
NORMAL_IMPORTS = {
    52: "from qiskit import QuantumRegister, ClassicalRegister, QuantumCircuit\n",
    64: "from qiskit import QuantumCircuit, QuantumRegister, ClassicalRegister\n",
    67: "from qiskit import QuantumCircuit\nfrom numpy import pi\n",
    91: "from qiskit import QuantumCircuit\nfrom qiskit.converters import circuit_to_instruction\n",
}

CHECK = """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, Gate, Instruction, Measure
    from qiskit.circuit.library import GlobalPhaseGate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for measured protocol checks')
    task = MEASURED_TASK
    tolerance = 1e-10

    def close(actual, expected):
        return np.allclose(actual, expected, atol=tolerance, rtol=0)

    def same_action(actual, expected):
        overlap = np.vdot(expected, actual)
        return abs(overlap) > 0 and close(actual, expected * (overlap / abs(overlap)))

    def circuit_action(circuit, width, expected_targets):
        remaining = 256

        def primitives(source, qubits, clbits, depth=0):
            nonlocal remaining
            assert isinstance(source, QuantumCircuit), 'Expected a QuantumCircuit'
            assert depth <= 8, 'Too many composite definition levels'
            # Materialize lazy SDK circuits before reading trusted intrinsic values.
            _ = source.data
            data = source._data
            intrinsic = data.copy_empty_like()
            assert intrinsic.num_qubits == len(qubits), 'Incorrect qubit count'
            assert intrinsic.num_clbits == len(clbits), 'Incorrect classical bit count'
            assert not QuantumCircuit._from_circuit_data(data).num_parameters, 'Unbound parameters'
            assert np.isfinite(float(data.global_phase)), 'Invalid global phase'
            remaining -= len(data)
            assert remaining >= 0, 'Too many instructions including composite definitions'
            qmap = dict(zip(intrinsic.qubits, qubits, strict=True))
            cmap = dict(zip(intrinsic.clbits, clbits, strict=True))
            for item in data:
                op = native_operation(item, intrinsic)
                wires = tuple(qmap[bit] for bit in item.qubits)
                targets = tuple(cmap[bit] for bit in item.clbits)
                if op.base_class is Barrier:
                    continue
                if op.base_class is GlobalPhaseGate:
                    assert np.isfinite(float(op.params[0])), 'Invalid global phase'
                    continue
                if type(op) in (Gate, Instruction):
                    assert op.definition is not None, 'Missing explicit instruction definition'
                    yield from primitives(op.definition, wires, targets, depth + 1)
                else:
                    yield op, wires, targets

        measured = {}
        targets_used = set()
        gates = []
        actual = Operator(np.eye(1 << width, dtype=complex))
        for op, wires, targets in primitives(circuit, range(width), range(len(expected_targets))):
            if op.base_class is Measure:
                wire, = wires
                target, = targets
                assert wire not in measured and target not in targets_used, 'Repeated measurement'
                measured[wire] = target
                targets_used.add(target)
                continue
            assert isinstance(op, Gate) and not targets, 'Expected a unitary gate or measurement'
            assert not any(wire in measured for wire in wires), 'Expected terminal measurement'
            try:
                part = Operator(op)
            except (QiskitError, TypeError, ValueError) as error:
                raise AssertionError('Invalid numeric gate') from error
            matrix = part.data
            size = 1 << len(wires)
            assert (
                matrix.shape == (size, size) and np.isfinite(matrix).all()
                and close(matrix.conj().T @ matrix, np.eye(size))
            ), 'Expected a finite unitary gate'
            actual = actual.compose(part, qargs=wires)
            if task in (52, 67):
                embedded = Operator(np.eye(4)).compose(part, qargs=wires).data
                gates.append(embedded)
        assert measured == dict(enumerate(expected_targets)), 'Incorrect measurement mapping'
        return actual.data, gates

    # Bell columns are ordered by their message values 00, 01, 10 and 11.
    bell = np.array([[1, 1, 0, 0], [0, 0, 1, 1], [0, 0, 1, -1], [1, -1, 0, 0]]) / np.sqrt(2)

    def prefix_states(gates):
        states = [np.array([1, 0, 0, 0])]
        for embedded in gates:
            states.append(embedded @ states[-1])
        return states

    def superdense(circuit, message):
        matrix, gates = circuit_action(circuit, 2, (0, 1))
        states = prefix_states(gates)
        suffix = np.eye(4)
        decoders = [close(abs(bell) ** 2, np.eye(4))]
        for embedded in reversed(gates):
            suffix = suffix @ embedded
            decoders.append(close(abs(suffix @ bell) ** 2, np.eye(4)))
        decoders.reverse()
        for start, state in enumerate(states):
            if not same_action(state, bell[:, 0]):
                continue
            for end in range(start, len(states)):
                if end > start:
                    gate = gates[end - 1]
                    if not close(gate, np.kron(np.eye(2), gate[:2, :2])):
                        break
                if decoders[end] and same_action(states[end], bell[:, message]):
                    assert close(abs(matrix[:, 0]) ** 2, np.eye(4)[:, message]), (
                        'Incorrect superdense measurement probabilities'
                    )
                    return
        raise AssertionError('Incorrect superdense preparation, encoding or decoding')

    def observable(unitary):
        return unitary.conj().T @ np.diag([1, -1]) @ unitary

    def rotation(theta):
        cos = np.cos(theta / 2)
        sin = np.sin(theta / 2)
        return np.array([[cos, -sin], [sin, cos]])

    def local_factors(matrix):
        # Reshuffle the output/input index pairs per wire. A product unitary has rank one.
        pairs = matrix.reshape(2, 2, 2, 2).transpose(0, 2, 1, 3).reshape(4, 4)
        left, values, right = np.linalg.svd(pairs)
        scale = np.sqrt(values[0])
        receiver = left[:, 0].reshape(2, 2) * scale
        sender = right[0].reshape(2, 2) * scale
        if close(matrix, np.kron(receiver, sender)):
            return sender, receiver
        return None

    def chsh(circuit, alice, bob):
        matrix, gates = circuit_action(circuit, 2, (0, 1))
        alpha, beta = -alice * np.pi / 2, (2 * bob - 1) * np.pi / 4
        expected = [observable(rotation(theta)) for theta in (alpha, beta)]
        states = prefix_states(gates)
        local = [np.eye(2), np.eye(2)]
        for end in range(len(states) - 1, -1, -1):
            if same_action(states[end], bell[:, 0]) and all(
                close(observable(actual), wanted)
                for actual, wanted in zip(local, expected, strict=True)
            ):
                probabilities = [
                    (1 + (-1) ** value.bit_count() * np.cos(alpha - beta)) / 4
                    for value in range(4)
                ]
                assert close(abs(matrix[:, 0]) ** 2, probabilities), (
                    'Incorrect CHSH measurement probabilities'
                )
                return
            if end == 0:
                break
            factors = local_factors(gates[end - 1])
            if factors is None:
                break
            local = [a @ b for a, b in zip(local, factors, strict=True)]
        raise AssertionError('Incorrect CHSH shared preparation or local measurement bases')

    def simon(circuit, width, secret):
        assert isinstance(circuit, QuantumCircuit), 'Expected a QuantumCircuit'
        _ = circuit.data
        intrinsic = circuit._data.copy_empty_like()
        registers = intrinsic.cregs
        assert (
            len(registers) == 1
            and registers[0].name == 'c'
            and len(registers[0]) == width
            and set(registers[0]) == set(intrinsic.clbits)
        ), 'Expected all classical bits in the sole register c'
        positions = {bit: index for index, bit in enumerate(intrinsic.clbits)}
        readout = tuple(positions[bit] for bit in registers[0])
        actual, _ = circuit_action(circuit, 2 * width, readout)
        size = 1 << width
        rows = range(size)
        hadamard = np.array([
            [(-1) ** ((x & y).bit_count() % 2) for x in rows] for y in rows
        ]) / np.sqrt(size)
        outer = np.kron(np.eye(size), hadamard)
        oracle = outer @ actual @ outer
        # Read f(x) from the target-zero columns, then independently verify every column.
        values = np.argmax(abs(oracle[:, :size]), axis=0) // size
        destinations = [
            x + size * (y ^ int(values[x])) for y in rows for x in rows
        ]
        permutation = np.eye(size * size)[:, destinations]
        assert same_action(oracle, permutation), 'Incorrect Simon oracle XOR action'
        assert all(
            (values[x] == values[y]) == ((x ^ y) in (0, secret))
            for x in rows for y in rows
        ), 'Incorrect Simon collision promise'
        probabilities = [
            int((value & secret).bit_count() % 2 == 0) / (size if secret == 0 else size // 2)
            for value in rows
        ]
        observed = (abs(actual[:, 0].reshape(size, size)) ** 2).sum(axis=0)
        assert close(observed, probabilities), 'Incorrect Simon measurement probabilities'

    if task == 52:
        for message in range(4):
            superdense(candidate(f'{message:02b}'), message)
    elif task == 64:
        for width in (1, 2, 3, 4):
            for secret in range(1 << width):
                simon(candidate(f'{secret:0{width}b}'), width, secret)
    elif task == 67:
        for alice in (0, 1):
            for bob in (0, 1):
                chsh(candidate(alice, bob), alice, bob)
    else:
        instruction = candidate()
        assert type(instruction) is Instruction, 'Expected a plain Qiskit Instruction'
        assert not instruction.is_parameterized(), 'Unbound instruction parameters'
        assert instruction.name == 'bell_instruction', 'Incorrect instruction name'
        assert (instruction.num_qubits, instruction.num_clbits) == (2, 2), (
            'Incorrect instruction width'
        )
        assert instruction.definition is not None, 'Expected an explicit instruction definition'
        actual, _ = circuit_action(instruction.definition, 2, (0, 1))
        assert same_action(actual[:, 0], bell[:, 0]), 'Incorrect phi-plus Bell state'
"""


def revised_task(task, recipe):
    number, entry, signature, call = MEASURED_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    contract = REQUIREMENTS[number] + MEASURED_RULE
    if suite == "normal":
        return_type = "" if number == 91 else " -> QuantumCircuit"
        prompt = (
            NORMAL_IMPORTS[number]
            + f"def {entry}({signature}){return_type}:\n"
            + f'    """{contract}"""\n'
        )
    else:
        prompt = contract + f" Implement {entry}({call}) in Python."
    checker = CHECK.replace("MEASURED_TASK", str(number))
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"]
    del context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned task or its exact measured protocol revision")


class MeasuredProtocolJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        limits = ROTATION_GRAPH_LIMITS
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
        ):
            raise ValueError("Measured protocol checks require their frozen delta graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=limits,
            output_limit=OUTPUT_BYTES,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the measured protocol task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _, _, _ = MEASURED_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": REQUIREMENTS[number] + MEASURED_RULE,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
