# Output Budget Ladder Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans or superpowers:subagent-driven-development. Steps use checkboxes for tracking.

**Goal** Measure how often an exact model reports a generation limit at predeclared output caps.

**Architecture** Freeze the existing campaign setups and compare their prepared HTTP requests after removing only the documented cap field. Bind each result to the original setup and a verified read-only ledger. Replay provider finish categories from captured responses and preserve unresolved slots. A declared target setup can establish family disjointness for the planned diagnostic.

**Tech stack** Python 3.12, Pydantic, HTTPX evidence, SQLite and pytest.

- [x] Test cap-only changes, provider finish categories, identical task and generation controls, disjointness and incomplete evidence.
- [x] Implement the frozen plan and deterministic report with an offline CLI verifier.
- [x] Exercise the planner and report with paired normal and hard fixture ledgers and retain the replay evidence.
- [ ] Verify the adjacent provider and ledger regressions, then record the result in draft PR #3.
