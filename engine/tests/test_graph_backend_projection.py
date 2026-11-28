"""Backend projections remain bounded and immutable across graph transfers."""

from copy import deepcopy

import pytest

from graybench.circuit_wire import WireError, WireLimitError
from graybench.graph_limits import GraphLimits
from graybench.graph_wire import GraphArena
from graybench.scientific_wire import array_record


@pytest.fixture
def readout_model():
    noise = pytest.importorskip("qiskit_aer.noise")
    model = noise.NoiseModel()
    model.add_all_qubit_readout_error(noise.ReadoutError([[0.8, 0.2], [0.3, 0.7]]))
    return model


def arenas(limits=None):
    return tuple(
        GraphArena(side=side, session="backend-projection", limits=limits or GraphLimits())
        for side in ("judge", "candidate")
    )


def test_noise_projection_preserves_aliases_and_copies_updated_native_values(readout_model):
    receiver, sender = arenas()
    snapshot = sender.snapshot({"value": readout_model, "alias": readout_model}, sequence=1)
    result = receiver.commit(receiver.prepare(snapshot, sequence=1))
    view = result["value"]
    assert view is result["alias"]
    record = view.record()
    record["readout"].clear()
    assert len(view.record()["readout"]) == 1
    readout_model.reset()
    changed = sender.snapshot({"value": readout_model}, sequence=2)
    latest = receiver.commit(receiver.prepare(changed, sequence=2))["value"]
    assert latest is not view and not latest.record()["readout"]
    assert len(view.record()["readout"]) == 1


def test_invalid_readout_matrix_and_duplicate_scope_are_rejected(readout_model):
    import numpy as np

    receiver, sender = arenas()
    snapshot = sender.snapshot({"value": readout_model}, sequence=1)
    for mutation, error in (
        (array_record(np.array([[1.0, 0.01], [0.5, 0.5]])), "stochastic"),
        (array_record(np.array([[1.0, 0.0], [np.nan, np.nan]])), "noise matrix"),
    ):
        bad = deepcopy(snapshot)
        bad["nodes"][0]["state"]["readout"][0]["matrix"] = mutation
        with pytest.raises(WireError, match=error):
            receiver.prepare(bad, sequence=1)
    bad = deepcopy(snapshot)
    rows = bad["nodes"][0]["state"]["readout"]
    rows.append(rows[0])
    with pytest.raises(WireError, match="duplicate noise scope"):
        receiver.prepare(bad, sequence=1)


def test_nested_projection_retains_value_and_containers_across_calls(readout_model):
    from qiskit.transpiler import PropertySet

    from graybench.graph_anchors import PublicAnchorRegistry

    anchors = PublicAnchorRegistry.capture()
    receiver, sender = (
        GraphArena(side=side, session="nested-projection", limits=GraphLimits(), anchors=anchors)
        for side in ("judge", "candidate")
    )
    cycle = []
    properties = PropertySet()
    properties.update({"copy": readout_model, "cycle": cycle})
    native = (readout_model, properties)
    cycle.append(native)
    first = receiver.commit(
        receiver.prepare(sender.snapshot({"result": native}, sequence=1), sequence=1)
    )["result"]
    assert first is first[1]["cycle"][0] and first[0] is first[1]["copy"]
    assert type(first[1]) is PropertySet
    readout_model.reset()
    second = receiver.commit(
        receiver.prepare(sender.snapshot({"result": native}, sequence=2), sequence=2)
    )["result"]
    assert second is second[1]["cycle"][0] and second[0] is second[1]["copy"]
    assert first is not second and first[0].record()["readout"]
    assert not second[0].record()["readout"]


def test_live_graph_values_cannot_be_replaced_by_projection_snapshots(readout_model):
    _, sender = arenas()
    args = []
    sender.snapshot({"args": (args,)}, sequence=1)
    args.append(readout_model)
    with pytest.raises(WireError, match="live graph container"):
        sender.snapshot({"args": (args,)}, sequence=2)


@pytest.mark.parametrize("limit", ("array_bytes", "matrix_bytes"))
def test_inline_noise_counts_against_graph_numeric_budgets(readout_model, limit):
    _, sender = arenas(GraphLimits(**{limit: 31}))
    with pytest.raises(WireLimitError, match=f"{limit.split('_')[0]} storage"):
        sender.snapshot({"value": readout_model}, sequence=1)
