# Signed task admission reviews

A reviewer can sign an assessment of specific normal and hard
protected task cards. The review target binds the exact admission
bundle manifest, recomputed audit, inventory and selected cards.
It reports structural blockers and whether the inventory source and
finding registry match the checkout.

Pass `--oracle-roster PRIVATE_CASES.json` to include a private-call
packet in the target. GrayBench verifies its inventory and source,
the selected cards and judge digests, and the ordered private calls
against each frozen judge manifest. The target records the packet's
SHA-256. This binds the call data the reviewer is asked to assess.
Connecting those calls to the public requirements remains part of the review.

## Prepare and verify an assessment

```sh
graybench admission-review-target BUNDLE CACHE TARGET.json \
  --task normal/qiskitHumanEval/2 --task hard/qiskitHumanEval/2
graybench admission-review-statement TARGET.json REVIEWER approve NOTES.md STATEMENT.json
ssh-keygen -Y sign -f REVIEWER_KEY -n graybench-task-review-v1@github.com STATEMENT.json
graybench admission-review-verify TARGET.json BUNDLE CACHE ALLOWED_SIGNERS \
  --review STATEMENT.json NOTES.md STATEMENT.json.sig
```

Supply the original private-call packet during verification when the
target included it. Reviewers may record an `approve` or `reject`
decision. The statement binds their principal, the target and the
exact review notes. The verifier replays the entire bundle and checks
every supplied signature. Provide a separate `--review` for each
assessment. A valid rejection keeps the result at
`rejection_recorded`. Two approval signatures require two authorized
principals and two distinct verified signing-key fingerprints.

The verifier takes its trust policy from the supplied OpenSSH
`ALLOWED_SIGNERS` file. Obtain that file separately from the review
artifacts. Verification uses one reported UTC clock value for the
whole batch. For an archived policy with a validity window, use
`--verify-at YYYYMMDDHHMMSSZ` with a time established independently
of the statement. This chooses the policy evaluation time. A detached
signature alone supplies no trusted signing timestamp.
[OpenSSH signing and allowed-signers reference](https://man.openbsd.org/ssh-keygen#ALLOWED_SIGNERS)

The report summarizes the supplied statements and always leaves
publication eligibility false. The independent review process must
establish reviewer qualification, separate key ownership, and the
complete set of responses. Runtime qualification, oracle adequacy,
finding resolution, and release approval have their own evidence.

## Assess value tasks

Use a packet built with the [current control logs](current-admission-review-packet.md#include-current-sandbox-controls).
Select value tasks with `admission-review-target` and supply
`--oracle-roster PACKET/private-cases.json`. For each clause, the requirement
map names the frozen private calls, passing alternatives, and rejected
answers. A rejection can be a test failure or a candidate error. The
generated notes preserve the observed outcome for each witness and
link the known findings to specific requirements.

From `engine/`, generate the notes, fill in `assessment`, then sign the
completed notes with the same statement and OpenSSH commands above.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/review_value_oracles.py \
  notes PACKET CACHE NORMAL_SETUP.json HARD_SETUP.json TARGET.json REQUIREMENTS.json NOTES.json
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/review_value_oracles.py \
  verify PACKET CACHE NORMAL_SETUP.json HARD_SETUP.json TARGET.json REQUIREMENTS.json REPORT.json ALLOWED_SIGNERS \
  --review STATEMENT.json NOTES.json STATEMENT.json.sig
```

Verification rebuilds the packet and reproduces the requirement links before
checking the signatures. Supply the same `--condition-map` when a packet was
built with a custom map. Reviewers assess whether the selected witnesses
isolate the quoted clause and cover all relevant behavior.

The density task map links 26 public clauses on six Normal and Hard cards
to the frozen calls and observed controls. It identifies four upstream
findings for reviewers to assess. Linux and Windows produced byte-identical
notes. Two disposable keys exercised verification, and a valid test
signature over changed evidence was rejected. The map covers the clauses
cited in the notes. Other clauses and independent review remain open.
[Density requirement map](two-qubit-density-value-requirements.json) ·
[Verification receipt](artifacts/two-qubit-value-requirement-review-2026-12-01.json)

## Assess recipe tasks

Use a [recipe oracle packet](current-admission-review-packet.md#inspect-recipe-oracles)
and the two frozen Protected setups. From `engine/`, create a review target
selecting the recipe tasks and generate the structured notes template.

```sh
uv run --locked --extra dataset graybench admission-review-target PACKET CACHE TARGET.json \
  --task normal/qiskitHumanEval/110 --task hard/qiskitHumanEval/110
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/review_recipe_oracles.py \
  notes PACKET CACHE NORMAL_SETUP.json HARD_SETUP.json TARGET.json NOTES.json
```

The notes bind the target, engine source, selected task keys, public coverage
and full private recipe file. Each reviewer fills in the `assessment` field
with their analysis, chooses a decision, and signs an individual statement
using the established namespace.

```sh
uv run --locked graybench admission-review-statement TARGET.json REVIEWER approve NOTES.json STATEMENT.json
ssh-keygen -Y sign -f REVIEWER_KEY -n graybench-task-review-v1@github.com STATEMENT.json
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/review_recipe_oracles.py \
  verify PACKET CACHE NORMAL_SETUP.json HARD_SETUP.json TARGET.json REPORT.json ALLOWED_SIGNERS \
  --review STATEMENT.json NOTES.json STATEMENT.json.sig
```

Use the recipe verification report to assess signed recipe evidence. It
rebuilds the packet, checks the evidence in each supplied note, and verifies
the signatures over those exact note bytes. Add a separate `--review`
argument for each reviewer. Keep the packet and assessment material under
the authorized reviewer access policy.

When the packet was built with `--condition-map FROZEN_CONDITIONS.json`, supply
the same file to both the `notes` and `verify` commands.

### Bind isolated verdicts to individual requirements

For a schema 2 or 3 recipe packet, add `--requirements REQUIREMENTS.json
--control-log CONTROLS.jsonl` to both commands. The requirement map must cover
the selected task cards. Each entry quotes a clause from the frozen public
prompt and names passing alternatives and failed mutants that exercise it.
The verifier checks the complete control chain, the engine source, the
predeclared judge, the public contract identity and both the expected and
observed verdict. Each evidence link cites the verified case digest. The
schema 3 check also matches the receipt's recipe name against the frozen
manifest. The oracle link cites the frozen recipe payload, or its manifest
for an oracle without a payload. Reviewers assess whether those cases cover
the clause.

For controls recorded in separate runs, include all selected task keys in
one requirement map and repeat `--control-log` for each log in both
commands. The verifier checks every log against the frozen engine and
orders their distinct SHA-256 digests in the note. Conflicting records
for a cited case stop verification. A single distinct log is recorded
under `control_log_sha256`.

The Task 82 qualification combined the separate Normal and Hard logs.
Ten recorded cases supported six clause links. Reversing the log order
produced identical notes, and both earlier single-log notes reproduced
byte for byte. Two disposable signing keys exercised verification of the
combined notes. Removing either required log leaves missing evidence.
Independent task review remains pending. The qualification receipt has
SHA-256 `16f631aa3f9c52edd82688302e9fb50a7d2329240cbcf29b62612ad50ae9cd24`.

The [Task 66 map](task66-recipe-requirements.json) covers ten clauses in each
suite. All 20 requirement bindings verified against the isolated Task 66
log, and a second run produced byte-identical unsigned notes. The note
SHA-256 is `d968cf44377e7a9be3dcb8fd1281802a1aeb97d15e38beb82b61386de60226c5`.
Two disposable signing keys exercised the full signing and verification
path. Verification rejected the same signatures when the requirement
evidence was omitted. The focused regression passed 34 tests. Independent
review of the real task cards remains open. [Task 66 isolated evidence](task66-symmetric-w.md#isolated-controls-against-the-frozen-campaign-judges)

### Link known findings to the verified controls

A schema 2 requirement map adds a `finding_requirements` object. It lists the
same task keys as `tasks` and maps each frozen finding's UTF-8 SHA-256 to one or
more verified requirement IDs from that card. For a selected card with no
known findings, use an empty object. The verifier checks the complete
finding roster against the replayed coverage and records each finding's
exact text and requirement IDs in the notes. This binds a review to the
specific positive controls and failed mutants it cites.

Use the schema 2 map with the existing `--requirements` option for both
`notes` and `verify`. The five-family map covers ten findings across
Normal and Hard and cites 12 requirement links from the 18 verified
clauses. Reviewers assess whether each linked requirement and its controls
address the finding. Use the LF checkout bytes to reproduce the original
map digest.
[Five-family map](known-task-finding-requirements.json)
· [Control evidence](admission-control-audit.md#paired-controls-for-five-known-task-families)

Linux and Windows generated byte-identical notes from the frozen packet.
Two temporary test keys verified the signing path on those notes.
The verifier rejected both signatures after the cited requirement list
changed. The earlier schema 1 notes reproduced byte for byte.
[Verification receipt](artifacts/current-protected-review-2026-12-01/known-task-finding-review-verification.json)

## Verification

The unsigned handoff includes an eight-card target and a Task 139
normal and hard target from the preserved admission bundle. A third
target binds six normal and hard cards and 3,150 private calls from
the earlier archive. Both historical bundles reproduced without
changing their stored bytes. These targets retain their historical
source identities and show the open task-card blockers.
[Task 139 bundle](artifacts/admission-task139-current-2026-10-06/README.md) ·
[Private-call packet](artifacts/oracle-case-roster-2026-10-06-v2.json)

Temporary test keys verified independent test signatures and rejected
a key under two names, a changed statement, a changed review document,
and a signature from the ledger-bundle namespace. A time-limited policy
was checked both after expiry and at an explicit historical time. The
private-call check rejected a changed call even after its individual
checksum was recomputed. The focused regression passed 62 tests
without skips.

### Recipe review verification

The frozen packet covers 262 recipe tasks across Normal and Hard.
Two temporary test keys signed fixture assessments of the Normal and Hard
Task 110 oracles. Verification rebuilt the packet using the other model’s
setups and accepted both signatures. It rejected a valid signature over
a different private recipe digest. The focused regression also checked
the response to a substituted bundle manifest and an oversized packet file.

The signature fixture uses synthetic assessments. Independent task review
and isolated qualification remain open. The local signed verification report
is `outputs/signed-recipe-review-evidence-20261128/signed-fixture-verification-final.json`
with SHA-256 `c1bf2d64a78fe62d064e028e3b8393d598bf12b4a2af4da6d47a639ac00e8464`.
