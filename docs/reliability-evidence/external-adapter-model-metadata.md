# Model identity for external adapters

An installed native adapter registered under `graybench.adapters` can use
`metadata_identity` in its model specification. This freezes the read operation
and identifies the observed provider model and revision. It supports the
attempt-bound 3.2 and 3.3 protocols. Native and protected plans use 3.3.
For a legacy `campaign-plan` command, choose `--protocol-version 3.3` explicitly.

The adapter entry point must register its class. Plan creation binds its
existing adapter source manifest. The adapter's `discovery_requests` method
must return the single operation declared in the model spec. The planners and
transport verify its method, literal path, body, public headers and credential
header names. A path that HTTPX would rewrite is rejected. A request can use
GET or POST. The captured credential scope is a public label, and its
credential value is loaded through `credential_env`.

For an example adapter that returns metadata from `GET /models/bench`:

```json
{
  "adapter": "example-native-adapter",
  "model": "bench-model",
  "base_url": "https://example.test/v1",
  "credential_env": "EXAMPLE_API_KEY",
  "credential_scope_id": "example/project/graybench",
  "metadata_identity": {
    "path": "/models/bench",
    "public_headers": {"x-model-profile": "evaluation"},
    "credential_header_names": ["authorization"],
    "model_path": ["model", "id"],
    "revision_path": ["model", "revision"],
    "expected_revision": "checkpoint-17",
    "stable_paths": [["configuration", "chat_template"]]
  }
}
```

The field paths are sequences of object keys. The reported ID must match
`model` exactly. The provider must report its revision as nonblank text or
a nonnegative integer. Specify `expected_revision` to require a particular
revision from the start. Every optional `stable_paths` entry must resolve to
a non-null value. Include fields that can change the meaning of an experiment,
such as a provider-disclosed template or configuration identifier.
Volatile fields outside that selection remain in the captured metadata and
can change between observations.

An unavailable observation prevents dispatch. If metadata changes after an
answer, the answer remains recorded and the run stops. Reopening that run
preserves the stop state. Built-in discovery and previously frozen model
specifications retain their existing contracts.

## Replay and verification

`verify-ledger` reconstructs each declared metadata identity from the saved
HTTP observation without loading the adapter. It checks the recorded client
request, decoded response digest and JSON contents. For an uncompressed
response it checks that the encoded and decoded claims agree. For a compressed
response the record preserves the observed wire hash and size, and replay
checks the retained decoded bytes. Unavailable responses keep their transport
evidence. Credential echoes omit the body and leave the observation unresolved.
Exact capability-probe replay is a separate check that
can require the adapter for bundle summary reconstruction.

The resulting identity records provider-reported fields and local capture
evidence. Independent weight identity, effective settings and admission for
published comparison still require separate evidence.

The loopback experiment used a fixture installed through the real entry-point
mechanism and fixed responses on a local HTTP server. The stable case recorded
two answers in six requests across pinned normal and hard tasks. The drift
case recorded one answer in three requests and stopped because the observed
template changed. Two subsequent steps made no additional requests. Both
chains independently passed `verify-ledger` in a subprocess where the fixture
distribution was absent. The experiment checked the encoded and decoded
hashes against the fixture server, including gzip responses. It made zero
model API calls and produced no scores.

Three previously recorded OpenAI and Gemini ledgers also passed read-only
verification. Their database file hashes stayed unchanged.

The script and records are retained in the calling workspace at
`outputs/plugin-model-metadata-loopback-20261128.py` and
`outputs/plugin-model-metadata-loopback-20261128-confirmed/`.
The local `report.json` SHA-256 is
`c676c777d4de1702dd4a7a486e20bc700a784fd4705bb80b470298997daa128f`.
