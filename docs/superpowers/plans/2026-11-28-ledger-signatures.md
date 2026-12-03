# Verify externally signed ledger bundles

The reliability plan requires external release signing. The ledger bundle
already commits to the database and projections through a canonical
manifest. Use the documented OpenSSH detached signature format and keep the
existing bundle layout.

Extend `ledger-bundle-verify` with `--signature PATH --allowed-signers PATH
--signer PRINCIPAL`. All three inputs are required when requesting signature
verification. The operator supplies the trusted signers file separately.
Verify the bytes already read for ledger replay under the fixed
`graybench-ledger-bundle-v1@github.com` namespace. Check any expected manifest
digest as well. Inspect the exact files and rederive the ledger reports as
before. Return authentication evidence only when signature and replay both pass.

- [x] Exercise the CLI with a disposable signing key and verify exact replay.
- [x] Reject wrong keys, principals, namespaces, manifests, and altered payloads.
- [x] Document separate key ownership, unsigned verification, and scope.

The Windows OpenSSH test fixture signed a manifest for a two-run ledger
with one saved judgment. A separate CLI invocation verified the signature
and external digest and replayed both runs. The wider ledger, campaign,
admission and reporting regression passed 110 tests. Only disposable
fixture keys were used.
