# Published Baseline Audit Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans or superpowers:subagent-driven-development. Steps use checkboxes for tracking.

**Goal** Make the conditions behind published Qiskit HumanEval scores inspectable against a validated GrayBench plan.

**Architecture** A source record stores one published score and distinguishes facts about that score from separate public reference artifacts. An offline command validates a GrayBench setup using its existing track rules, compares declared conditions, and optionally compares task content against a SHA-256-pinned JSONL file. A plan alone has no observed generations, judgments, or score.

**Tech stack** Python 3.12, Pydantic, argparse, and pytest.

- [x] Test missing conditions, factual differences, corpus integrity, task joins, and protected prompt revisions.
- [x] Implement the versioned baseline record, strict input handling, and deterministic audit command.
- [x] Check the original QHE paper, IBM's Qwen2.5 normal and hard entries, and a published ScienceEval entry. Run the audit against both pinned GrayBench suites and retain results tied to the exact input artifacts.
- [x] Verify an independent replay and review the code. Record the replay and focused regression evidence in the audit documentation.
