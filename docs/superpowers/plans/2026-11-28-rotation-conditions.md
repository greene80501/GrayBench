# Protected rotation checks for Qiskit HumanEval

- Bind the exact normal and hard records for Tasks 7, 8, 13 and 38 to newly
  named graph conditions. Keep the original checks available for native reproduction.
- Check Task 7's single symbolic RX by comparing its angle to the sole
  named Qiskit parameter. For Task 8, check omitted and explicit None and
  several finite numeric values, including zero and negative angles.
- Compare Task 13's complete U action up to global phase. For Task 38,
  verify the ordered gate and wire sequence, the closed controls and both
  supplied angles across multiple deterministic calls.
- Declare structural, numeric, circuit and graph bounds in the public
  contract before requests. Expand explicit wrappers by intrinsic wire
  order. Permit barriers and numeric global phase.
- Verify frozen mixed plans, pinned references, valid alternative circuits,
  and incorrect controls on the delta bridge. Run the authored controls
  through the separately staged workers and update both offline rosters.
