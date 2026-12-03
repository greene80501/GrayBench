# Local Docker runtime implementation plan

> **For agentic workers:** Use superpowers:executing-plans for the steps below.

Close the gap between a campaign's local-image preflight and the
actual container command. Resolve a local Unix socket or Windows
named pipe at launch. Use the same endpoint for the command,
cleanup and candidate control. An upstream trusted checker and its
candidate share the binding.

Each launch forbids automatic image pulls. An empty Docker client
configuration prevents the user's Docker proxy settings from
entering the container. Keep artifact and evaluation identities
bound to the revised engine source.

- [x] Reproduce the missing launch policy in a focused test.
- [x] Bind the candidate, oracle, upstream, protected value and native paths.
- [x] Verify local and rejected endpoint paths, launch and cleanup commands,
  and normal and hard worker regressions.
- [x] Document runtime scope and publish the locally verified change.
