"""Small JSON observation contract shared by the trusted worker and replay."""

BELL_SHOTS = "task14-ordered-bell-shots-v1"
BV_SHOTS = "qhe37-bv-shots-v1"
READOUT_SHOTS = "qhe75-readout-shots-v1"
BOUND_POLICIES = (BV_SHOTS, READOUT_SHOTS)
POLICIES = (BELL_SHOTS, *BOUND_POLICIES)
POLICY_FIELD = "trusted_observation_policy"
OBSERVATION_FIELD = "trusted_observation"
BV_SECRETS = tuple(f"{i:0{n}b}" for n in range(1, 5) for i in range(1 << n))
READOUT_LAYOUTS = (
    {"flag": (0,), "out": (1, 2)},
    {"flag": (0,), "out": (1, 2)},
    *({"readout": tuple(range(n))} for n in range(1, 10)),
    {"alpha": (2, 0), "beta": (1,)},
)


def _valid_readout(record, layout):
    if type(record) is not dict or set(record) != {"bits_by_index", "register_bitstrings"}:
        return False
    bits, registers = record["bits_by_index"], record["register_bitstrings"]
    if (
        type(bits) is not str
        or len(bits) != sum(map(len, layout.values()))
        or type(registers) is not dict
        or registers.keys() != layout.keys()
    ):
        return False
    return all(
        type(registers[name]) is str
        and len(registers[name]) == len(indices)
        and set(registers[name]) <= {"0", "1"}
        and registers[name] == "".join(bits[index] for index in reversed(indices))
        for name, indices in layout.items()
    )


def _valid_exchange(record):
    return (
        type(record) is dict
        and record.keys() == {"call", "response"}
        and all(
            type(value) is str and len(value) == 64 and set(value) <= set("0123456789abcdef")
            for value in record.values()
        )
    )


def validate_observation(policy, outcome, evidence):
    if policy is not None and policy not in POLICIES:
        raise ValueError("Unknown trusted observation policy")
    if policy is None or outcome != "pass":
        if OBSERVATION_FIELD in evidence:
            raise ValueError("Unexpected trusted observation")
        return
    observation = evidence.get(OBSERVATION_FIELD)
    fields = {"schema", "samples"}
    if policy in BOUND_POLICIES:
        fields.add("exchanges")
    if (
        type(evidence.get("calls")) is not int
        or type(observation) is not dict
        or observation.keys() != fields
        or observation["schema"] != policy
    ):
        raise ValueError("Missing or invalid trusted shot observation")
    samples = observation["samples"]
    if type(samples) is not list:
        raise ValueError("Invalid samples in trusted shot observation")
    calls = evidence["calls"]
    if policy in BOUND_POLICIES:
        exchanges = observation["exchanges"]
        if (
            type(exchanges) is not list
            or len(exchanges) != calls
            or not all(_valid_exchange(record) for record in exchanges)
        ):
            raise ValueError("Invalid trusted observation exchange identities")
    if policy == BELL_SHOTS:
        valid = (
            calls == 1
            and len(samples) == 100
            and all(type(shot) is str and shot in ("00", "11") for shot in samples)
        )
    elif policy == BV_SHOTS:
        valid = (
            calls == 1 + 2 * len(BV_SECRETS)
            and len(samples) == 1 + len(BV_SECRETS)
            and samples[0] in ("10", "11")
            and tuple(samples[1:]) == BV_SECRETS
        )
    else:
        valid = (
            calls == len(samples) == len(READOUT_LAYOUTS)
            and all(
                _valid_readout(record, layout)
                for record, layout in zip(samples, READOUT_LAYOUTS, strict=True)
            )
            and samples[0]["bits_by_index"] != samples[1]["bits_by_index"]
        )
    if not valid:
        raise ValueError("Invalid samples in trusted shot observation")


def observe_check_return(policy, result, calls, exchanges=()):
    if policy is None:
        return {}
    observation = {"schema": policy, "samples": result}
    if policy in BOUND_POLICIES:
        observation["exchanges"] = list(exchanges)
    evidence = {OBSERVATION_FIELD: observation}
    validate_observation(policy, "pass", {**evidence, "calls": calls})
    return evidence
