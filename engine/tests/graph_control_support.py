"""Run trusted authored fixtures across the same delta graph format as the workers."""

import json

from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits
from graybench.graph_rpc import validate_root_shapes
from graybench.graph_wire import GraphArena
from graybench.identity import canonical


def run_graph_control(task, judge, candidate):
    trusted = {}
    exec(compile(task.upstream_test, "<trusted-graph-check>", "exec"), trusted)
    payload, _ = judge.configuration(task)
    limits = GraphLimits.from_record(payload["graph_limits"])
    anchors = PublicAnchorRegistry.capture()
    oracle, worker = (
        DeltaGraphArena(
            GraphArena(side=side, session="authored-graph-control", limits=limits, anchors=anchors),
            wire_limit=limits.message_bytes,
        )
        for side in ("judge", "candidate")
    )
    calls = []

    def invoke(*args, **kwargs):
        calls.append((args, kwargs))
        sequence = len(calls)
        record = oracle.snapshot({"args": args, "kwargs": kwargs}, sequence=sequence)
        request = worker.prepare(json.loads(canonical(record)), sequence=sequence)
        validate_root_shapes(request.snapshot)
        arguments = worker.commit(request)
        result = candidate(*arguments["args"], **arguments["kwargs"])
        record = worker.snapshot(
            {**arguments, "result": result, "exception_args": None}, sequence=sequence
        )
        response = oracle.prepare(json.loads(canonical(record)), sequence=sequence)
        validate_root_shapes(response.snapshot, response=True, raised=None)
        return oracle.commit(response)["result"]

    trusted["check"](invoke)
    return calls
