# Secure Software Project : Remote Patient Monitoring System.



### Architecture & Stack
- Language: Python 3.11+
- Hospital server: FastAPI
- Database: SQLite (single file, easy to inspect)
- Crypto: cryptography library (AES-GCM, secure random)
- Password hashing: bcrypt (salted)
- Auth: pyjwt (JSON Web Tokens)
- Validation: Pydantic (comes with FastAPI)
- Containerisation: Docker Compose (planned)
- Diagrams: Mermaid



### Project Structure
```bash
.
├── data/
│   ├── hospital.db          # SQLite DB (gitignored, auto-created)
│   └── seed.json            # Initial users, sensors, doctor↔patient assignments
├── docs/
│   ├── DFD.mmd              # Data Flow Diagram
│   └── DFD_STRIDE.mmd       # STRIDE threat model on DFD
├── scripts/
│   └── demo_audit.py        # Exercises every audit path against live server
├── src/
│   ├── attacker/            # Demo scripts for negative scenarios (TODO)
│   ├── doctor/
│   │   └── main.py          # CLI client: mTLS → login → fetch patient data
│   ├── researcher/          # CLI client (empty; covered by tests)
│   ├── sensor/
│   │   └── simulate_ingest.py  # Simulates sensor encrypting & sending data (TODO)
│   ├── smartphone/          # Untrusted BLE relay emulator (TODO)
│   └── hospital/            # MAIN SERVER
│       ├── config.py        # 12-factor config (all secrets via env vars)
│       ├── main.py          # FastAPI entry point + lifespan + dev routes
│       ├── database/
│       │   ├── database.py  # Engine, seed_db, drop_db, init
│       │   └── models.py    # SQLModel tables (User, Sensor, Measurement, AuditLog…)
│       ├── security/        # SECURITY-CRITICAL CODE (isolated for auditability)
│       │   ├── audit.py        # Hash-chain audit log + verification
│       │   ├── dependencies.py # JWT validation, RoleChecker, token creation
│       │   ├── rate_limit.py   # SlowAPI limiter + 429 audit handler
│       │   └── generate_demo_certs.py  # Local CA + server/client certs
│       └── routes/          # Thin HTTP controllers
│           ├── auth.py      # /login, /refresh (rate limited, account throttle)
│           ├── doctor.py    # Doctor endpoints (RBAC + object-level auth)
│           ├── patient.py   # Patient endpoints (/me only)
│           └── researcher.py# Researcher endpoints (anonymized data)
├── tests/
│   └── hospital/            # Mirrors src/hospital structure
│       ├── conftest.py      # Shared fixtures (DB, client, auth headers)
│       ├── test_database.py
│       ├── test_tls.py      # Real mTLS handshake tests
│       ├── security/
│       │   ├── test_audit.py
│       │   └── test_rate_limit.py
│       └── routes/
│           ├── test_auth.py
│           ├── test_doctor.py
│           ├── test_patient.py
│           └── test_researcher.py
├── pytest.ini               # Fixes module import paths
├── requirements.txt
└── README.md
```

## Architectural Layers (Server)
The hospital server (`src/hospital/`) enforces a strict three-layer separation:

| Layer | Responsibility | Key Files |
|-------|----------------|-----------|
| **database/** | Persistence only. No auth, no HTTP logic. | `models.py`, `database.py` |
| **security/** | Every enforcement point: JWT, RBAC, audit, rate limiting. | `dependencies.py`, `audit.py`, `rate_limit.py` |
| **routes/** | HTTP surface. Thin controllers → call security + database. | `auth.py`, `doctor.py`, `patient.py`, `researcher.py` |

This keeps security-critical code in one auditable place.


---


## Quick Start
### 1. Environment Setup
```bash
python3 --version          # 3.11+
python3 -m venv venv
source venv/bin/activate   # Windows: .\venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```


### 2. Generate mTLS Certificates
Creates a local CA (7 days), server cert (`localhost`), and client certs (doctor, researcher — 24h each) in `.tls/mtls/`. Refuses to overwrite existing directory.

```bash
python -m src.hospital.security.generate_demo_certs
# Or: python src/hospital/security/generate_demo_certs.py
```

### 3. Start Servers
- One is dedicated for the trusted hospital devices (doctors, researchers) and uses mTLS.
- The other is separate and for the untrusted patients smartphones, TLS only.

```python
# Terminal 1: Internal Portal (mTLS, Port 8000)
python -m uvicorn src.hospital.main:app \
    --host 127.0.0.1 --port 8000 \
    --ssl-keyfile .tls/mtls/hospital.key \
    --ssl-certfile .tls/mtls/hospital.crt \
    --ssl-ca-certs .tls/mtls/ca.crt \
    --ssl-cert-reqs 2

# Terminal 2: Edge Ingest (TLS-only, Port 8443)
python -m uvicorn src.hospital.ingest_app:app \
    --host 127.0.0.1 --port 8443 \
    --ssl-keyfile .tls/mtls/hospital.key \
    --ssl-certfile .tls/mtls/hospital.crt

```
Notes :
- `--ssl-cert-reqs 2` = `CERT_REQUIRED` (mutual TLS: server verifies client cert)
- Health check: `https://localhost:8000/`


### 4. Run a Client (separate terminal, same venv)
```bash
python -m src.doctor.main
# Press Enter for defaults (dr_smith / password123)
```
The CLI:
1. Presents its client certificate (mTLS handshake)
2. Verifies server CA + hostname
3. Logs in with username/password -> gets JWT
4. Fetches assigned patients + their measurements

> **Note:** The client certificate authenticates the *device*, not the *user*. JWT + RBAC still enforce identity and authorization.

### 5. Run Tests
```bash
# All tests (uses temp in-memory DB, real mTLS handshakes)
pytest tests/ -v

# Specific suites
pytest tests/hospital/security/test_audit.py -v
pytest tests/hospital/routes/test_auth.py -v
pytest tests/hospital/test_tls.py -v
```


---
# Design

## 1. mTLS Design
| Requirement | Channel | Mechanism |
|-------------|---------|-----------|
| **SR-A6** | Smartphone ↔ Server | TLS 1.3, **server-auth only**. Phone is patient-owned, untrusted — no client cert. |
| **SR-A7** | Doctor/Researcher Portal ↔ Server | **mTLS**. Both sides trusted internal components. |

### Certificate Flow
1. `generate_demo_certs.py` acts as internal CA
2. CA signs: server cert (`hospital.crt`/`key`) + client certs (`doctor.crt`/`key`, `researcher.crt`/`key`)
3. All certs valid **24 hours** (short-lived, per SR-A7)
4. Generator **refuses to overwrite** existing `.tls/mtls/` (key hygiene)


### pytest :
- `test_https_health_and_doctor_client`: Proves a trusted client can complete an mTLS handshake, reach the health endpoint, and run the full doctor CLI flow to fetch patient data over HTTPS (Validates SR-A7).
- `test_https_researcher_endpoint`: Proves the researcher client certificate establishes a valid channel and can access the anonymized dataset (Validates SR-A7).
- `test_mtls_authorized_read_is_logged`: Proves that a successful read over mTLS still produces a correct, hash-chained audit entry (Validates SR-D1).
- `test_doctor_rejects_untrusted_certificate`: Negative scenario; a client that does not trust the server's CA aborts the handshake with CERTIFICATE_VERIFY_FAILED (Validates SR-A7 / server authentication).
- `test_doctor_rejects_wrong_hostname`: Negative scenario; a trusted certificate presented for the wrong hostname is rejected (Validates SR-A7 / strict certificate validation).
- `test_hospital_rejects_invalid_client_certificate`: Negative scenario; the server refuses connections with a missing, untrusted, or role-mismatched (server-only) client certificate (Validates SR-A7 / CERT_REQUIRED).
- `test_client_certificate_does_not_replace_login`: Proves a valid client certificate does not bypass login or password verification (Validates SR-C1 / transport ≠ user identity).
- `test_mtls_preserves_roles`: Negative scenario; even with a valid client certificate, cross-role access (e.g., a researcher calling a doctor route) is still rejected with 403 (Validates SR-C3).
- `test_mtls_preserves_doctor_patient_permissions`: Negative scenario; object-level authorization still blocks a doctor from reading an unassigned patient's data over mTLS (Validates SR-C3).
- `test_demo_certificates_are_short_lived`: Asserts that generated server and client certificates expire within 24 hours (Validates SR-A7 / short-lived certificates).
- `test_certificate_generation_refuses_overwrite`: Asserts that the certificate generator will not overwrite an existing CA or key directory (Validates SR-A7 / key management hygiene).


### Out of Scope (PoC Limitations)
- CA management (renewal, revocation, OCSP/CRL)
- HSM/KMS key custody
- Certificate pinning (SR-A6 — smartphone branch)
- Network segmentation
- TLS version floor enforcement (uvicorn negotiates 1.2/1.3)

---



## 2. Authentification & Authorization
### Auth
- **Passwords**: bcrypt (salted, via `passlib`)
- **Tokens**: JWT HS256
  - Access: 15 min (`type: "access"`)
  - Refresh: 7 days (`type: "refresh"`)

Flow :
- `database.py` hashes and salts the passwords using `bcrypt`.
- `dependencies.py` creates the jwt tokens, and does the token validation (access and refresh).
- `auth.py` manages the user Session.


### Authorization :
| Level | Mechanism | Example |
|-------|-----------|---------|
| **RBAC** | `RoleChecker(["doctor"])` dependency | Patient → `/api/doctor/*` = 403 |
| **Object-level** | `DoctorPatientLink` table check | Dr. House → patient_jane = 403 |
| **Patient self-only** | Token `user_id` used directly | `/api/patient/me/measurements` ignores URL params |


### pytest :
- `test_login_success`: Valid username with correct password gets accepted (Validates SR-C1).
- `test_login_wrong_password`: Valid username with a wrong password gets rejected (Validates SR-C1).
- `test_refresh_token_flow`: A valid refresh token generates a new access token (Validates SR-C2).
- `test_cannot_use_access_token_as_refresh`: Prevents using short-lived access tokens to bypass expiration (Validates SR-C2).
- `test_access_token_flow`: Proves the issued token works on protected routes (Validates SR-C2).
- `test_tampered_access_token_rejected`: Modifying the JWT payload breaks the cryptographic signature, returning a 401 (Validates SR-C1 / Integrity).
- `test_missing_token_rejected`: Routes are deny-by-default; missing tokens return a 401 (Validates SR-C3).
```bash
pytest tests/hospital/routes/test_auth.py -v
```



---

## 3. Audit logging (Tamper-Evident Hash Chain)
Goal: Create a tamper-evident SHA-256 hash chain where every entry contains `H(prev_hash || entry_data)`. Verification detects changed entries and broken links; deleting the end of the chain needs an external checkpoint to detect.


- **Chain**: `entry_hash = SHA256(prev_hash || timestamp || actor || action || resource || result || details)`
- **Atomicity**: `log_action()` commits in same transaction as business logic
- **Denials**: `log_denial()` uses **separate session** → survives `HTTPException`
- **Verification**: `GET /api/dev/audit/verify` walks full chain
- **Concurrency-safe**: Global lock + SQLite serialization; tested with 6 parallel writers

> **Known gap (SR-D2)**: No external checkpoints/WORM storage. Truncation attacks possible. Production would sign chain head periodically to HSM-backed WORM log.


The system creates a log of every action taken by any actor, including its results, parameters, and the identity of the actor. 

In `src/hospital/audit.py`, we define reusable functions to write to the log table and verify the hash chain's integrity.


### Usage in other files
- For every action that needs to be logged, the pattern is to call `log_action(...)` inside the same `with Session(engine)` block as the database operation, then commit (ensuring atomicity).
- For denials, use `log_denial()` and then raise the HTTP exception.
- `log_action` also accepts anonymous actions such as failed logins. `log_denial` requires an authenticated `User` object and is used inside `RoleChecker` and object-level authorization checks.



Added a dev route to verify the log chain integrity in `/hospital/main.py`
```bash
# Consult to see logs IRT :
http://127.0.0.1:8000/api/dev/audit

# Run manual demo script
curl -X POST http://127.0.0.1:8000/api/dev/reset
python scripts/demo_audit.py
```

### pytest:
- `test_login_writes_audit_entry`: Successful logins are logged (Validates SR-D1).
- `test_failed_login_logged_with_username`: Failed logins are logged with the attempted username (Validates SR-D1).
- `test_doctor_read_logs_success`: Successful data reads by doctors are logged (Validates SR-D1).
- `test_doctor_denial_logged`: Access denied by object-level authorization (e.g., wrong patient) is logged (Validates SR-D1).
- `test_role_check_denial_is_logged`: Access denied by the RoleChecker (RBAC) is logged (Validates SR-D1).
- `test_researcher_denial_on_doctor_route_is_logged`: Cross-role access attempts are logged (Validates SR-D1).
- `test_chain_is_intact_after_activity`: Proves the chain remains verifiably intact after normal operations (Validates SR-D2).
- `test_chain_detects_tampering`: Proves that manually modifying a database record breaks the chain and is detected by the verification function (Validates SR-D2).
- `test_concurrent_audit_writes_keep_chain_valid`: Checks concurrent writes using separate connections to a temporary SQLite file.
- `test_bad_access_token_is_rejected_and_logged` in `routes/test_auth.py`: Checks 401 responses and audit entries for invalid, expired and wrong-type tokens.
- `test_mtls_authorized_read_is_logged` in `test_tls.py`: Checks that an authorized read over real mTLS creates the correct audit entry.


Run:
```bash
pytest tests/hospital/test_audit.py -v
# Run auditing, authentication, database and real mTLS tests together
pytest tests/hospital -q
```

Notes :
- The dev `/reset` endpoint wipes the audit log. That's intentional for development. In production, audit logs would live in a separate, write-once store.
- Log chain verification is done using the dev routes. In production, this endpoint would be restricted to administrators or an external monitoring service.
- Known Limitation (SR-D2): No periodic checkpoints/signing. In production, we would sign the chain head every N minutes with a key stored in an HSM and publish it to an external trust domain (WORM storage) to prevent truncation attacks.



## 4. Rate Limiting (Two-Layer Defense)
There are 2 types of attacks we need to manage ([Source - Login Rate Limiting and Brute-Force Protection in FastAPI](https://dhairyasenjaliya.com/blog/fastapi-login-rate-limiting-brute-force-protection)) : 
- **Brute force** : One IP, many passwords on one account. Solved by adding a per-account counter (e.g., 5 failures / 15 min)

- **Credential stuffing** : Many IPs, one password across many accounts	Solved by adding a per-IP counter (e.g., 10 attempts / min)


| Endpoint | IP Limit (SlowAPI) | Account Limit | Audit |
|----------|-------------------|---------------|-------|
| `POST /login` | 10/min | 5 failures / 15 min | ✅ both |
| `POST /refresh` | 10/min | — | ✅ |
| `GET /doctor/*` | 60/min | — | ✅ |
| `GET /researcher/*` | 30/min | — | ✅ |

- **Account throttle** reads from audit log (single source of truth)
- Logs `denied` (not `failure`) to avoid self-feeding lockout
- Custom 429 message prevents username enumeration
- Redis-backed in production (`REDIS_URL=redis://...`); `memory://` for dev/tests




### limits implemented
`/login`
- Attack vector 1 : 

`/refresh`
- Attack vector: An attacker with a stolen refresh token could hammer the endpoint to mint access tokens.
- Solution : Refresh tokens are long-lived (7 days). A legitimate user refreshes once every 15 minutes at most. There's no legitimate reason to call it more than ~4 times per hour. So 10/minute per IP is extremely generous and still blocks abuse.


`/ingest`
- AV1 : classic Rate limiting for DoS
- AV2 : compromised sensor
... ?


`/doctor` and `/researcher`
- AV1 :  A legitimate user (or someone who stole their token) scraping bulk patient data.

|Endpoint	|IP layer	|User layer|
|/doctor/patient/{id}/measurements	60/min (decorator, 1 line)	60/min (inline via audit log)
|/researcher/anonymized-data	30/min	30/min
|/doctor/patients (list)	60/min	— (list is cheap)
based on our own estimates, can be changed
- doctor traffic :  10-20 requests/min peak (patient chart, open patient info...)
- researcher only load all measurements once, less requests than doctor.


`/patient`
- IP-only is probably enough.
- A patient can only fetch their own data, so bulk scraping has limited value — they're already restricted by design. 
- The IP limit from the @limiter.limit("60/minute") decorator is enough.


### Dependencies & Implementation
add to `requirements.txt` :
```bash
slowapi[redis]
redis
```


### Usage in other files
- create base RL functions in (`rate_limit.py`).
```python
@router.post("/login")
@limiter.limit("5/minute")
def login(request: Request, body: LoginRequest):
    ...
```
- Apply Rate limiting as decorators to the function, 
- we also need to add a new argumen `LoginRequest`, so slowAPI can get the source IP (actor).
- Note: order of decorators is important, Python applies them from the bottom-up, so Rate-limiting is first, then route registering.





Notes :
- Redis will make our app scalable
- Must change the error message aswell, if not the attackers can enumerate valid usernames which is big leakage


Pytest:
- SR-C1 (rate limiting on login) — two-layer defense explicitly implemented
- SR-D1 (audit logging) — every blocked login is logged with result="denied"



## 5. Data Model (SQLModel)


```
User (Patient/Doctor/Researcher)
  │
  ├── Sensor (owned by Patient)
  │     └── Measurement (encrypted sensor data)
  │
  ├── DoctorPatientLink (many-to-many, enforces object-level auth)
  │
  └── AnonymMeasurement (researcher view: sensor_type + value + time, no IDs)
```

Defined using SQLModel in `src/hospital/models.py`.
Relational model: 
- Patients own Sensors. 
- Sensors generate Measurements. 
- DoctorPatientLink enforces object-level access control (SR-C3). 
- AnonymMeasurement enforces privacy for researchers (SR-C5).
- AuditLog stores actions and their hash chain.

On startup, `seed_db()` calls `SQLModel.metadata.create_all(engine)` before
checking for existing users. This adds the missing `audit_log` table without
dropping tables or changing existing rows. Existing users prevent demo seeding.
Use normal startup to add the table; do not use `/api/dev/reset` or `/delete`.
The committed `hospital.db` remains the main version. Tests check this startup
path using temporary data; they do not migrate the working database.




## 6. Dev routes (disabled in prod)
Manage the database using `/data/seed.json` (disabled in production via ENV) :
```bash
curl --cacert .tls/mtls/ca.crt --cert .tls/mtls/doctor.crt --key .tls/mtls/doctor.key -X POST https://localhost:8000/api/dev/seed
curl --cacert .tls/mtls/ca.crt --cert .tls/mtls/doctor.crt --key .tls/mtls/doctor.key -X DELETE https://localhost:8000/api/dev/delete
curl --cacert .tls/mtls/ca.crt --cert .tls/mtls/doctor.crt --key .tls/mtls/doctor.key -X POST https://localhost:8000/api/dev/reset

# Pytest uses only the separate test database
# Pytest - test those dev routes
pytest tests/hospital/test_database.py -v
```



---
## 7. Client API's
### ACL - Doctor API
Doctor can only access data for patients explicitly assigned to them in the database.

pytest:
- `test_doctor_sees_own_patients`: Verifies the API returns only the patients assigned to the logged-in doctor (Validates SR-C3).
- `test_doctor_access_authorized_patient`: Positive scenario; a doctor successfully fetches measurements for an assigned patient (Validates SR-C3).
- `test_doctor_blocked_from_unauthorized_patient`: Negative scenario; a doctor receives 403 Forbidden when trying to access a patient not in their assigned list (Validates SR-C3).
- `test_patient_cannot_access_doctor_routes`: Negative scenario; a user with a valid token but the wrong role (patient) is blocked from doctor-only routes (Validates SR-C3 / RBAC).

```bash
pytest tests/hospital/routes/test_doctor.py -v
```

### ACL - Researcher API
Researchers can access a separate dataset without direct patient or sensor IDs.
Individual values and timestamps remain visible; this does not establish
anonymity against re-identification using other information.

pytest:
- `test_researcher_accesses_anonymized_data`: Positive scenario; a researcher successfully retrieves the anonymized dataset (Validates SR-C5).
- `test_researcher_cannot_access_raw_patient_data`: Negative scenario; a researcher tries to access identifiable data via the doctor's routes and is blocked with a 403 Forbidden (Validates SR-C5 / RBAC).
- `test_doctor_cannot_access_anonymized_data`: Negative scenario; a doctor tries to access the research data and is blocked (Validates role separation).

```bash
pytest tests/hospital/routes/test_researcher.py -v
```

### ACL - Patient API
Patient API is minimal by design. It only allows patients to view their own medical measurements. 
-> aka smartphone can consult its own metrics.

pytest:
- `test_patient_sees_own_measurements`: Positive scenario; a patient successfully fetches their own data using the /me endpoint (Validates SR-C3).
- `test_patient_cannot_access_doctor_routes`: Negative scenario; a patient tries to hit the doctor's endpoint and is blocked with a 403 Forbidden (Validates SR-C3 / RBAC).
- `test_patient_route_ignores_manual_ids`: Proves the server ignores malicious URL parameters and strictly uses the identity from the verified token (Validates SR-C3).

```bash
pytest tests/hospital/routes/test_patient.py -v
```


## 8. Data Ingestion & Smartphone
To securely connect the untrusted smartphone to the hospital, we isolate the ingestion traffic from the internal portal traffic.


### Split API Architecture (mTLS vs. TLS)
We cannot reuse the mTLS connection used for `doctors/researchers`. The smartphone is patient-owned and untrusted; we cannot give it a private key that grants network-level access.
- Internal Portal (Port 8000): `src/hospital/main.py`. Strictly for hospital-issued devices.
- Edge Ingest (Port 8443): `src/hospital/ingest_app.py` runs standard TLS (server-auth only, no client certs). Exposed to the public internet for phones.
- This physically isolates ingestion from the doctors' portal. A DDoS or exploit on the ingestion endpoint will not take down the doctors' ability to access patient data. The hospital relies on the sensor's cryptographic signatures (not the network) to reject bad data.

### Cryptography & Replay Protection
Confidentiality & Integrity (SR-A1): The sensor encrypts the payload using AES-GCM. The phone only sees opaque ciphertext.
- Non-Repudiation (SR-A2): The sensor digitally signs the plaintext with Ed25519 before encrypting. The hospital verifies the signature using the sensor's public key. The phone cannot forge this.
- Replay Protection (SR-A2): An attacker could record yesterday's reading and replay it. We add a strictly increasing counter to the sensor and the database. Additionally, we reject messages with a timestamp older than 5 minutes, even if the counter is valid.

### Key Provisioning (SR-A3)
In production: The factory generating the sensor stores the private keys in the sensor's secure element (e.g., HSM) and uploads the public key to the hospital's device registry. When a patient receives a sensor, the doctor scans the sensor UUID to bind it to the patient.


In our PoC: We simulate this factory provisioning by hardcoding the pre-shared AES keys and Ed25519 public keys in data/seed.json and the sensor simulation script.


### File Architecture & Reuse
We reuse the existing database engine, audit logging, and models.
- New App Entry Point: `src/hospital/ingest_app.py`
- New Route: `src/hospital/routes/ingest.py`
- New Clients: `src/smartphone/main.py` and `src/sensor/simulate_ingest.py`



### The Flow

**1. Sensor (`src/sensor/simulate_ingest.py`)**
- Holds its pre-shared AES key and its Ed25519 private key (simulated in `data/sensors.json`).
- Generates a reading, increments a counter, and adds a timestamp.
- Signs the data using Ed25519.
- Encrypts the data + signature using AES-GCM.
- Sends the opaque payload to the smartphone endpoint (simulated BLE).

**2. Smartphone Relay (`src/smartphone/main.py`)**
- A small FastAPI server that listens on port 8001 (simulating the BLE connection).
- It blindly forwards the ciphertext to the Hospital's Edge API. It has no keys and cannot decrypt or forge the data.
- *Demo Feature:* Exposes a `GET /inspect` endpoint to visually prove to the audience that the phone only sees unreadable ciphertext.

**3. Hospital `/api/ingest` Endpoint (`src/hospital/routes/ingest.py`)**
1. Verify sensor exists and fetch its AES and Ed25519 public keys from the database. Rejects unknown sensors (403).
2. Per-sensor rate-limiting with SlowAPI IP limit (120/min) to prevent DDoS.
3. Decrypts using AES-GCM. If the tag fails (tampered), it logs an audit failure and returns 400. Verifies the Ed25519 signature. If invalid, it logs and returns 400.
4. Replay Protection (Counter + Timestamp) : Checks the strictly increasing counter against the DB. Checks the timestamp to ensure it is not older than 5 minutes.
5. Save measurement to database
6. Audit log whether sucessful or Decryption failed (tampered data) or JSON error



### Generate the sensors asymetric keys
```bash
# Generate the keys
python scripts/sensors-keys/generate_sensor_keypair.py 

# Verify all keypairs match within the /data folder
python scripts/sensors-keys/verify_sensors_keypair.py 
```
Then :
- Paste the Public key into `data/seed.json`.
- Paste the Private key into `data/sensors.json`.





### Pytest
File: `tests/hospital/security/test_ingest.py`

- `test_valid_ingest_success`: Proves a valid encrypted and signed payload is accepted, decrypted, and stored in the database (Validates SR-A1, SR-A2).
- `test_unknown_sensor_rejected`: Proves the server rejects data from a UUID not registered in the database (Validates SR-A3).
- `test_tampered_ciphertext_rejected`: Negative scenario; flips a byte in the ciphertext. The AES-GCM tag fails, and the server rejects the data with a 400 (Validates SR-A1 / Integrity).
- `test_invalid_signature_rejected`: Negative scenario; simulates an attacker who stole the AES key and encrypted fake data ("HR:40") but cannot forge the Ed25519 signature. The server rejects it (Validates SR-A2 / Origin Authentication).
- `test_replay_attack_rejected`: Negative scenario; sends the exact same valid payload twice. The second attempt fails the counter check and returns 409 Conflict (Validates SR-A2 / Replay Protection).
- `test_old_timestamp_rejected`: Negative scenario; generates a perfectly valid, signed payload but sets the timestamp to 10 minutes in the past. The server rejects it (Validates SR-A2 / Freshness).

```bash
pytest tests/hospital/security/test_ingest.py -v
```




Changelog :
- Database Models updated to include sensors public key and Measurement Counters.
- New route : `ingest.py`, uses TLS, separate from Doctor/researcher endpoints.






---
This section details the skeleton for the remaining PoC features.

The Data Flow :
1. Sensor generates raw medical data.
2. Sensor encrypts the data using AES-GCM (SR-A1). It uses a shared secret key provisioned during enrollment (SR-A3).
3. Sensor sends the ciphertext to the Smartphone (simulating BLE).
4. Smartphone acts as an untrusted relay. It cannot read the data. It forwards the ciphertext to the Hospital Server via HTTPS (SR-A6).
5. Hospital (/api/ingest) receives the data, decrypts it using the shared AES-GCM key, verifies the sensor ID, and stores it.


### Implementation Plan
- `src/smartphone/main.py`: A lightweight FastAPI server or Python script that listens for POST requests (BLE simulation) and immediately forwards the payload to https://localhost:8000/api/ingest.
- `src/sensor/simulate_ingest.py`: A script that generates fake heart rate data, encrypts it, and sends it to the smartphone.
- `src/hospital/routes/ingest.py`: The /api/ingest endpoint. It must implement rate limiting (e.g., 20/min per sensor) to prevent a compromised device from flooding the DB.

### Pytest: 
- `test_ingest.py` to verify that encrypted payloads are successfully decrypted and stored.

Pending Tasks (SR-A1, A2, A3, A6)
□ Implement AES-GCM encryption in simulate_ingest.py.
□ Build the /api/ingest route to handle decryption and database insertion.
□ Apply SlowAPI rate limiting to /api/ingest keyed by sensor_uuid.
□ Write tests to verify replay protection (using a strictly increasing counter).














---

## TODO (Remaining Work)
- SR-A1, A2, A3 : Sensor ingestion endpoint (`/ingest`) + AES-GCM decryption
- SR-A6 :
- 

| Priority | Feature | Spec Ref | Status |
|----------|---------|----------|--------|
| **P0** |  | SR-A1, A2, A3 | 🔄 Next |
| **P0** | Smartphone BLE relay simulation (untrusted transport) | | 📋 Planned |
| **P1** | External audit checkpoints (sign chain head → WORM) | SR-D2 | 📋 Planned |
| **P1** | Distributed rate limiting (Redis sliding window) | SR-E1 | 📋 Planned |
| **P2** | Attacker demo scripts (`/attacker/main.py`) | — | 📋 Planned |
| **P2** | Doctor/Researcher/Patient demo UIs | — | 📋 Planned |
| **P2** | Dockerfile + docker-compose.yml | — | 📋 Planned |
| **P3** | FIDO2/WebAuthn MFA | SR-C1 | ⏸️ Out of scope |
| **P3** | HSM/KMS key storage | SR-B1 | ⏸️ Out of scope |

---



The smartphone relays opaque ciphertext. The hospital decrypts it using a shared AES-GCM key (SR-A1, SR-A2, SR-A3).

Run the simulation (sends data to the running server):


TODO :
- External audit checkpoints and write-once storage (SR-D2)
- Rate limiting across multiple server processes (SR-E1)
- Data Ingestion Endpoint (SR-A1, SR-A2, SR-A3)
- Smartphone transport (SR-A6): separate smartphone branch

- Broader account and network rate limiting (SR-E1); the relay already has body,
  response, deadline and concurrency limits.
- Database rollback/deletion and user/assignment-table integrity.



---
---

## TODO (Remaining)
Requirements :
- Audit Logging (SR-D2): External checkpoints and write-once storage.
- Rate Limiting (SR-E1): Coordinate account limits across multiple server processes.
- Secure Transport (SR-A6): HTTPS / TLS configuration.
- Attacker Scripts: Write /attacker/main.py to demo negative scenarios live.

Presentation :
- use /doctor, /researcher... to add a small script/UI to show the flow of each user for the presentation
- use /attacker to add small scripts that try to break (reuse pytests but add visual).



Dockerization: 
- Create Dockerfile and docker-compose.yml.










---
---

## Report Summary

### Unreasonable requirements :
- `HSM / KMS (SR-B1)`: In a production system, encryption keys would be stored in an HSM. In our PoC, they are securely loaded via environment variables.
- `FIDO2/MFA (SR-C1)`: Our PoC uses passwords. In production, this would be extended with WebAuthn.
- `WORM Storage (SR-D2)`: The SQLite hash chain is implemented. A trusted external checkpoint and write-once storage remain future work.


### Preventing Privilege Escalation (SR-C3, SR-C4)
1. Cryptographic Integrity: If a user tries to modify the token to change their role, the cryptographic signature breaks. The server returns 401 Unauthorized before the request even reaches the route.

2. RoleChecker Class: For routes requiring specific privileges (e.g., /api/doctor/patients), the RoleChecker dependency intercepts the request. It loads the authenticated user from the database and checks the role stored there. If a patient sends their own valid JWT to a doctor's route, the RoleChecker sees "role": "patient", blocks the execution, and returns 403 Forbidden.

1. **Token integrity**: Modified JWT → signature breaks → 401 before route logic
2. **RoleChecker**: Intercepts request, loads user from DB, checks `role` column → 403 if mismatch
3. **Object-level**: `DoctorPatientLink` verified per request → 403 if no assignment

### Secure Development (SR-F3)
All secrets, keys, thresholds externalized in `src/hospital/config.py` (12-factor).



### Other
- SR-F3 (Secure server development), all secrets, cryptographic keys, and rate-limiting thresholds are externalized into `src/config.py`








---
### Dev changelog


- V1.2 - Added Data Ingestion Endpoint (AES-GCM decryption) and Sensor simulation script. Added interactive Doctor CLI for presentation.
- V1.1 - Added Researcher and Patient routes, including strict object-level access control and role isolation. Restructured test directories to mirror /src. Added conftest.py for shared test fixtures.
- V1.0 - Core Hospital Backend complete. Implemented modular routing (/auth, /doctor), JWT access/refresh tokens, bcrypt password hashing, and Doctor RBAC with object-level authorization. Added dedicated Pytest suites for DB, Auth, and Doctor routes.

.

- V0.6 - Authentication and Role-Based Access Control (RBAC). Refactored API into `/routes` folder. Added `dependencies.py` for token validation and role checks.
- V0.5 - Added dev endpoints (`/api/dev/seed`, `/delete`, `/reset`) for quick DB management. Protected them using environment variables (`ENV=production`).
- V0.4 - Replaced raw SQL with SQLModel (ORM) for a Prisma-like schema. Added models.py and data/seed.json for easy database seeding.
- V0.3 - Hospital FastAPI server running on port 8000. SQLite database initializes automatically on startup. Basic health-check endpoint (/) returns 200 OK.
- v0.2 - architecture: Every component acts as a microservice/Web Server. BLE simulated via HTTP.
- V0.1 - Initial file structure created, empty folders for all actors.
- v0.0 - Initial commit, README created.









---
## Project Guidelines : 
- Teams: max 4 students 
- Weight: group project = 4/20 points 
- Final mark: written exam + group project 
- Component mark: 5/7/9 rule applies 
- Deadline: 30/11/2026 – 23:59 CET 
- Main focus: security, not full product functionality 


Presentation 
- 30 minutes including Q&A 
- Focus on security requirements, design, and implementation 
- Every group member must be able to answer every question 


Grading Criteria 
- Explanation for security decisions and assumptions 
- Security of the design 
- Quality of the security implementation 
- Presentation + Q&A 

---
## License
MIT License — see [LICENSE](LICENSE).  
*Academic Proof of Concept — not for production medical use.*