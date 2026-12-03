"""Authored witnesses for the three independent one-qubit state metrics."""

from graybench.one_qubit_values import (
    ENTROPY_ORACLE,
    FIDELITY_ORACLE,
    PURITY_ORACLE,
    QUBIT_TASK_KEYS,
)
from graybench.oracle_review import Probe

TWO_QUBIT_DENSITY = "return [[[[int(i == j == 0), 0] for j in range(4)] for i in range(4)]] * 10"
CONTROLS = {
    ENTROPY_ORACLE: (
        (
            "pure",
            "pass",
            "Pure state at all tolerances",
            "return [[[[1,0],[0,0]],[[0,0],[0,0]]]] * 10",
        ),
        (
            "adaptive",
            "pass",
            "A valid mixed state that meets each supplied tolerance",
            "p = epsilon**2 / 32\n    return [[[[1-p,0],[0,0]],[[0,0],[p,0]]]] * 10",
        ),
        (
            "reused-return-buffer",
            "pass",
            "Each call's value is valid even when the candidate reuses its storage",
            "global buffer\n"
            "    if 'buffer' not in globals(): buffer = [[[1,0],[0,0]],[[0,0],[0,0]]]\n"
            "    p = epsilon**2 / 32\n"
            "    buffer[0][0][0], buffer[1][1][0] = 1-p, p\n"
            "    return [buffer] * 10",
        ),
        (
            "tolerance-blind",
            "fail",
            "Pinned native false pass at epsilon 0.01",
            "return [[[[0.9996,0],[0,0]],[[0,0],[0.0004,0]]]] * 10",
        ),
        (
            "entropy-boundary",
            "fail",
            "Mixed state entropy equals the upper tolerance of one bit",
            "p = 0.5 if epsilon == 1 else 1\n    return [[[[p,0],[0,0]],[[0,0],[1-p,0]]]] * 10",
        ),
        (
            "non-hermitian",
            "fail",
            "The off-diagonal components are not conjugate",
            "return [[[[0.5,0],[0,0.2]],[[0,0.2],[0.5,0]]]] * 10",
        ),
        ("two-qubit", "candidate_error", "A four-by-four density matrix", TWO_QUBIT_DENSITY),
    ),
    PURITY_ORACLE: (
        ("pure", "pass", "A pure one-qubit state", "return [[[[1,0],[0,0]],[[0,0],[0,0]]]] * 10"),
        (
            "mixed-coherent",
            "pass",
            "A mixed state with nonzero imaginary coherence",
            "return [[[[0.5,0],[0,0.125]],[[0,-0.125],[0.5,0]]]] * 10",
        ),
        (
            "above-half",
            "pass",
            "Strictly above the boundary even when the displayed purity rounds to one half",
            "d = 2**-40\n    return [[[[0.5+d,0],[0,0]],[[0,0],[0.5-d,0]]]] * 10",
        ),
        (
            "maximally-mixed",
            "fail",
            "Pinned native false pass at purity one half",
            "return [[[[0.5,0],[0,0]],[[0,0],[0.5,0]]]] * 10",
        ),
        (
            "bad-trace",
            "fail",
            "Trace differs from one",
            "return [[[[0.7,0],[0,0]],[[0,0],[0.7,0]]]] * 10",
        ),
        (
            "negative-eigenvalue",
            "fail",
            "Hermitian trace one does not make this matrix positive",
            "return [[[[1,0],[0.2,0]],[[0.2,0],[0,0]]]] * 10",
        ),
        ("two-qubit", "candidate_error", "Pinned native dimensional false pass", TWO_QUBIT_DENSITY),
    ),
    FIDELITY_ORACLE: (
        (
            "same-state",
            "pass",
            "Repeated identical valid pairs",
            "return [[[[1,0],[0,0]],[[1,0],[0,0]]]] * 10",
        ),
        (
            "global-phase",
            "pass",
            "A quarter-turn of global phase preserves fidelity",
            "return [[[[1,0],[0,0]],[[0,1],[0,0]]]] * 10",
        ),
        (
            "distinct",
            "pass",
            "Distinct states with fidelity fifteen sixteenths",
            "return [[[[1,0],[0,0]],[[15**0.5 / 4,0],[0.25,0]]]] * 10",
        ),
        (
            "equality",
            "fail",
            "Exact ratio nine tenths after normalization",
            "y = 0.3162277660168379\n    return [[[[1,0],[0,0]],[[3*y,0],[y,0]]]] * 10",
        ),
        (
            "orthogonal",
            "fail",
            "Normalized orthogonal states",
            "return [[[[1,0],[0,0]],[[0,0],[1,0]]]] * 10",
        ),
        (
            "unnormalized",
            "fail",
            "The second state's squared norm is four",
            "return [[[[1,0],[0,0]],[[2,0],[0,0]]]] * 10",
        ),
        (
            "two-qubit",
            "candidate_error",
            "Pinned native dimensional false pass",
            "state = [[1,0],[0,0],[0,0],[0,0]]\n    return [[state, state]] * 10",
        ),
    ),
}


def qubit_probes(source, *, oracle=None):
    expected = next(key for key, task in QUBIT_TASK_KEYS.items() if task == source.public.task_id)
    if oracle not in (None, expected):
        raise ValueError("Unknown one-qubit dataset oracle for controls")
    argument = "epsilon" if expected == ENTROPY_ORACLE else ""
    definition = f"def {source.public.entry_point}({argument}):"
    return tuple(
        Probe(name, outcome, reason, f"{definition}\n    {body}\n")
        for name, outcome, reason, body in CONTROLS[expected]
    )
