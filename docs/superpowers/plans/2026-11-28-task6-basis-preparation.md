# Task 6 Basis Preparation Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans or superpowers:subagent-driven-development. Steps use checkboxes for tracking.

**Goal** Detect wrong-width and wrong-state circuit answers without requiring a particular synthesis method.

**Architecture** Preserve both pinned upstream variants. Add a separately named, source-bound graph condition with the same normal and hard interfaces and explicit basis index, widths, and tolerance. Use the existing graph bridge and compare the returned circuit's deterministic density matrix with the independently specified basis projector.

**Tech stack** Python 3.12, Qiskit 2.4.2, graph protocol 4, and pytest.

- [x] Bind the original test and show that a constant five-qubit circuit passes both upstream variants.
- [x] Write failing controls for width, ordering, correct alternatives, mixed states and invalid circuit returns.
- [x] Implement and register the Task 6 graph condition. Freeze its request and judge identities for both suites.
- [x] Verify the authored controls and public request boundaries and document the local evidence.
