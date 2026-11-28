"""Source-bound protected sampling and measurement conversion."""

from textwrap import indent

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.trusted_observation import BV_SHOTS, READOUT_SHOTS
from graybench.upstream import UpstreamJudge

BV_RECIPE = "qhe37-trusted-bv-sampling-graph-v1"
READOUT_RECIPE = "qhe75-trusted-shot-bools-graph-v1"
SAMPLING_RECIPES = {BV_RECIPE: 37, READOUT_RECIPE: 75}
OBSERVATIONS = {37: BV_SHOTS, 75: READOUT_SHOTS}
SOURCES = {
    (37, "normal"): (
        "0ea07265d9703b2f8ff0e19236386e248894f7cb2e30d5b8cc5d05252614264a",
        "4f30ef93c318336a39b1bbd727db1f01995f50571944e9ed8a582716ca83b030",
    ),
    (75, "normal"): (
        "0031c116eab0fa8435b62296db2d95caa1f4f6523d0c4d7fe65d6daff9a114f3",
        "d4ad5d61877a41d4162e9f8e415cb01af5e4f649b175377647e049dfcec9612e",
    ),
    (37, "hard"): (
        "33980b72d2b9ce3807d869669e41e25c18200088075c395441809e8bddd7324d",
        "6c834315229048f7c8ce470bf8c33c692dca0d69ec4bacd75dc65fe6cea43f24",
    ),
    (75, "hard"): (
        "dbd9ccdf584b9672892850568f0480db7d8a313003b640d05d5bd9012ea2565e",
        "8d733a287e9b5d0cf24af243464e19274f96d73d1ddd99235ec679222f11741c",
    ),
}
LIMIT = 16 * 1024 * 1024
LIMITS = GraphLimits(message_bytes=LIMIT, depth=128)
IMPORTS = "from qiskit import QuantumCircuit\nfrom qiskit.primitives import PrimitiveResult\n"
SIGNATURES = {
    37: "def bv_algorithm(s: str | None, sample: PrimitiveResult | None = None):\n",
    75: "def circuit_to_bools(circuit: QuantumCircuit, sample: PrimitiveResult) -> list[bool]:\n",
}
CONTRACTS = {
    37: (
        "Implement bv_algorithm(s, sample=None) for any binary string s of width one through "
        "four. With sample=None, return a Qiskit QuantumCircuit with n data qubits, one final "
        "ancilla, and no classical bits. The rightmost character of s corresponds to qubit 0. "
        "Implement the Bernstein-Vazirani action on the whole basis: start with X on the "
        "ancilla and H on all qubits, apply the oracle |x,b> to |x,b XOR parity(x AND s)> "
        "and apply H on each data qubit. Any equivalent whole-circuit action is accepted, "
        "including a final ancilla-only unitary or global phase. Use bound numeric unitary "
        "gates and optional barriers, at most 256 instructions including expanded plain "
        "Gate and Instruction definitions, to depth eight. The judge measures only the data "
        "qubits to same-index bits of register meas and takes one shot using local Aer, "
        "optimization level 1 and fixed simulation and transpilation seeds. On a separate "
        "call with s=None and a Qiskit PrimitiveResult as sample, return a plain two-item "
        "list containing its ordered meas bitstrings and the same unmodified sample object. "
        "This call must work independently of any earlier circuit-construction call."
    ),
    75: (
        "Implement circuit_to_bools(circuit, sample). The judge has already sampled the "
        "supplied Qiskit QuantumCircuit once using the Qiskit StatevectorSampler. The "
        "supplied PrimitiveResult contains one result with named BitArray fields for the "
        "circuit's classical registers. The circuit has one to nine qubits and one to nine "
        "classical bits in disjoint nonempty named registers. Each classical bit is measured "
        "once and each measurement is terminal on its qubit. Register iteration order can "
        "differ from circuit-wide classical bit order. Convert the supplied shot into one "
        "plain list of Python bool values in increasing circuit-wide classical bit index "
        "order, so position 0 represents the circuit's classical bit 0. The rightmost "
        "character of a register's displayed bitstring is that register's bit 0."
    ),
}
GRAPH_CONTRACT = (
    " Use the graph-supported Qiskit 2.4.2 representation. The message, state and "
    "cumulative output limits are 16 MiB per process. Graph depth is 128, with 100,000 "
    "nodes and edges and 512 KiB each for array and matrix storage."
)
REFERENCES = {
    37: """if sample is not None:
    return [sample[0].data.meas.get_bitstrings(), sample]
width = len(s)
circuit = QuantumCircuit(width + 1)
circuit.x(width)
circuit.h(range(width + 1))
for wire, bit in enumerate(reversed(s)):
    if bit == '1':
        circuit.cx(wire, width)
circuit.h(range(width))
return circuit
""",
    75: """bits = [False] * circuit.num_clbits
for register in circuit.cregs:
    shot, = sample[0].data[register.name].get_bitstrings()
    for clbit, value in zip(register, reversed(shot), strict=True):
        bits[circuit.find_bit(clbit).index] = value == '1'
return bits
""",
}
BV_CHECK = """from importlib.metadata import version

import numpy as np
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
from qiskit.circuit import Barrier, Gate, Instruction
from qiskit.circuit.library import GlobalPhaseGate
from qiskit.exceptions import QiskitError
from qiskit.primitives import BitArray, DataBin, PrimitiveResult, SamplerPubResult
from qiskit.quantum_info import Operator

from graybench.circuit_wire import WireError
from graybench.graph_control_flow import native_operation
from graybench.graph_limits import GraphLimits
from graybench.graph_wire import GraphArena
from graybench.trusted_observation import BV_SECRETS


def measured_bv(circuit, secret):
    n = len(secret)
    dim = 1 << n
    tolerance = 1e-10
    remaining = 256
    measured = QuantumCircuit(QuantumRegister(n + 1, 'q'), ClassicalRegister(n, 'meas'))

    def primitives(source, mapping, depth=0):
        nonlocal remaining
        assert isinstance(source, QuantumCircuit), 'Expected a QuantumCircuit'
        assert depth <= 8, 'Too many nested Bernstein-Vazirani definitions'
        _ = source.data
        data = source._data
        intrinsic = data.copy_empty_like()
        assert intrinsic.num_qubits == len(mapping) and intrinsic.num_clbits == 0, (
            'Incorrect number of qubits or classical bits'
        )
        assert not QuantumCircuit._from_circuit_data(data).num_parameters, 'Unbound parameters'
        assert np.isfinite(float(data.global_phase)), 'Invalid global phase'
        remaining -= len(data)
        assert remaining >= 0, 'Too many Bernstein-Vazirani instructions'
        indices = dict(zip(intrinsic.qubits, mapping, strict=True))
        for item in data:
            operation = native_operation(item, intrinsic)
            wires = tuple(indices[bit] for bit in item.qubits)
            if operation.base_class is Barrier:
                continue
            if operation.base_class is GlobalPhaseGate:
                assert np.isfinite(float(operation.params[0])), 'Invalid global phase'
                continue
            if type(operation) in (Gate, Instruction):
                assert operation.definition is not None, 'Missing explicit gate definition'
                yield from primitives(operation.definition, wires, depth + 1)
            else:
                assert isinstance(operation, Gate) and not item.clbits, 'Expected a unitary gate'
                yield operation, wires

    actual = Operator(np.eye(dim * 2))
    for operation, wires in primitives(circuit, range(n + 1)):
        try:
            part = Operator(operation)
        except (QiskitError, TypeError, ValueError) as error:
            raise AssertionError('Invalid Bernstein-Vazirani gate') from error
        matrix = part.data
        gate_dim = 1 << len(wires)
        assert (
            matrix.shape == (gate_dim, gate_dim)
            and np.isfinite(matrix).all()
            and np.allclose(matrix.conj().T @ matrix, np.eye(gate_dim), atol=tolerance, rtol=0)
        ), 'Expected a finite numeric unitary'
        actual = actual.compose(part, qargs=wires)
        measured.append(operation, wires)
    h = np.array([
        [(-1) ** ((row & col).bit_count() % 2) for col in range(dim)] for row in range(dim)
    ]) / np.sqrt(dim)
    x = np.array([[0, 1], [1, 0]])
    one_h = np.array([[1, 1], [1, -1]]) / np.sqrt(2)
    mask = int(secret, 2)
    columns = range(dim * 2)
    destinations = [basis ^ (dim * ((basis & mask).bit_count() % 2)) for basis in columns]
    oracle = np.eye(dim * 2)[:, destinations]
    expected = np.kron(np.eye(2), h) @ oracle @ np.kron(one_h @ x, h)
    # Read out the ancilla-only discrepancy, allowing any unitary on that wire.
    correction = actual.data @ expected.conj().T
    ancilla = correction[::dim, ::dim]
    assert np.allclose(correction, np.kron(ancilla, np.eye(dim)), atol=tolerance, rtol=0), (
        'Incorrect Bernstein-Vazirani coherent action'
    )
    measured.measure(range(n), range(n))
    return measured


def sample_bv(circuit):
    from qiskit import transpile
    from qiskit_aer import AerSimulator
    from qiskit_ibm_runtime import Sampler
    from qiskit_ibm_runtime.options import SamplerOptions

    if version('qiskit-aer') != '0.17.0' or version('qiskit-ibm-runtime') != '0.45.0':
        raise RuntimeError('Expected the pinned local Aer and Sampler versions')
    backend = AerSimulator(max_parallel_threads=1)
    options = SamplerOptions()
    options.simulator.seed_simulator = 42
    compiled = transpile(circuit, backend=backend, optimization_level=1, seed_transpiler=42)
    return Sampler(mode=backend, options=options).run([compiled], shots=1).result()


def result_bitstrings(sample):
    if type(sample) is not PrimitiveResult or len(sample) != 1:
        raise ValueError('Expected one primitive result')
    result = sample[0]
    if type(result) is not SamplerPubResult or type(result.data) is not DataBin:
        raise ValueError('Expected sampler data')
    if tuple(result.data.keys()) != ('meas',):
        raise ValueError('Expected one meas register')
    bits = result.data.meas
    if (
        result.data['meas'] is not bits
        or type(bits) is not BitArray or bits.num_shots != 1 or bits.shape != ()
    ):
        raise ValueError('Expected a single shot')
    return bits.num_bits, bits.get_bitstrings()


def check(candidate):
    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2')
    def postprocess(measured, width, allowed):
        state = GraphArena(side='judge', session='sample-preservation', limits=GraphLimits())
        try:
            sample = sample_bv(measured)
            actual_width, bitstrings = result_bitstrings(sample)
            before = state.snapshot({'sample': sample}, sequence=1)
        except (AssertionError, TypeError, ValueError, WireError) as error:
            raise RuntimeError('Pinned Aer failed to return valid sampler data') from error
        if len(bitstrings) != 1 or bitstrings[0] not in allowed or actual_width != width:
            raise RuntimeError('Pinned Aer returned an unexpected shot')
        answer = candidate(None, sample)
        assert type(answer) is list and len(answer) == 2 and answer[1] is sample, (
            'Expected ordered bitstrings and the same sampler result'
        )
        assert (
            type(answer[0]) is list and all(type(shot) is str for shot in answer[0])
            and answer[0] == bitstrings
        ), 'Incorrect sampler bitstrings'
        try:
            after = state.snapshot({'sample': sample}, sequence=2)
        except (AttributeError, TypeError, ValueError, WireError) as error:
            raise AssertionError('Candidate changed the sampler result') from error
        assert (
            after['roots'] == before['roots'] and after['nodes'] == before['nodes']
        ), 'Candidate changed the sampler result'
        return bitstrings[0]

    control = QuantumCircuit(QuantumRegister(2, 'q'), ClassicalRegister(2, 'meas'))
    control.h(0)
    control.x(1)
    control.measure(range(2), range(2))
    observations = [postprocess(control, 2, ('10', '11'))]
    for secret in BV_SECRETS:
        measured = measured_bv(candidate(secret), secret)
        observations.append(postprocess(measured, len(secret), (secret,)))
    return observations
"""
READOUT_CHECK = """from importlib.metadata import version

from qiskit import ClassicalRegister, QuantumCircuit
from qiskit.primitives import StatevectorSampler


def entangled_case():
    circuit = QuantumCircuit(3)
    circuit.add_register(ClassicalRegister(1, 'flag'), ClassicalRegister(2, 'out'))
    circuit.h(0)
    circuit.cx(0, 1)
    circuit.x(2)
    circuit.measure(range(3), range(3))
    return circuit


def basis_case(width):
    circuit = QuantumCircuit(width)
    circuit.add_register(ClassicalRegister(width, 'readout'))
    for wire in range(width):
        if (wire + width) % 3 != 1:
            circuit.x(wire)
        circuit.measure(wire, (wire + 1) % width)
    return circuit


def reordered_case():
    circuit = QuantumCircuit(6)
    alpha, beta = ClassicalRegister(2, 'alpha'), ClassicalRegister(1, 'beta')
    circuit.add_bits([alpha[1], beta[0], alpha[0]])
    circuit.add_register(alpha, beta)
    circuit.x(0)
    circuit.measure([0, 5, 3], [alpha[1], alpha[0], beta[0]])
    return circuit


def observe(circuit, seed):
    try:
        sample = StatevectorSampler(seed=seed).run([circuit], shots=1).result()
        by_index = [None] * circuit.num_clbits
        fields = {}
        data = sample[0].data
        if set(data.keys()) != {register.name for register in circuit.cregs}:
            raise RuntimeError('Wrong trusted result registers')
        for register in circuit.cregs:
            bits, = data[register.name].get_bitstrings()
            if len(bits) != len(register) or any(bit not in '01' for bit in bits):
                raise RuntimeError('Wrong trusted shot width or data')
            fields[register.name] = bits
            for local, clbit in enumerate(register):
                idx = circuit.find_bit(clbit).index
                if by_index[idx] is not None:
                    raise RuntimeError('Trusted circuit has overlapping classical registers')
                by_index[idx] = bool(int(bits, 2) & (1 << local))
        if any(bit is None for bit in by_index):
            raise RuntimeError('Trusted circuit does not cover classical bits')
    except (AssertionError, AttributeError, TypeError, ValueError) as error:
        raise RuntimeError('Pinned StatevectorSampler did not produce a valid shot') from error
    evidence = {
        'bits_by_index': ''.join('1' if bit else '0' for bit in by_index),
        'register_bitstrings': fields,
    }
    return sample, by_index, evidence


def check(candidate):
    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2')
    inputs = [(entangled_case(), 1), (entangled_case(), 2)]
    inputs.extend((basis_case(width), 200 + width) for width in range(1, 10))
    inputs.append((reordered_case(), 300))
    cases = [(circuit, *observe(circuit, seed)) for circuit, seed in inputs]
    if cases[0][2] == cases[1][2]:
        raise RuntimeError('Trusted repeated circuit requires different single-shot results')
    for circuit, sample, expected, _ in cases:
        actual = candidate(circuit, sample)
        assert type(actual) is list and all(type(value) is bool for value in actual), (
            'Expected a plain list of Python bool values'
        )
        assert actual == expected, 'Incorrect bool values or circuit-wide classical bit order'
    return [evidence for _, _, _, evidence in cases]
"""


def revised_task(task, number):
    suite = task.public.suite
    pinned, context_digest = SOURCES[number, suite]
    prefix = IMPORTS + SIGNATURES[number]
    contract = CONTRACTS[number] + GRAPH_CONTRACT
    body = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{contract}"""\n'
        solution = body
    else:
        prompt = contract
        solution = prefix + body
    checker = BV_CHECK if number == 37 else READOUT_CHECK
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
    raise ValueError("Expected the exact pinned sampling task or its exact protected revision")


class TrustedSamplingJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number = SAMPLING_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Sampling checks require their frozen delta graph and evidence limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=LIMITS,
            graph_state_limit=LIMIT,
            output_limit=LIMIT,
            trusted_observation_policy=OBSERVATIONS[self.number],
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.number)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the sampling task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCES[self.number, task.public.suite][0],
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
