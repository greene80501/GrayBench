# Recover a Protected worker startup failure

Protected Hard task 62 retained 1,081 completed input receipts before a fresh worker failed to initialize. Its Docker client exited before the ready marker. The same prepared input and worker identity returned normally in an earlier qualification. The failed control remains attached to its original run.

A new `fresh_container_per_case_v3` condition keeps the v2 worker, fresh isolation, input roster and candidate timing budget. The trusted host may launch a replacement once for the same prepared input when the initial result is an infrastructure startup failure and the candidate payload writer never started. The Docker client must exit before cleanup is verified. The local daemon must acknowledge removal, or confirm the exact worker name is absent after a natural client exit. Both worker captures are retained under the original case receipt. The discarded launch consumes no candidate time or output budget. The replacement uses the original remaining budgets and a new worker name.

Repeating the whole control would execute candidate code again on earlier inputs. Extending every startup deadline would leave incomplete captures unresolved. A bounded pre-handoff replacement targets the observed failure and leaves the retained successful prefix intact. A failed replacement or unverified teardown remains an infrastructure error. An execution that reached the payload writer keeps its original outcome.

The change applies symmetrically to the fresh value conditions in Normal and Hard. Historical v1 and v2 evidence keeps its original format, and the new condition requires fresh qualification.
