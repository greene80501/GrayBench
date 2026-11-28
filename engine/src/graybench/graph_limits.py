"""SDK-independent graph resource contract shared by host and protected runtimes."""

from dataclasses import asdict, dataclass

from graybench.circuit_wire import WireError, fields

MIB = 1024 * 1024
STANDARD_GRAPH_PROFILE = "standard-v1"
DENSE_GRAPH_PROFILE = "dense-circuit-v1"
DENSE_GRAPH_OUTPUT_BYTES = 64 * MIB
DENSE_GRAPH_STORAGE_BYTES = 48 * MIB


@dataclass(frozen=True)
class GraphLimits:
    nodes: int = 100_000
    edges: int = 100_000
    message_bytes: int = 1_048_576
    array_bytes: int = 524_288
    matrix_bytes: int = 524_288
    depth: int = 32
    resource_profile: str = STANDARD_GRAPH_PROFILE

    def __post_init__(self):
        if type(self.resource_profile) is not str or self.resource_profile not in (
            STANDARD_GRAPH_PROFILE,
            DENSE_GRAPH_PROFILE,
        ):
            raise WireError("Unknown graph resource profile")
        dense = self.resource_profile == DENSE_GRAPH_PROFILE
        ceilings = dict(
            nodes=100_000,
            edges=100_000,
            message_bytes=DENSE_GRAPH_OUTPUT_BYTES if dense else 16 * MIB,
            array_bytes=DENSE_GRAPH_STORAGE_BYTES if dense else 16 * MIB,
            matrix_bytes=DENSE_GRAPH_STORAGE_BYTES if dense else 16 * MIB,
            depth=128,
        )
        if any(
            type(getattr(self, key)) is not int or not 1 <= getattr(self, key) <= maximum
            for key, maximum in ceilings.items()
        ):
            raise WireError("Invalid graph resource limit")

    @property
    def numeric_extent_bytes(self):
        return 16 * MIB if self.resource_profile == DENSE_GRAPH_PROFILE else 512 * 1024

    def record(self):
        record = asdict(self)
        if self.resource_profile == STANDARD_GRAPH_PROFILE:
            del record["resource_profile"]
        return record

    @classmethod
    def from_record(cls, record):
        fields(
            record,
            {"nodes", "edges", "message_bytes", "array_bytes", "matrix_bytes", "depth"}
            | _profile_fields(record),
        )
        return cls(**record)


def _profile_fields(record):
    if type(record) is dict and "resource_profile" in record:
        if record["resource_profile"] != DENSE_GRAPH_PROFILE:
            raise WireError("Invalid explicit graph resource profile")
        return {"resource_profile"}
    return set()


def transport_record(
    mode, wire_bytes, state_bytes=None, *, resource_profile=STANDARD_GRAPH_PROFILE
):
    """Freeze wire and expanded-state bounds without importing the SDK."""
    if type(mode) is not str or mode not in ("snapshot-v1", "delta-v1"):
        raise WireError("Unknown graph transport")
    state_bytes = wire_bytes if state_bytes is None else state_bytes
    GraphLimits(message_bytes=wire_bytes, resource_profile=resource_profile)
    GraphLimits(message_bytes=state_bytes, resource_profile=resource_profile)
    if mode == "snapshot-v1" and state_bytes != wire_bytes:
        raise WireError("Snapshot transport requires equal wire and state byte limits")
    record = {"mode": mode, "wire_bytes": wire_bytes, "state_bytes": state_bytes}
    if resource_profile != STANDARD_GRAPH_PROFILE:
        record["resource_profile"] = resource_profile
    return record


def validate_transport(record, *, limits=None):
    fields(record, {"mode", "wire_bytes", "state_bytes"} | _profile_fields(record))
    result = transport_record(**record)
    if limits is not None and (
        result["state_bytes"] != limits.message_bytes
        or result.get("resource_profile", STANDARD_GRAPH_PROFILE) != limits.resource_profile
    ):
        raise WireError("Graph state budget or resource profile disagrees with transport")
    return result
