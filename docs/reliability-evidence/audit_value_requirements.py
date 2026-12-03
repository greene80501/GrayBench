"""Bind authored controls to public clauses for four Protected value tasks."""

import argparse
from contextlib import ExitStack
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from graybench.binary_comparison import load_binary_json
from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.campaign_setup import CampaignSetup
from graybench.evaluation_campaign import prepare_judge
from graybench.identity import canonical, identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import Probe
from graybench.protected_oracle_review import protected_probes
from graybench.provenance import source_manifest
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases
from graybench.task_admission import RequirementEvidence

PURPOSE = "authored controls for Protected value requirements"
# Each text fragment must be visible in both suites. The longer contract
# remains accessible through the frozen public input and judge bindings.
CLAUSES = {
    2: (
        ("amplitude-count", "length-4 list", ("analytic-phi-plus",), ("short-vector",)),
        (
            "finite-components",
            "Each component must be finite and in [-1,1].",
            ("global-phase-phi-plus",),
            ("nonfinite", "component-range"),
        ),
        (
            "normalization",
            "norm and every amplitude are checked with absolute tolerance 1e-10",
            ("analytic-phi-plus", "qiskit-phi-plus"),
            ("wrong-norm",),
        ),
        (
            "bell-state-and-phase",
            "An arbitrary global phase is allowed.",
            ("global-phase-phi-plus", "qiskit-phi-plus"),
            ("psi-plus", "relative-minus"),
        ),
    ),
    142: (
        (
            "density-shape",
            "exactly ten one-qubit density matrices",
            ("mixed-coherent",),
            ("two-qubit", "too-few"),
        ),
        (
            "density-hermiticity",
            "Diagonal imaginary parts and differences between off-diagonal conjugates are at most 1e-12 per component.",
            ("mixed-coherent",),
            ("asymmetric", "imaginary-diagonal"),
        ),
        (
            "density-trace",
            "The real trace differs from one by at most 1e-12.",
            ("mixed-coherent", "pure"),
            ("bad-trace",),
        ),
        (
            "density-positive",
            "The resulting minimum eigenvalue is at least -1e-12.",
            ("mixed-coherent", "pure"),
            ("negative-eigenvalue",),
        ),
        (
            "purity-threshold",
            "is strictly above 1/2.",
            ("above-half", "mixed-coherent"),
            ("maximally-mixed",),
        ),
    ),
    143: (
        (
            "pair-shape",
            "exactly ten pairs of one-qubit statevectors",
            ("distinct", "global-phase"),
            ("two-qubit", "too-few"),
        ),
        (
            "statevector-norm",
            "Each squared norm differs from one by at most 1e-12.",
            ("distinct",),
            ("unnormalized",),
        ),
        (
            "fidelity-threshold",
            "is strictly above 9/10.",
            ("distinct", "global-phase"),
            ("equality", "orthogonal"),
        ),
    ),
    144: (
        (
            "density-shape",
            "Return exactly ten matrices.",
            ("classical-mixture", "phased-product"),
            ("too-few", "wrong-dimension"),
        ),
        (
            "density-hermiticity-and-trace",
            "The real trace, diagonal imaginary parts and off-diagonal conjugacy are checked with absolute tolerance 1e-12 per applicable component.",
            ("classical-mixture", "phased-product"),
            ("bad-trace", "asymmetric", "imaginary-diagonal"),
        ),
        (
            "density-positive",
            "the minimum eigenvalue must be at least -1e-12.",
            ("classical-mixture", "phased-product"),
            ("indefinite",),
        ),
        (
            "zero-concurrence",
            "Each matrix's rounded concurrence must be zero.",
            ("classical-mixture", "phased-product"),
            ("bell",),
        ),
    ),
}


def extra_probes(number, entry):
    def make(name, outcome, detail, body):
        return Probe(name, outcome, detail, f"def {entry}():\n    {body}\n")

    if number == 2:
        return (
            make(
                "short-vector",
                "candidate_error",
                "Three amplitudes",
                "return [[0,0]] * 3",
            ),
            make(
                "nonfinite",
                "candidate_error",
                "NaN amplitude component",
                "return [[float('nan'),0],[0,0],[0,0],[1,0]]",
            ),
            make(
                "component-range",
                "candidate_error",
                "Component exceeds one",
                "return [[1.25,0],[0,0],[0,0],[0,0]]",
            ),
            make(
                "wrong-norm",
                "fail",
                "Each aligned amplitude is within tolerance but squared norm exceeds tolerance",
                "a = (1 + 7.5e-11) / 2**0.5\n    return [[a,0],[0,0],[0,0],[a,0]]",
            ),
        )
    if number == 142:
        return (
            make(
                "too-few",
                "candidate_error",
                "Nine density matrices",
                "return [[[[1,0],[0,0]],[[0,0],[0,0]]]] * 9",
            ),
            make(
                "asymmetric",
                "fail",
                "Trace-one matrix with unequal off-diagonal conjugates",
                "return [[[[0.5,0],[0,0.125]],[[0,0.125],[0.5,0]]]] * 10",
            ),
            make(
                "imaginary-diagonal",
                "fail",
                "Trace-one matrix with a complex diagonal",
                "return [[[[1,0.125],[0,0]],[[0,0],[0,0]]]] * 10",
            ),
        )
    if number == 143:
        return (
            make(
                "too-few",
                "candidate_error",
                "Nine statevector pairs",
                "return [[[[1,0],[0,0]],[[1,0],[0,0]]]] * 9",
            ),
        )
    return (
        make(
            "imaginary-diagonal",
            "fail",
            "Real trace one with a non-real diagonal",
            "m = [[[int(i == j == 0), 0] for j in range(4)] for i in range(4)]\n"
            "    m[0][0][1] = 0.125\n    return [m] * 10",
        ),
        make(
            "bad-trace",
            "fail",
            "Semidefinite product matrix with trace below one",
            "return [[[[0.8 if i == j == 0 else 0, 0] for j in range(4)] for i in range(4)]] * 10",
        ),
        make(
            "asymmetric",
            "fail",
            "Conjugacy fails independently of trace",
            "m = [[[0.5 if i == j and i in (0,3) else 0,0] for j in range(4)] for i in range(4)]\n"
            "    m[0][3] = [0,0.125]\n    m[3][0] = [0,0.125]\n    return [m] * 10",
        ),
        make(
            "metric-boundary",
            "infrastructure_error",
            "Concurrence near the rounding boundary",
            "b = 2.5e-7\n    a = (1-b*b)**0.5\n"
            "    m = [[[0,0] for j in range(4)] for i in range(4)]\n"
            "    m[0][0], m[3][3] = [a*a,0], [b*b,0]\n"
            "    m[0][3] = m[3][0] = [a*b,0]\n    return [m] * 10",
        ),
    )


def freeze(cache, paths, coverage_file):
    raw_coverage = coverage_file.read_bytes()
    coverage = load_binary_json(raw_coverage)
    source = source_manifest()
    if coverage["engine_source_digest"] != source["digest"]:
        raise ValueError("Review packet belongs to a different engine source")
    y = 0.3162277660168379
    a, b = Fraction(3 * y), Fraction(y)
    if a != 3 * b or abs(a * a + b * b - 1) > Fraction(1, 10**12):
        raise ValueError("The fidelity equality fixture no longer has exact ratio 9/10")
    scopes, cases, contexts = {}, {}, {}
    for suite, path in zip(("normal", "hard"), paths, strict=True):
        setup = CampaignSetup.model_validate_json(path.read_bytes())
        tasks = setup.tasks(cache)
        binding, _ = prepare_judge(setup, tasks, cache)
        if setup.protocol.mixed_offline_suite != suite:
            raise ValueError("Protected plan uses the wrong suite")
        contexts[suite] = (setup, tasks)
        indexed = {task_key(t): t for t in tasks}
        for number, clauses in CLAUSES.items():
            key = f"{suite}/qiskitHumanEval/{number}"
            task = indexed[key]
            expected = coverage["tasks"][key]
            judge = binding["judges"][key]
            if (
                expected["judge_digest"] != judge
                or expected["protected_public_digest"] != task.public.digest
            ):
                raise ValueError(
                    f"Review packet judge or public contract differs for {key}"
                )
            items = protected_probes(task.source, oracle=task.revised.oracle)
            items += extra_probes(number, task.public.entry_point)
            probes = {p.name: p for p in items}
            if len(probes) != len(items):
                raise ValueError(f"Duplicate control for {key}")
            roster = [
                {"case_id": c.case_id, "call": c.call.model_dump(mode="json")}
                for c in task.revised.cases
            ]
            if len(roster) != 1:
                raise ValueError(
                    "This requirement map binds the four no-argument task families"
                )
            controls_used = {name for _, _, yes, no in clauses for name in (*yes, *no)}
            if number == 144:
                controls_used.add("metric-boundary")
            for name in sorted(controls_used):
                probe = probes[name]
                cases[f"{key}/{name}"] = {
                    "task": key,
                    "name": name,
                    "expectation": probe.expectation,
                    "rationale": probe.rationale,
                    "completion": probe.completion,
                    "judge": judge,
                }
            requirements = []
            for label, clause, positive, negative in clauses:
                if clause not in task.public.prompt or any(
                    probes[n].expectation != "pass" for n in positive
                ):
                    raise ValueError(f"Requirement differs for {key}/{label}")
                if any(
                    probes[n].expectation not in {"fail", "candidate_error"}
                    for n in negative
                ):
                    raise ValueError(
                        f"Wrong-answer witness is not a candidate rejection for {key}/{label}"
                    )
                requirement = RequirementEvidence(
                    requirement_id=label,
                    public_clause=clause,
                    oracle_case_digests=(identity(roster[0]),),
                    independent_alternative_digests=tuple(
                        identity(cases[f"{key}/{n}"]) for n in positive
                    ),
                    wrong_mutant_digests=tuple(
                        identity(cases[f"{key}/{n}"]) for n in negative
                    ),
                )
                requirements.append(requirement.model_dump(mode="json"))
            scopes[key] = {
                "judge": judge,
                "public": task.public.digest,
                "requirements": requirements,
            }
    plan = {
        "method": "protected-value-requirement-controls-v1",
        "source": source,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "coverage_sha256": sha256(raw_coverage).hexdigest(),
        "requirements": scopes,
        "controls": cases,
    }
    return plan, contexts


def verify(plan, evidence):
    selection = {"plan_digest": identity(plan)}
    roster = {key: identity(case) for key, case in plan["controls"].items()}
    seen = {}

    def check(event):
        if event["kind"] == "header":
            if (
                event["source"],
                event["purpose"],
                event["selection"],
                event["tasks"],
            ) != (plan["source"], PURPOSE, selection, roster):
                raise ValueError("Evidence differs from the frozen requirement plan")
        elif event["kind"] == "result":
            key = event["task_key"]
            expected = plan["controls"][key]
            result = event["evidence"]
            if event["judge_digest"] != expected["judge"]:
                raise ValueError(f"Unexpected judge for {key}")
            validate_judgment_result(
                event["outcome"],
                result,
                expected["judge"],
                completion=expected["completion"],
                require_completion=True,
            )
            name = expected["name"]
            claims = {
                "bad-trace": "density_trace",
                "asymmetric": "density_hermiticity",
                "imaginary-diagonal": "density_hermiticity",
                "negative-eigenvalue": "density_negative_eigenvalue",
                "indefinite": "density_negative_eigenvalue",
                "unnormalized": "statevector_norm",
            }
            if name in claims:
                rows = result["case_results"][0]["checks"]
                if len(rows) != 10 or any(
                    row.get("reason") != claims[name] for row in rows
                ):
                    raise ValueError(f"Wrong requirement rejected for {key}")
            if name == "wrong-norm":
                row = result["case_results"][0]
                if not abs(row["norm"] - 1) > 1e-10 >= row["max_aligned_error"]:
                    raise ValueError(
                        f"Bell norm witness did not isolate normalization for {key}"
                    )
            if name == "equality":
                rows = result["case_results"][0]["checks"]
                if len(rows) != 10 or any(Fraction(row["margin"]) != 0 for row in rows):
                    raise ValueError(
                        f"Equality receipt does not demonstrate the exact threshold for {key}"
                    )
            if expected["name"] == "metric-boundary":
                rows = result["case_results"][0]["checks"]
                if len(rows) != 10 or any(
                    row.get("reason") != "metric_boundary_unresolved" for row in rows
                ):
                    raise ValueError(
                        f"Concurrence receipt does not show numerical uncertainty for {key}"
                    )
            seen[key] = {
                "outcome": event["outcome"],
                "judgment_sha256": identity(result),
            }

    scan = inspect_reference_scan(
        evidence, check_event=check, max_event_bytes=16 * 1024**2
    )
    expected_outcomes = {
        key: case["expectation"] for key, case in plan["controls"].items()
    }
    if (
        not scan["complete"]
        or scan["results"] != expected_outcomes
        or set(seen) != set(expected_outcomes)
    ):
        raise ValueError("Incomplete or unexpected authored control outcomes")
    return {
        "plan_sha256": identity(plan),
        "evidence_sha256": scan["file_sha256"],
        "chain_head": scan["chain_head"],
        "tasks": len(plan["requirements"]),
        "requirements": sum(
            len(row["requirements"]) for row in plan["requirements"].values()
        ),
        "controls": seen,
        "provider_requests": 0,
        "independent_review": False,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run", "verify"))
    for name in ("cache", "normal", "hard", "coverage", "plan"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    plan, contexts = freeze(args.cache, (args.normal, args.hard), args.coverage)
    if args.mode == "plan":
        with args.plan.open("xb") as stream:
            stream.write(canonical(plan))
        print(identity(plan))
        return
    if args.evidence is None or args.report is None or args.plan_sha256 is None:
        parser.error("Supply --plan-sha256, --evidence and --report")
    if args.plan.read_bytes() != canonical(plan) or identity(plan) != args.plan_sha256:
        raise ValueError("Control inputs differ from the frozen requirement plan")
    if args.mode == "run":
        with ExitStack() as resources:
            docker = bind_campaign_runtime("docker", resources)
            judges = {}
            for suite, (setup, tasks) in contexts.items():
                if unavailable_runtime(setup, docker) is not None:
                    raise ValueError("Frozen evaluator image unavailable")
                _, judges[suite] = prepare_judge(
                    setup, tasks, args.cache, docker=docker
                )
            run_evidence_cases(
                [(key, identity(case), case) for key, case in plan["controls"].items()],
                lambda case: judges[case["task"].split("/", 1)[0]](
                    case["task"], case["completion"]
                ),
                args.evidence,
                purpose=PURPOSE,
                selection={"plan_digest": identity(plan)},
                expected_source_digest=plan["source"]["digest"],
                max_event_bytes=16 * 1024**2,
            )
    report = verify(plan, args.evidence)
    with args.report.open("xb") as stream:
        stream.write(canonical(report))


if __name__ == "__main__":
    main()
