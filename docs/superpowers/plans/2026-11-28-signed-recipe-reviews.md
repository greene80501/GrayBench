# Signed Protected recipe reviews implementation plan

> **For agentic workers:** Use the existing signing procedure and the pinned review packet replay.

**Goal:** Bind each signed assessment of a Protected recipe task to the exact archived test payloads and judge configurations.

1. Reuse the packet replay and signed task review checks. Bind the selected task keys, frozen source, coverage hash and private recipe hash in the signed assessment record.
2. Verify the scope and evidence before accepting the supplied assessments. Compare the note hashes checked during validation with the note hashes checked by the signature verifier.
3. Test the selection, editable notes and mismatches. Exercise the workflow with the actual pinned packet and two temporary test signing keys.
4. Document the review workflow and retain the private evidence locally. Publish the verifier and focused tests to the draft PR.
