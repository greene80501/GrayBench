"""Trusted checks for Bell observables and the data visible in native figures."""

import re
from importlib.metadata import version
from numbers import Real

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator, Pauli, Statevector
from qiskit.transpiler import TranspileLayout
from qiskit_ibm_runtime.fake_provider import FakeAthensV2, FakeBelemV2, FakeManilaV2

from graybench.graph_projection import GraphProjection

VISUAL_TASK = None
ATOL = 1e-9
BINARY = ("00", "01", "10", "11")
PAULI_LABELS = ("II", "XX", "YY", "ZZ")
DEVICES = {"fake_belem": FakeBelemV2, "fake_manila": FakeManilaV2}


def close(actual, expected):
    return np.allclose(actual, expected, atol=ATOL, rtol=0)


def figure(result):
    assert type(result) is GraphProjection and result.kind == "figure_projection", (
        "Expected a matplotlib Figure"
    )
    view = result.record()
    assert view["visible"], "Expected a visible matplotlib Figure"
    return view


def ticks(axis, key, expected, *, partial=False):
    labels = axis[key]
    names = [name for name, _ in labels]
    locs = {loc for _, loc in labels}
    assert len(names) == len(set(names)) == len(locs), "Ambiguous plot category labels"
    assert bool(names) and (
        set(names) <= set(expected) if partial else set(names) == set(expected)
    ), "Incorrect plot category labels"
    return sorted(labels, key=lambda datum: datum[1])


def category(start, stop, labels):
    """Match an artist to the unique tick cell containing its full span."""
    lo, hi = sorted((start, stop))
    midpoint = lo + (hi - lo) / 2
    cell = min(range(len(labels)), key=lambda index: abs(labels[index][1] - midpoint))
    name, center = labels[cell]
    if cell:
        separator = (labels[cell - 1][1] + center) / 2
        assert lo >= separator - ATOL, "Plot artist overlaps a neighboring category"
    if cell + 1 < len(labels):
        separator = (labels[cell + 1][1] + center) / 2
        assert hi <= separator + ATOL, "Plot artist overlaps a neighboring category"
    return name


def histograms(candidate):
    groups = {"phi_plus", "phi_minus"}
    for supplied in (None, "X", "Y", "Z"):
        basis = supplied or "Z"
        if supplied is None:
            visual = candidate()
        elif supplied == "Z":
            visual = candidate(basis=basis)
        else:
            visual = candidate(basis)
        view = figure(visual)
        assert len(view["axes"]) == 1, "Expected one histogram axis"
        axis = view["axes"][0]
        assert axis["visible"] and axis["kind"] == "2d" and not axis["other"], (
            "Expected a visible histogram of Matplotlib bars"
        )
        swatches = dict(axis["legend"])
        assert (
            len(axis["legend"]) == 2
            and set(swatches) == groups
            and len(set(swatches.values())) == 2
        ), "Incorrect Bell histogram legend"
        labels = ticks(axis, "xticks", BINARY, partial=True)
        totals = {group: {} for group in groups}
        occupied = {key: [] for key in BINARY}
        current = None
        for container in axis["bars"]:
            if not container["label"].startswith("_"):
                current = container["label"]
            assert current in totals and container["orientation"] == "vertical", (
                "Incorrect histogram data series"
            )
            for style, x, y, w, h, visible in container["rows"]:
                assert close(y, 0) and w > 0 and 0 <= h <= 1e12, "Invalid histogram bar extent"
                assert visible or close(h, 0), "Expected a visible histogram bar"
                outcome = category(x, x + w, labels)
                assert outcome not in totals[current], "Duplicate histogram outcome bar"
                if not close(h, 0):
                    assert style == swatches[current], "Histogram legend identifies the wrong bars"
                    assert all(
                        min(x + w, end) - max(x, start) <= ATOL for start, end in occupied[outcome]
                    ), "Histogram series bars overlap"
                    occupied[outcome].append((x, x + w))
                totals[current][outcome] = h
        for group, table in totals.items():
            total = sum(table.values())
            assert total > 0, "Empty Bell histogram series"
            probabilities = [table.get(key, 0.0) / total for key in BINARY]
            even = basis != ("Y" if group == "phi_plus" else "X")
            expected = [0.5, 0, 0, 0.5] if even else [0, 0.5, 0.5, 0]
            assert close(probabilities, expected), "Incorrect Bell histogram probabilities"


def panel_roles(axes, names, *, prefix=False, description):
    panels = {}
    for axis in axes:
        titles = {title.partition(" ")[0] if prefix else title for title in axis["titles"]}
        roles = titles & names
        assert len(roles) == 1, description
        role = roles.pop()
        assert role not in panels, description
        panels[role] = axis
    assert panels.keys() == names, description
    return panels


def cities(candidate):
    for supplied in (None, np.pi / 2, -2.1, np.pi):
        phase = 0 if supplied is None else float(supplied)
        if supplied is None:
            visual = candidate()
        elif supplied == np.pi:
            visual = candidate(phase=phase)
        else:
            visual = candidate(phase)
        view = figure(visual)
        axes = view["axes"]
        assert len(axes) == 2 and all(
            axis["kind"] == "3d" and axis["visible"] and not axis["other"] for axis in axes
        ), "Expected real and imaginary 3D density panels"
        labelled = panel_roles(
            axes, {"Real", "Imaginary"}, prefix=True, description="Incorrect density panel labels"
        )
        state = np.array([1, 0, 0, np.exp(1j * phase)]) / np.sqrt(2)
        rho = np.outer(state, state.conjugate())
        for name, reference in (("Real", rho.real), ("Imaginary", rho.imag)):
            axis = labelled[name]
            xlabels = ticks(axis, "xticks", BINARY)
            ylabels = ticks(axis, "yticks", BINARY)
            observed = np.zeros((4, 4))
            visited = set()
            for x0, x1, y0, y1, z0, z1, visible in axis["boxes"]:
                assert x0 < x1 and y0 < y1 and (close(z0, 0) or close(z1, 0)), (
                    "Invalid zero-based density bar"
                )
                row = BINARY.index(category(y0, y1, ylabels))
                col = BINARY.index(category(x0, x1, xlabels))
                assert (row, col) not in visited, "Duplicate density matrix bar"
                height = z1 if abs(z1) > abs(z0) else z0
                assert visible or close(height, 0), "Expected a visible density matrix bar"
                visited.add((row, col))
                observed[row, col] = height
            assert close(observed, reference), "Incorrect plotted density matrix"


def device_edges(backend):
    return set(map(tuple, backend.coupling_map.get_edges()))


def device_map(axis, backend, physical=()):
    assert axis["visible"] and axis["kind"] == "2d" and not axis["other"] and not axis["bars"], (
        "Expected a visible device diagram"
    )
    names = {f"q{index}": index for index in range(backend.num_qubits)}
    for logical, index in enumerate(physical):
        del names[f"q{index}"]
        names[f"q{index} / logical {logical}"] = index
    points = {}
    for text, x, y in axis["text"]:
        if re.match(r"^q[0-9]+(?:\b|$)", text):
            assert text in names and names[text] not in points, "Incorrect device node label"
            assert not any(close((x, y), known) for known in points.values()), "Overlapping nodes"
            points[names[text]] = (x, y)
    assert len(points) == backend.num_qubits, "Missing physical or logical device nodes"
    edges = []
    for line in axis["lines"]:
        assert line["visible"] and len(line["points"]) == 2, "Incorrect visible device edges"
        ends = []
        for point in line["points"]:
            candidates = [index for index, location in points.items() if close(location, point)]
            assert len(candidates) == 1, "Device edges must join labelled physical qubits"
            ends.extend(candidates)
        edges.append(tuple(sorted(ends)))
    expected = {tuple(sorted(edge)) for edge in device_edges(backend)}
    assert len(edges) == len(expected) and set(edges) == expected, "Incorrect plotted device edges"


def bell():
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
    return circuit


def athens_layout(candidate):
    backend = FakeAthensV2()
    pairs = sorted(device_edges(backend) - {(0, 1)})
    for supplied in (None, *pairs, (0, 1)):
        physical = (0, 1) if supplied is None else supplied
        if supplied is None:
            result = candidate()
        elif supplied == (0, 1):
            result = candidate(physical=physical)
        else:
            result = candidate(physical)
        assert type(result) in (tuple, list) and len(result) == 2, (
            "Return the transpiled circuit and figure"
        )
        circuit, visual = result
        assert type(circuit) is QuantumCircuit and type(circuit.layout) is TranspileLayout, (
            "Expected the transpiled circuit and its layout"
        )
        assert (
            circuit.num_qubits == backend.num_qubits
            and not circuit.num_clbits
            and not circuit.num_parameters
            and len(circuit.data) <= 32
        ), "Incorrect bounded Athens transpiled circuit"
        assert all(
            tuple(indices(filter_ancillas=True)) == physical
            for indices in (circuit.layout.initial_index_layout, circuit.layout.final_index_layout)
        ), "Incorrect initial or final logical placement"
        data = circuit._data
        indices = {bit: index for index, bit in enumerate(data.qubits)}
        for item in data:
            wires = tuple(indices[bit] for bit in item.qubits)
            assert (
                item.is_standard_gate()
                and len(wires) in (1, 2)
                and backend.target.instruction_supported(operation_name=item.name, qargs=wires)
            ), "Incorrect instruction or direction for the Athens target"
        expected = QuantumCircuit(backend.num_qubits)
        expected.h(physical[0])
        expected.cx(*physical)
        action = Operator.from_circuit(circuit, ignore_set_layout=True)
        assert action.equiv(Operator(expected), atol=ATOL, rtol=0), (
            "Incorrect physical Bell circuit action"
        )
        view = figure(visual)
        assert len(view["axes"]) == 1, "Expected one physical layout diagram"
        device_map(view["axes"][0], backend, physical)


def expectations(candidate):
    plus, minus, psi, unbalanced, complex_phase, product = (bell() for _ in range(6))
    minus.z(0)
    psi.x(1)
    unbalanced = QuantumCircuit(2)
    unbalanced.ry(0.9, 0)
    unbalanced.cx(0, 1)
    unbalanced.p(0.73, 0)
    complex_phase.s(0)
    product = QuantumCircuit(2)
    product.rx(0.4, 0)
    for index, circuit in enumerate((plus, minus, psi, unbalanced, complex_phase, product)):
        state = Statevector.from_instruction(circuit)
        expected = [float(state.expectation_value(Pauli(label)).real) for label in PAULI_LABELS]
        if index == 0:
            actual = candidate()
        elif index == 5:
            actual = candidate(circuit=circuit)
        else:
            actual = candidate(circuit)
        if type(actual) is np.ndarray:
            assert actual.shape == (4,), "Expected four real expectations in II, XX, YY, ZZ order"
        assert (
            type(actual) in (tuple, list, np.ndarray)
            and len(actual) == 4
            and all(
                isinstance(item, Real)
                and not isinstance(item, (bool, np.bool_))
                and np.isfinite(item)
                for item in actual
            )
        ), "Expected four real expectations in II, XX, YY, ZZ order"
        assert close(actual, expected), "Incorrect individual Pauli expectation"


def error_values(backend):
    data = {
        "Single-qubit gate error (%)": {},
        "Two-qubit gate error (%)": {},
        "Readout error (%)": {},
    }
    categories = {
        "Single-qubit gate error (%)": [(q,) for q in range(backend.num_qubits)],
        "Two-qubit gate error (%)": device_edges(backend),
        "Readout error (%)": [(q,) for q in range(backend.num_qubits)],
    }
    for title, wires in categories.items():
        for qargs in wires:
            options = [
                properties[qargs].error
                for name, properties in backend.target.items()
                if (name == "measure") == title.startswith("Readout")
                and qargs in properties
                and properties[qargs] is not None
                and properties[qargs].error is not None
            ]
            label = "->".join(f"q{index}" for index in qargs)
            data[title][label] = 100 * max(options, default=0)
    return data


def calibration_map(candidate):
    for supplied in (None, "fake_manila", "fake_belem"):
        backend = DEVICES[supplied or "fake_belem"]()
        if supplied is None:
            visual = candidate()
        elif supplied == "fake_belem":
            visual = candidate(backend_name=supplied)
        else:
            visual = candidate(supplied)
        view = figure(visual)
        assert view["title"] == f"{backend.name} Error Map", "Incorrect device title"
        expected = error_values(backend)
        panels = panel_roles(
            view["axes"], {"Device", *expected}, description="Incorrect calibration panels"
        )
        device_map(panels["Device"], backend)
        for role, values in expected.items():
            axis = panels[role]
            assert axis["visible"] and axis["kind"] == "2d" and not axis["other"]
            labels = ticks(axis, "yticks", values)
            actual = {}
            for group in axis["bars"]:
                assert group["orientation"] == "horizontal", "Expected horizontal calibration bars"
                for _, x, y, w, h, visible in group["rows"]:
                    assert close(x, 0) and h > 0 and 0 <= w <= 100, "Invalid calibration bar"
                    assert visible or close(w, 0), "Expected a visible calibration bar"
                    label = category(y, y + h, labels)
                    assert label not in actual, "Duplicate calibration value"
                    actual[label] = w
            assert set(actual) == set(values) and all(
                close(actual[name], reference) for name, reference in values.items()
            ), "Incorrect plotted calibration value"


CHECKS = {
    28: histograms,
    29: athens_layout,
    30: cities,
    32: expectations,
    123: calibration_map,
}


def check(candidate):
    if any(
        version(k) != v
        for k, v in {
            "qiskit": "2.4.2",
            "qiskit-ibm-runtime": "0.45.0",
            "matplotlib": "3.10.1",
        }.items()
    ):
        raise RuntimeError("Expected the pinned plotting and Qiskit runtime")
    assert callable(candidate), "Expected a benchmark entry point"
    CHECKS[VISUAL_TASK](candidate)
