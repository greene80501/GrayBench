"""Physical-state validation and versioned metrics for two-qubit value tasks."""

import math
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction

from graybench.one_qubit_values import STATE_TOLERANCE
from graybench.protected_value_contract import (
    ValueCall,
    ValueShape,
    validate_value,
    value_check_outcome,
)

EOF_ORACLE = "task137-two-qubit-formation-values-v1"
MI_ORACLE = "task138-two-qubit-mutual-information-values-v1"
CONCURRENCE_ORACLE = "task144-two-qubit-concurrence-values-v1"
TWO_QUBIT_TASK_KEYS = {
    EOF_ORACLE: "qiskitHumanEval/137",
    MI_ORACLE: "qiskitHumanEval/138",
    CONCURRENCE_ORACLE: "qiskitHumanEval/144",
}
NUMPY_VERSION = "2.2.4"
METRIC_RESOLUTION = Decimal("0.000001")
GUARDS = {
    EOF_ORACLE: Decimal("0.0000002"),
    MI_ORACLE: Decimal("0.0000000001"),
    CONCURRENCE_ORACLE: Decimal("0.0000002"),
}
EPSILON_SHAPES = {
    EOF_ORACLE: ValueShape(kind="number", minimum=0, maximum=1),
    MI_ORACLE: ValueShape(kind="number", minimum=0, maximum=math.nextafter(2.0, 0.0)),
}
_COMPONENT = ValueShape(kind="number", minimum=-2, maximum=2)
_PAIR = ValueShape(kind="array", item=_COMPONENT, min_items=2, max_items=2)
_ROW = ValueShape(kind="array", item=_PAIR, min_items=4, max_items=4)
_MATRIX = ValueShape(kind="array", item=_ROW, min_items=4, max_items=4)
DENSITY_DATASET = ValueShape(kind="array", item=_MATRIX, min_items=1, max_items=32)
TEN_DENSITIES = ValueShape(kind="array", item=_MATRIX, min_items=10, max_items=10)


def _require_numpy():
    try:
        import numpy as np
    except ImportError as error:
        raise ValueError(
            "Two-qubit metrics require the locked qiskit extra for host NumPy"
        ) from error
    if np.__version__ != NUMPY_VERSION:
        raise ValueError(f"Two-qubit metrics require NumPy {NUMPY_VERSION}, found {np.__version__}")
    return np


def numerical_policy(oracle):
    np = _require_numpy()
    return {
        "numpy": np.__version__,
        "metric_resolution": str(METRIC_RESOLUTION),
        "rounding": "ties_to_even",
        "comparison_guard": str(GUARDS[oracle]),
        "state_validity_tolerance": str(STATE_TOLERANCE),
    }


def two_qubit_calls(oracle):
    if oracle == CONCURRENCE_ORACLE:
        return (("dataset", ValueCall()),)
    thresholds = {
        EOF_ORACLE: (0, 0.1, 0.5, 0.9, 1),
        MI_ORACLE: (0, 0.1, 0.5, 1, 1.5, 1.99),
    }[oracle]
    return tuple((f"epsilon-{value}", ValueCall(args=(value,))) for value in thresholds)


def _is_real_psd(matrix):
    """Check a symmetric rational matrix by exact Schur complements."""
    size = len(matrix)
    for i in range(size):
        pivot = matrix[i][i]
        if pivot < 0 or (pivot == 0 and any(matrix[i][i + 1 :])):
            return False
        if pivot == 0:
            continue
        for j in range(i + 1, size):
            scale = matrix[j][i] / pivot
            for k in range(j, size):
                entry = matrix[j][k] - scale * matrix[i][k]
                matrix[j][k] = matrix[k][j] = entry
    return True


def _density(np, value):
    reals = [[Fraction(pair[0]) for pair in row] for row in value]
    imags = [[Fraction(pair[1]) for pair in row] for row in value]
    trace = sum(reals[i][i] for i in range(4))
    if abs(trace - 1) > STATE_TOLERANCE:
        raise ValueError("density_trace")
    if any(
        abs(imags[i][i]) > STATE_TOLERANCE
        or any(
            abs(reals[i][j] - reals[j][i]) > STATE_TOLERANCE
            or abs(imags[i][j] + imags[j][i]) > STATE_TOLERANCE
            for j in range(i + 1, 4)
        )
        for i in range(4)
    ):
        raise ValueError("density_hermiticity")
    real = [[(reals[i][j] + reals[j][i]) / (2 * trace) for j in range(4)] for i in range(4)]
    imag = [[(imags[i][j] - imags[j][i]) / (2 * trace) for j in range(4)] for i in range(4)]
    shifted = [
        [entry + STATE_TOLERANCE if i == j else entry for j, entry in enumerate(row)]
        for i, row in enumerate(real)
    ]
    # A complex Hermitian matrix A+iB is PSD iff its real form
    # [[A,-B],[B,A]] is PSD. The shift tests the announced eigenvalue floor.
    block = [row + [-entry for entry in imag[i]] for i, row in enumerate(shifted)]
    block.extend(imag[i] + row for i, row in enumerate(shifted))
    if not _is_real_psd(block):
        raise ValueError("density_negative_eigenvalue")
    return np.array(
        [[complex(real[i][j], imag[i][j]) for j in range(4)] for i in range(4)],
        dtype=np.complex128,
    )


def _normalized_probabilities(np, values):
    clipped = np.maximum(values, 0)
    return clipped / math.fsum(clipped)


def _entropy(probabilities):
    return math.fsum(-p * math.log2(p) for p in probabilities if p > 0)


def _measured_metric(np, oracle, matrix):
    eigenvalues, eigenvectors = np.linalg.eigh(matrix)
    spectrum = _normalized_probabilities(np, eigenvalues)
    factor = eigenvectors * np.sqrt(spectrum)
    if oracle == MI_ORACLE:
        tensor = (factor @ factor.conj().T).reshape(2, 2, 2, 2)
        reduced = (np.trace(tensor, axis1=0, axis2=2), np.trace(tensor, axis1=1, axis2=3))
        entropies = [
            _entropy(_normalized_probabilities(np, np.linalg.eigvalsh(state))) for state in reduced
        ]
        return math.fsum((*entropies, -_entropy(spectrum)))

    # With rho = A A† the spin-flip overlap A† (Y⊗Y) A* has singular
    # values equal to the square roots in Wootters' concurrence formula.
    spin_flip = np.array([[0, 0, 0, -1], [0, 0, 1, 0], [0, 1, 0, 0], [-1, 0, 0, 0]])
    singular = np.linalg.svd(factor.conj().T @ spin_flip @ factor.conj(), compute_uv=False)
    concurrence = min(1.0, max(0.0, math.fsum((singular[0], *(-singular[1:])))))
    if oracle == CONCURRENCE_ORACLE:
        return concurrence
    square = concurrence**2
    low = square / (2 * (1 + math.sqrt(1 - square)))
    return _entropy((low, 1 - low))


def metric_decision(oracle, measured, epsilon):
    """Apply the public definition to each end of the numerical guard."""
    guard = GUARDS[oracle]
    ceiling = Decimal(2 if oracle == MI_ORACLE else 1)
    if not math.isfinite(measured):
        return {"passed": False, "unresolved": True, "reason": "nonfinite_metric"}
    with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)):
        raw = Decimal(str(measured))
        if raw < -guard or raw > ceiling + guard:
            return {"passed": False, "unresolved": True, "reason": "metric_beyond_physical_range"}
        bounded = max(Decimal(0), min(ceiling, raw))
        low = max(Decimal(0), bounded - guard).quantize(METRIC_RESOLUTION)
        high = min(ceiling, bounded + guard).quantize(METRIC_RESOLUTION)
        threshold = Decimal(0) if epsilon is None else Decimal(str(epsilon))

        def passes(value):
            if oracle == EOF_ORACLE:
                return value >= threshold
            if oracle == MI_ORACLE:
                return value > threshold
            return value == 0

        low_passed, high_passed = passes(low), passes(high)
        evidence = {
            "measured_metric": float(measured),
            "metric": str(bounded.quantize(METRIC_RESOLUTION)),
            "decision_range": [str(low), str(high)],
            "passed": low_passed and high_passed,
        }
        if low_passed != high_passed:
            evidence.update(unresolved=True, reason="metric_boundary_unresolved")
        return evidence


def check_density_dataset(oracle, values, *, epsilon=None):
    if oracle not in TWO_QUBIT_TASK_KEYS:
        raise ValueError("Unknown two-qubit oracle")
    try:
        validate_value(values, TEN_DENSITIES if oracle == CONCURRENCE_ORACLE else DENSITY_DATASET)
        if oracle in EPSILON_SHAPES:
            validate_value(epsilon, EPSILON_SHAPES[oracle])
    except ValueError:
        return {"passed": False, "reason": "invalid_array_or_epsilon"}
    np = _require_numpy()
    checks = []
    for value in values:
        try:
            matrix = _density(np, value)
        except ValueError as error:
            checks.append({"passed": False, "reason": str(error)})
            continue
        try:
            metric = _measured_metric(np, oracle, matrix)
        except np.linalg.LinAlgError:
            checks.append({"passed": False, "unresolved": True, "reason": "spectral_calculation"})
            continue
        checks.append(metric_decision(oracle, metric, epsilon))
    outcome = value_check_outcome(checks)
    evidence = {
        "passed": outcome == "pass",
        "values": values,
        "epsilon": epsilon,
        "checks": checks,
    }
    if outcome == "infrastructure_error":
        evidence["unresolved"] = True
    return evidence
