"""Hermitian physical states and explicit metric thresholds in both QHE suites."""

import math
import os
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from test_protected_task116 import TrustedFixtureRunner

from graybench.datasets import load_suite
from graybench.protected_oracle_review import protected_probes
from graybench.protected_semantic_judge import ProtectedSemanticJudge, ProtectedSemanticTask
from graybench.protected_task_registry import revised_value_task
from graybench.two_qubit_values import (
    CONCURRENCE_ORACLE,
    EOF_ORACLE,
    MI_ORACLE,
    check_density_dataset,
    metric_decision,
)


def diagonal(*weights):
    return [[[weight if i == j else 0, 0] for j in range(4)] for i, weight in enumerate(weights)]


def bell():
    return [[[0.5 if i in {0, 3} and j in {0, 3} else 0, 0] for j in range(4)] for i in range(4)]


def test_quantity_and_threshold_semantics():
    classical = diagonal(0.5, 0, 0, 0.5)
    assert check_density_dataset(EOF_ORACLE, [bell()] * 3, epsilon=1)["passed"]
    assert check_density_dataset(EOF_ORACLE, [classical], epsilon=0)["passed"]
    assert not check_density_dataset(EOF_ORACLE, [classical], epsilon=0.1)["passed"]
    assert check_density_dataset(MI_ORACLE, [classical] * 3, epsilon=0.5)["passed"]
    assert not check_density_dataset(MI_ORACLE, [classical] * 3, epsilon=1)["passed"]
    assert check_density_dataset(MI_ORACLE, [bell()], epsilon=1.99)["passed"]
    assert not check_density_dataset(MI_ORACLE, [], epsilon=0)["passed"]
    assert check_density_dataset(CONCURRENCE_ORACLE, [classical] * 10)["passed"]
    assert not check_density_dataset(CONCURRENCE_ORACLE, [classical] * 3)["passed"]
    assert not check_density_dataset(CONCURRENCE_ORACLE, [bell()] * 10)["passed"]


def test_density_checks_trace_symmetry_and_exact_eigenvalue_floor():
    bad_trace = diagonal(0.6, 0, 0, 0.6)
    bad_symmetry = diagonal(0.5, 0, 0, 0.5)
    bad_symmetry[0][3] = [0.25, 0.5]
    indefinite = diagonal(1 + 2e-12, -2e-12, 0, 0)
    off_diagonal_indefinite = diagonal(1, 0, 0, 0)
    off_diagonal_indefinite[1][2] = off_diagonal_indefinite[2][1] = [0.25, 0]
    clipped = diagonal(1 + 5e-13, -5e-13, 0, 0)
    for value, reason in (
        (bad_trace, "density_trace"),
        (bad_symmetry, "density_hermiticity"),
        (indefinite, "density_negative_eigenvalue"),
        (off_diagonal_indefinite, "density_negative_eigenvalue"),
    ):
        result = check_density_dataset(EOF_ORACLE, [value], epsilon=0)
        assert not result["passed"]
        assert result["checks"][0]["reason"] == reason
    assert check_density_dataset(EOF_ORACLE, [clipped], epsilon=0)["passed"]


def test_guard_only_blocks_when_the_rounded_decision_is_uncertain():
    assert not metric_decision(MI_ORACLE, 1, 1)["passed"]
    assert metric_decision(EOF_ORACLE, 1, 1)["passed"]
    result = metric_decision(MI_ORACLE, 1.0000005, 1)
    assert result["unresolved"]
    assert result["decision_range"] == ["1.000000", "1.000001"]
    assert metric_decision(CONCURRENCE_ORACLE, 0.0000005, None)["unresolved"]


def test_wrong_numpy_is_rejected_when_freezing_the_judge(monkeypatch):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned source cache required")
    task = revised_value_task(load_suite("normal", Path(cache))[137])
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace(__version__="2.0.0"))
    with pytest.raises(ValueError, match="require NumPy 2.2.4"):
        ProtectedSemanticJudge(TrustedFixtureRunner()).manifest(task)


@pytest.mark.parametrize(
    ("upper_case_metric", "outcome"), [(2, "infrastructure_error"), (1, "fail")]
)
def test_metric_guard_only_blocks_if_it_can_change_the_verdict(
    monkeypatch, upper_case_metric, outcome
):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned source cache required")
    source = load_suite("normal", Path(cache))[138]
    completion = protected_probes(source)[0].completion
    task = revised_value_task(source)
    by_epsilon = {
        0: 2,
        0.1: 2,
        0.5: 2,
        1: 1.0000005,
        1.5: upper_case_metric,
        1.99: upper_case_metric,
    }
    measurements = iter(by_epsilon[case.call.args[0]] for case in task.cases for _ in range(3))
    monkeypatch.setattr(
        "graybench.two_qubit_values._measured_metric", lambda *_: next(measurements)
    )
    judgment = ProtectedSemanticJudge(TrustedFixtureRunner()).evaluate(task, source, completion)
    assert judgment.outcome == outcome
    if outcome == "infrastructure_error":
        assert judgment.evidence["reason"] == "two_qubit_metric_unresolved"
    boundary = next(row for row in judgment.evidence["case_results"] if row["epsilon"] == 1)
    assert boundary["unresolved"] is True


def test_invalid_matrix_decides_failure_even_with_guard_crossing_elsewhere():
    b = 2.5e-7
    a = math.sqrt(1 - b * b)
    near_product = diagonal(a * a, 0, 0, b * b)
    near_product[0][3] = near_product[3][0] = [a * b, 0]
    values = [near_product] * 9 + [diagonal(1.25, -0.25, 0, 0)]
    result = check_density_dataset(CONCURRENCE_ORACLE, values)
    assert result["checks"][0]["unresolved"]
    assert result["checks"][-1]["reason"] == "density_negative_eigenvalue"
    assert not result["passed"] and not result.get("unresolved")


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_pinned_revisions_freeze_calls_and_match_authored_controls(suite):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned source cache required")
    sources = load_suite(suite, Path(cache))
    judge = ProtectedSemanticJudge(TrustedFixtureRunner())
    expected = {
        137: {"pass": 3, "fail": 4, "candidate_error": 2},
        138: {"pass": 3, "fail": 3, "candidate_error": 2},
        144: {"pass": 3, "fail": 2, "candidate_error": 2},
    }
    for number, wanted in expected.items():
        source = sources[number]
        task = revised_value_task(source)
        assert task == revised_value_task(source, oracle=task.oracle)
        assert task.contract.source_task_digest == source.digest
        assert task.contract.public.prompt_format == source.public.prompt_format
        assert task.contract.public.digest != source.public.digest
        with pytest.raises(ValueError, match="exact pinned"):
            revised_value_task(source.model_copy(update={"upstream_test": "changed"}))
        if number != 144:
            with pytest.raises(ValidationError, match="full frozen case set"):
                ProtectedSemanticTask(
                    contract=task.contract, oracle=task.oracle, cases=task.cases[:-1]
                )
        manifest = judge.manifest(task)
        assert len(manifest["two_qubit_oracle_code_sha256"]) == 64
        assert len(manifest["value_contract_code_sha256"]) == 64
        assert manifest["two_qubit_numerics"]["numpy"] == "2.2.4"
        actual = Counter()
        for probe in protected_probes(source, oracle=task.oracle):
            result = judge.evaluate(task, source, probe.completion)
            assert result.outcome == probe.expectation, (probe.name, result.evidence)
            actual[result.outcome] += 1
            if result.outcome in ("pass", "fail"):
                for observed in result.evidence["case_results"]:
                    assert len(observed["values"]) == len(observed["checks"])
        assert actual == wanted
