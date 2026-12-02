"""Compare normalized Shannon entropy without binary64 rounding at the cutoff."""

from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal, localcontext
from fractions import Fraction

from graybench.probability_values import THRESHOLD_SHAPE, VECTORS_SHAPE
from graybench.protected_value_contract import validate_value, value_check_outcome

TASK140_ORACLE_V2 = "task140-probability-entropy-values-v2"
MASS_TOLERANCE = Fraction(1, 10**12)


def _entropy_bounds(probabilities, precision):
    down = Context(prec=precision, rounding=ROUND_FLOOR)
    up = Context(prec=precision, rounding=ROUND_CEILING)
    lower = upper = zero = Decimal(0)
    for p in probabilities:
        numerator, denominator = Decimal(p.numerator), Decimal(p.denominator)
        low_p = down.divide(numerator, denominator)
        high_p = up.divide(numerator, denominator)
        # Decimal ln rounds to nearest. One outward step encloses its exact value.
        low_log = max(zero, up.next_plus(up.ln(high_p)).copy_negate())
        high_log = down.next_minus(down.ln(low_p)).copy_negate()
        lower = down.add(lower, down.multiply(low_p, low_log))
        upper = up.add(upper, up.multiply(high_p, high_log))
    two = Decimal(2)
    return (
        down.divide(lower, up.next_plus(up.ln(two))),
        min(Decimal(4), up.divide(upper, down.next_minus(down.ln(two)))),
    )


def _entropy_check(probabilities, threshold):
    if all(p.numerator == 1 and p.denominator.bit_count() == 1 for p in probabilities):
        exact = sum(p * (p.denominator.bit_length() - 1) for p in probabilities)
        with localcontext(Context(prec=65)):
            entropy = Decimal(exact.numerator) / Decimal(exact.denominator)
        return {
            "entropy_bits": float(entropy),
            "entropy_bounds_bits": [str(entropy), str(entropy)],
            "passed": exact > Fraction(threshold),
        }
    limit = Decimal(threshold)
    for precision in (65, 130, 260):
        lower, upper = _entropy_bounds(probabilities, precision)
        if lower > limit or upper <= limit:
            return {
                "entropy_bits": float(lower),
                "entropy_bounds_bits": [str(lower), str(upper)],
                "passed": lower > limit,
            }
    return {
        "entropy_bits": None,
        "entropy_bounds_bits": [str(lower), str(upper)],
        "passed": False,
        "unresolved": True,
        "reason": "probability_entropy_boundary_unresolved",
    }


def check_probability_vectors_v2(threshold, vectors):
    try:
        validate_value(threshold, THRESHOLD_SHAPE)
        validate_value(vectors, VECTORS_SHAPE)
    except ValueError:
        return {"passed": False, "reason": "invalid_threshold_or_vectors"}

    checks = []
    estimates = {}
    for vector in vectors:
        exact = tuple(map(Fraction, vector))
        mass = sum(exact)
        evidence = {"mass": float(mass), "mass_error": str(mass - 1)}
        if abs(mass - 1) > MASS_TOLERANCE:
            checks.append({**evidence, "entropy_bits": None, "passed": False})
            continue
        probabilities = tuple(sorted(p / mass for p in exact if p))
        if probabilities not in estimates:
            estimates[probabilities] = _entropy_check(probabilities, threshold)
        checks.append({**evidence, **estimates[probabilities]})
    outcome = value_check_outcome(checks)
    evidence = {
        "passed": outcome == "pass",
        "threshold_bits": threshold,
        "vectors": vectors,
        "vector_checks": checks,
    }
    if outcome == "infrastructure_error":
        evidence["unresolved"] = True
    return evidence
