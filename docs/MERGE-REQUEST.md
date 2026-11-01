# Smartphone/BLE integration with the team hospital

## Why

The team baseline has empty sensor/smartphone files; Victor also had a local opaque HTTP relay, preserved in an external backup. The hospital baseline has no ingestion route. Consequently the medical-data path cannot be
demonstrated alongside the existing doctor/patient/researcher APIs.

## Changes

- Add a persistent simulated sensor, authenticated AES-GCM envelopes and MACed
  hospital receipts verified by the sensor.
- Add the opaque smartphone relay with verified TLS 1.3, bounded input/output,
  timeouts and concurrent-request admission limits.
- Add `/ingest` using the existing sensor registrations and SQLModel database.
  Authenticate before changing state; atomically store measurements and persistent
  replay counters; return a receipt only after commit.
- Protect stored measurement values and preserve existing authorized API responses.
- Add private provisioning, local launchers, a complete disposable security demo
  and Windows instructions.
- Remove the source-code JWT fallback, disable destructive dev routes by default,
  isolate all tests and update the existing doctor client to verified HTTPS.

## Validation

`python -m pytest tests -q`: 165 passed, one Starlette deprecation warning, 17.65 seconds on the final Windows/Python 3.11.2 run (initial run: 19.35 seconds).
`python -m scripts.demo_security`: 27/27 live checks, exit 0, with verified TLS and replay rejection after an actual hospital process restart. Initial Windows runs exposed temporary cleanup failures; explicit SQLite closure and termination of the disposable Windows process tree fixed them.
`python -m pip check`: no broken requirements.
Fetched origin/main (`a101e5e`) and the remote featurebranch; normal fast-forward integration. All guarded baseline hashes matched current team code. Existing local relay/requirements were backed up before replacement; httpx is retained in main requirements. No change to the tracked input database or existing runtime state.

## Reviewer attention

This includes small necessary changes to the hospital, existing route serializers,
doctor client and test fixtures; review them with their owners. It preserves their
routes and response shapes. Provision a fresh private demo: the tracked old database
is neither opened nor automatically migrated. Config/secrets are outside Git.

Audit logging, full database rollback/authorization-metadata integrity, stronger
deployment isolation, broader account/DoS controls and proven research privacy
remain explicit team work. This is a simulated BLE PoC, not a radio implementation.
