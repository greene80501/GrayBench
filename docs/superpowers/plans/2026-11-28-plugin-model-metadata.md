# External Adapter Model Metadata Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans or superpowers:subagent-driven-development. Steps use checkboxes for tracking.

**Goal** Let an installed native adapter make a development run with reproducible provider-reported model metadata.

**Architecture** A versioned model-spec option freezes one per-model metadata request and the JSON fields that identify the returned model and revision. Planning and transport check the installed adapter's operation. The ledger verifies the recorded request, response and derived identity without importing the plugin. Existing discovery methods retain their serialized identities.

**Tech stack** Python 3.12, Pydantic, HTTPX, SQLite and pytest.

- [x] Test a real installed-entry-point fixture, stable and drifting metadata, offline replay and contradictory evidence.
- [x] Add the model metadata contract and validation at planning, dispatch and ledger replay.
- [x] Exercise the local HTTP boundary with fixed responses, verify both accepted and stopped states, and retain local evidence.
- [x] Review compatibility and preserve the focused and historical replay verification records.
