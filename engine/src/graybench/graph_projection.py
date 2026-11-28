"""Shared bounded value snapshots for immutable graph projections."""

import json
from collections import defaultdict, deque
from dataclasses import dataclass

from graybench.circuit_wire import WireError, WireLimitError


@dataclass(frozen=True)
class GraphProjection:
    kind: str
    _data: bytes

    def record(self):
        return json.loads(self._data)


class ProjectionCodec:
    immutable = True

    def matches(self, value):
        if type(value) is GraphProjection:
            return value.kind == self.kind
        return self.matches_native(value)

    def state(self, value, ref):
        if type(value) is GraphProjection:
            return value.record()
        try:
            return self.capture(value)
        except (AttributeError, TypeError, ValueError, ArithmeticError) as exc:
            if isinstance(exc, WireError):
                raise
            raise WireError("Invalid native graph projection") from exc

    def snapshot_native(self, value):
        if type(value) is GraphProjection:
            return value
        state = self.state(value, None)
        self.validate(state, {})
        return self.allocate(state, {})

    def allocate(self, state, index):
        raw = json.dumps(
            state, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("ascii")
        return GraphProjection(self.kind, raw)

    def tokens(self, state):
        return ()

    def validate_update(self, previous, state):
        pass  # The graph arena compares immutable wire states before reconstruction.

    def array_bytes(self, state):
        return 0

    def matrix_refs(self, state):
        return ()


def project_roots(roots, registry, limits, live_ids):
    """Freeze projected leaves while preserving aliases in detached result containers."""
    codecs = tuple(codec for codec in registry.values() if isinstance(codec, ProjectionCodec))
    parents = defaultdict(set)
    containers = {}
    originals, snapshots = {}, {}
    pending = deque(roots.values())
    edges = 0
    while pending:
        value = pending.popleft()
        if type(value) in (str, bytes, int, float, complex, bool, type(None), GraphProjection):
            continue
        key = id(value)
        if key in originals:
            continue
        originals[key] = value
        if len(originals) > limits.nodes:
            raise WireLimitError("Projection graph exceeds node limit")
        kind = type(value)
        if kind is not dict and isinstance(value, dict) and registry["property_set"].matches(value):
            if vars(value):
                raise WireError("PropertySet instance attributes require a graph codec")
            kind = dict
        if (
            kind is not list
            and isinstance(value, list)
            and registry["qiskit_frozen_list"].matches(value)
        ):
            kind = list
        if kind in (tuple, list, dict):
            containers[key] = kind
            size = len(value) * (2 if kind is dict else 1)
            edges += size
            if edges > limits.edges:
                raise WireLimitError("Projection graph exceeds edge limit")
            children = (item for pair in value.items() for item in pair) if kind is dict else value
            for child in children:
                parents[id(child)].add(key)
                pending.append(child)
        else:
            for codec in codecs:
                if codec.matches_native(value):
                    snapshots[key] = codec.snapshot_native(value)
                    break
    if not snapshots:
        return roots
    affected = set(snapshots)
    pending = deque(snapshots)
    while pending:
        for owner in parents[pending.popleft()] - affected:
            affected.add(owner)
            pending.append(owner)
    if any(key in live_ids for key in affected):
        raise WireError("A native projection cannot replace a member of a live graph container")
    for key in affected - snapshots.keys():
        if containers[key] in (dict, list):
            snapshots[key] = type(originals[key])()

    def resolve(value, depth=0):
        key = id(value)
        if key not in affected:
            return value
        if key not in snapshots:
            if depth > limits.depth:
                raise WireLimitError("Projection tuple nesting exceeds depth limit")
            snapshots[key] = tuple(resolve(child, depth + 1) for child in value)
        return snapshots[key]

    for key in affected:
        source = originals[key]
        kind = containers.get(key)
        if kind is list:
            list.extend(snapshots[key], (resolve(child) for child in source))
        elif kind is dict:
            if any(id(name) in affected for name in source):
                raise WireError("A graph projection cannot be used as a dictionary key")
            dict.update(snapshots[key], ((name, resolve(child)) for name, child in source.items()))
    return {name: resolve(value) for name, value in roots.items()}
