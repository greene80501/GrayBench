"""Trusted, dimension-specific checks for one-qubit state datasets."""

from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal, localcontext
from fractions import Fraction

from graybench.protected_value_contract import (
    ValueCall,
    ValueShape,
    validate_value,
    value_check_outcome,
)

ENTROPY_ORACLE = "task136-one-qubit-entropy-values-v1"
PURITY_ORACLE = "task142-one-qubit-purity-values-v1"
FIDELITY_ORACLE = "task143-one-qubit-fidelity-values-v1"
QUBIT_TASK_KEYS = {
    ENTROPY_ORACLE: "qiskitHumanEval/136",
    PURITY_ORACLE: "qiskitHumanEval/142",
    FIDELITY_ORACLE: "qiskitHumanEval/143",
}
STATE_TOLERANCE = Fraction(1, 10**12)
ENTROPY_EPSILON = ValueShape(kind="number", minimum=1e-12, maximum=1)


def _array_of(item, size):
    return ValueShape(kind="array", item=item, min_items=size, max_items=size)


_COMPONENT = ValueShape(kind="number", minimum=-2, maximum=2)
_COMPLEX = _array_of(_COMPONENT, 2)
_VECTOR = _array_of(_COMPLEX, 2)
# A two-row matrix and a pair of two-amplitude states have the same wire shape.
QUBIT_DATASET = _array_of(_array_of(_VECTOR, 2), 10)


def one_qubit_calls(oracle):
    if oracle == ENTROPY_ORACLE:
        return tuple(
            (f"epsilon-{epsilon}", ValueCall(args=(epsilon,)))
            for epsilon in (1e-12, 0.001, 0.01, 0.25, 1)
        )
    if oracle in (PURITY_ORACLE, FIDELITY_ORACLE):
        return (("dataset", ValueCall()),)
    raise ValueError("Unknown one-qubit oracle")


def _determinant(matrix):
    (a, ai), (br, bi) = matrix[0]
    (cr, ci), (d, di) = matrix[1]
    trace = a + d
    tolerance = STATE_TOLERANCE
    if abs(trace - 1) > tolerance:
        raise ValueError("density_trace")
    if max(abs(ai), abs(di), abs(br - cr), abs(bi + ci)) > tolerance:
        raise ValueError("density_hermiticity")

    # Symmetrize the validated matrix and normalize its real trace.
    off_real = (br + cr) / 2
    off_imag = (bi - ci) / 2
    determinant = (a * d - off_real**2 - off_imag**2) / trace**2
    # For a trace-one Hermitian 2×2 matrix the smaller eigenvalue is
    # at least -tolerance iff det >= -tolerance * (1 + tolerance).
    if determinant < -tolerance * (1 + tolerance):
        raise ValueError("density_negative_eigenvalue")
    # Clipping a tolerated negative eigenvalue and renormalizing gives
    # eigenvalues (0, 1). Both metrics depend only on the eigenvalues.
    return max(Fraction(0), determinant)


def _as_decimal(value):
    return Decimal(value.numerator) / Decimal(value.denominator)


def _entropy_bounds(determinant, precision):
    """Enclose binary entropy using directed arithmetic and one-ulp log/sqrt bounds."""
    if determinant in (0, Fraction(1, 4)):
        endpoint = Decimal(int(bool(determinant)))
        return endpoint, endpoint
    down = Context(prec=precision, rounding=ROUND_FLOOR)
    up = Context(prec=precision, rounding=ROUND_CEILING)
    zero, one, two, four = map(Decimal, (0, 1, 2, 4))
    low_ln2 = down.next_minus(down.ln(two))
    high_ln2 = up.next_plus(up.ln(two))
    discriminant = 1 - 4 * determinant
    if discriminant <= Fraction(1, 10**16):
        # Near the maximum, bound 1-H by the first term and the
        # geometric upper bound of its series in z = 1 - 4*det.
        # The series coefficients before division by ln(2) are
        # 1 / (2n * (2n-1)), decreasing for n >= 1.
        num, den = map(Decimal, (discriminant.numerator, discriminant.denominator))
        low_z, high_z = down.divide(num, den), up.divide(num, den)
        low_gap = down.divide(low_z, up.multiply(two, high_ln2))
        high_den = down.multiply(down.multiply(two, low_ln2), down.subtract(one, high_z))
        high_gap = up.divide(high_z, high_den)
        return down.subtract(one, high_gap), up.subtract(one, low_gap)
    num, den = map(Decimal, (determinant.numerator, determinant.denominator))
    low_d, high_d = down.divide(num, den), up.divide(num, den)
    # The smaller eigenvalue is 2d / (1 + sqrt(1 - 4d)).
    high_discriminant = up.subtract(one, down.multiply(four, low_d))
    low_discriminant = down.subtract(one, up.multiply(four, high_d))
    high_sqrt = up.next_plus(up.sqrt(high_discriminant))
    low_sqrt = max(zero, down.next_minus(down.sqrt(low_discriminant)))
    low_small = down.divide(down.multiply(two, low_d), up.add(one, high_sqrt))
    high_small = min(Decimal("0.5"), up.divide(up.multiply(two, high_d), down.add(one, low_sqrt)))
    low_large, high_large = down.subtract(one, high_small), up.subtract(one, low_small)
    # Each nonnegative entropy term is x times -ln(x). The factors bound
    # the product independently, including at the peak of -x*ln(x).
    lower = upper = zero
    for low, high in ((low_small, high_small), (low_large, high_large)):
        log_low = max(zero, up.next_plus(up.ln(high)).copy_negate())
        log_high = down.next_minus(down.ln(low)).copy_negate()
        lower = down.add(lower, down.multiply(low, log_low))
        upper = up.add(upper, up.multiply(high, log_high))
    return (
        down.divide(lower, high_ln2),
        min(one, up.divide(upper, low_ln2)),
    )


def _entropy_check(determinant, epsilon):
    limit = Decimal(epsilon)
    for precision in (65, 130, 260, 520, 780):
        lower, upper = _entropy_bounds(determinant, precision)
        if upper < limit or lower >= limit:
            with localcontext(Context(prec=precision)):
                metric = (lower + upper) / 2
                return {
                    "metric": float(metric),
                    "margin": str(limit - metric),
                    "entropy_bounds_bits": [str(lower), str(upper)],
                    "passed": upper < limit,
                }
    return {
        "passed": False,
        "unresolved": True,
        "reason": "entropy_boundary_unresolved",
        "entropy_bounds_bits": [str(lower), str(upper)],
    }


def _fidelity(pair):
    left, right = pair
    left_norm = sum(real**2 + imag**2 for real, imag in left)
    right_norm = sum(real**2 + imag**2 for real, imag in right)
    if max(abs(left_norm - 1), abs(right_norm - 1)) > STATE_TOLERANCE:
        raise ValueError("statevector_norm")
    real = sum(x * u + y * v for (x, y), (u, v) in zip(left, right, strict=True))
    imag = sum(x * v - y * u for (x, y), (u, v) in zip(left, right, strict=True))
    return (real**2 + imag**2) / (left_norm * right_norm)


def check_qubit_dataset(oracle, values, *, epsilon=None):
    if oracle not in QUBIT_TASK_KEYS:
        raise ValueError("Unknown one-qubit oracle")
    try:
        validate_value(values, QUBIT_DATASET)
        if oracle == ENTROPY_ORACLE:
            validate_value(epsilon, ENTROPY_EPSILON)
    except ValueError:
        return {"passed": False, "reason": "invalid_array_or_epsilon"}

    checks = []
    with localcontext(Context(prec=65)):
        for item in values:
            state = [[tuple(map(Fraction, pair)) for pair in row] for row in item]
            try:
                if oracle == ENTROPY_ORACLE:
                    checks.append(_entropy_check(_determinant(state), epsilon))
                    continue
                if oracle == FIDELITY_ORACLE:
                    metric = _fidelity(state)
                    margin = metric - Fraction(9, 10)
                else:
                    metric = 1 - 2 * _determinant(state)
                    margin = metric - Fraction(1, 2)
            except ValueError as error:
                checks.append({"passed": False, "reason": str(error)})
                continue
            checks.append(
                {
                    "metric": float(metric),
                    "margin": str(_as_decimal(margin) if isinstance(margin, Fraction) else margin),
                    "passed": margin > 0,
                }
            )
    outcome = value_check_outcome(checks)
    evidence = {"passed": outcome == "pass", "values": values, "checks": checks}
    if outcome == "infrastructure_error":
        evidence["unresolved"] = True
    return evidence
