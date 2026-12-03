# Campaign reference sentinel implementation

> Apply the established GrayBench implementation and verification workflow.

**Goal** Bind reference controls to the actual campaign and prevent scoring when
the evaluator fails them.

**Design** Freeze an explicit, ordered roster of authored controls with expected
verdicts, completion digests and the exact task/judge bindings. Attach the plan
when the run is created. Each of the two phases records a durable claim before
executing any controls, then one append-only set of validated receipts. A failed
or interrupted first phase prevents model dispatch. The final phase begins after
the full scheduled judgment roster is recorded and gates score visibility.
Historical runs have no sentinel policy. The judge uses the existing candidate
execution path and never sends control code to a model.

- [x] Demonstrate missing guards, wrong controls, incomplete phases and replay gaps with failing tests.
- [x] Implement the ledger phase and evidence validators and enforce the gates at dispatch, judgment and reporting.
- [x] Attach plans at each campaign creation entry point and execute the controls through the frozen judge.
- [x] Verify normal and hard loopback campaigns, archived evidence and adjacent regressions.
