"""Compare four frozen threshold oracles with independent analytic fixtures."""

import argparse
import math
from collections import Counter
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from pathlib import Path

from graybench.identity import canonical
from graybench.one_qubit_values import ENTROPY_ORACLE, check_qubit_dataset
from graybench.probability_values import check_probability_vectors
from graybench.provenance import source_manifest
from graybench.two_qubit_values import EOF_ORACLE, MI_ORACLE, check_density_dataset


def h(p):
    """Binary entropy from the two analytical eigenvalues."""
    if p in (0, 1):
        return Decimal(0)
    if p == Decimal("0.5"):
        return Decimal(1)
    q = 1 - p
    return -(p * p.ln() + q * q.ln()) / Decimal(2).ln()


def eigenvalue_for_bits(bits):
    low, high = Decimal(0), Decimal("0.5")
    with localcontext(Context(prec=55)):
        for _ in range(100):
            midpoint = (low + high) / 2
            if h(midpoint) < bits:
                low = midpoint
            else:
                high = midpoint
    return float((low + high) / 2)


def matrix(p, coherent, imaginary=False):
    """Use a Bell-subspace state with known reduced-state eigenvalues."""
    weights = [p, 1 - p]
    density = [[[0, 0] for _ in range(4)] for _ in range(4)]
    density[0][0][0], density[3][3][0] = weights
    if coherent:
        amplitude = math.sqrt(weights[0] * weights[1])
        density[0][3] = [0, amplitude] if imaginary else [amplitude, 0]
        density[3][0] = [0, -amplitude] if imaginary else [amplitude, 0]
    return density


def brackets(value, lower, upper, inclusive_upper=True):
    center = float(value)
    thresholds = (
        math.nextafter(center, -math.inf),
        center,
        math.nextafter(center, math.inf),
    )
    return [
        t
        for t in thresholds
        if lower <= t and (t < upper or inclusive_upper and t == upper)
    ]


def add_qubit_entropy(out):
    for weight in (0, 2**-20, 1 / 64, 1 / 8, 1 / 4, 1 / 2):
        # Normalize the exact records that the candidate value ABI will carry.
        p, q = Decimal(weight), Decimal(1 - weight)
        eta = h(p / (p + q))
        thresholds = [1e-12] if not weight else brackets(eta, 1e-12, 1)
        density = [[[weight, 0], [0, 0]], [[0, 0], [1 - weight, 0]]]
        for epsilon in thresholds:
            out.append(
                {
                    "task": 136,
                    "threshold": epsilon,
                    "value": density,
                    "reference": str(eta),
                    "expected": "pass" if eta < Decimal(epsilon) else "fail",
                }
            )


def add_two_qubit(out, task):
    formation = task == 137
    resolution = Decimal("0.000001")
    guard = Decimal("0.0000002") if formation else Decimal("0.0000000001")
    max_metric = Decimal(1 if formation else 2)
    cases = [
        (p, coherent)
        for p in (0, 1 / 128, 1 / 16, 1 / 8, 1 / 4, 1 / 2)
        for coherent in (True, False)
    ]
    target = Decimal("0.5000005") if formation else Decimal("0.75000025")
    cases.append((eigenvalue_for_bits(target), True))
    for p, coherent in cases:
        a, b = Decimal(p), Decimal(1 - p)
        reduced = h(a / (a + b))
        reference = (
            (reduced if coherent else Decimal(0))
            if formation
            else reduced * (2 if coherent else 1)
        )
        lo = max(Decimal(0), reference - guard).quantize(
            resolution, rounding=ROUND_HALF_EVEN
        )
        hi = min(max_metric, reference + guard).quantize(
            resolution, rounding=ROUND_HALF_EVEN
        )
        rounded = reference.quantize(resolution, rounding=ROUND_HALF_EVEN)
        chosen = {
            v
            for v in (rounded - resolution, rounded, rounded + resolution)
            if 0 <= v <= max_metric and (formation or v < max_metric)
        }
        if reference == max_metric and not formation:
            chosen.add(Decimal("1.999999"))
        for threshold in sorted(chosen):
            if formation:
                accepts_low, accepts_high = lo >= threshold, hi >= threshold
            else:
                accepts_low, accepts_high = lo > threshold, hi > threshold
            if accepts_low != accepts_high:
                expected = "infrastructure_error"
            else:
                expected = "pass" if accepts_low else "fail"
            out.append(
                {
                    "task": task,
                    "threshold": float(threshold),
                    "value": matrix(p, coherent, imaginary=True),
                    "reference": str(reference),
                    "comparison_interval": [str(lo), str(hi)],
                    "expected": expected,
                }
            )


def add_shannon(out):
    for power in range(5):
        support = 1 << power
        vector = [1 / support] * support + [0] * (16 - support)
        for threshold in brackets(power, 0, 4, inclusive_upper=False):
            out.append(
                {
                    "task": 140,
                    "threshold": threshold,
                    "value": vector,
                    "reference": str(power),
                    "expected": "pass" if power > threshold else "fail",
                }
            )


def build():
    cases = []
    with localcontext(Context(prec=920)):
        add_qubit_entropy(cases)
        add_two_qubit(cases, 137)
        add_two_qubit(cases, 138)
        add_shannon(cases)
    return {
        "method": "analytic-value-threshold-audit-v1",
        "engine_source": source_manifest()["digest"],
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "cases": cases,
    }


def evaluate(case):
    task, threshold, values = case["task"], case["threshold"], case["value"]
    if task == 136:
        check = check_qubit_dataset(ENTROPY_ORACLE, [values] * 10, epsilon=threshold)[
            "checks"
        ][0]
        lower, upper = map(Decimal, check["entropy_bounds_bits"])
        if not lower <= Decimal(case["reference"]) <= upper:
            raise ValueError("Independent entropy is outside the recorded enclosure")
    elif task in (137, 138):
        check = check_density_dataset(
            EOF_ORACLE if task == 137 else MI_ORACLE, [values], epsilon=threshold
        )["checks"][0]
        if check.get("decision_range") != case["comparison_interval"]:
            raise ValueError(
                f"Independent rounded guard interval differs for {task}, {threshold}"
            )
    else:
        check = check_probability_vectors(threshold, [values] * 10)["vector_checks"][0]
        if check["entropy_bits"] != int(case["reference"]) or check["mass"] != 1:
            raise ValueError(
                "Dyadic distribution did not yield its exact entropy and mass"
            )
    actual = (
        "infrastructure_error"
        if check.get("unresolved")
        else "pass"
        if check["passed"]
        else "fail"
    )
    if actual != case["expected"]:
        raise ValueError(
            f"Independent {case['task']} verdict differs at {threshold}: {actual}"
        )
    return actual, check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run"))
    parser.add_argument("plan", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    plan = build()
    raw = canonical(plan)
    digest = sha256(raw).hexdigest()
    if args.mode == "plan":
        with args.plan.open("xb") as f:
            f.write(raw)
        print(digest)
        return
    if args.output is None or digest != args.sha256 or args.plan.read_bytes() != raw:
        parser.error(
            "Supply the exact frozen plan and its SHA-256, and a new output path"
        )
    rows = []
    counts = {}
    for i, case in enumerate(plan["cases"]):
        outcome, check = evaluate(case)
        rows.append(
            {"index": i, "task": case["task"], "outcome": outcome, "check": check}
        )
        counts.setdefault(str(case["task"]), Counter())[outcome] += 1
    result = {
        "plan_sha256": digest,
        "counts": counts,
        "cases": rows,
        "provider_requests": 0,
        "publication_eligible": False,
    }
    with args.output.open("xb") as f:
        f.write(canonical(result))
    print(
        canonical(
            {"plan_sha256": digest, "counts": counts, "samples": len(rows)}
        ).decode()
    )


if __name__ == "__main__":
    main()
