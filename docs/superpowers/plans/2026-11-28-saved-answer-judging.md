# Saved answer judging implementation plan

> **For agentic workers:** Use superpowers:executing-plans for the steps below.

Freeze a new diagnostic judgment of an entire saved run without
modifying it or creating another provider attempt. Bind the source
ledger chain, archived protocol, sample slots, returned generations
and original judgments to the destination setup and engine source.
Check the destination's prepared path and body against each retained
request. Retain unreturned slots, and decline scoring on incomplete
or unscorable evidence.

Use the same task-judge factory as campaign reference checks. Require
the frozen local runtime before launching a judge. Write separate
append-only evidence with a durable claim per judged sample. Offline
verification checks the roster, judge and completion bindings and
reports old-to-new verdict counts. Prior generation and judgment
records remain read-only.

- [x] Demonstrate the missing archive workflow using a fixture ledger.
- [x] Add the plan, run and verify commands and shared judge preparation.
- [x] Exercise complete and incomplete fixtures, reject drift and verify
  source bytes. Prepare plans from preserved real provider ledgers.
- [x] Document scope and publish the locally verified changes.
