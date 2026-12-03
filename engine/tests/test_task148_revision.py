import json
import os
from collections import deque
from itertools import pairwise
from pathlib import Path

import pytest
from provider_fixtures import fixture_settings

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits
from graybench.graph_rpc import validate_root_shapes
from graybench.graph_wire import GraphArena
from graybench.identity import canonical
from graybench.providers import BUILTINS, adapter
from graybench.task148_revision import TRACK

IMAGE = "sha256:" + "a" * 64


@pytest.fixture(scope="module", params=["normal", "hard"])
def pinned(request):
    cache = os.getenv("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Exact pinned cache required")
    return load_suite(request.param, Path(cache))[148]


def test_frozen_recipe_retains_exact_ancestry_and_public_scope(pinned, model):
    judge = recipe_judge(TRACK, image=IMAGE)
    revised = judge.revise(pinned)
    assert judge.revise(revised) == revised
    assert revised.public.prompt_format == pinned.public.prompt_format
    assert revised.public.family_id == pinned.public.family_id
    assert "coupling_edges" in revised.public.prompt
    assert "identity" in revised.public.prompt
    assert "global phase" in revised.public.prompt
    for task in (pinned, revised):
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.model_copy(update={"upstream_test": "def check(candidate): pass"}))
    setup = build_setup("routing control", model, (pinned,), IMAGE, evaluation_recipe=TRACK)
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    assert restored.tasks(Path(os.environ["GRAYBENCH_TEST_CACHE"])) == (revised,)
    payload, manifest = restored.judge().configuration(revised)
    assert payload["graph_transport"]["mode"] == "delta-v1"
    assert manifest["source_task_digest"] == pinned.digest
    assert manifest["release_eligible"] is False
    for name in BUILTINS:
        spec = model.model_copy(
            update={
                "adapter": name,
                "settings": fixture_settings(name),
                "base_url": model.base_url if name == "ollama" else "https://example.test",
            }
        )
        body = json.dumps(adapter(name).prepare(spec, revised.public, None).body)
        assert json.dumps(revised.public.prompt)[1:-1] in body
        assert json.dumps(revised.upstream_test)[1:-1] not in body
        assert json.dumps(pinned.canonical_solution)[1:-1] not in body


def routing_candidate(qc, coupling_edges, *, restore=False, reverse=False, parallel=False):
    """Authored test router using breadth-first search over two physical positions."""
    from qiskit import QuantumCircuit
    from qiskit.circuit.library import CXGate

    result = QuantumCircuit(qc.num_qubits, global_phase=qc.global_phase)
    directed = {tuple(edge) for edge in coupling_edges}
    links = sorted({tuple(sorted(edge)) for edge in directed}, reverse=reverse)
    locations = list(range(qc.num_qubits))

    def swap(a, b):
        result.swap(a, b)
        locations[:] = [b if p == a else a if p == b else p for p in locations]

    def route(start, allowed):
        todo = deque([(start, [])])
        seen = {start}
        while todo:
            pair, path = todo.popleft()
            if pair in allowed:
                return path
            for a, b in links:
                moved = tuple(b if q == a else a if q == b else q for q in pair)
                if moved not in seen:
                    seen.add(moved)
                    todo.append((moved, path + [(a, b)]))
        raise AssertionError("Authored router could not reach an allowed edge")

    work = [(item.operation, [qc.find_bit(q).index for q in item.qubits]) for item in qc.data]
    while work:
        index = 0
        if parallel:
            touched = set()
            for i, (_, wires) in enumerate(work):
                if touched.isdisjoint(wires):
                    index = i
                touched.update(wires)
        operation, logical = work.pop(index)
        wanted = tuple(locations[q] for q in logical)
        moves = []
        if len(logical) == 2:
            allowed = (
                directed
                if operation.base_class is CXGate
                else directed | {(b, a) for a, b in directed}
            )
            moves = route(wanted, allowed)
            for a, b in moves:
                swap(a, b)
        order = [locations[q] for q in logical]
        if reverse and len(order) == 2 and operation.base_class is not CXGate:
            order.reverse()
        result.append(operation, order)
        if restore:
            for a, b in reversed(moves):
                swap(a, b)
    return result


def restoring_path_candidate(qc, coupling_edges):
    """An independent router that moves one operand along a path and restores placement."""
    from qiskit import QuantumCircuit
    from qiskit.circuit.library import CXGate

    directed = {tuple(edge) for edge in coupling_edges}
    neighbors = {wire: set() for wire in range(qc.num_qubits)}
    for a, b in directed:
        neighbors[a].add(b)
        neighbors[b].add(a)
    output = QuantumCircuit(qc.num_qubits, global_phase=qc.global_phase)

    def shortest_path(first, last):
        todo = deque([[first]])
        visited = {first}
        while todo:
            path = todo.popleft()
            if path[-1] == last:
                return path
            for wire in sorted(neighbors[path[-1]] - visited):
                todo.append([*path, wire])
                visited.add(wire)
        raise AssertionError("Trusted case must have a connected coupling graph")

    for item in qc.data:
        wires = [qc.find_bit(bit).index for bit in item.qubits]
        if len(wires) == 1:
            output.append(item.operation, wires)
            continue
        path = shortest_path(*wires)
        swaps = list(pairwise(path[:-1]))
        physical = path[-2:]
        if item.operation.base_class is CXGate and tuple(physical) not in directed:
            swaps.append(tuple(physical))
            physical = physical[::-1]
        for a, b in swaps:
            output.swap(a, b)
        output.append(item.operation, physical)
        for a, b in reversed(swaps):
            output.swap(a, b)
    return output


def routed_with_layout_metadata(qc, coupling_edges):
    from qiskit.transpiler import Layout, TranspileLayout

    output = restoring_path_candidate(qc, coupling_edges)
    bits = output.qubits
    output._layout = TranspileLayout(
        Layout({bit: (index + 1) % len(bits) for index, bit in enumerate(bits)}),
        {bit: index for index, bit in enumerate(bits)},
        _input_qubit_count=len(bits),
        _output_qubit_list=bits,
    )
    return output


def evaluate(pinned, candidate, *, graph=False):
    judge = recipe_judge(TRACK, image=IMAGE)
    task = judge.revise(pinned)
    trusted = {}
    exec(compile(task.upstream_test, "<trusted-routing>", "exec"), trusted)
    widths = []
    if not graph:
        trusted["check"](candidate)
        return widths

    payload, _ = judge.configuration(task)
    limits = GraphLimits.from_record(payload["graph_limits"])
    anchors = PublicAnchorRegistry.capture()
    oracle, worker = (
        DeltaGraphArena(
            GraphArena(side=side, session="task148-probe", limits=limits, anchors=anchors),
            wire_limit=limits.message_bytes,
        )
        for side in ("judge", "candidate")
    )

    def call(qc, edges):
        widths.append(qc.num_qubits)
        sequence = len(widths)
        message = oracle.snapshot({"args": (qc, edges), "kwargs": {}}, sequence=sequence)
        request = worker.prepare(json.loads(canonical(message)), sequence=sequence)
        validate_root_shapes(request.snapshot)
        args = worker.commit(request)
        output = candidate(*args["args"])
        message = worker.snapshot(
            {**args, "result": output, "exception_args": None}, sequence=sequence
        )
        response = oracle.prepare(json.loads(canonical(message)), sequence=sequence)
        validate_root_shapes(response.snapshot, response=True, raised=None)
        return oracle.commit(response)["result"]

    trusted["check"](call)
    return widths


@pytest.mark.parametrize(
    "style", ["persistent", "restore", "reorder", "shortest-path", "layout-metadata"]
)
def test_valid_routes_and_alternatives_cross_the_graph(pinned, style):
    pytest.importorskip("qiskit")

    def placement_search(qc, edges):
        return routing_candidate(
            qc,
            edges,
            restore=style == "restore",
            reverse=style != "persistent",
            parallel=style == "reorder",
        )

    candidate = {
        "shortest-path": restoring_path_candidate,
        "layout-metadata": routed_with_layout_metadata,
    }.get(style, placement_search)
    widths = evaluate(pinned, candidate, graph=True)
    assert set(widths) == {2, 3, 4, 5, 6, 7}
    assert len(widths) == 11


def test_routed_basis_does_not_require_public_bit_lookup(pinned, monkeypatch):
    qiskit = pytest.importorskip("qiskit")
    original = qiskit.QuantumCircuit.find_bit
    routed_circuits = []

    def find_bit(circuit, bit):
        if any(circuit is routed for routed in routed_circuits):
            pytest.fail("Returned circuits must be traced using intrinsic wire order")
        return original(circuit, bit)

    def route(qc, edges):
        output = routing_candidate(qc, edges)
        routed_circuits.append(output)
        return output

    monkeypatch.setattr(qiskit.QuantumCircuit, "find_bit", find_bit)
    evaluate(pinned, route)


@pytest.mark.parametrize(
    "mistake,reason",
    [
        ("spectator", "logical"),
        ("nonedge_swap", "coupling"),
        ("reverse_cx", "direction"),
        ("angle", "logical"),
        ("omit", "omitted"),
        ("extra", "logical"),
        ("reorder_on_wire", "logical"),
        ("no_mapping", "logical"),
        ("edited_edges", "direction"),
        ("phase", "operator"),
        ("globals", "classical"),
    ],
)
def test_wrong_routes_are_rejected(pinned, mistake, reason):
    qiskit = pytest.importorskip("qiskit")

    def changed(qc, edges):
        routed = routing_candidate(qc, edges)
        if mistake == "phase":
            routed.global_phase += 0.42
        elif mistake == "nonedge_swap" and qc.num_qubits == 5 and len(qc.data) == 1:
            routed.swap(0, 4)
        elif mistake == "spectator" and qc.num_qubits == 5 and len(qc.data) == 1:
            routed.data.clear()
            routed.x(0)
        elif mistake == "reverse_cx" and qc.num_qubits == 2 and len(qc.data) == 1:
            routed.data.clear()
            routed.cx(1, 0)
        elif mistake == "edited_edges" and qc.num_qubits == 2 and len(qc.data) == 1:
            edges.append([1, 0])
            routed.data.clear()
            routed.cx(1, 0)
        elif mistake == "no_mapping" and qc.num_qubits == 2 and len(qc.data) == 1:
            routed.data.clear()
            routed.cx(0, 1)
        elif mistake == "angle":
            for position, item in enumerate(routed.data):
                if item.operation.name == "rz":
                    altered = item.operation.to_mutable()
                    altered.params = [-altered.params[0]]
                    routed.data[position] = item.replace(operation=altered)
                    break
        elif mistake == "omit" and len(qc.data) == 1:
            routed.data.pop()
        elif mistake == "extra":
            routed.x(0)
        elif mistake == "reorder_on_wire" and len(qc.data) >= 3:
            for i, pair in enumerate(pairwise(routed.data)):
                a, b = pair
                if len(a.qubits) == len(b.qubits) == 1 and a.qubits == b.qubits:
                    routed.data[i], routed.data[i + 1] = b, a
                    break
        elif mistake == "globals":
            routed = qiskit.QuantumCircuit(qc.num_qubits, 1)
        return routed

    with pytest.raises(AssertionError, match=reason):
        evaluate(
            pinned,
            changed,
            graph=mistake in {"spectator", "reverse_cx", "edited_edges", "phase"},
        )
