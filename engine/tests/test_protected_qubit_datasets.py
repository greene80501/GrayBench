"""Protected one-qubit datasets check physical states and strict thresholds."""

import os
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_protected_task116 import TrustedFixtureRunner

from graybench import one_qubit_values
from graybench.datasets import load_suite
from graybench.one_qubit_values import (
    ENTROPY_ORACLE,
    FIDELITY_ORACLE,
    PURITY_ORACLE,
    check_qubit_dataset,
)
from graybench.protected_oracle_review import protected_probes
from graybench.protected_semantic_judge import ProtectedSemanticJudge, ProtectedSemanticTask
from graybench.protected_task_registry import revised_value_task


def diagonal(a, b):
    return [[[a, 0], [0, 0]], [[0, 0], [b, 0]]]


def dataset(oracle, item, *, epsilon=None):
    return check_qubit_dataset(oracle, [item] * 10, epsilon=epsilon)


def test_entropy_distinguishes_pure_valid_near_pure_and_tolerance_blind_results():
    near_pure = diagonal(0.9996, 0.0004)
    assert dataset(ENTROPY_ORACLE, diagonal(1, 0), epsilon=1e-12)["passed"]
    assert dataset(ENTROPY_ORACLE, near_pure, epsilon=0.01)["passed"]
    assert not dataset(ENTROPY_ORACLE, near_pure, epsilon=0.001)["passed"]
    assert not dataset(ENTROPY_ORACLE, diagonal(0.5, 0.5), epsilon=1)["passed"]


def test_entropy_resolves_near_equality_and_almost_maximally_mixed_states():
    tiny = [
        [[1, 0], [3.2963911953005253e-15, 5.182206331196194e-31]],
        [[3.054422651596335e-31, -1.2564600928513069e-46], [2.134198673575994e-14, 0]],
    ]
    assert dataset(ENTROPY_ORACLE, tiny, epsilon=1e-12)["passed"]
    tiny[0][1][1] = 5.182206331119007e-31
    tiny[1][0][1] = -1.0784505711105697e-46
    assert not dataset(ENTROPY_ORACLE, tiny, epsilon=1e-12)["passed"]
    coherent = [[[0.5, 0], [5e-324, 0]], [[5e-324, 0], [0.5, 0]]]
    result = dataset(ENTROPY_ORACLE, coherent, epsilon=1)
    assert result["passed"]
    assert result["checks"][0]["metric"] == 1


def test_unresolved_entropy_boundary_is_an_unscored_infrastructure_outcome(monkeypatch):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned source cache required")
    source = load_suite("normal", Path(cache))[136]
    task = revised_value_task(source)
    completion = next(
        probe.completion for probe in protected_probes(source) if probe.name == "adaptive"
    )
    monkeypatch.setattr(one_qubit_values, "_entropy_bounds", lambda *_: (Decimal(0), Decimal(1)))
    judgment = ProtectedSemanticJudge(TrustedFixtureRunner()).evaluate(task, source, completion)
    assert judgment.outcome == "infrastructure_error"
    assert judgment.evidence["reason"] == "entropy_boundary_unresolved"
    assert judgment.evidence["case_results"][0]["unresolved"] is True
    compound = check_qubit_dataset(
        ENTROPY_ORACLE,
        [diagonal(0.9996, 0.0004)] * 9 + [diagonal(1, 1)],
        epsilon=0.01,
    )
    assert compound["checks"][0]["unresolved"]
    assert not compound["passed"] and not compound.get("unresolved")


def test_purity_strict_boundary_without_rounded_half_false_rejection():
    assert not dataset(PURITY_ORACLE, diagonal(0.5, 0.5))["passed"]
    tiny = diagonal(0.5 + 2**-40, 0.5 - 2**-40)
    result = dataset(PURITY_ORACLE, tiny)
    assert result["passed"] and result["checks"][0]["metric"] == 0.5
    assert result["checks"][0]["passed"]


@pytest.mark.parametrize(
    "matrix",
    [
        diagonal(0.6, 0.6),  # trace
        [[[0.5, 0], [0, 0.2]], [[0, 0.2], [0.5, 0]]],  # non-Hermitian
        [[[1, 0], [0.2, 0]], [[0.2, 0], [0, 0]]],  # negative eigenvalue
        diagonal(float("nan"), 0),
    ],
)
def test_density_invariants_precede_metric(matrix):
    assert not dataset(PURITY_ORACLE, matrix)["passed"]
    assert not dataset(ENTROPY_ORACLE, matrix, epsilon=1)["passed"]


def test_spectral_tolerance_clips_only_the_declared_roundoff():
    clipped = diagonal(1 + 5e-13, -5e-13)
    bad = diagonal(1 + 2e-12, -2e-12)
    assert dataset(ENTROPY_ORACLE, clipped, epsilon=1e-12)["checks"][0]["metric"] == 0
    result = dataset(PURITY_ORACLE, bad)
    assert result["checks"][0] == {"passed": False, "reason": "density_negative_eigenvalue"}


def test_fidelity_strict_boundary_phase_and_normalization():
    zero = [[1, 0], [0, 0]]
    y = 0.3162277660168379
    equal = [[3 * y, 0], [y, 0]]
    tested = dataset(FIDELITY_ORACLE, [zero, equal])
    assert not tested["passed"]
    assert tested["checks"][0]["metric"] == 0.9
    assert dataset(FIDELITY_ORACLE, [zero, [[0, 1], [0, 0]]])["passed"]
    assert not dataset(FIDELITY_ORACLE, [zero, [[2, 0], [0, 0]]])["passed"]
    assert not dataset(FIDELITY_ORACLE, [zero, [[0, 0], [1, 0]]])["passed"]


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_qubit_revisions_preserve_source_ancestry_and_run_worker_controls(suite):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned source cache required")
    sources = load_suite(suite, Path(cache))
    judge = ProtectedSemanticJudge(TrustedFixtureRunner())
    expected = {
        136: {"pass": 3, "fail": 3, "candidate_error": 1},
        142: {"pass": 3, "fail": 3, "candidate_error": 1},
        143: {"pass": 3, "fail": 3, "candidate_error": 1},
    }
    for number, counts in expected.items():
        source = sources[number]
        task = revised_value_task(source)
        assert task == revised_value_task(source, oracle=task.oracle)
        assert task.contract.source_task_digest == source.digest
        assert task.contract.public.prompt_format == source.public.prompt_format
        assert task.contract.public.digest != source.public.digest
        with pytest.raises(ValueError, match="exact pinned"):
            revised_value_task(source.model_copy(update={"upstream_test": "different"}))
        manifest = judge.manifest(task)
        assert manifest["release_eligible"] is False
        assert len(manifest["one_qubit_oracle_code_sha256"]) == 64
        probes = protected_probes(source, oracle=task.oracle)
        actual = Counter()
        for control in probes:
            result = judge.evaluate(task, source, control.completion)
            assert result.outcome == control.expectation, (control.name, result.evidence)
            actual[result.outcome] += 1
            if result.outcome in {"pass", "fail"}:
                for row in result.evidence["case_results"]:
                    assert len(row["values"]) == len(row["checks"]) == 10
        assert actual == counts
        if number == 136:
            assert [case.call.args[0] for case in task.cases] == [1e-12, 0.001, 0.01, 0.25, 1]
            with pytest.raises(ValidationError, match="full frozen case set"):
                ProtectedSemanticTask(
                    contract=task.contract, oracle=task.oracle, cases=task.cases[:-1]
                )
