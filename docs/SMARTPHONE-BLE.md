# Smartphone / BLE: design and integration contract

## Ownership and trust

This extends the uploaded team hospital, not a replacement hospital design.
Victor owns sensor simulation, the opaque relay, the wire contract, provisioning
and the tests for this path. Hospital ingestion and a few adjacent safeguards are
included because the path cannot work securely without them.

The sensor and hospital hold per-sensor secrets; the phone holds only a public CA.
The sensor state and hospital host/configuration are trusted. The phone and the
network between endpoints may inspect, modify, duplicate, delay or drop packets.
Running all processes under one OS account simulates those roles but does not
enforce filesystem isolation against an actually compromised phone process.

```mermaid
sequenceDiagram
    participant S as Sensor
    participant P as Smartphone
    participant H as Hospital
    participant D as Database
    S->>S: Commit counter, then encrypt
    S->>P: Opaque envelope over simulated BLE
    P->>H: Forward over verified TLS 1.3
    H->>H: Verify tag, identity, type and time
    H->>D: Begin transaction and check counter
    H->>D: Store protected values and new counter
    D-->>H: Commit succeeds
    H-->>P: Authenticated receipt for envelope digest
    P-->>S: Forward receipt
    S->>S: Verify receipt MAC and exact packet
```

## Wire contract

The outer JSON contains exactly `sensor_id`, `counter`, `nonce`, `ciphertext`.
It is validated independently by the phone and hospital. `sensor_id` has 1–64
ASCII letters/digits/underscore/hyphen; `counter` is a strict integer from 1 to
`2**63 - 1`. The nonce is the counter encoded as 12 big-endian bytes, then standard
canonical Base64. Ciphertext is canonical Base64, capped at 8192 text characters,
and includes the 16-byte GCM tag. Additional fields are rejected.

AES-256-GCM uses a unique randomly provisioned 32-byte key for each registered
sensor. The exact additional authenticated data is:

```python
b"secsoft/ble/v1\0" + json.dumps(
    {"sensor_id": sensor_id, "counter": counter},
    sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")
```

The decrypted payload contains exactly `sensor_type`, `value`, `measured_at`.
Types currently match the team's seeded heart-rate and blood-pressure sensors.
The value remains a string to preserve the existing hospital API. Numeric input
bounds are for the demo; they are not clinical interpretation rules.
`measured_at` is UTC Unix time in whole seconds.

This changes the earlier standalone multi-vital-sign proposal to the team's
actual one-type-per-sensor database model. The UUID-to-patient association is
looked up by the hospital. A packet cannot choose a patient ID or supply a key.

## Counter and replay handling

The sensor persists its key and counter together in a private SQLite file.
`BEGIN IMMEDIATE` serializes concurrent reservations and `synchronous=FULL`
requests durable commit. The counter is consumed before encryption. A crash,
encryption error or network error can leave a gap but must not reuse a value.
Missing, corrupt or exhausted state stops the sender. Provisioning never
overwrites an existing state file.

The hospital authenticates the packet before changing state, checks the registered
sensor type and requires a timestamp in the past 24 hours or at most 60 seconds
in the future. It then atomically checks `counter > last_counter`, inserts the
raw and research measurement rows and updates the counter in one SQLite
transaction. Concurrent copies cannot both commit. Missing replay state or a
changed key fingerprint is a configuration failure, not permission to start at 0.
Counters remain persistent across process restarts. Older out-of-order messages
are rejected; availability/reordering tolerance is a separate design decision.

Do not clone or restore older sensor state under the same key. A software counter
cannot detect every rollback of its trusted storage. Reprovision with a fresh key
and identity after state loss or suspected compromise. Full hospital DB rollback
also needs a trusted external integrity mechanism; this change does not supply it.

## Hospital receipt

A success receipt contains `version=1`, `sensor_id`, `counter`, `packet_sha256`,
`status="stored"` and `mac`. The digest is SHA-256 of the canonical outer envelope.
The MAC is HMAC-SHA256 over canonical JSON of the other fields, with an independent
key derived using HKDF-SHA256, salt=None and info `b"secsoft/receipt/v1"`.
The hospital issues it only after commit. The sensor checks the exact field values,
digest and MAC. An HTTP success status alone does not count as delivered.

This is shared-key authentication to the trusted sensor, not a public signature,
nonrepudiation mechanism or protection against compromise of the sensor itself.
If the reply is lost after commit, the sender reports uncertainty; this version
does not automatically retry or implement a durable outbox/deduplicated receipt
recovery protocol.

## Transport and resource limits

BLE is simulated with HTTP on loopback. Sensor payloads are encrypted before
that hop, but IDs/counters/length/timing remain observable. Real BLE pairing,
bonding and radio behavior are not implemented or tested.

The hospital launcher and clients require TLS 1.3. The phone verifies the
hospital certificate against the explicitly provisioned public CA, disables
redirects and inherited proxies, and never forwards incoming cookies,
authorization or spoofed IP headers.

Phone/hospital requests are capped at 16 KiB before JSON parsing. Body reads have
a deadline and ambiguous Content-Length framing is rejected. The relay admits
at most 16 forwarded requests with immediate 503 on overload and a 10-second
exchange deadline. Its upstream response is bounded and compression is rejected.
The sensor independently caps receipts at 4096 bytes, refuses compression and
uses a 10-second exchange deadline. Runners bind loopback and limit server
concurrency to 64. These limits are not a claim of resistance to unlimited DoS.

## Hospital compatibility and protected values

The existing SQLModel tables and doctor/patient/researcher response shapes are
preserved. A separate `SensorReplayState` table holds the new replay state.
Measurement values use a separate random hospital AES key at rest. Their
authenticated metadata includes table, row ID, timestamp and sensor ID/type.
Read routes decrypt only after their existing authorization checks. Tampered,
relocated or unprotected values fail closed. This is not complete database
integrity: deletion, rollback and modifications to users/assignments need
additional controls.

Research rows omit direct patient/sensor IDs and round timestamps to UTC days.
Timing, rare values and other knowledge may still permit re-identification.
The term "anonymized" in the existing API path is not a proven anonymity guarantee.

Required adjacent changes: private configurable DB path; isolated tests; private
JWT secret instead of a source-code fallback; disabled-by-default destructive dev
routes; a doctor client that uses verified HTTPS. Setup generates random demo
passwords. The tracked old `hospital.db` is retained in the input snapshot but is
not opened or migrated. Old plaintext rows are not accepted by the protected
read path; the documented setup provisions a fresh private demo database.

## Remaining team work

- Define and implement audit logging for reads/writes and tamper detection, with
  a trusted anchor outside an attacker-controlled database.
- Protect user/role/assignment metadata and detect deletion/full DB rollback.
- Add account throttling, token revocation/refresh policy and deployment hardening.
- Enforce actual process/key isolation and decide secure backup/rotation procedures.
- Complete Docker/deployment integration and the group's own attacker scenarios.
- Justify research privacy and resource/availability requirements in the report.

## Primary references

- https://cryptography.io/en/stable/hazmat/primitives/aead/
- https://www.python-httpx.org/advanced/ssl/
- https://sqlmodel.tiangolo.com/tutorial/fastapi/tests/

The tests and observed results are listed in `VERIFICATION.md`.
