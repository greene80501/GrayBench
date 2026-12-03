"""Freeze and replay same-cohort comparisons of admitted private runs."""

from graybench.comparison import (
    HOLDOUT_METHOD,
    ComparisonPlan,
    capture_holdout_run,
    compare_runs,
    make_plan,
)
from graybench.holdout_campaign import VerifiedHoldout, replay_holdout_setup
from graybench.ledger import StateError


def _freeze_run(ledger, run, verified):
    ledger.db.execute("BEGIN")
    try:
        ledger.verify()
        setup = replay_holdout_setup(ledger, run, verified)
        if ledger.db.execute(
            "SELECT 1 FROM attempts a JOIN samples s ON a.sample_id=s.id WHERE s.run_id=? LIMIT 1",
            (run,),
        ).fetchone():
            raise StateError("Freeze the holdout comparison before either run records any attempts")
        bound = capture_holdout_run(ledger, run)
        ledger.db.execute("COMMIT")
    except BaseException:
        ledger.db.execute("ROLLBACK")
        raise
    return setup.protocol, bound


def freeze_holdout_comparison(
    verified: VerifiedHoldout,
    left,
    left_run,
    right,
    right_run,
    *,
    seed,
    configuration_comparison,
    resamples,
    confidence,
):
    if left_run == right_run:
        raise StateError("A private holdout comparison requires two distinct runs")
    a, a_binding = _freeze_run(left, left_run, verified)
    b, b_binding = _freeze_run(right, right_run, verified)
    return make_plan(
        a,
        b,
        verified.tasks,
        seed=seed,
        configuration_comparison=configuration_comparison,
        resamples=resamples,
        confidence=confidence,
        holdout_runs=(a_binding, b_binding),
    )


def replay_holdout_comparison(
    verified: VerifiedHoldout, plan: ComparisonPlan, left, left_run, right, right_run
):
    if plan.method != HOLDOUT_METHOD or plan.holdout_runs is None:
        raise StateError("Expected a frozen private holdout comparison plan")
    if tuple(run.run_id for run in plan.holdout_runs) != (left_run, right_run):
        raise StateError("Recorded run differs from the frozen holdout run identity")
    for book, run, protocol in ((left, left_run, plan.left), (right, right_run, plan.right)):
        setup = replay_holdout_setup(book, run, verified)
        if setup.protocol != protocol:
            raise StateError("Stored holdout setup differs from its frozen comparison protocol")
    return compare_runs(plan, left, left_run, right, right_run, tasks=verified.tasks)
