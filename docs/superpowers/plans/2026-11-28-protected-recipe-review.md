# Protected recipe oracle review packet implementation plan

> **For agentic workers:** Execute the plan with the existing review-packet workflow and verify changes before publication.

**Goal:** Give a reviewer the trusted configuration and private test input of every recipe-routed Protected task in each frozen offline suite.

**Design:** Add an optional artifact to the existing admission packet builder. Reuse its pinned setup validation, coverage record, judge configuration and atomic output directory. Bind the recipe file to coverage and record each exact judge manifest and trusted payload. Keep the signed value-case target in its existing format.

- [x] Add a regression for the optional recipe artifact against both pinned suites.
- [x] Export the recipe configuration and private payload only for recipe conditions. Include the file in replay and retain exact legacy output by default.
- [x] Verify the current Gemini and Ollama setups reproduce the same bytes. Check a changed private payload fails replay.
- [x] Document the scope and prepare the verified source for the existing draft PR.
