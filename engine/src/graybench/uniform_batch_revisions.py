"""Pinned plans for controlled uniform and batch sampling exercises."""

import json
from pathlib import Path
from textwrap import indent

from graybench.identity import canonical, identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS, PACKAGES
from graybench.trusted_observation import SAMPLER_LAYOUTS
from graybench.upstream import UpstreamJudge

UNIFORM_BATCH_RECIPES = {
    "qhe34-trusted-algiers-bell-batch-graph-v1": (34, "run_jobs_on_batch", "sample=None"),
    "qhe47-trusted-coin-flips-graph-v1": (47, "random_coin_flip", "samples, sample=None"),
    "qhe48-trusted-random-bytes-graph-v1": (
        48,
        "random_number_generator_unsigned_8bit",
        "n, sample=None",
    ),
    "qhe132-trusted-manila-batches-graph-v1": (
        132,
        "run_batched_random_circuits",
        "sample=None",
    ),
}
SOURCE_RECORDS = {
    (34, "normal"): (
        "258b26bef6d45655d2d6411557310e452ddeaa3abf29ce425ee81b53e17d5ac5",
        "88ff7fb4f6d9bf2c23f8a8df7ee32e45090ab8cc3163407ac2dd3a50e9215755",
    ),
    (47, "normal"): (
        "6e7f6638e8d5ee51359a573638ee7ed6c0f3a9c3e2141063c20d1e639438de7b",
        "73b8aedf7596e7b2fd9541fa3d812e2d7fb1d0dfd590d5320d14ad29f4a0e1ac",
    ),
    (48, "normal"): (
        "923baad0b3860661ecbd5f53c644e3c1ebcea162862a8ff3c69296caf4c7c953",
        "1ece4adbf99320fd0bdd15cde4b49b93a27cb6038a54b79bce2a33236302dd5a",
    ),
    (132, "normal"): (
        "c12ce68728907f0c8a543ae846c1a678afaf9027455b96e250acde0ea909e479",
        "e911536e9d59a76fc65130b4e5ce66429c186f41a64bf7d5ba534e8fdeabed3b",
    ),
    (34, "hard"): (
        "10efbc0064d8405a1e56a7dd0647e812b47a31ca8c4f69c11bf85a9b0a1fdc2a",
        "5294b311cfd94b263eedcb7b38cd52a8074493659a0958396dffee6578ef6a16",
    ),
    (47, "hard"): (
        "dced57ea9026703a5936c3c6771b0168ffaf7b37cb341483c4131558493041d2",
        "ce72ebc980f140a3b5a73fa843410aefc2dcc5689ebc75bdcef6581403994b52",
    ),
    (48, "hard"): (
        "bc1054e53582b3266d00dc5a2e57d5755fa93d3e1eada21aa525c73a3bc4e47a",
        "4deaad4c9f2dfdd2f4e454a0781eec990282c192836dc28bdb288dea55c12399",
    ),
    (132, "hard"): (
        "2a103793860942419aaaf0f91459d6600fbf119744a2658e7e9e71824c956317",
        "8a45a70ab75a8d762a91e12c08adfbc193b928061ef70d45af5349b8d091fd10",
    ),
}
POLICIES = {
    34: "qhe34-ordered-algiers-shots-v1",
    47: "qhe47-ordered-coin-shots-v1",
    48: "qhe48-ordered-byte-shots-v1",
    132: "qhe132-ordered-manila-shots-v1",
}
SNAPSHOTS = {
    34: {
        "conf_algiers.json": "ada3e7280ed29403e58417fadbbf99f76a2d91d478e872bf4e8fe2efbb35bbaa",
        "props_algiers.json": "187fa186510bb8eeca48c41ed415b091511bb4743ec4e0500b82cb8c00e1c57e",
    },
    132: {
        "conf_manila.json": "f73e604ae003fb189cfdb35f7bafa818707cb8b80ff590fb07aa0ae032b636d9",
        "props_manila.json": "5c1e0fe721a8e2fc00584007740db1b3d14cdf0c03cd033369187d4d4e2b1c24",
    },
}
BACKENDS = {
    34: ("FakeAlgiers", 3, 123, "meas"),
    47: ("AerSimulator", 1, 42, "meas"),
    48: ("AerSimulator", 1, 42, "meas"),
    132: ("FakeManilaV2", 1, 1, "c"),
}
BELL_NAMES = ("phi_plus", "phi_minus", "psi_plus", "psi_minus")
CONTRACTS = {
    34: (
        "With sample=None, return a plain dict of four unmeasured two-qubit "
        "QuantumCircuits with keys phi_plus, phi_minus, psi_plus and psi_minus. "
        "Prepare (|00> + |11>)/sqrt(2), (|00> - |11>)/sqrt(2), "
        "(|01> + |10>)/sqrt(2) and (|01> - |10>)/sqrt(2), respectively. The judge "
        "runs each as a single-PUB job in one local Runtime Batch on FakeAlgiers. "
        "With sample provided, it is a dict from the same names to the actual "
        "single-PUB PrimitiveResult from each job. Return a dict from those names to "
        "the respective bitstring histograms using each PUB's data.meas register. "
        "Each histogram is a plain Python dict of bitstrings to positive Python ints."
    ),
    47: (
        "The samples argument is an integer from 1 through 2048. With sample=None, "
        "return an unmeasured one-qubit QuantumCircuit that makes 0 and 1 equally "
        "likely from the zero input. With sample provided, it is the actual single-PUB "
        "PrimitiveResult containing samples shots in data.meas. Return a plain Python "
        "dict with the keys Heads for outcome 0 and Tails for outcome 1. Return a "
        "nonnegative Python integer for each key, using zero for an absent outcome."
    ),
    48: (
        "The n argument is an integer from 1 through 2048. With sample=None, return "
        "an unmeasured eight-qubit QuantumCircuit with a uniform distribution over "
        "all 256 computational-basis outcomes from the zero input. With sample "
        "provided, it is the actual single-PUB PrimitiveResult containing n shots "
        "in data.meas. Return a plain Python list of the unsigned integer values of "
        "those bitstrings in shot order. Retain duplicates."
    ),
    132: (
        "With sample=None, return a list or tuple of six unmeasured three-qubit "
        "QuantumCircuits, each implementing the complete operator from Qiskit's "
        "random_circuit(3, 2, seed=17). The judge runs two consecutive jobs of three "
        "circuits in one local Runtime Batch on FakeManilaV2. With sample provided, it "
        "is a tuple of two actual PrimitiveResults in batch order, with three PUBs each. "
        "Return a plain Python list containing two lists of three histograms each, "
        "in batch and PUB order. Each histogram is a plain Python dict of observed "
        "bitstrings to positive Python ints from that PUB's data.c register."
    ),
}
COMMON = (
    " Use graph-supported finite numeric unitary gates and optional barriers or global "
    "phase in a preparation with no classical bits or unbound parameters. The judge "
    "compares state, operator, or probability values at absolute tolerance 1e-10 and "
    "zero relative tolerance. State and operator comparisons allow one global phase. "
    "It expands definitions without a direct matrix to depth 16, checking at most 256 "
    "instructions including wrappers and barriers. Only the validated operations go "
    "to the simulator. The judge adds same-index measurements, with qubit 0 at the "
    "right of the displayed bitstring. Decode any valid sample of the declared shape, "
    "including calibration samples. The runtime is Qiskit 2.4.2, Aer 0.17.0 and Runtime "
    "Sampler 0.45.0. The graph message, state and cumulative output limits are each 16 "
    "MiB, with depth 128, up to 100,000 nodes and edges, and array and matrix storage "
    "limits of 512 KiB each."
)
REFERENCES = {
    34: """if sample is not None:
    return {name: job[0].data.meas.get_counts() for name, job in sample.items()}
circuits = {}
for name in ('phi_plus', 'phi_minus', 'psi_plus', 'psi_minus'):
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
    if name.endswith('minus'):
        circuit.z(0)
    if name.startswith('psi'):
        circuit.x(1)
    circuits[name] = circuit
return circuits
""",
    47: """if sample is not None:
    counts = sample[0].data.meas.get_counts()
    return {'Heads': counts.get('0', 0), 'Tails': counts.get('1', 0)}
circuit = QuantumCircuit(1)
circuit.h(0)
return circuit
""",
    48: """if sample is not None:
    return [int(word, 2) for word in sample[0].data.meas.get_bitstrings()]
circuit = QuantumCircuit(8)
circuit.h(range(8))
return circuit
""",
    132: """from qiskit.circuit.random import random_circuit
if sample is not None:
    return [[pub.data.c.get_counts() for pub in batch] for batch in sample]
return [random_circuit(3, 2, seed=17) for _ in range(6)]
""",
}


def sampler_spec(number):
    width, shots, calibration, pubs = SAMPLER_LAYOUTS[POLICIES[number]]
    backend, level, seed, register = BACKENDS[number]
    snapshot = SNAPSHOTS.get(number)
    return {
        "task": number,
        "width": width,
        "shots": shots,
        "calibration_shots": shots[0],
        "calibration": calibration,
        "bell_names": BELL_NAMES if number == 34 else (),
        "register": register,
        "pubs_per_job": pubs,
        "runtime": (backend, level, seed, 42, dict(snapshot) if snapshot is not None else None),
        "packages": dict(PACKAGES),
        "observation_policy": POLICIES[number],
    }


def contract(number):
    backend, level, seed, _ = BACKENDS[number]
    shots = "1024 shots per circuit" if number in (34, 132) else "the requested shot count"
    return (
        CONTRACTS[number]
        + COMMON
        + f" The judge samples locally with {backend}, {shots}, transpiler level {level}, "
        f"transpiler seed {seed}, and simulator seed 42."
    )


def revised_task(task, recipe):
    number, entry, args = UNIFORM_BATCH_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = f"from qiskit import QuantumCircuit\ndef {entry}({args}):\n"
    requirement = contract(number)
    reference = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({args}) in Python."
        reference = prefix + reference
    source = Path(__file__).with_name("uniform_batch_oracle.py").read_text(encoding="utf-8")
    checker = source + f"\n\nSAMPLER_SPEC = {sampler_spec(number)!r}\n"
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "canonical_solution": reference,
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"], context["canonical_solution"], context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.canonical_solution == reference
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned sampler task or its exact protected revision")


class UniformBatchJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = UNIFORM_BATCH_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Uniform and batch sampling requires its frozen graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=LIMITS,
            output_limit=LIMIT,
            trusted_observation_policy=POLICIES[self.number],
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the sampling task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": contract(self.number),
            # The checker uses the Python spec. Receipts validate its canonical JSON projection.
            "sampler": json.loads(canonical(sampler_spec(self.number))),
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
