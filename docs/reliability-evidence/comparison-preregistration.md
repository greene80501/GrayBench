# Timestamp comparison commitments

Freeze the comparison plan and create the two ledger runs before sending
model requests. The timestamp commitment binds the plan's exact SHA-256,
the ordered run IDs, the stored protocol manifests, and the two run
creation events. Creating the commitment requires both selected runs to
have distinct run IDs and zero recorded attempts. Both paired-family and exact binary
comparison plans are supported.

From `engine/`, freeze the commitment and create an RFC 3161 request.
The request carries the commitment hash and a nonce. [RFC 3161](https://www.rfc-editor.org/rfc/rfc3161.html)

```sh
uv run --locked python ../docs/reliability-evidence/verify_comparison_timestamp.py freeze PLAN.json LEFT.sqlite LEFT_RUN RIGHT.sqlite RIGHT_RUN COMMITMENT.json
openssl ts -query -data COMMITMENT.json -sha256 -cert -out COMMITMENT.tsq
```

Obtain a response before dispatch from a timestamp authority accepted by
the reviewer. Keep the query, response, commitment, and original plan.
Supply the authority's trust certificates through a separate trusted
channel. Check the original query's nonce when receiving the response.
The archive check below validates the commitment digest and the signed
time. Retain the authority's revocation evidence for review.
[OpenSSL timestamp verification](https://docs.openssl.org/3.5/man1/openssl-ts/#timestamp-response-verification)

```sh
openssl ts -verify -queryfile COMMITMENT.tsq -in COMMITMENT.tsr -CAfile TRUSTED_CA.pem
```

```sh
uv run --locked python ../docs/reliability-evidence/verify_comparison_timestamp.py verify PLAN.json LEFT.sqlite LEFT_RUN RIGHT.sqlite RIGHT_RUN COMMITMENT.json --receipt COMMITMENT.tsr --trusted-ca TRUSTED_CA.pem --output TIMING.json
```

Use `--openssl` with an absolute OpenSSL 3 executable path when needed.
The verifier checks the supplied trust chain at the signed time. It
reports the trust-file and receipt digests, the authority policy, and
the signed accuracy when present. The archived verification uses an
explicit trust file and performs no automatic revocation lookup.

Both read-only ledger snapshots must verify and match their commitment
entries. The verifier compares the latest time allowed by the signed
accuracy with the earliest recorded attempt in either run. Empty
ledgers, unspecified accuracy, and overlapping times have separate
statuses. The ordering uses the recorded ledger clocks. Earlier
unrecorded trials and the accuracy of those clocks require separate
evidence. SQLite can create WAL coordination files during read-only
inspection.

Keep the timing report alongside the [comparison output](paired-comparisons.md),
which verifies the task roster, request audit, and scoring. Both
verification commands make zero model requests. An independent reviewer
still determines release eligibility.

## Verification

The CLI created and replayed commitments for the four Normal and Hard
planning fixtures using a local test authority. Each signed response
matched the exact plan and both recorded run creations. All eight ledgers
had zero attempts. The test authority generated no production receipts.

With synthetic recorded attempts, the verifier accepted a time bound
before dispatch and reported an overlap when the accuracy window reached
the earlier attempt. It rejected changed plan bytes, an unknown trust
chain, a substituted run, an altered creation-event digest, duplicate
run IDs, and protocol serialization drift. The focused regression passed
59 tests. Two integrated comparison cases required Docker and were skipped.

| Evidence | SHA-256 |
| --- | --- |
| Planning-fixture commitment replay | `0699a0a46b3de8d90a4c278b5fed0fb2dc2f306a6f9924b826938f675b281bc8` |
| Focused regression JUnit | `658a7a354aafd72fb988a8ee882057e2225e07536fa4d4fe69d31d8cbc580ea8` |

## External receipts for the frozen development comparisons

DigiCert signed eight commitments for the Gemini–Qwen and GPT‑4o mini–Gemini
development comparisons. Each set covers Native and strengthened Normal
and Hard. They share the four Gemini runs. The 12 distinct ledgers had
zero recorded attempts when the receipts were obtained and replayed.
The requests carried SHA-256 imprints and nonces. [DigiCert timestamp service](https://knowledge.digicert.com/general-information/rfc3161-compliant-time-stamp-authority-server)

All eight receipts matched their exact commitments and original request
nonces. Verification used the published DigiCert Trusted Root G4 fingerprint
and the matching root already present in the Windows trust store. OpenSSL
validated the signer and issuing certificate for each receipt against the
issuer CRLs at each signed time. A receipt from another pair failed the
imprint check. An otherwise matching request with a new nonce failed
the nonce check. [DigiCert root fingerprints](https://knowledge.digicert.com/general-information/digicert-trusted-root-authority-certificates)

The receipts give signed UTC times and omit the signed accuracy field. The
verifier requires a stated accuracy to calculate the latest possible signing
time and compare it with the recorded attempt clocks. The plans remain
development runs.
[RFC 3161 time accuracy](https://www.rfc-editor.org/rfc/rfc3161.html#section-2.4.2)

The receipts, verification reports, and CRLs are retained in the calling
workspace under `outputs/comparison-timestamp-evidence-20261128/`.

| Evidence | SHA-256 |
| --- | --- |
| Verification index | `35870ec26bab9434a37c51f5cdf78b25ce0d4e89db900d8607530014305756a6` |
| Revocation and tamper checks | `31a6fdf0914185b3799e22752cdc7f37a5a3ed3a8a11fc8102382e93634234a4` |
