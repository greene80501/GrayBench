"""Replay the archived circuit and protocol controls on the frozen Protected judges."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from audit_circuit_synthesis_controls import main
from graybench.identity import canonical
from graybench.oracle_review import Probe


# Each clause is quoted from the current public contract. The archived
# negative case was selected for that clause, before current execution.
CLAUSES = {
    15: ("bell-state", "return a two-qubit circuit preparing phi-plus", "wrong-preparation"),
    16: ("mapped-action", "Retain the logical operation up to global phase", "incorrect-1"),
    18: ("readout-destinations", "measure each logical qubit into its own same-index classical bit", "incorrect-2"),
    19: ("terminal-barrier", "a single barrier across its eleven final logical positions", "incorrect-2"),
    21: ("bell-action", "H on logical qubit 0 followed by CX from qubit 0 to qubit 1", "incorrect-1"),
    22: ("alap-schedule", "as-late-as-possible scheduling", "incorrect-2"),
    25: ("coupling-links", "Every CX and SWAP must use a link.", "incorrect-3"),
    27: ("dag-order", "the appended Hadamard on qubit 0, in that order", "incorrect-1"),
    28: ("bell-probabilities", "Plot the ideal probabilities (or exactly proportional counts)", "incorrect-1"),
    29: ("bell-layout-action", "Bell circuit with H on logical 0 and CX from 0 to 1", "incorrect-5"),
    30: ("city-density-values", "Plot signed density entries", "incorrect-2"),
    31: ("bell-state", "return a two-qubit circuit preparing phi-plus", "wrong-preparation"),
    33: ("seeded-operator", "in the order of seeds 0 and 1", "wrong-preparation"),
    34: ("named-bell-states", "Prepare (|00> + |11>)/sqrt(2)", "wrong-preparation"),
    40: ("requested-state", "return its three-qubit pure preparation from |000>", "wrong-preparation"),
    45: ("signed-tableau", "The entire signed boolean tableau must match.", "weak-upstream"),
    47: ("uniform-coin", "makes 0 and 1 equally likely", "wrong-preparation"),
    48: ("uniform-byte", "a uniform distribution over all 256 computational-basis outcomes", "wrong-preparation"),
    49: ("interference-action", "Its logical action is H on qubit 0, CX with control 0 and target 1", "incorrect-1"),
    51: ("sender-prefix", "Realize the supplied data as a prefix of operations on the sender", "incorrect-3"),
    52: ("message-encoding", "Encode the rightmost bit with Z and the leftmost bit with X on qubit 0", "wrong"),
    61: ("single-measurement", "The only circuit instruction is a measurement", "incorrect-1"),
    64: ("simon-oracle-action", "XORing f(x) into the target for every target basis state", "distribution-only"),
    67: ("all-chsh-settings", "The local observables and the exact joint distribution are checked for every pair of settings.", "wrong"),
    68: ("observation-rotation", "apply exactly cycles identical RY(pi/cycles) gates on qubit 0", "incorrect-4"),
    72: ("retained-condition-prefix", "Preserve its registers, global phase and existing instruction prefix.", "incorrect-3"),
    73: ("retained-measurement-prefix", "Preserve its registers, global phase and existing instruction prefix.", "incorrect-3"),
    74: ("barrier-segments", "Split the circuit at each top-level Barrier and return the segments as a list of circuits in order.", "wrong"),
    75: ("python-bools", "one plain list of Python bool values", "integer-bits"),
    76: ("wire-rewrite", "Replace each ordinary one-qubit Z with exactly H, X, H on the same logical wire.", "incorrect-1"),
    77: ("requested-probability", "produce the given computational-basis probabilities", "incorrect-1"),
    79: ("instruction-count", "Return the total top-level instruction count", "wrong"),
    80: ("gate-count", "Return the top-level Qiskit Gate count", "wrong"),
    85: ("qasm-unitary-action", "preserve the full unitary action up to overall phase", "incorrect-1"),
    88: ("branch-action", "apply Z for bit value 1 and X for bit value 0", "incorrect-1"),
    91: ("instruction-name", "Return a plain Qiskit Instruction named bell_instruction", "wrong"),
    93: ("clifford-action", "Any synthesis with the same full operator is accepted.", "wrong"),
    94: ("qasm-include", "The optional include is stdgates.inc.", "incorrect-2"),
    95: ("recursive-barriers", "all Barrier instructions removed at the top level and recursively from control-flow blocks", "wrong"),
    96: ("bell-state", "return a two-qubit circuit preparing phi-plus", "wrong-preparation"),
    99: ("unbound-gates", "every top-level Qiskit Gate that has any unbound parameter removed", "wrong"),
    100: ("approximation-basis", "into standard H, T and Tdg gates", "incorrect-3"),
    101: ("physical-wire-order", "Physical device qubit i is circuit qubit i.", "incorrect-1"),
    103: ("distinct-backends", "Return a list of distinct exported class names", "incorrect-1"),
    124: ("noise-action", "all directed local and global quantum channel actions", "incorrect-3"),
    127: ("terminal-readout", "measure qubit i into classical bit i exactly once after all gates", "wrong"),
    135: ("readout-positions", "Use qubit_zero only for physical qubit 0 and default for all other qubits", "incorrect-3"),
}


def pass_role(number):
    return "integer-masks" if number == 75 else "alternative"


def digest(raw):
    return sha256(raw).hexdigest()


def prior_outcome(record):
    if isinstance(record, str):
        return record
    if not isinstance(record, dict):
        return None
    for field in ("protected", "terminal", "judgment", "result"):
        nested = prior_outcome(record.get(field))
        if nested in ("pass", "fail"):
            return nested
    return record.get("outcome")


def verify_archived_candidate(root, key, folder, row, expected):
    if Path(folder).name != folder:
        raise ValueError("Expected a local archive directory name")
    suite, _, number = key.split("/")
    name = f"{suite}-{number}-{row['role']}"
    if (row["case"], row["folder"], row["outcome"]) != (name, folder, expected):
        raise ValueError(f"Archive index does not bind {key}/{row['role']}")
    base = root / folder
    plan_raw = (base / "plan.json").read_bytes()
    report_raw = (base / "report.json").read_bytes()
    provenance = {
        "folder": folder,
        "plan_sha256": digest(plan_raw),
        "report_sha256": digest(report_raw),
    }
    if any(row[field] != provenance[field] for field in provenance):
        raise ValueError(f"Archive plan or report changed for {name}")
    plan, report = json.loads(plan_raw), json.loads(report_raw)
    entry = plan["controls"][name]
    observed = report.get("controls", report.get("results"))
    raw = (base / name / "candidate/candidate.py").read_bytes()
    if (
        report.get("plan_digest", report.get("plan_sha256"))
        not in (digest(plan_raw), digest(canonical(plan)))
        or prior_outcome(observed[name]) != expected
        or entry["source_task_digest"] != row["source_task_digest"]
        or digest(raw) != row["candidate_sha256"]
        or digest(raw) not in [item for item in entry.values() if isinstance(item, str)]
    ):
        raise ValueError(f"Historical record no longer binds {name}")
    return provenance, {
        "file_sha256": row["candidate_sha256"],
        "source_task_digest": row["source_task_digest"],
        "completion": raw.decode("utf-8"),
        "outcome": expected,
        "archive_folder": folder,
    }


def stage_archive(root, inventory, output):
    indexed = json.loads(inventory.read_bytes())["verified_candidate_pairs"]
    required = {f"{suite}/qiskitHumanEval/{number}" for suite in ("normal", "hard") for number in CLAUSES}
    if set(indexed) != required:
        raise ValueError("Archive index differs from the declared task set")
    archives, cases = {}, {}
    for key, selection in sorted(indexed.items()):
        number = int(key.rsplit("/", 1)[1])
        folder = selection["archive_folder"]
        cases[key] = {}
        for name, expected in ((pass_role(number), "pass"), (CLAUSES[number][2], "fail")):
            matches = [row for row in selection["candidates"] if row["role"] == name]
            if len(matches) != 1:
                raise ValueError(f"Expected one archived {key}/{name} control")
            provenance, candidate = verify_archived_candidate(root, key, folder, matches[0], expected)
            if archives.setdefault(folder, provenance) != provenance:
                raise ValueError(f"Conflicting archive provenance for {folder}")
            cases[key][name] = candidate
    with output.open("xb") as stream:
        stream.write(canonical({"archives": archives, "cases": cases}))


def replay():
    archive = json.loads(Path(__file__).with_name("retained-circuit-protocol-controls.json").read_bytes())
    requirements = {
        number: ((identifier, text, pass_role(number), negative),)
        for number, (identifier, text, negative) in CLAUSES.items()
    }

    def probes(source):
        number = int(source.public.task_id.rsplit("/", 1)[1])
        key = f"{source.public.suite}/{source.public.task_id}"
        cases = archive["cases"][key]
        roles = {pass_role(number): "pass", CLAUSES[number][2]: "fail"}
        if set(cases) != set(roles):
            raise ValueError(f"Archive pair differs for {key}")
        for name, expected in roles.items():
            item = cases[name]
            if (
                item["source_task_digest"] != source.digest
                or item["outcome"] != expected
                or digest(item["completion"].encode()) != item["file_sha256"]
                or item["archive_folder"] not in archive["archives"]
            ):
                raise ValueError(f"Archived candidate does not bind {key}/{name}")
            yield Probe(name, expected, f"Retained {item['archive_folder']} control for {key}/{name}",
                        item["completion"])

    main(
        requirement_definitions=requirements,
        probes_for=probes,
        schema="frozen-retained-circuit-protocol-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "stage":
        stage_archive(*(Path(arg) for arg in sys.argv[2:]))
    else:
        replay()
