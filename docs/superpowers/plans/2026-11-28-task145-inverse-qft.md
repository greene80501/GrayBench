# Check the full inverse QFT circuit action

Both pinned Task 145 variants swallow the assertion for zero-width
results. Preserve that historical task and register a separate
`qhe145-inverse-qft-graph-v1` development recipe in the existing
protected matrix judge.

Declare every integer width from zero through ten, an empty quantum
register at width zero, the wire order, the negative Fourier sign,
exact qubit count and global phase tolerance in both prompts. Keep
their original normal completion header and hard standalone format.
Derive the expected matrix from integer basis indices. Evaluate the
transferred circuit with the pinned SDK and compare every entry.

- [x] Freeze the exact pinned source ancestry and register the recipe.
- [x] Check independent correct circuit constructions and wrong controls.
- [x] Verify full graph round-trips and document qualification limits.

The host regression passed 102 tests with six skips before the separate
dense-representation check. The isolated control runner reserved 28
entries prior to execution, and the focused dense diagnostic verified the
width-eight transport limit. The real planning and creation commands
froze both task variants without generation. Docker qualification
remains pending.
