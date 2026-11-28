"""Small JSON observation contract shared by the trusted worker and replay."""

BELL_SHOTS = "task14-ordered-bell-shots-v1"
POLICY_FIELD = "trusted_observation_policy"
OBSERVATION_FIELD = "trusted_observation"


def validate_observation(policy, outcome, evidence):
    if policy not in (None, BELL_SHOTS):
        raise ValueError("Unknown trusted observation policy")
    if policy is None or outcome != "pass":
        if OBSERVATION_FIELD in evidence:
            raise ValueError("Unexpected trusted observation")
        return
    observation = evidence.get(OBSERVATION_FIELD)
    if (
        type(evidence.get("calls")) is not int
        or evidence["calls"] != 1
        or type(observation) is not dict
        or set(observation) != {"schema", "samples"}
        or observation["schema"] != BELL_SHOTS
    ):
        raise ValueError("Missing or invalid trusted Bell shot observation")
    samples = observation["samples"]
    if (
        type(samples) is not list
        or len(samples) != 100
        or any(type(shot) is not str or shot not in ("00", "11") for shot in samples)
    ):
        raise ValueError("Invalid samples in trusted Bell shot observation")


def observe_check_return(policy, result, calls):
    if policy is None:
        return {}
    evidence = {OBSERVATION_FIELD: {"schema": policy, "samples": result}}
    validate_observation(policy, "pass", {**evidence, "calls": calls})
    return evidence
