"""Probability and entropy checks for the protected Task 140 revision."""

import math

from graybench.protected_value_contract import ValueShape, validate_value

TASK140_ORACLE = "task140-probability-entropy-values-v1"
TASK140_THRESHOLDS = (0, 1, 2, 3, 3.5, 3.9)
MASS_TOLERANCE = 1e-12
THRESHOLD_SHAPE = ValueShape(kind="number", minimum=0, maximum=math.nextafter(4.0, 0.0))
VECTORS_SHAPE = ValueShape(
    kind="array",
    item=ValueShape(
        kind="array",
        item=ValueShape(kind="number", minimum=0, maximum=1),
        min_items=16,
        max_items=16,
    ),
    min_items=10,
    max_items=10,
)


def check_probability_vectors(threshold, vectors):
    try:
        validate_value(threshold, THRESHOLD_SHAPE)
        validate_value(vectors, VECTORS_SHAPE)
    except ValueError:
        return {"passed": False, "reason": "invalid_threshold_or_vectors"}

    checks = []
    for vector in vectors:
        mass = math.fsum(vector)
        if abs(mass - 1) > MASS_TOLERANCE:
            checks.append({"mass": mass, "entropy_bits": None, "passed": False})
            continue
        positive = [p / mass for p in vector if p > 0]
        entropy = math.fsum(-p * math.log2(p) for p in positive)
        checks.append({"mass": mass, "entropy_bits": entropy, "passed": entropy > threshold})

    return {
        "passed": all(check["passed"] for check in checks),
        "threshold_bits": threshold,
        "vectors": vectors,
        "vector_checks": checks,
    }
