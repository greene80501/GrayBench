"""Qualify declared sampling conditions with correct and incorrect authored answers."""

from pathlib import Path

from audit_circuit_synthesis_controls import change, main
from audit_published_test_differences import body_completion
from graybench.evaluation_recipes import recipe_judge
from graybench.oracle_review import Probe

IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"

BELL_COUNTS = """from collections import Counter
from qiskit import QuantumCircuit
if sample is not None:
    return dict(Counter(sample[0].data.meas.get_bitstrings()))
qc = QuantumCircuit(2)
qc.h(1)
qc.cx(1, 0)
qc.global_phase = 0.23
return qc"""

BELL_REQUEST = """from qiskit import QuantumCircuit
qc = QuantumCircuit(2)
qc.h(1)
qc.cx(1, 0)
qc.global_phase = 0.17
return {'circuit': qc, 'optimization_level': 1, 'shots': 100}"""

BERNSTEIN_VAZIRANI = """from qiskit import QuantumCircuit
if sample is not None:
    return [sample[0].data.meas.get_bitstrings(), sample]
width = len(s)
qc = QuantumCircuit(width + 1)
qc.x(width)
qc.h(range(width + 1))
for wire, bit in enumerate(reversed(s)):
    if bit == '1':
        qc.cx(wire, width)
qc.h(range(width))
qc.h(width)
qc.global_phase = 0.27
return qc"""

MANILA_BATCH = """from collections import Counter
from qiskit.circuit.random import random_circuit
if sample is not None:
    return [[dict(Counter(pub.data.c.get_bitstrings())) for pub in batch] for batch in sample]
qc = random_circuit(3, 2, seed=17)
qc.global_phase = 0.42
return [qc] * 6"""

DEFINITIONS = {
    1: ("qhe1-trusted-bell-counts-graph-v1", "sample=None", "histogram", BELL_COUNTS),
    14: ("qhe14-bell-sampling-request-graph-v2", "", "reversed-pair", BELL_REQUEST),
    37: (
        "qhe37-trusted-bv-sampling-graph-v1",
        "s, sample=None",
        "ancilla-unitary",
        BERNSTEIN_VAZIRANI,
    ),
    132: (
        "qhe132-trusted-manila-batches-graph-v1",
        "sample=None",
        "ordered-histograms",
        MANILA_BATCH,
    ),
}

NEGATIVES = {
    1: (
        (
            "wrong-bell",
            "Change the relative Bell phase.",
            change(BELL_COUNTS, "return qc", "qc.z(0)\nreturn qc"),
        ),
        (
            "fixed-counts",
            "Return a fixed balanced histogram instead of the supplied counts.",
            change(
                BELL_COUNTS,
                "dict(Counter(sample[0].data.meas.get_bitstrings()))",
                "{'00': 500, '11': 500}",
            ),
        ),
        (
            "negative-count",
            "Report a negative count.",
            change(
                BELL_COUNTS,
                "dict(Counter(sample[0].data.meas.get_bitstrings()))",
                "{'00': -1, '11': 1001}",
            ),
        ),
        (
            "floating-counts",
            "Report the observed counts as floats.",
            change(
                BELL_COUNTS,
                "dict(Counter(sample[0].data.meas.get_bitstrings()))",
                "{k: float(v) for k, v in Counter(sample[0].data.meas.get_bitstrings()).items()}",
            ),
        ),
    ),
    14: (
        (
            "two-shots",
            "Request two shots instead of one hundred.",
            change(BELL_REQUEST, "'shots': 100", "'shots': 2"),
        ),
        (
            "optimization-two",
            "Request optimization level two.",
            change(BELL_REQUEST, "'optimization_level': 1", "'optimization_level': 2"),
        ),
        (
            "wrong-bell",
            "Change the relative Bell phase.",
            change(BELL_REQUEST, "return {", "qc.z(0)\nreturn {"),
        ),
        (
            "fixed-bitstrings",
            "Return a prewritten sequence of one hundred bitstrings.",
            "return ['00', '11'] * 50",
        ),
    ),
    37: (
        (
            "reversed-oracle",
            "Use the opposite input bit order.",
            change(BERNSTEIN_VAZIRANI, "enumerate(reversed(s))", "enumerate(s)"),
        ),
        (
            "copied-result",
            "Return a copy instead of the supplied result object.",
            "from copy import deepcopy\n"
            + change(
                BERNSTEIN_VAZIRANI,
                "get_bitstrings(), sample]",
                "get_bitstrings(), deepcopy(sample)]",
            ),
        ),
        (
            "fixed-bitstrings",
            "Return a fixed valid-width bitstring for the decoding call.",
            change(BERNSTEIN_VAZIRANI, "sample[0].data.meas.get_bitstrings()", "['00']"),
        ),
        (
            "direct-state",
            "Load the secret into a basis state without the full oracle action.",
            "from qiskit import QuantumCircuit\n"
            "if sample is not None:\n    return [sample[0].data.meas.get_bitstrings(), sample]\n"
            "qc = QuantumCircuit(len(s) + 1)\n"
            "for wire, bit in enumerate(reversed(s)):\n    if bit == '1':\n        qc.x(wire)\n"
            "return qc",
        ),
    ),
    132: (
        (
            "wrong-seed",
            "Prepare the circuit with seed 18.",
            change(MANILA_BATCH, "seed=17", "seed=18"),
        ),
        (
            "fixed-histograms",
            "Return fixed legal-shape histograms for every PUB.",
            change(
                MANILA_BATCH,
                "[[dict(Counter(pub.data.c.get_bitstrings())) for pub in batch] "
                "for batch in sample]",
                "[[{'000': 1024} for _ in range(3)] for _ in range(2)]",
            ),
        ),
        (
            "missing-pubs",
            "Return only the first PUB from each job.",
            change(MANILA_BATCH, "for pub in batch", "for pub in list(batch)[:1]"),
        ),
        (
            "reversed-pubs",
            "Return the PUB histograms in reverse order inside each job.",
            change(MANILA_BATCH, "for pub in batch", "for pub in reversed(list(batch))"),
        ),
        (
            "reversed-jobs",
            "Return the two jobs in reverse order.",
            change(MANILA_BATCH, "for batch in sample", "for batch in reversed(sample)"),
        ),
    ),
}

REQUIREMENTS = {
    1: (
        ("state", "preparing phi-plus", "histogram", "wrong-bell"),
        (
            "use-samples",
            "read the supplied single-shot sequence data or its histogram",
            "histogram",
            "fixed-counts",
        ),
        ("positive-counts", "to positive Python integers", "histogram", "negative-count"),
        ("integer-counts", "to positive Python integers", "histogram", "floating-counts"),
    ),
    14: (
        ("shot-count", "shots to Python int 100", "reversed-pair", "two-shots"),
        ("optimization", "optimization_level to Python int 1", "reversed-pair", "optimization-two"),
        (
            "preparation",
            "the circuit must prepare (|00> + |11>)/sqrt(2)",
            "reversed-pair",
            "wrong-bell",
        ),
        (
            "request-type",
            "Return a plain Python dict with exactly three keys",
            "reversed-pair",
            "fixed-bitstrings",
        ),
    ),
    37: (
        (
            "bit-order",
            "rightmost character of s corresponds to qubit 0",
            "ancilla-unitary",
            "reversed-oracle",
        ),
        ("whole-action", "on the whole basis", "ancilla-unitary", "direct-state"),
        (
            "ordered-decode",
            "containing its ordered meas bitstrings",
            "ancilla-unitary",
            "fixed-bitstrings",
        ),
        (
            "result-identity",
            "the same unmodified sample object",
            "ancilla-unitary",
            "copied-result",
        ),
    ),
    132: (
        ("seeded-action", "random_circuit(3, 2, seed=17)", "ordered-histograms", "wrong-seed"),
        (
            "supplied-counts",
            "positive Python ints from that PUB's data.c register",
            "ordered-histograms",
            "fixed-histograms",
        ),
        ("all-pubs", "two lists of three histograms each", "ordered-histograms", "missing-pubs"),
        ("pub-order", "in batch and PUB order", "ordered-histograms", "reversed-pubs"),
        ("job-order", "in batch and PUB order", "ordered-histograms", "reversed-jobs"),
    ),
}


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    recipe, arguments, name, alternative = DEFINITIONS[number]
    reference = recipe_judge(recipe, image=IMAGE).revise(source).canonical_solution
    return (
        Probe("reference", "pass", "Use the pinned recipe reference.", reference),
        Probe(
            name,
            "pass",
            "Use an independently authored equivalent answer.",
            body_completion(source, arguments, alternative),
        ),
        *(
            Probe(label, "fail", rationale, body_completion(source, arguments, body))
            for label, rationale, body in NEGATIVES[number]
        ),
    )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-documented-sampling-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
