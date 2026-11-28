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
