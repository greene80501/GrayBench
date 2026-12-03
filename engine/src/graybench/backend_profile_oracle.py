"""Trusted checks for pinned hardware metadata and effective noise."""

import inspect
import math
from importlib.metadata import version

import numpy as np
from qiskit_aer.noise import NoiseModel
from qiskit_ibm_runtime import fake_provider
from qiskit_ibm_runtime.fake_provider import FakeCairoV2, FakeKyoto, FakeManilaV2

from graybench.graph_backend_projection import BACKEND_CODECS, BackendProjection, channel_matrix

BACKEND_TASK = None
TOLERANCE = 1e-10
VERSIONS = {
    "qiskit": "2.4.2",
    "qiskit-aer": "0.17.0",
    "qiskit-ibm-runtime": "0.45.0",
}


def projection(actual, kind):
    assert type(actual) is BackendProjection and actual.kind == kind, (
        f"Expected the registered {kind} projection"
    )
    return actual.record()


def close(actual, expected):
    return np.allclose(actual, expected, atol=TOLERANCE, rtol=0)


def fake_classes():
    base = fake_provider.fake_backend.FakeBackendV2
    return [
        (name, cls)
        for name, cls in inspect.getmembers(fake_provider, inspect.isclass)
        if cls is not base and issubclass(cls, base)
    ]


def operation_catalog(candidate):
    operations = {name: set(cls().operation_names) for name, cls in fake_classes()}
    for gate in (None, "cx", "ecr", "measure", "sx", "graybench_no_such_operation"):
        result = candidate() if gate is None else candidate(gate)
        requested = "ecr" if gate is None else gate
        assert type(result) is list and all(type(name) is str for name in result), (
            "Expected a list of fake backend class names"
        )
        names = set(result)
        assert len(names) == len(result), "Unexpected duplicate provider names"
        assert names == {name for name, gate_set in operations.items() if requested in gate_set}, (
            "Incorrect fake backend operation catalog"
        )


def coupling_map(candidate):
    result = projection(candidate(), "coupling_map_projection")
    assert result["vertices"] == list(range(8)), "Incorrect physical qubits"
    assert result["edges"] == [[origin, origin + 1] for origin in range(6)], (
        "Incorrect directed edges or extra multiplicity"
    )


def target_placements(candidate):
    result = projection(candidate(), "target_projection")
    assert result["width"] == 2, "Target must have two physical qubits"
    placements = result["placements"]
    expected = [
        ("cx", "cx", [0, 1]),
        ("cx", "cx", [1, 0]),
        ("u", "u", [0]),
        ("u", "u", [1]),
    ]
    assert [(row["name"], row["role"], row["qargs"]) for row in placements] == expected, (
        "Incorrect target instruction roles or directed placements"
    )
    for row in placements:
        wanted = ["theta", "phi", "lambda"] if row["role"] == "u" else []
        assert row["params"] == wanted, "Incorrect independent parameters or parameter order"
        assert row["duration"] is not None and row["duration"] > 0, (
            "Target properties need positive duration"
        )
        assert row["error"] is not None and 0 < row["error"] <= 1, (
            "Target properties need a nonzero error probability"
        )


def check_channel_families(result, expected, family):
    quantum = family == "quantum"
    assert len(result) == len(expected), f"Incorrect {family} noise row count"
    for actual, wanted in zip(result, expected, strict=True):
        assert all(actual[key] == wanted[key] for key in ("name", "qargs", "width")), (
            f"Incorrect {family} noise scope"
        )
        assert close(
            channel_matrix(actual, quantum=quantum), channel_matrix(wanted, quantum=quantum)
        ), f"Incorrect {family} noise action"


def same_time(actual, expected):
    if actual is None or expected is None:
        return actual is expected
    return math.isclose(actual, expected, rel_tol=TOLERANCE, abs_tol=0)


def cairo_noise(candidate):
    codec = BACKEND_CODECS["noise_model_projection"]
    expected = codec.state(NoiseModel.from_backend(FakeCairoV2()), None)
    codec.validate(expected, {})
    actual = projection(candidate(), "noise_model_projection")
    assert all(actual[k] == expected[k] for k in ("basis", "instructions", "noisy_qubits")), (
        "Incorrect Cairo basis, noisy instructions or physical qubits"
    )
    check_channel_families(actual["quantum"], expected["quantum"], "quantum")
    check_channel_families(actual["readout"], expected["readout"], "readout")
    delay, reference = actual["delay"], expected["delay"]
    assert delay is not None and same_time(delay["dt"], reference["dt"]), (
        "Incorrect Cairo delay relaxation or sample time"
    )
    for name in ("t1", "t2"):
        assert len(delay[name]) == len(reference[name]) and all(
            same_time(a, b) for a, b in zip(delay[name], reference[name], strict=True)
        ), "Incorrect Cairo delay relaxation times"
    assert close(delay["population"], reference["population"]), (
        "Incorrect Cairo delay relaxation population"
    )


def edge_set(edges, width):
    assert type(edges) in (tuple, list), "Expected a sequence of directed backend edges"
    assert all(
        type(edge) in (tuple, list)
        and len(edge) == 2
        and all(type(qubit) is int and 0 <= qubit < width for qubit in edge)
        for edge in edges
    ), "Invalid directed backend edge"
    values = {tuple(edge) for edge in edges}
    assert len(values) == len(edges), "Unexpected duplicate backend edge"
    return values


def backend_info(candidate):
    for backend in (
        FakeCairoV2(),
        FakeManilaV2(),
        FakeKyoto(),
        fake_provider.FakeAthensV2(),
        fake_provider.FakeFractionalBackend(),
        fake_provider.FakeArmonkV2(),
        fake_provider.FakeAlmadenV2(),
    ):
        config = backend.configuration()
        result = candidate(backend.name)
        assert type(result) is dict and set(result) == {
            "num_qubits",
            "coupling_map",
            "supported_instructions",
        }, "Incorrect backend information fields"
        width = result["num_qubits"]
        assert type(width) is int and width == config.num_qubits, "Incorrect backend qubit count"
        expected_edges = config.coupling_map
        if expected_edges is None:
            assert result["coupling_map"] is None, "Backend has no coupling map"
        else:
            assert edge_set(result["coupling_map"], width) == {
                tuple(edge) for edge in expected_edges
            }, "Incorrect backend directed coupling map"
        instructions = result["supported_instructions"]
        expected_instructions = getattr(config, "supported_instructions", None)
        if expected_instructions is None:
            assert instructions is None, "Missing configured instruction names must be None"
            continue
        assert type(instructions) in (list, tuple) and all(
            type(name) is str for name in instructions
        ), "Incorrect supported instruction names"
        assert len(set(instructions)) == len(instructions), "Duplicate supported instruction names"
        assert set(instructions) == set(expected_instructions), (
            "Incorrect supported instruction set"
        )
    try:
        candidate("fake_graybench_missing_backend")
    except ValueError:
        return
    raise AssertionError("Expected ValueError for an unknown backend")


def readout_noise(candidate):
    for index, (zero, default) in enumerate(
        (
            ((0.3, 0.2), (0.02, 0.03)),
            ((0.12, 0.57), (0.09, 0.23)),
            ((0.0, 0.15), (0.22, 0.0)),
            ((1.0, 0.0), (0.0, 1.0)),
            ((0.37, 0.19), (0.37, 0.19)),
        )
    ):
        model = candidate() if index == 0 else candidate(zero, default)
        state = projection(model, "noise_model_projection")
        assert (
            state["instructions"] == ["measure"] and not state["quantum"] and state["delay"] is None
        ), "Expected measurement-only readout noise"
        scopes = [(row["qargs"], row["width"]) for row in state["readout"]]
        if zero == default and scopes == [(None, 1)]:
            rates = (default,)
            assert not state["noisy_qubits"], "Unexpected local readout positions"
        else:
            rates = (default, zero)
            assert scopes == [(None, 1), ([0], 1)] and state["noisy_qubits"] == [0], (
                "Incorrect global and local readout positions"
            )
        for row, (p01, p10) in zip(state["readout"], rates, strict=True):
            assert close(channel_matrix(row, quantum=False), [[1 - p01, p01], [p10, 1 - p10]]), (
                "Incorrect asymmetric readout probabilities"
            )


CHECKS = {
    103: operation_catalog,
    114: coupling_map,
    115: target_placements,
    124: cairo_noise,
    131: backend_info,
    135: readout_noise,
}


def check(candidate):
    if any(version(name) != pinned for name, pinned in VERSIONS.items()):
        raise RuntimeError("Expected the pinned Qiskit, Aer and local Runtime snapshots")
    assert callable(candidate), "Expected a benchmark entry point"
    CHECKS[BACKEND_TASK](candidate)
