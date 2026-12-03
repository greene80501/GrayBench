"""Authored physical-state witnesses for two-qubit density judges."""

from graybench.oracle_review import Probe
from graybench.two_qubit_values import (
    CONCURRENCE_ORACLE,
    EOF_ORACLE,
    MI_ORACLE,
    TWO_QUBIT_TASK_KEYS,
)


def _diagonal(weights):
    return [
        [[weight if i == j else 0, 0] for j in range(len(weights))]
        for i, weight in enumerate(weights)
    ]


def _bell(*, other=3, amplitude=0.5, background=0, imaginary=False):
    matrix = _diagonal([background] * 4)
    matrix[0][0][0] += amplitude
    matrix[other][other][0] += amplitude
    matrix[0][other] = [0, -amplitude] if imaginary else [amplitude, 0]
    matrix[other][0] = [0, amplitude] if imaginary else [amplitude, 0]
    return matrix


_BELL = _bell()
_PHASED = _bell(imaginary=True)
_CLASSICAL = _diagonal([0.5, 0, 0, 0.5])
_PRODUCT = _diagonal([1, 0, 0, 0])
_WERNER = _bell(amplitude=0.4375, background=0.03125)
_WERNER_BELOW_HALF = _bell(amplitude=0.34375, background=0.078125)
_WRONG_TRACE = _bell(amplitude=0.65)
_INDEFINITE = _diagonal([1.25, -0.25, 0, 0])
_ASYMMETRIC = _bell()
_ASYMMETRIC[0][3] = [0, 0.5]
_WRONG_DIMENSION = (
    "wrong-dimension",
    "candidate_error",
    "One-qubit matrix",
    f"return [{_diagonal([1, 0])!r}] * 10",
)
_EMPTY = ("empty-array", "candidate_error", "Return must be nonempty", "return []")


def two_qubit_probes(source, *, oracle=None):
    expected = next(
        key for key, task in TWO_QUBIT_TASK_KEYS.items() if task == source.public.task_id
    )
    if oracle not in (None, expected):
        raise ValueError("Unknown two-qubit density oracle for controls")
    if expected == EOF_ORACLE:
        witnesses = (
            (
                "three-bell",
                "pass",
                "Three qualifying matrices are allowed",
                f"return [{_BELL!r}] * 3",
            ),
            (
                "one-phased-bell",
                "pass",
                "Local phase leaves entanglement intact",
                f"return [{_PHASED!r}]",
            ),
            (
                "mixed-and-bell",
                "pass",
                "A mixed entangled state qualifies at lower inputs",
                f"return [{_WERNER!r} if epsilon <= 0.5 else {_BELL!r}] * 2",
            ),
            (
                "product",
                "fail",
                "Zero entanglement fails positive thresholds",
                f"return [{_PRODUCT!r}]",
            ),
            (
                "bad-trace",
                "fail",
                "Scaling a Bell matrix makes it invalid before entropy is checked",
                f"return [{_WRONG_TRACE!r}]",
            ),
            (
                "indefinite",
                "fail",
                "Invalid eigenvalue despite trace one",
                f"return [{_INDEFINITE!r}]",
            ),
            (
                "concurrence-is-not-formation",
                "fail",
                "Concurrence exceeds one half but formation falls below one half",
                f"return [{_WERNER_BELOW_HALF!r} if epsilon == 0.5 else {_BELL!r}]",
            ),
            _WRONG_DIMENSION,
            _EMPTY,
        )
    elif expected == MI_ORACLE:
        witnesses = (
            (
                "three-bell",
                "pass",
                "Three qualifying matrices are allowed",
                f"return [{_BELL!r}] * 3",
            ),
            (
                "one-phased-bell",
                "pass",
                "Phase changes neither local entropy nor joint spectrum",
                f"return [{_PHASED!r}]",
            ),
            (
                "classical-and-bell",
                "pass",
                "Classical correlation can meet low thresholds",
                f"return [{_CLASSICAL!r} if epsilon < 1 else {_BELL!r}] * 2",
            ),
            (
                "equality",
                "fail",
                "One bit is not strictly greater than one bit",
                f"return [{_CLASSICAL!r} if epsilon == 1 else {_BELL!r}] * 3",
            ),
            (
                "product",
                "fail",
                "Product states have zero mutual information",
                f"return [{_PRODUCT!r}]",
            ),
            ("asymmetric", "fail", "Conjugacy required", f"return [{_ASYMMETRIC!r}]"),
            _WRONG_DIMENSION,
            _EMPTY,
        )
    else:
        witnesses = (
            (
                "basis-product",
                "pass",
                "Pure product states have zero concurrence",
                f"return [{_PRODUCT!r}] * 10",
            ),
            (
                "classical-mixture",
                "pass",
                "A correlated separable mixture",
                f"return [{_CLASSICAL!r}] * 10",
            ),
            (
                "phased-product",
                "pass",
                "Complex single-qubit amplitudes in a product state",
                f"return [{_bell(other=1, imaginary=True)!r}] * 10",
            ),
            ("bell", "fail", "Positive concurrence", f"return [{_BELL!r}] * 10"),
            ("indefinite", "fail", "Invalid density matrix", f"return [{_INDEFINITE!r}] * 10"),
            ("too-few", "candidate_error", "Public count is ten", f"return [{_PRODUCT!r}] * 9"),
            _WRONG_DIMENSION,
        )
    entry = source.public.entry_point
    argument = "" if expected == CONCURRENCE_ORACLE else "epsilon"
    return tuple(
        Probe(name, outcome, detail, f"def {entry}({argument}):\n    {body}\n")
        for name, outcome, detail, body in witnesses
    )
