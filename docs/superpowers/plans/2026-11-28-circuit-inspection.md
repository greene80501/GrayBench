# Protected circuit inspection and editing checks

- Freeze the exact pinned normal and hard records for Tasks 74, 79, 80,
  95 and 99, with the native tests available on their original track.
- Use varied trusted circuits to verify full split results, top-level
  instruction and Gate counts, recursive barrier removal, and removal of
  top-level Gates with unbound parameters in any parameter position.
- Compare output structure, registers, wire order, phases, parameters and
  graph-supported definitions. Accept reorderings on disjoint wires in
  the barrier-removal condition. Verify read-only counts against the
  original input after return.
- Verify pinned weak controls, authorized alternatives and mixed planning
  with zero model requests. Update the checked-in development map only
  after auditing both pinned suites.
