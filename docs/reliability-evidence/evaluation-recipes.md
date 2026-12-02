# Explicit development evaluation recipes

Campaign planning now freezes one named recipe and uses it for generation,
protected judgment, resume, summaries and paired comparisons. `upstream` remains
the default. These selections are development evaluations, not certified scores.

| Recipe | Supported family | Public request |
|---|---|---|
| `upstream` | Existing supported upstream boundaries | Original pinned prompt |
| `qhe0-size-domain-v1` | Task 0 | Original pinned prompt |
| `qhe2-bell-statevector-v1` | Task 2 | Explicit Qiskit Statevector, two-qubit and amplitude-tolerance contract |
| `qhe14-bell-sampling-request-graph-v1` | Task 14 | Explicit Bell circuit and sampling request; trusted judge runs level-1 transpilation and 100 Aer shots |
| `qhe14-bell-sampling-request-graph-v2` | Task 14 | Same request and judge check with required ordered shot evidence on a pass |
| `task82-file-semantic-v1` | Task 82 | Original pinned prompt |
| `task82-file-semantic-v2` | Task 82 | Original pinned prompt; reject files without the required QPY magic |
| `qhe141-pauli-group-anticommutator-v1` | Task 141 | Explicit Pauli contract appended before request freezing |
| `qhe113-barrier-metrics-v1` | Task 113 | Explicit observable metrics and no-mutation contract appended before request freezing |
| `qhe113-barrier-metrics-graph-v2` | Task 113 | Same explicit contract with an observed input-state check |
| `qhe116-evolution-semantics-v1` | Task 116 | Explicit evolution matrix, phase and behavioral scoring contract |
| `qhe120-diagonal-semantics-v1` | Task 120 | Explicit diagonal, global-phase allowance and no-mutation contract |
| `qhe63-explicit-bases-v1` | Task 63 | New three-argument BB84 task with receiver bases supplied publicly |
| `qhe149-most-common-bitstring-v1` | Task 149 | Explicit unique-most-common BitArray string contract with varied counts and insertion orders |
| `qhe50-remove-position-graph-v1` | Exact pinned task 50 | Position-sensitive circuit editing with both input mutation and copied results allowed; graph protocol 4 |
| `qhe145-inverse-qft-graph-v1` | Exact pinned Task 145 ancestry | [Full inverse Fourier action at widths 0–10](task145-inverse-qft.md), with explicit ordering, zero width and phase tolerance |
| `qhe145-inverse-qft-wide-graph-v2` | Exact pinned Task 145 ancestry | Same public inverse Fourier contract with the [dense graph resource profile](task145-inverse-qft.md#dense-graph-resource-profile) |
| `qhe147-controlled-y-graph-v1` | Exact pinned Task 147 | [Preserve the supplied circuit and append four-controlled Pauli Y](task147-controlled-y.md), with a declared width range and phase convention |
| `qhe148-logical-routing-graph-v1` | Exact pinned Task 148 | [Preserve logical circuit action under directed SWAP routing](task148-logical-routing.md), with declared topology, gate and resource bounds |

Select exact tasks; a revision rejects other families rather than filtering or
falling back. From `engine/`, with a model specification and an inspected immutable
image ID, the task 141 example is:

```powershell
uv run graybench campaign-plan model.json ../data/datasets pauli-setup.json --name pauli-development --image $image --evaluation-recipe qhe141-pauli-group-anticommutator-v1 --task normal/qiskitHumanEval/141 --task hard/qiskitHumanEval/141
uv run graybench campaign-create pauli-setup.json ../data/datasets pauli.sqlite
uv run graybench campaign-step pauli.sqlite RUN_ID ../data/datasets
```

Each step performs at most one generation or judgment. Planning and creation do
not call the model. Generation uses the configured provider and may incur costs.
Use the returned run ID and `--docker PATH` if Docker is not on PATH.

The setup binds the recipe and applicable limits. Task 82 propagates its output
limit to candidate, isolated QPY decoder and oracle; parser timing is separately
bound. A real Docker regression verifies that an oversized parser response stops
at the parser boundary. A parser rejection remains unscored, not an automatic
incorrect answer.

For either task 82 file recipe, `campaign-plan --parser-image sha256:...` freezes
a separate QPY decoder image. The candidate and oracle keep `--image`.
The parser digest is stored in the setup and judge identity; changing it after
planning fails cohort validation. The option is rejected for other recipes.
The patched-parser development build and controls are documented in
[task82-semantic-track.md](task82-semantic-track.md).

Task 141 revisions are reconstructed before cohort validation and provider
request hashing. Original task records cannot be substituted after planning.
Private tests and references remain outside provider requests. Saved contexts
identify the recipe in summaries; that field records the declared setup and is
not independent certification. Old context-free runs report no declared recipe.

`comparison-plan` loads revised tasks from both setups. `compare` reconstructs
strengthened tasks from both saved run contexts and validates their protocols.
The existing context-free upstream comparison path remains supported. Do not mix
upstream scores with revisions or silently rejudge old answers against new public
contracts. Source-bound historical runs require their original engine bytes and
runtime; these changes do not upgrade old evidence.

## Retained integration evidence

`GrayBench-v3-evaluation-recipe-demo.json` and its SQLite ledger record six runs:
valid and invalid authored answers for each of the three revision recipes, each
covering the pinned normal and hard variants. All twelve protected judgments
matched their expected outcome: six passes and six failures. HTTP responses were
deterministic authored fixtures, not model generations. No model API was called.

Each comparison plan was saved before its generation fixtures. The ledger binds
setup, source, public requests, raw responses and protected judgments; verification
passed. Source bytes remained unchanged across the demonstration. All comparisons
remain publication-ineligible. A single family per comparison cannot estimate
between-family uncertainty; these fixtures establish lifecycle behavior only.

Tests additionally cover wrong-family selection, unknown recipes, setup round
trips, changed limits, private sentinels and CLI reconstruction. Independent oracle
certification, full task admission and live provider calibration remain unfinished.

Report SHA-256: `e54753eb47c871f91106a06563ecf92dfe9ad1cf1e6c34d6403a009e11c2e37f`.
Ledger SHA-256 after close: `5a216c9741d39dc141c0df77313e4a7af8fd655cb7b9513d13993b38b4270611`.
The report is retained as [evaluation-recipe-demo.json](evaluation-recipe-demo.json).
It binds actual worktree bytes, which may differ from Git LF blobs on Windows.
Final validation: 365 tests passed with Docker enabled in 136.20 seconds, with
no failures, errors or skips; Ruff lint and formatting passed.

The [task 116/120 gate revisions](gate-semantics-revisions.md) use independent
expected matrices over varied inputs. They score returned behavior and explicitly
do not certify the named synthesis/construction procedure.

The [task 63 explicit-bases revision](task63-explicit-bases-revision.md) replaces
hidden receiver-basis randomness with a public third argument in a separate
development recipe. Protected positive implementations and mutants pass their
predeclared controls, but the finite task remains release-ineligible.

The [task 2 Bell-state revision](task2-statevector-revision.md) replaces the
upstream call to candidate-controlled `equiv` with a trusted amplitude check.
Its native and protected positive/negative controls run, but
[candidate-side encoder and graph snapshot substitution](protected-worker-encoder-integrity.md)
still produce authored protected false passes. Task admission remains pending;
the recipe is release-ineligible.

The [task 149 most-common-bitstring revision](task149-most-common-revision.md)
adds order-diverse count cases under a separate public contract. Its host checks
pass, but protected Docker controls and independent review remain open; it is
release-ineligible.

The [Task 150 conditional-loop revision](task150-conditional-loop.md) checks
the preserved prefix, iteration values, measured-bit predicate and break scope
in both suites.

The [Task 110 Clifford-list condition](task110-campaign-judge.md) checks the
requested number of circuits and the original Clifford action of every output.

The [conditional preparation judges](conditional-preparation-judges.md)
check the gates, measurements and full correction truth tables for Tasks
121 and 128 in both suites.

The [Bloch-sphere coverage judges](bloch-coverage-judges.md) check
equator and whole-sphere reachability for Tasks 109 and 111 in both suites.
The [affine circuit value conditions](affine-circuit-values.md) use the
original typed angle records to grade rational parameterizations.

The [fixed-gate conditions](fixed-gate-conditions.md) check the complete
two-qubit action and the declared gate rules for Tasks 4 and 57–60.

The [reversible bitwise conditions](bitwise-truth-table-conditions.md)
verify every local basis input for XOR, AND, OR and NOT in Tasks 53–56.

The [rotation conditions](rotation-conditions.md) check symbolic and bound
RX, complete U rotation action, and controlled rotation order and operands
for Tasks 7, 8, 13 and 38.

The [circuit sequence and action conditions](circuit-sequence-conditions.md)
check tensor and inverse action, controlled gate order and wire placement,
and delay timing for Tasks 44, 69, 70, 71, 87 and 130.

The [circuit inspection and editing conditions](circuit-inspection-conditions.md)
verify splits, counts and filters for Tasks 74, 79, 80, 95 and 99.

The [quantum output conditions](quantum-output-conditions.md) verify
complete state, operator, and dihedral values for Tasks 5, 39, 42, 83, 92,
105, 106 and 107.

The [oracle and Fourier-transform conditions](oracle-fourier-conditions.md)
verify Boolean oracle behavior and complete Fourier actions for Tasks 23,
24, 36, 65 and 78.

The [measured protocol conditions](measured-protocol-conditions.md) check
superdense coding, Simon's promise, CHSH measurement bases, and Bell circuit
conversion for Tasks 52, 64, 67 and 91.

The [trusted sampling conditions](trusted-sampling-conditions.md) verify the
Bernstein–Vazirani algorithm and classical-bit ordering using judge-owned
single-shot observations for Tasks 37 and 75.

The [circuit artifact conditions](circuit-artifact-conditions.md) verify a
real GHZ diagram and a bounded OpenQASM 2 conversion for Tasks 3 and 81.

The [gate basis and controlled action conditions](controlled-basis-conditions.md)
check complete operators, basis membership, and wire placement for Tasks
10, 17, 84, 89, 90, and 118.

The [seeded count conditions](seeded-count-conditions.md) bind local
simulator settings and grade both preparation and count extraction for
Tasks 1, 15, 31, 33, 40 and 96.

The [circuit generation conditions](circuit-generation-conditions.md)
verify seeded Clifford, binary linear, synthesized Clifford and measured
circuit results for Tasks 45, 46, 93 and 127.

The [uniform and batch sampling conditions](uniform-batch-sampling.md)
verify state preparation and decode actual local sampler results for
Tasks 34, 47, 48 and 132.

The [dynamic measurement conditions](dynamic-measurement-conditions.md)
verify teleportation transfer, measurement operands and full conditional
gate actions for Tasks 51, 61, 72, 73 and 88.

The [circuit representation conditions](circuit-representation-conditions.md)
verify bounded DAG results and OpenQASM 2 and 3 exports for Tasks 26, 27, 85 and 94.
