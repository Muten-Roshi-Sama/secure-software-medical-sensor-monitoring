# Security Requirements

## Assessment basis

- Review date: **2026-11-17** (Europe/Brussels).
- Branch: `victor/sensor-relay-integration`.
- Code/test commit: `320d544ce03cf5c408c3c84fdbd2844ab7e03a9c`.
- Source: `risk_assessment_security_requirements_EN.xlsx`, **Security Requirements** sheet, rows 5–31 (provided separately; not copied into this repository).
- All 27 IDs, titles, requirement texts, categories, origins and priorities were checked against that workbook again. They are unchanged. The original requirement text is kept in full, including its technical terms; the notes describe what this PoC actually does.
- Fresh evidence: on 2026-11-17, `.\.venv\Scripts\python.exe -m pytest tests/ -q` completed with **209 passed, 1 Starlette/httpx deprecation warning**, in 140.68 seconds, using Python 3.11.2 and the existing `.venv`. The earlier 209-pass result from 2026-11-12 is historical, not this run.
- Start instructions checked: fresh temporary sensor state, hospital database and certificates; both servers started using the README commands; sensor `counter=1` received `status=stored`; the doctor read **73** under `patient_john`. The repository database's hash stayed unchanged. No new demo system or tests were added.

Workbook SHA-256: `f442b6b215bfa52ab159132bd44136ad1e5a6e6df0915e484e03e8908869d7ca`.

| Status | Meaning |
| --- | --- |
| Verified | Evidence supports every part of the original requirement. |
| Partial | Some required behaviour exists, but important parts or their evidence are missing. |
| Missing | The required control/workflow is not implemented in the reviewed application. Related controls do not replace it. |
| Not verified | Relevant environment/device evidence is unavailable; no compliance claim can be made. |

No requirement is marked Verified: **18 Partial, 8 Missing, 1 Not verified**.
A passing test supports only the behaviour it checks, not every part of an Excel
requirement. Missing controls remain gaps for this project until the group and
teacher explicitly agree on the scope. They are not automatically moved to
"production work".

## What works and was tested

| Working part | Evidence from the existing tests | Related requirements, still partial |
| --- | --- | --- |
| The sensor encrypts a reading; hospital rejects changed, repeated, old or invalid messages and returns a receipt after storage. | [Sensor tests](tests/integration/test_sensor.py), [ingest tests](tests/hospital/test_ingest.py). | SR-A1, SR-A2, SR-A3 |
| The relay forwards ciphertext over mTLS. Trusted clients connect; missing or wrong client certificates are rejected. | [Relay tests](tests/integration/test_relay.py), [real TLS tests](tests/hospital/test_tls.py), [relay-to-hospital tests](tests/hospital/test_ingest.py). | SR-A6, SR-A7 |
| Seed users log in; doctors read assigned patients; patients read their own records; researcher access is restricted to its table. | [Route tests](tests/hospital/routes), [TLS role and patient checks](tests/hospital/test_tls.py). The known JWT key limits these checks. | SR-C1, SR-C2, SR-C3, SR-C4, SR-C5 |
| Selected actions enter a hash-linked audit log; ingest rolls back its data, counter and audit row together on a storage failure. | [Audit tests](tests/hospital/test_audit.py), [ingest tests](tests/hospital/test_ingest.py). | SR-D1, SR-D2, SR-D3 |
| Selected routes have IP limits; login also limits failed attempts per username; the relay limits input size and concurrent requests. | [Rate-limit tests](tests/hospital/test_rate_limit.py), [relay tests](tests/integration/test_relay.py). | SR-C1, SR-E1, SR-F1 |

## What is simulated

- The sensor is a Python program that makes up one reading per run; it is not a medical device.
- Loopback HTTP stands in for BLE. Pairing and bonding are not implemented (SR-A4).
- The smartphone is a local Python relay, not a mobile app with a protected keystore (SR-F1).
- Users, patients and readings are fictitious. All processes run under the same local OS account.
- The CA and certificates are generated locally for the demo. There is no managed certificate service or segmented network (SR-A7).

Encryption, mTLS, database transactions and the tested access checks run as real
code. Simulated devices do not prove the hardware, mobile or operational clauses.

## What is missing or unverified

The eight **Missing** requirements are SR-A4, SR-A5, SR-B1, SR-B2, SR-C6,
SR-D4, SR-D5 and SR-E2. Sensor hardware security (SR-F2) is **Not verified**.
Each Partial requirement also has open clauses, listed below: examples include
sensor signatures, key revocation, MFA, session revocation, research privacy,
independent audit checkpoints and buffering after an outage.

The known JWT signing key is deliberately kept for this local PoC. It allows
forged user tokens when a caller also has a trusted client certificate. This
remains a limitation for SR-C2, SR-C3 and SR-F3; mTLS does not remove it. This
documentation change does not add security features or claim production fitness.

## What still needs a scope decision

No requirement has been waived. The group and teacher must agree which full
requirements must be implemented, which may use an explicit simulation, and what
evidence is needed. The decisions and three next tasks are listed at the end.
Until agreement is recorded, every gap below stays open.

## Important distinctions

- AES-GCM authenticates data with a shared key; it is **not a digital sensor signature** and does not provide the required non-repudiation.
- Trusting a CA and checking a hostname is **not certificate pinning**.
- mTLS authenticates both peers; it does **not by itself enforce TLS 1.3-only** operation. The relay sets a TLS 1.3 minimum; the current hospital/doctor configuration does not prove universal TLS 1.3-only operation.
- An internal hash chain does **not prove protection against a complete rollback**, truncation or a rewritten chain without an independent trusted reference.
- Rate limiting is **not complete DDoS protection**, nor evidence of isolated capacity.
- SQLite is a local file, with **no network connection for mTLS**. That difference requires an explicit scope decision, not a green SR-A7 status.
- Current measurement values are **stored unencrypted**. Password hashing is not database encryption.
- `ENV=production` only disables development routes. It does not enable missing controls or make the application production-ready.

## A. Data transmission

### SR-A1 - End-to-end protection of measurements

**Category:** A. Data transmission

**Priority:** Critical

**Origin:** Minimum requirement A

**Requirement:** Every measurement is encrypted and integrity-protected on the sensor (authenticated encryption, e.g. ECDH-derived session key + AES-GCM or ChaCha20-Poly1305) with the hospital server as the only recipient. The smartphone only relays opaque ciphertext, so a fully compromised phone can neither read nor alter measurements.

- **Status:** Partial
- **Implemented behaviour:** The sensor encrypts and authenticates each payload with a separate 32-byte AES-GCM key. The relay forwards the envelope without loading sensor keys. Sensor ID and counter are authenticated too. However, all demo processes share one OS account; the demo does not isolate hospital/sensor files from a fully compromised relay process.
- **Evidence:** [encrypt_measurement](src/common/protocol.py), [_forward_to_hospital](src/smartphone/main.py); [test_valid_measurement_round_trip](tests/integration/test_sensor.py), [test_relay_forwards_only_envelope_and_returns_actual_receipt](tests/integration/test_relay.py), [test_tampering_preserves_existing_measurement_and_counter](tests/hospital/test_ingest.py). These verify the protocol, not deployment isolation.
- **Remaining work:** Separate sensor, phone and hospital trust domains. Verify that a compromised phone cannot obtain keys, read plaintext or inject an accepted modified reading.

### SR-A2 - Origin authentication and replay protection

**Category:** A. Data transmission

**Priority:** Critical

**Origin:** Minimum requirement A

**Requirement:** Every message is digitally signed by the sensor (per-sensor key, e.g. Ed25519 or ECDSA P-256) and carries the sensor ID, a strictly increasing counter and a timestamp. The server verifies signature, sensor-to-patient binding and freshness, and rejects forged, replayed, duplicated or out-of-order messages. The origin of each reading is thus verifiable and non-repudiable, and a compromised phone cannot inject false measurements.

- **Status:** Partial
- **Implemented behaviour:** Messages carry sensor ID, a persistent increasing counter and an encrypted timestamp. Hospital derives patient ownership from registration and rejects changed, repeated, older or stale messages. Authentication uses a shared AES key, not a sensor signing key. Hospital holds that key too, so it could create valid messages; origin is not non-repudiable.
- **Evidence:** [_build_packet_with_key](src/sensor/device.py), [ingest](src/hospital/routes/ingest.py); [test_counter_persists_after_reopening](tests/integration/test_sensor.py), [test_concurrent_replays_and_other_audit_writes](tests/hospital/test_ingest.py), [test_rejected_message_preserves_data](tests/hospital/test_ingest.py). No sensor-signature test exists.
- **Remaining work:** Add per-sensor digital signatures and verifiable origin. Test signatures and sensor-to-patient binding explicitly, alongside forgery, duplication, order and freshness.

### SR-A3 - Sensor key provisioning and lifecycle

**Category:** A. Data transmission

**Priority:** High

**Origin:** Minimum requirement A

**Requirement:** Each sensor receives a unique key pair during enrolment under hospital control (the private key never leaves the sensor's protected storage) and is bound to exactly one patient. Keys are revoked on loss or compromise and retired when the sensor is replaced (lifetime < 1 year), so there is no long-lived shared secret.

- **Status:** Partial
- **Implemented behaviour:** Provisioning creates a distinct symmetric key per registered sensor, with a patient binding and key fingerprint in replay state. It refuses to overwrite existing state. The same secret is stored in a sensor SQLite file and a hospital JSON file. There is no key pair, protected hardware storage, expiry or revocation workflow.
- **Evidence:** [provision](src/hospital/sensor_keys.py), [initialize_sensor](src/sensor/device.py), [Sensor](src/hospital/models.py); [test_distinct_keys_are_required](tests/hospital/test_ingest.py), [test_restart_preserves_replay_state_and_setup_refuses_overwrite](tests/hospital/test_ingest.py), [test_ingest_never_resets_damaged_replay_state](tests/hospital/test_ingest.py).
- **Remaining work:** Implement hospital-controlled key-pair enrolment, protected sensor private keys, revocation and replacement with lifetime strictly below one year. File permissions are not proof of protected device storage.

### SR-A4 - Authenticated local pairing (sensor ↔ phone)

**Category:** A. Data transmission

**Priority:** High

**Origin:** Minimum requirement A

**Requirement:** The sensor pairs with the patient's phone using authenticated BLE pairing (LE Secure Connections with passkey or out-of-band exchange) and accepts connections only from bonded devices. Unbonded devices cannot read data or send commands; connection attempts are rate-limited.

- **Status:** Missing
- **Implemented behaviour:** The sensor sends HTTP requests to a loopback relay. There is no BLE radio stack, authenticated pairing, bonding or limit on radio connection attempts.
- **Evidence:** [_check_phone_url](src/sensor/device.py), [send_packet](src/sensor/device.py); related [test_unencrypted_remote_transport_is_refused_before_sending](tests/integration/test_sensor.py) only restricts simulated HTTP to loopback. No BLE pairing test exists.
- **Remaining work:** Use LE Secure Connections with passkey or out-of-band pairing on actual hardware. Test bonded-only access and connection-attempt limits. A simulation-only scope needs group/teacher approval.

### SR-A5 - Signed sensor configuration

**Category:** A. Data transmission

**Priority:** High

**Origin:** Minimum requirement A

**Requirement:** Sensor settings (sampling, calibration, thresholds) can only be changed by commands signed by the hospital server and protected against replay. The sensor rejects unsigned or stale commands and reports every configuration change in its next signed message.

- **Status:** Missing
- **Implemented behaviour:** The sensor generates fake measurements with local settings. There is no hospital-to-sensor configuration command protocol or signed change report.
- **Evidence:** [_fake_payload](src/sensor/main.py), [MeasurementPayload](src/common/protocol.py). No test covers signed configuration commands; message validation does not prove this requirement.
- **Remaining work:** Define signed, replay-protected commands for sampling, calibration and thresholds. Reject unsigned/old commands and report each configuration change in the next signed sensor message.

### SR-A6 - Secure channel phone ↔ server

**Category:** A. Data transmission

**Priority:** High

**Origin:** Minimum requirement A

**Requirement:** All phone-to-server traffic uses TLS 1.3 with server certificate validation and certificate pinning in the app, plus mutual authentication with a device-bound credential. This is a second layer: confidentiality and integrity of the measurements do not depend on it (see SR-A1, SR-A2).

- **Status:** Partial
- **Implemented behaviour:** The relay requires HTTPS, validates the hospital CA/hostname, sets a TLS 1.3 minimum and loads its own client certificate/key. Hospital requires client certificates with the documented start flags. CA trust is not certificate/public-key pinning. The client key is a file, not a proven device-bound credential. The hospital start configuration does not enforce TLS 1.3-only access.
- **Evidence:** [create_app](src/smartphone/main.py), [generate_certificates](src/hospital/generate_demo_certs.py); [test_sensor_relay_mtls_and_existing_doctor_client](tests/hospital/test_ingest.py), [test_ingest_refuses_invalid_smartphone_certificate](tests/hospital/test_ingest.py), [test_unsafe_hospital_configuration_is_rejected](tests/integration/test_relay.py). No pinning or TLS downgrade-rejection test exists.
- **Remaining work:** Add pinning with a renewal policy, device-bound credentials and explicit protocol-version enforcement. Reject an otherwise trusted but unpinned peer and TLS 1.2-only peers, while retaining end-to-end message protection.

### SR-A7 - Mutually authenticated internal channels

**Category:** A. Data transmission

**Priority:** High

**Origin:** Minimum requirement A

**Requirement:** All internal connections (server ↔ database, portals ↔ server, services ↔ logging, administrator ↔ server) use mutual TLS with short-lived certificates from an internal CA and strict certificate validation. Credentials are never sent to a peer that has not authenticated itself, and components sit in segmented networks.

- **Status:** Partial
- **Implemented behaviour:** The internal demo CA issues 24-hour server/client certificates. Doctor and test researcher clients use mTLS, with tests for trust, hostname and client purpose. SQLite and auditing use local file access inside hospital: there is no database/logging network channel for mTLS. No segmented deployment or hardened administrator channel is provided.
- **Evidence:** [generate_certificates](src/hospital/generate_demo_certs.py), [run_doctor_client](src/doctor/main.py), [src/hospital/database.py](src/hospital/database.py); [test_hospital_rejects_invalid_client_certificate](tests/hospital/test_tls.py), [test_doctor_rejects_wrong_hostname](tests/hospital/test_tls.py), [test_demo_certificates_are_short_lived](tests/hospital/test_tls.py), [test_https_researcher_endpoint](tests/hospital/test_tls.py).
- **Remaining work:** Inventory all internal channels, implement segmented networks and admin/service authentication, and test every boundary. Discuss how the database/logging clauses apply to in-process SQLite; local access is not proof of mTLS compliance.

## B. Storage & data security

### SR-B1 - Encryption at rest

**Category:** B. Storage & data security

**Priority:** Critical

**Origin:** Minimum requirement B

**Requirement:** All medical records, patient identities and credentials in the database and in backups are encrypted (e.g. AES-256-GCM) using envelope encryption. Master keys are held in an HSM/KMS outside the control of database administrators.

- **Status:** Missing
- **Implemented behaviour:** Measurement values and identities are plaintext in SQLite. Passwords are salted bcrypt hashes, which are not envelope encryption. Sensor and TLS keys are files. There is no encrypted-backup or HSM/KMS implementation.
- **Evidence:** [ingest](src/hospital/routes/ingest.py), [Measurement](src/hospital/models.py), [seed_db](src/hospital/database.py); [test_valid_measurement_and_receipt](tests/hospital/test_ingest.py) explicitly asserts plaintext storage. No at-rest encryption or KMS test exists.
- **Remaining work:** Encrypt all required records, identities and credential material using envelope encryption. Cover backups and keep master keys in an HSM/KMS outside database-admin control.

### SR-B2 - Integrity of stored data

**Category:** B. Storage & data security

**Priority:** High

**Origin:** Minimum requirement B

**Requirement:** Each stored measurement keeps the sensor's signature and receives a server-side integrity tag (MAC/signature or hash chain) that is verified on every read. Records are append-only and versioned (updates create new versions); backups are immutable, encrypted and restore-tested.

- **Status:** Missing
- **Implemented behaviour:** Ingest inserts data atomically with replay state and an audit event, but stores no sensor signature or value-bound integrity tag. Readers return stored values without integrity verification. The audit hash does not cover the measurement value. No versioned append-only record store or protected backup/restore workflow exists.
- **Evidence:** [Measurement](src/hospital/models.py), [get_patient_measurements](src/hospital/routes/doctor.py), [_write_log](src/hospital/audit.py); related [test_storage_failure_rolls_back_measurement_counter_and_audit](tests/hospital/test_ingest.py) proves rollback, not stored-data integrity. No current test verifies corrupt measurement detection on read.
- **Remaining work:** Store and verify sensor signatures and server integrity tags on every read; enforce append-only versions. Add immutable encrypted backups and restore tests.

### SR-B3 - Least-privilege database access

**Category:** B. Storage & data security

**Priority:** Critical

**Origin:** Minimum requirement B

**Requirement:** Each service has its own database account with minimum rights (e.g. the ingest service can only insert). No human has standing access to production data; emergency access requires approval and is logged. The database is not reachable from the Internet and is accessed only through parameterised queries.

- **Status:** Partial
- **Implemented behaviour:** Application data queries use SQLModel parameters; BEGIN IMMEDIATE contains no user input. SQLite has no listening database port. All hospital functions share one database engine and local OS identity, with no separate insert-only service account or approved emergency-access process.
- **Evidence:** [src/hospital/database.py](src/hospital/database.py), [ingest](src/hospital/routes/ingest.py), [src/hospital/routes/doctor.py](src/hospital/routes/doctor.py); [test_db_relationships](tests/hospital/test_database.py) tests relationships, not database privileges. No service-account, emergency-access or network-isolation test exists.
- **Remaining work:** Separate service privileges and human access, approve/log emergency access and check query safety across all paths. Agree how SQLite file permissions can meet, or must be replaced to meet, the per-service database-account requirement.

## C. Identity, authorisation & access control

### SR-C1 - Strong user authentication

**Category:** C. Identity, authorisation & access control

**Priority:** Critical

**Origin:** Minimum requirement C

**Requirement:** Doctors, researchers and administrators must use multi-factor authentication (phishing-resistant, e.g. FIDO2/WebAuthn, for doctors and administrators); patients use MFA or passkeys. Passwords are stored only as salted memory-hard hashes (e.g. Argon2id) in a dedicated authentication service, with rate limiting and lockout, so the database never handles raw credentials.

- **Status:** Partial
- **Implemented behaviour:** Users log in with passwords hashed with bcrypt. IP limits and per-username lockout exist. There is no MFA/passkey flow, phishing-resistant user authentication, memory-hard hash or dedicated authentication service. Client certificates are not bound to individual logins and do not establish the required MFA.
- **Evidence:** [seed_db](src/hospital/database.py), [login](src/hospital/routes/auth.py); [test_login_wrong_password](tests/hospital/routes/test_auth.py), [test_account_throttle_blocks_after_threshold_failures](tests/hospital/test_rate_limit.py), [test_client_certificate_does_not_replace_login](tests/hospital/test_tls.py).
- **Remaining work:** Provide the required MFA/passkeys by role, a dedicated authentication service and salted memory-hard hashes. Retain lockout/rate limits; remove public seed credentials from real deployments.

### SR-C2 - Secure session management

**Category:** C. Identity, authorisation & access control

**Priority:** Critical

**Origin:** Minimum requirement C

**Requirement:** Sessions use short-lived tokens bound to the client, server-side revocation, idle and absolute timeouts, and re-authentication for sensitive actions such as export or role changes.

- **Status:** Partial
- **Implemented behaviour:** Access JWTs expire after 15 minutes and refresh JWTs after 7 days. Type, signature and expiry are checked, but the signing key is a known demo key. Tokens are bearer credentials, not bound to a certificate/device. There is no server-side revocation, idle timeout, session-wide absolute timeout or sensitive-action re-authentication. Refresh tokens can be reused until expiry.
- **Evidence:** [create_access_token](src/hospital/dependencies.py), [create_refresh_token](src/hospital/dependencies.py), [refresh_token](src/hospital/routes/auth.py); [test_refresh_token_flow](tests/hospital/routes/test_auth.py), [test_cannot_use_access_token_as_refresh](tests/hospital/routes/test_auth.py), [test_bad_access_token_is_rejected_and_logged](tests/hospital/routes/test_auth.py).
- **Remaining work:** Bind sessions to clients; add revocation and idle/absolute limits. Require re-authentication for sensitive actions and test copied, revoked, idle, expired and reused credentials.

### SR-C3 - Server-side object-level authorisation

**Category:** C. Identity, authorisation & access control

**Priority:** Critical

**Origin:** Minimum requirement C

**Requirement:** Every request is authorised on the server, deny by default. A doctor can only access patients explicitly assigned to them, a patient only their own records (identity taken from the verified token, never from request parameters). Authorisation cannot be bypassed from the client or the portal.

- **Status:** Partial
- **Implemented behaviour:** Data routes check server-side roles, doctor assignments and patient identity from the token. Ingest uses registered ownership. However, a caller with a trusted client certificate can use the known, hard-coded JWT secret to forge another user's token. Development routes lack user authentication when ENV is not production. Current tests do not cover every possible bypass.
- **Evidence:** [get_current_user](src/hospital/dependencies.py), [get_patient_measurements](src/hospital/routes/doctor.py), [get_my_measurements](src/hospital/routes/patient.py), [verify_dev_mode](src/hospital/main.py); [test_doctor_blocked_from_unauthorized_patient](tests/hospital/routes/test_doctor.py), [test_patient_route_ignores_manual_ids](tests/hospital/routes/test_patient.py), [test_mtls_preserves_doctor_patient_permissions](tests/hospital/test_tls.py).
- **Remaining work:** Remove the known signing secret, secure administration paths and test the full route/role/record matrix, including forged identities, patient isolation and sensor-to-patient mapping. Keep public health/login exceptions explicit.

### SR-C4 - Tamper-proof role management

**Category:** C. Identity, authorisation & access control

**Priority:** High

**Origin:** Minimum requirement C

**Requirement:** Roles are stored and changed only through a separate administrative workflow requiring four-eyes approval; users cannot change their own role or claims. Role information is signed and verified server-side, and administrator functions are reachable only from hardened admin workstations. Role assignments are reviewed regularly.

- **Status:** Partial
- **Implemented behaviour:** JWT signatures are checked, and RoleChecker reads the current role from the database. There is no user-facing role-edit API. This is not a four-eyes workflow: role rows are not separately signed, and workstation restriction and regular reviews are absent.
- **Evidence:** [RoleChecker](src/hospital/dependencies.py), [User](src/hospital/models.py); [test_tampered_access_token_rejected](tests/hospital/routes/test_auth.py), [test_mtls_preserves_roles](tests/hospital/test_tls.py). These test token/route checks, not approved role changes.
- **Remaining work:** Implement two-person approval, protected/signed role changes, hardened admin access and periodic reviews. Test self-escalation, unapproved changes and stale role claims.

### SR-C5 - De-identified research access

**Category:** C. Identity, authorisation & access control

**Priority:** Critical

**Origin:** Minimum requirement C

**Requirement:** Researchers only access a separate research dataset: direct identifiers removed, pseudonymised, generalised to a minimum group size (e.g. k-anonymity) and queried through aggregate interfaces with query limits or differential privacy. The identity mapping is not accessible to researchers, and exports are quota-limited.

- **Status:** Partial
- **Implemented behaviour:** Researchers read a separate table without direct patient/sensor IDs; ingest rounds research timestamps to a day. Access is role-restricted and IP-limited. Individual values are still returned. There is no minimum group size, aggregate-only interface, privacy budget or export quota, nor demonstrated protection against re-identification.
- **Evidence:** [AnonymMeasurement](src/hospital/models.py), [ingest](src/hospital/routes/ingest.py), [get_anonymized_data](src/hospital/routes/researcher.py); [test_researcher_cannot_access_raw_patient_data](tests/hospital/routes/test_researcher.py), [test_researcher_rate_limit](tests/hospital/test_rate_limit.py). The success test checks rows, not anonymity.
- **Remaining work:** Add the required de-identification/pseudonymisation, group-size generalisation, aggregate queries and query/privacy/export limits. Test small-group disclosure and repeated-query reconstruction.

### SR-C6 - Separation of duties for administrators

**Category:** C. Identity, authorisation & access control

**Priority:** High

**Origin:** Minimum requirement C

**Requirement:** Administrators operate infrastructure but have no access to plaintext medical data or encryption keys; key custody is split (dual control/quorum). Privileged access uses named accounts, just-in-time elevation and session recording; there are no shared administrator accounts.

- **Status:** Missing
- **Implemented behaviour:** The local account can access database and key files. There is no administrator workflow, split key custody, just-in-time elevation or session recording. Disabling dev endpoints does not separate administrator duties.
- **Evidence:** [provision](src/hospital/sensor_keys.py), [generate_certificates](src/hospital/generate_demo_certs.py), [verify_dev_mode](src/hospital/main.py). No dual-control or privileged-access test exists.
- **Remaining work:** Separate key and infrastructure custody. Enforce named accounts, quorum approval, temporary elevation and recorded sessions; verify infrastructure administrators cannot obtain plaintext or keys.

## D. Auditability

### SR-D1 - Complete audit logging

**Category:** D. Auditability

**Priority:** Critical

**Origin:** Minimum requirement D

**Requirement:** Every read and write of sensitive patient data, and every authentication, authorisation decision, configuration/role change and administrator action, is logged with who (named user or service), what (record IDs), when (synchronised time), from where and with what result. Logging is performed in the authorisation layer so database operations are attributed to the originating user. If an event cannot be logged, access to the data is denied (fail closed).

- **Status:** Partial
- **Implemented behaviour:** Login outcomes, selected token failures, data reads, role/patient denials, ingest and rate limits are logged. Ingest data and audit commit or roll back together. Coverage is incomplete: missing tokens and some refresh/user-not-found failures lack entries; record IDs and source addresses are not consistently recorded; clock synchronisation and admin/configuration auditing are not established.
- **Evidence:** [log_action](src/hospital/audit.py), [_log_bad_token](src/hospital/dependencies.py), [ingest](src/hospital/routes/ingest.py); [test_doctor_denial_logged](tests/hospital/test_audit.py), [test_mtls_authorized_read_is_logged](tests/hospital/test_tls.py), [test_storage_failure_rolls_back_measurement_counter_and_audit](tests/hospital/test_ingest.py).
- **Remaining work:** Make an event/field checklist, centralise attribution in authorisation, cover every required action and synchronise clocks. Inject logging failures on every sensitive path and prove that access fails closed.

### SR-D2 - Tamper-evident log

**Category:** D. Auditability

**Priority:** High

**Origin:** Minimum requirement D

**Requirement:** Logs are append-only. Each entry contains the hash of the previous entry and is signed by the logging service (key in an HSM). Periodic signed checkpoints (e.g. a Merkle root) are published to an independent trust domain (WORM storage or external witness), so any deletion, modification or truncation, even by a hacked administrator, is detectable and verifiable.

- **Status:** Partial
- **Implemented behaviour:** SHA-256 links each audit entry to the previous entry. A process-wide lock protects hash selection through commit. Verification detects altered entries in the current chain. Entries are not digitally signed; no HSM or independent checkpoints exist, and SQLite rows remain editable. A rewritten chain, deleted suffix or complete older database can pass the internal chain check.
- **Evidence:** [_write_log](src/hospital/audit.py), [verify_log_chain](src/hospital/audit.py); [test_chain_detects_tampering](tests/hospital/test_audit.py), [test_concurrent_audit_writes_keep_chain_valid](tests/hospital/test_audit.py). These do not prove full rollback/truncation detection.
- **Remaining work:** Enforce append-only logs, sign entries with an HSM-held key and publish signed checkpoints to an independent witness/WORM domain. Test edits, deletion, suffix truncation and whole-database rollback.

### SR-D3 - Independent log operation and verification

**Category:** D. Auditability

**Priority:** High

**Origin:** Minimum requirement D

**Requirement:** The logging infrastructure is operated in an administrative domain separate from the application and database administrators, who have no modify or delete rights on logs. The chain and checkpoints are verified automatically and continuously; a failed check raises an immediate alert.

- **Status:** Partial
- **Implemented behaviour:** A manual verify_log_chain function and a development verification route exist. Logs share the application database and administrator boundary. Verification is not continuous or connected to alerts; there are no external checkpoints to verify.
- **Evidence:** [verify_log_chain](src/hospital/audit.py), [dev_audit_verify](src/hospital/main.py); [test_chain_is_intact_after_activity](tests/hospital/test_audit.py), [test_chain_detects_tampering](tests/hospital/test_audit.py) explicitly invoke verification. No independent-operation or automatic-alert test exists.
- **Remaining work:** Operate logs in a separate administrative domain, deny app/DB-admin modification rights, and continuously verify chain plus checkpoints with immediate alerts.

### SR-D4 - Protected log ingestion and capacity

**Category:** D. Auditability

**Priority:** High

**Origin:** Minimum requirement D

**Requirement:** Only mutually authenticated components may write to the log (mTLS, signed events, schema validation, per-source rate limits). Log storage has reserved capacity, quotas and capacity alerts so that log flooding cannot exhaust it or silently stop logging.

- **Status:** Missing
- **Implemented behaviour:** Audit functions write directly to the same SQLite file. API mTLS and HTTP limits are not a mutually authenticated logging service. There is no signed-event intake, per-log-source quota, reserved log capacity or capacity alert. Denied requests also add log rows.
- **Evidence:** [_write_log](src/hospital/audit.py), [rate_limit_handler](src/hospital/rate_limit.py); related [test_ip_rate_limit_is_logged](tests/hospital/test_rate_limit.py) proves denials create records, not log-flood resistance. No protected log-intake/capacity test exists.
- **Remaining work:** Add authenticated, signed, schema-validated log intake with per-source limits, reserved capacity, quotas and alerts. Test forged sources, disk/quota exhaustion and flooding without silent loss.

### SR-D5 - Monitoring and alerting

**Category:** D. Auditability

**Priority:** Critical

**Origin:** Minimum requirement D

**Requirement:** Logs are analysed for anomalies: bulk reads, access outside assigned patients, off-hours or unusual-location access, privilege changes, repeated failed logins and physiologically implausible measurement jumps. Alerts go to a security team with a documented response procedure.

- **Status:** Missing
- **Implemented behaviour:** Events are stored and repeated failed logins are throttled. MeasurementPayload checks simple format/range bounds, not changes between consecutive measurements. There is no anomaly-analysis pipeline, security-team alert delivery or response procedure.
- **Evidence:** [MeasurementPayload](src/common/protocol.py), [_login_retry_after](src/hospital/routes/auth.py), [src/hospital/audit.py](src/hospital/audit.py); related [test_invalid_measurements_are_rejected](tests/integration/test_sensor.py) checks input bounds only. No anomaly-alert or incident-response test exists.
- **Remaining work:** Detect every listed anomaly, including unusual place/time and measurement jumps. Route alerts to a security team and exercise a documented response procedure.

## E. Availability & resilience

### SR-E1 - Edge protection and rate limiting

**Category:** E. Availability & resilience

**Priority:** Critical

**Origin:** Derived from risk assessment (beyond minimum)

**Requirement:** Internet-facing endpoints are protected by DDoS mitigation/WAF with per-client, per-token and per-IP rate limits and request size limits. The ingest API and the doctor, patient and research portals use separate ingress paths and quotas so that overload of one does not take down the others.

- **Status:** Partial
- **Implemented behaviour:** Selected endpoints have per-IP fixed-window limits; login also has per-username throttling. The relay bounds body size and simultaneous forwards. Hospital itself does not install that body-limit middleware, and patient reads have no limiter. No per-token/device quota, WAF/DDoS service or separate ingress/resource isolation exists.
- **Evidence:** [src/hospital/rate_limit.py](src/hospital/rate_limit.py), [create_app](src/smartphone/main.py), [BodyLimitMiddleware](src/common/http_limits.py); [test_concurrent_ip_requests_respect_limit](tests/hospital/test_rate_limit.py), [test_different_ips_have_separate_budgets](tests/hospital/test_rate_limit.py), [test_ingest_rate_limit_and_recovery](tests/hospital/test_ingest.py), [test_large_phone_request_is_rejected_before_upstream](tests/integration/test_relay.py).
- **Remaining work:** Cover all exposed paths with per-client/token/IP quotas and body limits. Deploy WAF/DDoS protection and separate ingress capacity. Overload ingest while proving doctor/patient/research paths remain available.

### SR-E2 - Redundancy and resource isolation

**Category:** E. Availability & resilience

**Priority:** Critical

**Origin:** Derived from risk assessment (beyond minimum)

**Requirement:** Stateless services are horizontally scaled behind load balancers across multiple zones. The database is replicated with automatic failover, uses connection limits and query timeouts, and heavy research queries run on a separate replica so they cannot lock or exhaust the clinical database.

- **Status:** Missing
- **Implemented behaviour:** Hospital uses one process, local SQLite and in-memory IP counters by default. No load-balanced multi-zone topology, database replication/failover or separate research replica is provided. Relay HTTP timeouts do not establish database query isolation.
- **Evidence:** [src/hospital/database.py](src/hospital/database.py), [src/hospital/audit.py](src/hospital/audit.py), [src/hospital/config.py](src/hospital/config.py). Concurrency tests in [tests/hospital/test_rate_limit.py](tests/hospital/test_rate_limit.py) and [tests/hospital/test_ingest.py](tests/hospital/test_ingest.py) use one application process; no multi-zone failover or research-isolation test exists.
- **Remaining work:** Coordinate shared state before scaling, then add multi-zone load balancing, replicated storage/failover, DB connection/query limits and separate research resources. Test failures and heavy research load.

### SR-E3 - Buffering and graceful degradation

**Category:** E. Availability & resilience

**Priority:** Critical

**Origin:** Derived from risk assessment (beyond minimum)

**Requirement:** Sensor and app buffer authenticated measurements and retransmit them with back-off after an outage; server ingestion is idempotent. The system alerts the responsible doctor when a patient's data stream stops, so an outage is never silently mistaken for a normal state.

- **Status:** Partial
- **Implemented behaviour:** Duplicates cannot create another measurement, and verified receipts confirm commit. The sender tries delivery once and consumes a counter even on failure. There is no persistent measurement queue, retry/back-off or doctor stream-loss alert. After a lost receipt, replay returns 409 rather than repeating the success acknowledgement.
- **Evidence:** [send_packet](src/sensor/device.py), [ingest](src/hospital/routes/ingest.py); [test_concurrent_replays_and_other_audit_writes](tests/hospital/test_ingest.py), [test_sender_rejects_errors_and_redirects_without_retry](tests/integration/test_sensor.py), [test_transport_failure_does_not_reset_counter](tests/integration/test_sensor.py).
- **Remaining work:** Buffer authenticated measurements on sensor and app, retry with back-off and safe idempotent acknowledgement, and alert the responsible doctor when data stops. Test outage/restart and lost replies without nonce reuse or duplicate rows.

## F. Device & endpoint security

### SR-F1 - Phone app hardening

**Category:** F. Device & endpoint security

**Priority:** Critical

**Origin:** Derived from risk assessment (beyond minimum)

**Requirement:** The app stores no plaintext medical data (only the ciphertext from SR-A1) and keeps tokens in the platform keystore. App-integrity attestation is used only as defence in depth, never as the trust anchor. The app validates all inputs, avoids logging sensitive data and is fuzz-tested so malformed data cannot crash it.

- **Status:** Partial
- **Implemented behaviour:** The Python relay forwards envelopes without decrypting them, validates fields, returns generic errors and bounds sizes, deadlines and concurrency. It uses a file-based mTLS key and no app bearer token. This is not a mobile app with a platform keystore or attestation. Deterministic malformed-input cases are not a fuzz-testing campaign.
- **Evidence:** [src/smartphone/main.py](src/smartphone/main.py), [src/common/http_limits.py](src/common/http_limits.py); [test_bad_input_is_not_forwarded_or_echoed](tests/integration/test_relay.py), [test_excess_simultaneous_request_gets_503_without_a_waiting_queue](tests/integration/test_relay.py), [test_relay_accepts_next_request_after_upstream_failure](tests/integration/test_relay.py).
- **Remaining work:** Implement/test the actual mobile app with platform-protected credentials, no plaintext persistence, defence-in-depth attestation and fuzz testing. Check logs, crash dumps and recovery for sensitive data.

### SR-F2 - Sensor firmware and hardware security

**Category:** F. Device & endpoint security

**Priority:** High

**Origin:** Derived from risk assessment (beyond minimum)

**Requirement:** The sensor uses secure boot and signed firmware updates, has debug interfaces disabled and flash readout protected, stores keys in protected memory or a secure element, and limits the rate of radio requests to resist battery-drain and jamming-based denial of service.

- **Status:** Not verified
- **Implemented behaviour:** The repository contains a Python sensor simulation, not firmware or hardware configuration. File-based counter/key handling does not demonstrate secure boot, protected flash, disabled debug or radio safeguards. No physical-device evidence was supplied.
- **Evidence:** [src/sensor/device.py](src/sensor/device.py), [src/sensor/main.py](src/sensor/main.py); related [test_missing_state_is_never_recreated](tests/integration/test_sensor.py) protects software state only. No boot/update/debug/flash/radio test exists here.
- **Remaining work:** Select and inspect hardware; verify signed boot/updates, disabled debug, readout/key protection and radio/battery-drain controls. Jamming resilience needs physical tests and stated operating limits; simulation is not evidence.

### SR-F3 - Secure server development and hardening

**Category:** F. Device & endpoint security

**Priority:** Critical

**Origin:** Derived from risk assessment (beyond minimum)

**Requirement:** Server components follow secure development practice: input validation, dependency and patch management, vulnerability scanning and regular penetration tests, secrets in a vault (never in code), and least-privilege runtime identities.

- **Status:** Partial
- **Implemented behaviour:** Strict protocol validation, parameterised data queries and security regression tests exist. Dependencies are listed but unpinned. No patch policy, vulnerability scans, regular penetration-test evidence or least-privilege deployment is supplied. The JWT signing secret is in source; sensor/TLS secrets are files, not a vault.
- **Evidence:** [StrictModel](src/common/protocol.py), [src/hospital/dependencies.py](src/hospital/dependencies.py), [src/hospital/sensor_keys.py](src/hospital/sensor_keys.py), [requirements.txt](requirements.txt); [test_invalid_envelopes_are_rejected](tests/integration/test_sensor.py), [test_tampering_preserves_existing_measurement_and_counter](tests/hospital/test_ingest.py). Unit/integration tests are not penetration tests or dependency audits.
- **Remaining work:** Move secrets to protected managed storage and replace the known JWT secret. Establish dependency/patch management, scanning, restricted runtime identities and documented penetration tests.

## Three next tasks for the PoC

These are proposed follow-up tasks, not changes made in this documentation update.
Keep each agreed implementation small and understandable. The checks below are
future checks, not results from the current test run.

| Order | Task | Requirement IDs | Why / next check |
| --- | --- | --- | --- |
| 1 | Agree and record the school PoC scope and acceptance checks with the group and teacher. | All 27; especially SR-A4, SR-A7, SR-E2, SR-F2. | Real BLE, networked services, replication and hardware need an explicit decision. Record what must work, what may be simulated, and who will demonstrate it. Missing work is not automatically outside scope. |
| 2 | Plan and implement the agreed sensor-signature and key-lifecycle demonstration. | SR-A2, SR-A3. | Shared-key AES-GCM does not provide a sensor digital signature. Check signatures, patient binding, revoked keys and replacement without breaking replay protection. Hardware key protection remains open unless demonstrated or explicitly accepted as a limitation. |
| 3 | Plan and implement the agreed protection for stored readings. | SR-B1, SR-B2. | SQLite currently exposes plaintext readings and readers do not detect changes to stored values. Check encrypted storage and detection of changed records; agree how key custody, backups and restore checks will be demonstrated. |

Keep the known JWT key unchanged for now. Its documented weakness remains open;
this is not a waiver of SR-C2, SR-C3 or SR-F3.

## Scope decisions for the group and teacher

| Decision | Relevant IDs | What must be agreed |
| --- | --- | --- |
| Local SQLite or separate services/database | SR-A7, SR-B3, SR-E2 | Are networked database accounts, mTLS between services and replication required, or may the local design be an explicit PoC limitation? |
| Real devices or simulation | SR-A3, SR-A4, SR-A5, SR-A6, SR-F1, SR-F2 | Which BLE, secure storage, signed configuration, mobile-app and firmware controls need real hardware evidence? |
| Identity and administrator workflows | SR-C1, SR-C2, SR-C3, SR-C4, SR-C6, SR-F3 | Which MFA, session, approval and privilege controls must the group demonstrate, and how long is the known demo JWT key acceptable? |
| Storage and independent audit infrastructure | SR-B1, SR-B2, SR-D1, SR-D2, SR-D3, SR-D4 | What access is available to protected key storage, encrypted backups and a separate log/checkpoint service? Define acceptable local demonstrations without claiming the full requirement is met. |
| Research, outages and operations | SR-C5, SR-D5, SR-E1, SR-E2, SR-E3, SR-F3 | What privacy checks, retry/stream-loss behaviour, alerts, load tests, dependency checks and response procedures must be shown? |

Keep all 27 original requirements until explicit agreement is recorded.
For each decision, record the requirement IDs, agreed demo behaviour, acceptance
check and approver/date here. No such approval is claimed in this review.
An accepted PoC limitation does not make the original requirement Verified.
