"""Qualify the production Task 113 graph recipe against its pinned public contract."""

from pathlib import Path

from audit_circuit_synthesis_controls import change, main
from audit_published_test_differences import body_completion
from audit_revised_task_controls import BARRIER, REQUIREMENTS
from audit_revised_task_controls import probes as prior_probes
from graybench.oracle_review import Probe

MUTATIONS = (
    (
        "changed-operations",
        "Remove the input operations after computing the metrics.",
        "qc.data.clear()",
    ),
    (
        "changed-phase",
        "Change the input circuit phase after computing the metrics.",
        "qc.global_phase += 0.5",
    ),
    (
        "changed-metadata",
        "Change the input metadata after computing the metrics.",
        "qc.metadata['tag'] = 1",
    ),
)


def probes(source):
    metrics = change(BARRIER, "return PropertySet(", "result = PropertySet(")
    return (
        *prior_probes(source),
        *(
            Probe(
                name,
                "fail",
                rationale,
                body_completion(source, "qc", f"{metrics}\n{statement}\nreturn result"),
            )
            for name, rationale, statement in MUTATIONS
        ),
    )


if __name__ == "__main__":
    main(
        requirement_definitions={
            113: (
                *REQUIREMENTS[113],
                *(
                    (
                        "input-" + name.removeprefix("changed-"),
                        "Do not mutate the supplied circuit.",
                        "manual-filter",
                        name,
                    )
                    for name, _, _ in MUTATIONS
                ),
            ),
        },
        probes_for=probes,
        schema="frozen-barrier-input-state-controls-v2",
        script=Path(__file__),
        description=__doc__,
    )
