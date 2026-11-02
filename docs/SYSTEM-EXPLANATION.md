# Remote Patient Monitoring System: technical explanation

KU Leuven - Developing Secure Software Systems, team 9.

This guide describes the code on `victor/smartphone-ble` at commit `507081406e204584411728ac20819de704747677`, inspected on 2 November 2026. It explains the implemented proof of concept, rather than every feature in the original plan. All measurements are fictional. This is an academic security demonstration, not software for real patient care.

## Contents

1. [Architecture](#architecture)
2. [Files and responsibilities](#files-and-responsibilities)
3. [Sensor and protocol](#sensor-and-protocol)
4. [Smartphone relay and simulated BLE](#smartphone-relay-and-simulated-ble)
5. [HTTPS and certificates](#https-and-certificates)
6. [Hospital ingestion and storage](#hospital-ingestion-and-storage)
7. [Cryptographic receipts](#cryptographic-receipts)
8. [Authentication and authorization](#authentication-and-authorization)
9. [Windows CMD instructions](#windows-cmd-instructions)
10. [Attack scenarios and tests](#attack-scenarios-and-tests)
11. [Troubleshooting](#troubleshooting)
12. [Security decisions explained](#security-decisions-explained)
13. [Limitations and remaining group work](#limitations-and-remaining-group-work)
14. [Presentation guide](#presentation-guide)

## Architecture

A trusted sensor creates a value and encrypts it before sending it. The smartphone forwards only an encrypted envelope. The hospital authenticates the sensor, checks freshness and replay state, and stores protected values. It then sends an authenticated receipt through the phone. The sensor verifies that receipt before reporting success.

Separately, users log into the hospital. Their role and patient assignment determine which measurements they may read. Stored values are decrypted only after authorization.

```mermaid
flowchart LR
    S["Trusted sensor\nprivate key and counter"]
    P["Untrusted smartphone relay\npublic CA certificate only"]
    H["Trusted hospital API\nsensor keys, storage key, JWT secret"]
    D[("Private SQLite database\nprotected values and replay state")]
    U["Doctor, patient, researcher\nJWT bearer authentication"]
    S -->|"Loopback HTTP: encrypted envelope"| P
    P -->|"Verified HTTPS / TLS 1.3"| H
    H -->|"Atomic measurement and counter transaction"| D
    D -->|"Authorized reads"| H
    H -->|"MACed receipt after commit"| P
    P -->|"Same receipt"| S
    U <-->|"Verified HTTPS"| H
```

The trust assumptions are part of the design:

- Sensor keys and persistent counter files must remain trusted. A sensor must never reuse a counter under the same key.
- The hospital host, configuration and sensor-to-patient registrations are trusted.
- The phone and network may inspect metadata, modify messages, replay them, delay them or drop them.
- Running all roles under one Windows account demonstrates logical separation. It does not prevent a malicious process from reading files accessible to that account.

The APIs use FastAPI and Uvicorn. The hospital uses SQLModel/SQLAlchemy with SQLite; the phone uses HTTPX. Cryptography uses `cryptography`; user authentication uses bcrypt and PyJWT.

## Files and responsibilities

All paths are relative to the repository root. Links point to the actual code.

| Python file | Responsibility and important entry points |
| --- | --- |
| [src/sensor/main.py](../src/sensor/main.py) | Sensor CLI; `_fake_payload()` generates a value; `main()` selects state and sends it. |
| [src/sensor/device.py](../src/sensor/device.py) | `initialize_sensor()`, durable counter reservation, `build_packet()`, `send_packet()`, bounded delivery and receipt verification. |
| [src/sensor/simulate_ingest.py](../src/sensor/simulate_ingest.py) | Compatibility entry point calling the same sensor CLI. |
| [src/ble/main.py](../src/ble/main.py) | Older BLE entry point, also calling `src.sensor.main.main`; no hardware Bluetooth. |
| [src/common/protocol.py](../src/common/protocol.py) | Strict schemas, canonical JSON, AES-GCM/AAD, packet digest, HKDF and receipt HMAC. |
| [src/common/settings.py](../src/common/settings.py) | Runtime paths and validated hospital secrets; no hardcoded fallback. |
| [src/common/http_limits.py](../src/common/http_limits.py) | ASGI `BodyLimitMiddleware`: body limits, framing checks and read deadline. |
| [src/smartphone/main.py](../src/smartphone/main.py) | `create_app()`, health and forwarding endpoints; verified TLS, limits and timeouts. |
| [src/hospital/main.py](../src/hospital/main.py) | Hospital startup, routers, middleware, health/dev routes and safe storage/configuration errors. |
| [src/hospital/database.py](../src/hospital/database.py) | Private engine, foreign keys, durable writes, explicit seed/drop helpers and non-destructive startup check. |
| [src/hospital/models.py](../src/hospital/models.py) | Users, sensors, assignments, measurements and `SensorReplayState`. |
| [src/hospital/dependencies.py](../src/hospital/dependencies.py) | JWT creation/validation, current-user lookup and `RoleChecker`. |
| [src/hospital/routes/auth.py](../src/hospital/routes/auth.py) | Login with bcrypt and refresh-token exchange. |
| [src/hospital/routes/ingest.py](../src/hospital/routes/ingest.py) | Sensor authentication, type/time/replay checks, atomic storage and receipt generation. |
| [src/hospital/storage.py](../src/hospital/storage.py) | `protect_value()` / `read_value()`: encryption with authenticated row metadata. |
| [src/hospital/routes/doctor.py](../src/hospital/routes/doctor.py) | Assigned-patient list and object-authorized measurement reads. |
| [src/hospital/routes/patient.py](../src/hospital/routes/patient.py) | Current patient's own sensor measurements. |
| [src/hospital/routes/researcher.py](../src/hospital/routes/researcher.py) | Research table reads without direct patient/sensor identifiers. |
| [src/doctor/main.py](../src/doctor/main.py) | Interactive verified-HTTPS client and hidden password prompt. |
| [scripts/setup_demo.py](../scripts/setup_demo.py) | One-time provisioning: keys, TLS, database, random account passwords, sensor states. |
| [scripts/run.py](../scripts/run.py) | Supported loopback launchers for hospital and smartphone. |
| [scripts/demo_security.py](../scripts/demo_security.py) | Disposable real-process security demo, hospital restart and Windows cleanup. |
| [tests/conftest.py](../tests/conftest.py) | Temporary configuration before hospital imports; environment restoration and cleanup. |
| [tests/hospital/conftest.py](../tests/hospital/conftest.py) | Shared hospital fixtures, protected dummy values and replay records. |
| [tests/hospital/test_database.py](../tests/hospital/test_database.py) | Seed counts and relationships. |
| [tests/hospital/routes/test_auth.py](../tests/hospital/routes/test_auth.py) | Login/refresh, token types, signature changes and missing tokens. |
| [tests/hospital/routes/test_doctor.py](../tests/hospital/routes/test_doctor.py) | Doctor role and assigned-patient checks. |
| [tests/hospital/routes/test_patient.py](../tests/hospital/routes/test_patient.py) | Patient ownership and ignoring attacker-supplied patient query IDs. |
| [tests/hospital/routes/test_researcher.py](../tests/hospital/routes/test_researcher.py) | Research responses and separation from doctor privileges. |
| [tests/integration/test_sensor.py](../tests/integration/test_sensor.py) | Crypto, receipts, persistent/concurrent counters, invalid state and delivery failures. |
| [tests/integration/test_relay.py](../tests/integration/test_relay.py) | Mock upstream forwarding, configuration, limits, errors, framing and overload. |
| [tests/integration/test_ingest.py](../tests/integration/test_ingest.py) | Ingest/storage, replay races, rollback and existing API integration. |
| [src/attacker/main.py](../src/attacker/main.py) | Empty placeholder; implemented attacks are in tests and the live demo. |
| [src/researcher/main.py](../src/researcher/main.py) | Empty client placeholder; the hospital researcher API exists. |

Other important files:

- [data/seed.json](../data/seed.json): user roles, sensors and assignments. Normal demo setup replaces fixture passwords with random passwords. Do not use test/seed credentials for deployment.
- [requirements-lock.txt](../requirements-lock.txt): tested dependency versions; `requirements.txt` is the broader unpinned list.
- [pytest.ini](../pytest.ini): adds the repository root to the test import path.
- [.gitignore](../.gitignore): excludes venvs, caches, databases and several private-key formats. It is not a guarantee against committing secrets in other files.
- `__init__.py` files enable package imports; some contain only descriptions.
- [DFD.mmd](DFD.mmd) and [DFD_STRIDE.mmd](DFD_STRIDE.mmd): broader design diagrams. Logging/portal boxes are not evidence of implemented features. Real clients read through the hospital API, not directly from SQLite.

## Sensor and protocol

### Fictional values

The CLI sends one measurement per execution. `_fake_payload()` uses the provisioned sensor type:

| Type | Generation | Example |
| --- | --- | --- |
| `heart_rate` | `str(70 + secrets.randbelow(26))`: 70 through 95 | `"83"` |
| `blood_pressure` | Systolic 115-125; diastolic 75-85 | `"120/80"` |

`measured_at` is `int(time.time())`, UTC Unix seconds. Values are strings to preserve the existing API. These are demo rules, not clinical validation.

```python
MeasurementPayload(
    sensor_type="heart_rate",
    value="83",
    measured_at=int(time.time()),
)
```

The validator permits heart-rate decimal strings from 1 to 300 with at most two decimal places. Blood pressure requires `systolic/diastolic`, systolic 50-300, diastolic 30-200 and diastolic lower than systolic. The three plaintext fields are exact: extra fields or wrong types are rejected.

### Envelope and AES-GCM

The transmitted JSON has exactly four fields:

| Field | Meaning and validation |
| --- | --- |
| `sensor_id` | 1-64 ASCII letters, digits, `_` or `-`; selects a registered hospital key. |
| `counter` | Strict integer 1 through `2**63 - 1`; strings and booleans rejected. |
| `nonce` | Counter encoded as 12 big-endian bytes, then 16 standard Base64 characters. Hospital verifies agreement with counter. |
| `ciphertext` | Canonical Base64 of encrypted payload and 16-byte GCM tag; at most 8192 characters and at least 17 decoded bytes. |

Schematic example; the placeholder is deliberately not sendable ciphertext:

```json
{
  "sensor_id": "sensor-abc-123",
  "counter": 1,
  "nonce": "AAAAAAAAAAAAAAAB",
  "ciphertext": "<Base64 of encrypted payload and authentication tag>"
}
```

AES-256-GCM hides plaintext and authenticates it. Base64 is byte encoding, not encryption. The code calls:

```python
nonce = counter.to_bytes(12, "big")
ciphertext = AESGCM(key).encrypt(
    nonce, canonical_json(payload.model_dump()),
    canonical_aad(sensor_id, counter),
)
```

Canonical JSON sorts keys, removes optional whitespace, uses ASCII escapes and rejects NaN. The exact additional authenticated data (AAD) for counter 1 is:

```python
b'secsoft/ble/v1\x00{"counter":1,"sensor_id":"sensor-abc-123"}'
```

AAD is authenticated, not encrypted. Changing the ID or counter breaks authentication, even if the attacker also changes the nonce. The encrypted type, value and timestamp are protected by the tag too.

### Persistent counters

Each sensor has a private SQLite file containing ID, type, 32-byte key and counter. `_build_packet_with_key()`:

1. Opens existing state with SQLite `mode=rw`; missing files are not silently created.
2. Uses `PRAGMA synchronous=FULL` and `BEGIN IMMEDIATE`.
3. Validates the single state record and rejects type mismatch or exhaustion.
4. Increments and commits the counter, then closes the connection.
5. Encrypts using that reserved counter.

Committing before encryption avoids reuse after an encryption failure or crash at that point. Concurrent reservations serialize. Network failures still consume counters; gaps are safe. Missing, corrupt or exhausted state stops sending. Initialization uses exclusive creation and refuses overwrites.

Never restore an older sensor database under the same key. Software persistence does not detect every storage rollback. State loss/rollback requires trusted fresh-key reprovisioning, not resetting a counter to zero.

### Key management and runtime paths

Setup creates a new runtime unit outside Git. Default: `%USERPROFILE%\.secsoft\team9`, or `C:\Users\victor\.secsoft\team9` for Victor.

```text
%USERPROFILE%\.secsoft\team9\
  READY
  public\ca.crt
  hospital\secrets.json
  hospital\server.key
  hospital\server.crt
  hospital\demo-accounts.json
  hospital\hospital.db
  sensor\sensor-abc-123.sqlite3
  sensor\sensor-def-456.sqlite3
  sensor\sensor-ghi-789.sqlite3
```

| Material | Holder and purpose |
| --- | --- |
| Separate random 32-byte key per sensor | Corresponding sensor state and hospital `sensor_keys` registry; message encryption/authentication. |
| Derived receipt key | Sensor/hospital derive it in memory with HKDF-SHA256; domain-separated receipt authentication, not an extra saved secret. |
| Separate random 32-byte storage key | Hospital private configuration; protects database values. |
| Random JWT secret | Hospital configuration; signs/verifies HS256 tokens. |
| Server private key/certificate | Hospital launcher; HTTPS server authentication. |
| Public local CA certificate | Relay/doctor client; verifies the hospital. Distribute through trusted provisioning. |

`load_hospital_secrets()` checks configuration version/schema, key lengths/encoding, uniqueness of sensor keys and separation from the storage key. It bounds configuration to 128 KiB and has no fallback secret. The relay does not call it.

Setup randomizes demo passwords and stores bcrypt hashes in SQLite. `demo-accounts.json` contains sensitive plaintext credentials for this local demonstration. Keep it private. Production account issuance is not implemented.

## Smartphone relay and simulated BLE

The sensor POSTs to `http://127.0.0.1:8001/receive_ble_data`. This simulates BLE; there is no radio, discovery, pairing, bonding, Bluetooth stack or mobile app. Encryption occurs before this HTTP hop.

`create_app()` builds the FastAPI relay. Its lifespan loads the public CA and creates a reusable verified HTTPX client and an admission semaphore.

| Endpoint | Behavior |
| --- | --- |
| `GET /health` | `{"status":"ok","component":"smartphone"}`. Proves the relay responds, not upstream connectivity. |
| `POST /receive_ble_data` | Validates `Envelope`, forwards its four fields, returns a structurally valid `Receipt` with HTTP 200. |
| `GET /docs`, `GET /redoc`, `GET /openapi.json` | Default FastAPI documentation and schema. |

Destination defaults to `https://127.0.0.1:8000/ingest`, configurable by `HOSPITAL_URL` before startup. A packet cannot choose it. Validation requires HTTPS and a path, and rejects embedded credentials, query and fragment. Redirects and inherited proxies are disabled. Incoming authorization, cookies and spoofed forwarding headers are not copied to the fresh upstream request.

The phone validates structure but has no sensor key to decrypt values or verify receipt MACs. Importing protocol models does not load secrets. IDs, counters, lengths and timing remain visible. A compromised phone can still drop data or fabricate HTTP success; the sensor checks the receipt independently. Same-account filesystem access remains a deployment limitation.

### Limits and error handling

- Phone/hospital request bodies: 16,384 bytes before parsing, 10-second read deadline. Middleware checks chunked bodies, declared lengths and ambiguous/duplicate framing.
- Relay: 16 simultaneous forwarded exchanges; excess requests immediately get 503.
- Upstream: 5-second HTTPX operation timeout and 10-second overall exchange deadline; response capped at 16,384 bytes, compression refused.
- Sensor: separate 4096-byte receipt cap, compression refusal, 5-second operation timeout and 10-second overall exchange deadline.
- Launchers: loopback bind, concurrency limit 64, 5-second keep-alive and graceful-shutdown timeouts.

Hospital rejections 400/401/403/409/413/422/429 retain their status through the relay with generic detail. Unexpected upstream statuses, redirects, connection errors or malformed receipts become 502; timeouts become 504. Hospital configuration failures may be 503 directly and 502 through the relay. The relay checks receipt ID/counter agreement; only the sensor verifies digest and MAC. These limits are not unlimited DoS resistance.

## HTTPS and certificates

`scripts.setup_demo.create_tls()` creates an EC P-256 local CA and hospital server key/certificate. The CA signs the server certificate; its private signing key is not saved. The CA certificate lasts 365 days and the server certificate 90 days, with a five-minute start-time allowance. Server certificate subject alternative names include `localhost`, `127.0.0.1` and `::1`.

The hospital launcher loads `hospital/server.key` and `hospital/server.crt` and sets minimum TLS 1.3. Relay and doctor client use `ssl.create_default_context(cafile=...)` with minimum TLS 1.3. Certificate chain, validity period and requested hostname/IP are verified. Never replace this with `verify=False` or `curl -k`.

AES-GCM protects the medical payload even from the phone. Verified TLS authenticates/protects the hospital connection, including user API traffic. The phone terminates its own TLS connection but still cannot read the sensor-encrypted value.

There is no mutual TLS requirement: ingest authenticates sensors through their messages; user APIs use bearer tokens. A browser may not trust the private demo CA. Use configured clients or an explicit `--cacert`; global CA installation is not required.

## Hospital ingestion and storage

### Successful message flow

```mermaid
sequenceDiagram
    participant S as Sensor
    participant P as Smartphone
    participant H as Hospital
    participant D as Private SQLite
    S->>S: Reserve and commit new counter
    S->>S: Encrypt payload and authenticate header
    S->>P: POST /receive_ble_data
    P->>H: POST /ingest over verified TLS 1.3
    H->>H: Check schema, key, tag, nonce and freshness
    H->>D: BEGIN IMMEDIATE
    H->>D: Read registration and replay state
    H->>H: Check type and counter greater than last
    H->>D: Store two protected rows and update counter
    H->>D: COMMIT
    H-->>P: 201 and authenticated receipt
    P-->>S: 200 and same receipt
    S->>S: Verify exact packet digest and MAC
```

`POST /ingest` in `routes/ingest.py`:

1. Validates the strict outer envelope after body limiting.
2. Finds the provisioned sensor key. Unknown key: 401.
3. Calls `decrypt_measurement()` to check nonce/counter agreement, GCM authentication and plaintext schema. Failure: generic 401. A valid tag alone is not replay prevention.
4. Requires the timestamp to be within the past 24 hours or at most 60 seconds in the future. Failure: 422. Both clocks matter.
5. Inside `BEGIN IMMEDIATE`, finds the registered sensor and checks the stored sensor type against the payload. A packet cannot select a patient ID.
6. Requires an existing replay record with a matching SHA-256 key fingerprint and valid counter. Missing/damaged state: 503, never automatic reset.
7. Requires `packet.counter > state.last_counter`. Duplicate or older packet: 409.
8. Inserts raw and research rows, flushes to obtain their IDs, encrypts their values, and commits both rows together with the new counter.
9. Creates the receipt only after commit.

After counter 3 is accepted, another counter 3 and delayed counter 2 fail. Counter 5 may succeed; gaps are allowed. An unauthenticated high counter cannot advance state. Concurrent copies serialize through the write transaction, so only one copy commits. A storage error rolls back both rows and counter advancement.

Startup keeps the team's `init_db_and_seed()` name but requires valid configuration and an existing runtime database. It may create missing tables, but does not seed users or reconstruct replay records automatically. The tracked `src/hospital/hospital.db` is not the default runtime database and is not automatically migrated.

### Tables

```mermaid
erDiagram
    USERS ||--o{ SENSORS : owns
    USERS ||--o{ DOCTOR_PATIENT_LIST : doctor_or_patient
    SENSORS ||--o{ MEASUREMENTS : records
    SENSORS ||--o| SENSOR_REPLAY_STATE : has
    ANONYM_MEASUREMENTS {
        int id PK
        string sensor_type
        string value
        datetime recorded_at
    }
```

The diagram uses the implemented table names. The assignment table has two foreign keys to `users`, for doctor and patient. Research rows deliberately have no foreign key to a patient/sensor.

| Table | Stored information |
| --- | --- |
| `users` | ID, unique username, role, bcrypt password hash. |
| `sensors` | Internal ID, unique sensor UUID, type, patient ID. |
| `doctor_patient_list` | Doctor ID and patient ID, composite primary key. |
| `measurements` | Row ID, sensor ID, protected value, precise timestamp. |
| `anonym_measurements` | Row ID, type, protected value, timestamp rounded down to a UTC day. One row per accepted measurement, not statistical aggregation. |
| `sensor_replay_state` | Sensor ID, last accepted counter, key fingerprint. |

### Storage protection

The trusted hospital decrypts the sensor packet in memory and re-encrypts the value using its separate storage AES-GCM key and a random 12-byte nonce:

```text
enc:v1:<Base64 of storage nonce followed by ciphertext and GCM tag>
```

Storage AAD starts with `secsoft/storage/v1` and a zero byte. It binds table, row ID, timestamp and either raw sensor ID or research sensor type. Copying a protected value to another row or changing its bound metadata becomes detectable. `read_value()` rejects unprotected plaintext or failed authentication; the app returns generic 503 rather than the altered value.

This protects values, not the whole database. Usernames, roles, assignments, IDs, types and timestamps are not all encrypted. Deletion/full rollback are not detected. Research rows omit direct identifiers and coarsen time, but individual values and outside knowledge may still allow re-identification.

## Cryptographic receipts

An HTTP 200 from an untrusted phone is insufficient delivery evidence. A receipt has exactly:

| Field | Meaning |
| --- | --- |
| `version` | Strict integer `1`. |
| `sensor_id`, `counter` | Exact packet header. |
| `packet_sha256` | Lowercase hexadecimal SHA-256 of the canonical full envelope, including nonce/ciphertext. |
| `status` | Exactly `"stored"`. |
| `mac` | Canonical Base64 of a 32-byte HMAC-SHA256 result. |

HKDF-SHA256 derives a 32-byte receipt key from the sensor key, with `salt=None` and `info=b"secsoft/receipt/v1"`. The MAC covers canonical JSON of every receipt field except `mac`. This separates receipt authentication from encryption without giving the relay a secret.

`verify_receipt()` checks the expected body and packet digest, then compares MACs using `hmac.compare_digest()`. A forged MAC, changed status or receipt for another packet fails. The sensor reports `Hospital receipt verified: ... status=stored` only after verification.

This is shared-key authentication, not a public digital signature/nonrepudiation proof: the trusted sensor also knows the secret. If storage commits but the reply is lost, delivery remains uncertain to the sender. It keeps its consumed counter and does not automatically retry. Durable outbox and receipt-recovery protocols are not implemented.

## Authentication and authorization

### User login is separate from sensor authentication

`POST /api/auth/login` accepts username/password JSON. It looks up the user and verifies bcrypt. Passwords exceeding 72 UTF-8 bytes are rejected with 401. Success returns `access_token`, `refresh_token`, `token_type="bearer"` and `role`.

JWTs use HS256 with the provisioned hospital JWT secret:

- Access token: `user_id`, `role`, `type="access"`, `exp` after 15 minutes.
- Refresh token: `user_id`, `type="refresh"`, `exp` after seven days.
- `POST /api/auth/refresh` accepts `refresh_token` and returns a new access token; no new refresh token is issued.

Read APIs require `Authorization: Bearer <access token>`. `decode_token()` checks algorithm, expiry, required claims and expected type. `get_current_user()` loads the current database user. `RoleChecker` uses that user's current database role; the JWT role claim alone is not the authorization decision.

No registration, logout/revocation endpoint, MFA or account throttling is implemented. The doctor CLI does not automatically refresh tokens; rerunning it performs a new login.

### Hospital endpoints

| Method/path | Access and behavior |
| --- | --- |
| `GET /` | Public health: hospital status/service. |
| `POST /ingest` | Sensor-key authentication in the message; no user JWT required; 201 with receipt after commit. |
| `POST /api/auth/login` | Username/password login. |
| `POST /api/auth/refresh` | Valid refresh token. |
| `GET /api/doctor/patients` | Doctor only; assigned IDs/usernames. |
| `GET /api/doctor/patient/{patient_id}/measurements` | Doctor plus explicit patient assignment. |
| `GET /api/patient/me/measurements` | Patient only; ownership based on authenticated user ID. |
| `GET /api/researcher/anonymized-data` | Researcher only; separate research table. |
| `POST /api/dev/seed`, `DELETE /api/dev/delete`, `POST /api/dev/reset` | Development helpers; 403 by default/under supported launchers. Not an administrator API. |
| `GET /docs`, `GET /redoc`, `GET /openapi.json` | Default FastAPI docs/schema. These do not grant access to protected data. |

Dev helpers require both `ENABLE_DEV_ENDPOINTS=1` and non-production `ENV`. The launchers force production and disabled helpers. Keep them disabled for the normal demo.

### Roles, ownership and responses

| Sensor | Patient | Type |
| --- | --- | --- |
| `sensor-abc-123` | `patient_john` | `heart_rate` |
| `sensor-def-456` | `patient_john` | `blood_pressure` |
| `sensor-ghi-789` | `patient_jane` | `heart_rate` |

`dr_smith` is assigned to John and Jane; `dr_house` only to John. `researcher_alice` is a researcher. Obtain numeric IDs through the API/trusted configuration rather than assuming them.

An unassigned doctor receives 403 even with a valid token. Adding `?patient_id=999` to `/me/measurements` does not change ownership; the route uses the authenticated identity. Researchers cannot use doctor routes; doctors cannot use the researcher-only route.

Authorized doctor/patient responses contain measurement entries with `value` and `time`, decrypted after authorization. Doctor responses identify the requested patient. Patient responses normally contain `patient_id`, but the no-sensor early return is just `{"measurements":[]}`. Research responses contain `total_records` and `data` entries with only `sensor_type`, `value`, `time`. These API values differ from the encrypted database strings.

## Windows CMD instructions

Use **CMD**, not PowerShell, with Python 3.11 or newer. No activation is needed: call the project `.venv` interpreter directly. Other members should substitute their checkout path. If changing directory fails, stop and fix the path/access problem; do not continue from another directory.

### 1. Repository and dependencies

```cmd
cd /d C:\Users\victor\Projects\9
git rev-parse --show-toplevel
git branch --show-current
py -3 --version
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
.venv\Scripts\python.exe --version
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe -m pip check
```

Confirm the root and `victor/smartphone-ble` branch. Stop if Python is below 3.11. The conditional preserves an existing environment. If that environment is outdated, deliberately select a supported interpreter before replacing the venv; never overwrite runtime keys/state to solve dependency errors.

### 2. Safe first-time initialization

Use a fresh CMD window and select the repository as above. For the default demo, clear any custom overrides previously set in that window:

```cmd
set SECURE_MONITORING_HOME=
set HOSPITAL_DB_PATH=
set HOSPITAL_SECRETS_FILE=
set HOSPITAL_CA_CERT=
set HOSPITAL_URL=
set DOCTOR_HOSPITAL_URL=
.venv\Scripts\python.exe -m scripts.setup_demo
```

Clearing these variables does not delete files. Run setup only when the intended default runtime root does not exist. For a complete existing demo, skip setup and start services. Setup refuses to overwrite a root; do not remove keys or reset counters to bypass this.

It generates fresh secrets/certificates, seeds relationships, randomizes account passwords, initializes replay/sensor state and writes `READY` last. A partial setup is not ready. If state is lost or initialization failed, preserve the old root for diagnosis. A separate new demo requires a new unused `SECURE_MONITORING_HOME` and fresh provisioning, coordinated with the team. All manual processes must then use that same custom root.

### 3. Hospital: CMD window 1

For the default setup, use a fresh CMD window without custom overrides:

```cmd
cd /d C:\Users\victor\Projects\9
.venv\Scripts\python.exe -m scripts.run hospital
```

Wait for startup. Hospital address: `https://127.0.0.1:8000`. Use this launcher instead of a bare HTTP Uvicorn command; it loads TLS certificates and enforces TLS 1.3.

### 4. Smartphone: CMD window 2

```cmd
cd /d C:\Users\victor\Projects\9
.venv\Scripts\python.exe -m scripts.run smartphone
```

Relay: `http://127.0.0.1:8001`; interactive schema: `http://127.0.0.1:8001/docs`. HTTP here represents only the local simulated BLE hop.

### 5. Send a measurement: CMD window 3

```cmd
cd /d C:\Users\victor\Projects\9
.venv\Scripts\python.exe -m src.sensor.main --sensor-id sensor-abc-123
```

Success prints the verified receipt's sensor ID/counter/status, not the medical value. Run again for a new measurement and counter. Other registrations:

```cmd
.venv\Scripts\python.exe -m src.sensor.main --sensor-id sensor-def-456
.venv\Scripts\python.exe -m src.sensor.main --sensor-id sensor-ghi-789
```

Compatibility commands invoke the same sensor implementation:

```cmd
.venv\Scripts\python.exe -m src.ble.main --sensor-id sensor-abc-123
.venv\Scripts\python.exe -m src.sensor.simulate_ingest --sensor-id sensor-abc-123
```

Each execution sends a new measurement; these are alternative entry points, not extra required services.

### 6. Optional health checks and doctor client

With curl installed, these checks send no credentials:

```cmd
curl http://127.0.0.1:8001/health
curl --cacert "%USERPROFILE%\.secsoft\team9\public\ca.crt" https://127.0.0.1:8000/
.venv\Scripts\python.exe -m src.doctor.main
```

The doctor client prompts for username (default `dr_smith`) and password with `getpass`. Obtain the random password privately from `hospital\demo-accounts.json` under the runtime root. Do not put credentials/tokens in shared commands, chat or screenshots. The client logs in, lists assigned patients and reads their values through the API.

Stop each manual server with Ctrl+C in its own window. Keep runtime state for the next start.

### 7. Full tests and live security demo

```cmd
cd /d C:\Users\victor\Projects\9
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe -m scripts.demo_security
```

No manual servers or persistent setup are needed for these commands. Root test fixtures create temporary paths/secrets before hospital imports. The live demo provisions a separate temporary runtime, selects free loopback ports, starts real servers and stops/removes its disposable resources. It overrides relevant inherited hospital settings internally; it does not reset the manual demo.

To investigate a component:

```cmd
.venv\Scripts\python.exe -m pytest tests\integration\test_sensor.py -q
.venv\Scripts\python.exe -m pytest tests\integration\test_relay.py -q
.venv\Scripts\python.exe -m pytest tests\integration\test_ingest.py -q
.venv\Scripts\python.exe -m pytest tests\hospital -q
```

### Configuration reference

Set variables before starting a process: several values are read during imports/app creation. Commands above use defaults.

| Variable | Meaning/default |
| --- | --- |
| `SECURE_MONITORING_HOME` | Runtime root; default `Path.home() / ".secsoft" / "team9"`. |
| `HOSPITAL_DB_PATH` | Hospital SQLite path; otherwise `hospital/hospital.db` under root. |
| `HOSPITAL_SECRETS_FILE` | Private config path; otherwise `hospital/secrets.json`. |
| `HOSPITAL_CA_CERT` | Relay/doctor public CA; otherwise `public/ca.crt`. |
| `HOSPITAL_URL` | Relay destination; default `https://127.0.0.1:8000/ingest`. |
| `DOCTOR_HOSPITAL_URL` | Doctor base; default `https://127.0.0.1:8000`. |
| `ENV`, `ENABLE_DEV_ENDPOINTS` | Dev guards; supported launchers force production/disabled helpers. |

The sensor CLI offers `--sensor-id` and `--state`, not a phone-URL flag. `send_packet()` has a URL parameter for code/tests; normal CLI uses relay port 8001. `scripts.run` accepts `--port`, but changing hospital ports requires matching relay/doctor URL configuration. Changing relay port does not automatically change the sensor destination.

## Attack scenarios and tests

### Automated suite

| Group | Recorded cases | Scenarios |
| --- | ---: | --- |
| Hospital behavior | 19 | Seed relationships, login/refresh, wrong token type, changed signature, missing token and role/ownership boundaries. |
| Sensor/protocol | 75 | Changed ciphertext/tag/header, wrong keys, strict fields, forged/swapped receipts, persistent/concurrent counters, invalid/exhausted state and failed delivery. |
| Relay | 44 | Envelope-only forwarding, no private incoming headers, unsafe destinations, missing CA, generic errors, bounded/compressed responses, framing and overload. |
| Ingest/storage | 27 | Protected storage, replay/gaps/concurrent copies, type/time/key checks, damaged replay provisioning, transaction rollback, API integration and altered/relocated stored values. |

Concrete examples:

- `test_counter_and_matching_nonce_cannot_be_changed` changes both counter and nonce and still expects authentication failure.
- `test_concurrent_copies_accepted_exactly_once` sends eight copies, expecting one 201 and seven 409 responses.
- `test_storage_failure_rolls_back_rows_and_counter` injects failure during the second storage operation and checks neither rows nor counter advance survive.
- The JWT tamper test changes a decoded signature byte. Changing only a final Base64URL character might affect unused padding bits without changing bytes, producing a misleading test.

Mock HTTPX/ASGI transports make many tests deterministic, but do not establish real TLS negotiation. The live demo covers that separately. `src/attacker/main.py` remains empty; it is not the entry point for these implemented scenarios.

### Live real-process checks

`scripts.demo_security` performs 27 checks:

1. Reach trusted TLS 1.3 hospital and phone; reject untrusted certificates and TLS 1.2-only connections.
2. Forward valid encrypted data and verify its exact receipt; reject forged receipt and replay.
3. Reject changed ciphertext/counter/nonce/identity, unknown sensor and wrong key; prove forgeries do not consume replay state.
4. Reject expired authentic data, malformed packets and oversized bodies at both APIs.
5. Reject dev reset and unauthenticated medical reads.
6. Read the actual ingested value through doctor/patient APIs; deny unassigned doctor; check research response fields.
7. Verify protected values in both tables; restart hospital and reject the old packet again; send/verify a new measurement.

On Windows, the demo stops its own process tree because a virtualenv launcher may have a separate server child. SQLite inspection uses `closing()` to release its handle before cleanup. Existing manual servers are not targeted.

### Recorded results and documentation validation

The integration was tested on Windows/Python 3.11.2 on 1 November 2026: **165 passed, one Starlette deprecation warning, 17.65 seconds** on the final pytest run; **27/27 live checks, exit 0** after Windows cleanup fixes. Initial demo runs passed the checks but failed during cleanup; [VERIFICATION.md](VERIFICATION.md) records those failures/fixes.

This documentation task checked the current source and CLI options; it does not claim a new full test execution. Test results support specific scenarios under stated assumptions, not protection against all attacks. Rerun after implementation/dependency changes.

## Troubleshooting

| Symptom | Likely cause and safe action |
| --- | --- |
| `No module named fastapi`, `httpx`, `sqlmodel`, etc. | Wrong interpreter/incomplete install. From root, run `.venv\Scripts\python.exe -m pip install -r requirements-lock.txt`, then `-m pip check`. Launch with the same interpreter. |
| `No module named scripts` or `src` | Wrong directory/direct file execution. Use `cd /d C:\Users\victor\Projects\9`, verify root, and documented `-m` entry points. |
| CMD cannot find Python/venv | Check installed Python/version and conditional environment creation. Stop after directory-access errors; do not continue from the drive root. |
| Demo not fully created | `READY` missing or wrong root. Verify paths. Do not fake the marker on a partial setup. |
| Setup refuses existing demo | Expected overwrite protection. Reuse complete state; preserve corrupt/partial state and investigate rather than resetting it. |
| Missing keys/sensor state/database | Wrong override, incomplete setup or lost trusted state. Check paths without printing secrets; state loss needs fresh-key reprovisioning. |
| Missing hospital CA | Check `HOSPITAL_CA_CERT` or root's `public\ca.crt`. Use the CA from the same provisioned hospital. |
| Certificate verification failure | Wrong CA/hostname, expired certificate, wrong server or incorrect clock. Verify intended root, URL and time; never disable verification. Renewal is not automated; coordinate trusted replacement without resetting sensor counters. |
| Address already in use / WinError 10048 | Identify the listener and stop your own old server with Ctrl+C. Do not kill unrelated processes. Custom ports need matching client configuration. |
| Relay health works, delivery gets 502 | Hospital may be down, TLS/configuration incorrect or receipt invalid. Check hospital terminal and verified hospital health request. Relay health does not test upstream. |
| 504 / sender timeout | Slow/unreachable peer. Inspect servers; delivery is unconfirmed and the counter stays consumed. Do not rewind it. |
| Ingest 401 | Unknown sensor, wrong key, tag/header tampering, nonce mismatch or invalid decrypted payload. Check trusted registration and genuine sender; do not weaken authentication. |
| User API 401 | Missing/expired/invalid/wrong-type token or failed login. Log in with privately provisioned credentials; use access tokens for reads. |
| 403 | Wrong role/assignment or disabled dev helper. Use correct permissions; keep dev helpers disabled. |
| 409 | Duplicate/out-of-order packet; expected replay protection. Send a new measurement with intact state. |
| 422 | Outer validation, sensor type or freshness failure. Check schema, registration and clocks; retain freshness checks. |
| 400 / 408 / 413 | Invalid framing, body deadline or excessive size. Use the normal JSON sender and bounded data; do not expand limits to accept attacks. |
| Hospital 503 | Replay/configuration/storage integrity failure. Investigate trusted state; do not auto-create replay records or return unauthenticated stored values. |
| Relay 503 | Not ready/busy or concurrency exhausted. Reduce load and inspect readiness; this is not evidence of storage. |
| Invalid success receipt | Exact body/digest/MAC does not match. Treat as unconfirmed even after HTTP success; never accept only `status=stored`. |
| Starlette HTTPX deprecation warning | Known with locked stack; warning alone is not failure. Review upgrades deliberately instead of hiding failures/changing security tests. |

Do not share diagnostic output containing credentials, tokens, keys or real medical data. The launcher disables Uvicorn access logs, but that is not a complete sensitive-data logging policy.

## Security decisions explained

| Decision | Why / attacks addressed | Boundary or trade-off |
| --- | --- | --- |
| Sensor-side AES-GCM | Hides medical values from the relay and detects packet/tag modification. | Sensor/hospital key compromise defeats that trust assumption. |
| ID/counter in AAD | Stops moving ciphertext to another sensor or changing ordering metadata unnoticed. | Header metadata stays visible. |
| Different random sensor keys | Avoids sharing one encryption key across all sensors. | Provisioning and rotation must remain trusted. |
| Commit counter before encryption | Avoids GCM nonce reuse after normal crashes/failures; serializes reservations. | Gaps are expected; trusted-state rollback is still dangerous. |
| Persistent atomic replay/store transaction | Rejects restart/race replays; keeps rows/counter consistent. | Out-of-order older packets are discarded; full rollback needs another mechanism. |
| Freshness and registered type | Bounds delayed messages and rejects inconsistent sensor types. | Relies on clocks; messages up to 24 hours old may be accepted. |
| Verified TLS and fixed configured destination | Rejects untrusted hospital impersonation and sender-selected forwarding destinations. | Depends on trusted configuration/CA distribution. |
| Packet-bound receipt MAC | Stops the phone substituting receipts or falsely confirming storage without a key. | Shared-key assurance; a lost reply remains uncertain. |
| Separate storage key and row AAD | Protects values against a database-only leak; detects altered/relocated ciphertext. | Does not encrypt all metadata or detect deletion/full rollback. |
| Current role and doctor-patient lookup | Separates authentication from authorization; blocks cross-role/patient reads. | Database roles/assignments themselves need integrity protection. |
| Strict schemas and bounded HTTP | Rejects extra fields, unsafe framing and oversized/slow inputs/responses; limits resource use. | Not general DoS resistance or login brute-force prevention. |
| No reset/default secret fallback | Missing keys/state fail closed rather than weakening authentication/replay. | Recovery needs a trusted procedure. |
| Disposable tests/demo | Destructive negative tests avoid the working database/counters. | Test isolation is not real service/OS isolation. |

## Limitations and remaining group work

Implemented: encrypted simulated sensor messages, opaque bounded relay, verified TLS 1.3, authenticated ingest, persistent replay, protected raw/research values, packet-bound receipts, bcrypt/JWT login/refresh, role/assignment checks, isolated tests and a real-process security demonstration.

Missing or limited:

- **Real BLE/mobile app:** no hardware transport, pairing/bonding or radio attack tests.
- **Host isolation:** local roles can share an OS account. Requested POSIX-style file modes are not a complete Windows ACL policy or separate service identities.
- **Audit integrity:** no audit hash chain, immutable log or trusted external anchor. Broader diagrams include planned features.
- **Full database integrity:** deletion, whole-database/replay-table rollback and malicious user/role/assignment changes need additional protection. Key fingerprints are not complete anti-tamper controls.
- **Recovery/key lifecycle:** no automated rotation, certificate renewal, trusted rollback detection, durable outbox or receipt recovery. A compromised sensor key enables messages/receipts for that sensor to be forged.
- **Account security:** no MFA, login throttling, comprehensive revocation or refresh-token rotation/reuse detection.
- **Research privacy:** removing direct IDs is not proof of anonymity; researchers still see individual values.
- **Deployment/availability:** no implemented Docker/Compose configuration, production gateway, distributed replay store or large-scale DoS defence. Supported runners are loopback-only.
- **Interfaces:** doctor CLI exists; patient/researcher portals and standalone attacker CLI are unfinished. The described APIs and tests exist independently of those clients.
- **Medical validity:** simulation bounds are not clinically validated.

## Presentation guide

### Explain each component

| Component | Short explanation to give | Code to show |
| --- | --- | --- |
| Sensor | "We generate one fake value, commit a new counter, then encrypt. The key is not transmitted. Failures may waste counters but must not reuse them." | `_fake_payload()`, `_build_packet_with_key()`, `encrypt_measurement()`. |
| Smartphone | "FastAPI simulates an untrusted phone. It validates shape and forwards opaque ciphertext to a configured HTTPS hospital. It gets a public CA, not sensor keys." | `create_app()`, `receive_ble_data()`. |
| TLS | "The phone verifies the certificate against our local CA and requires TLS 1.3. Encryption without certificate verification would not establish the intended hospital connection." | `create_tls()`, relay lifespan, `scripts.run`. |
| Hospital | "We authenticate before changing replay state. Registration selects the patient. Both rows and the accepted counter commit together." | `ingest()`, `SensorReplayState`. |
| Database | "Values are encrypted under a separate key and bound to row metadata. That does not detect every database deletion or rollback." | `protect_value()`, `read_value()`, models. |
| Users | "A JWT authenticates a user; the current database role and doctor assignment decide access." | `get_current_user()`, `RoleChecker`, doctor/patient routes. |
| Receipts | "The sensor requires an authenticated receipt for this exact packet after commit. HTTP 200 alone is not delivery proof." | `make_receipt()`, `verify_receipt()`. |
| Tests | "Precise negative tests check failure cases; the live demo also tests real TLS and replay after process restart." | Integration tests, `scripts.demo_security`. |

### Suggested demonstration order

1. Show the architecture and trust boundaries; explain simulated BLE.
2. Run the disposable security demo: successful delivery and expected rejections without touching manual state.
3. Start manual hospital/relay and send a new measurement. Point out the verified receipt and counter.
4. Use the doctor CLI to read the result after login. Explain the unassigned-doctor and researcher tests.
5. Show the atomic transaction, receipt functions and one replay/tamper test. A rejected attack is a successful security test.
6. End with limitations: no hardware BLE, no audit/full rollback defence, no true same-account process isolation and no proven research anonymity.

### Questions everyone should be ready to answer

- **Why AES-GCM and TLS?** AES-GCM protects the payload through an untrusted relay. TLS authenticates/protects the hospital hop and user API connections.
- **Why is a valid tag insufficient?** Authentic bytes can be decrypted repeatedly; replay needs persistent server state.
- **Why reserve before encryption?** Reusing a nonce under one GCM key is dangerous. Early commit avoids reuse after normal failures.
- **Can the phone lie?** It can fabricate HTTP success, but cannot create a valid packet-bound receipt without the key.
- **Can the sensor choose a patient?** No; the hospital uses its registration and rejects extra outer fields.
- **Is database encryption complete database security?** No; it protects values/binding, not all authorization metadata, deletion or rollback.
- **What if a receipt is dropped?** Storage may have succeeded, but the sensor reports uncertainty. Recovery is future work.

## Related documents

- [SMARTPHONE-BLE.md](SMARTPHONE-BLE.md): protocol contract and assumptions.
- [VERIFICATION.md](VERIFICATION.md): recorded Linux/Windows results, including initial Windows cleanup failures.
- [VICTOR-START-NL.md](VICTOR-START-NL.md): Dutch manual start guide.
- [MERGE-REQUEST.md](MERGE-REQUEST.md): integration/review scope.
- [README.md](../README.md): overview and historical plan; planned features must be distinguished from the implementation above.
