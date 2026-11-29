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
