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
/data
└── seed.json                # Initial users, sensors, and assignments

/tests
└── /hospital
    ├── conftest.py          # Pytest fixtures (DB setup, client, auth headers)
    ├── test_database.py
    └── /routes
        └── ...

/src
├── /attacker                # Scripts to demo negative security scenarios
├── /doctor                  # CLI Client: Logs in and fetches patient data
├── /researcher              # CLI Client.
├── /sensor
│   └── main.py              # Encrypts and sends one simulated measurement
├── /smartphone              # Forwards ciphertext to hospital over mTLS
└── /hospital
    ├── main.py              # FastAPI entry point & Lifespan
    ├── database.py          # SQLite engine & seeding logic
    ├── models.py            # SQLModel tables
    ├── dependencies.py      # JWT validation & RoleChecker
    └── /routes
        ├── auth.py          # Login & Refresh tokens
        ├── doctor.py        # Doctor endpoints (RBAC)
        ├── patient.py       # Patient endpoints (/me)
        ├── researcher.py    # Researcher endpoints (Anonymized data)
        └── ingest.py        # Receives and decrypts sensor data

pytest.ini                   # Fixes module import paths
requirements.txt
README.md
```



### Setup venv
```bash
python3 --version
python3 -m venv venv
source venv/bin/activate
# (on Windows, use: .\venv\Scripts\activate)
pip install --upgrade pip
pip install -r requirements.txt
```


### Start the Project
Hospital and clients use mutual TLS (mTLS). Both sides verify certificates.
Login and role checks remain required. A small Python script generates local
demo certificates. Private keys are excluded from Git.

From the repository root, with the virtualenv activated (Windows, macOS or Linux):
```bash
python -m src.hospital.generate_demo_certs
```
This creates an internal demo CA (7 days), a server certificate for `localhost`,
and doctor/researcher client certificates (24 hours each) in `.tls/mtls/`.
It refuses an existing output directory and never overwrites keys. To renew,
pass a new directory, e.g. `.tls/mtls-next`, and adjust the server paths and the
doctor client's `HOSPITAL_TLS_DIR` environment variable to match.
The `.tls/` directory and private-key file types are ignored by Git. Give each
client only its own certificate/key and `ca.crt`; keep `ca.key` with the issuer.

```bash
# Start the existing app with mandatory client certificate verification
python -m uvicorn src.hospital.main:app --host 127.0.0.1 --port 8000 --ssl-keyfile .tls/mtls/hospital.key --ssl-certfile .tls/mtls/hospital.crt --ssl-ca-certs .tls/mtls/ca.crt --ssl-cert-reqs 2
```
Here `2` means `ssl.CERT_REQUIRED`: Uvicorn rejects connections without a valid
client certificate from this CA. Use this complete start command; omitting its
TLS options does not enable mTLS. The API is at `https://localhost:8000`.
In a second terminal, with the virtualenv activated:

```bash
python -m src.doctor.main
```

The doctor client presents its client certificate and verifies the server's CA
and hostname. It still logs in with username/password; the JWT and existing
roles/patient assignments control access. A client certificate grants no user role.
`src/researcher/main.py` is empty; tests use an HTTPS client for its existing route.
SQLite remains local and needs no TLS.

This covers local mTLS checks for the portal/client transport part of SR-A7,
not full SR-A7 compliance or network segmentation. Production CA management,
automated renewal/revocation and deployment verification are not implemented.
The local sensor/relay flow is described in section 5 below.

### Pytest
```bash
# Run all tests
pytest tests/ -v
```
The existing file `tests/hospital/test_tls.py` uses real TLS connections.
The tests verify trusted connections, rejection of missing or untrusted client
certificates, rejection of untrusted servers and incorrect hostnames, and
existing access permissions. Tests use a temporary database.
The existing `hospital.db` is not changed.




.

## Hospital Server :

### Database Model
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

### Dev routes 
Manage the database using `/data/seed.json` (disabled in production via ENV) :
```bash
curl --cacert .tls/mtls/ca.crt --cert .tls/mtls/doctor.crt --key .tls/mtls/doctor.key -X POST https://localhost:8000/api/dev/seed
curl --cacert .tls/mtls/ca.crt --cert .tls/mtls/doctor.crt --key .tls/mtls/doctor.key -X DELETE https://localhost:8000/api/dev/delete
curl --cacert .tls/mtls/ca.crt --cert .tls/mtls/doctor.crt --key .tls/mtls/doctor.key -X POST https://localhost:8000/api/dev/reset

# Pytest uses only the separate test database
# Pytest - test those dev routes
pytest tests/hospital/test_database.py -v
```



### 1. Authentification
Use `bcrypt` for password hashing/salting and `pyjwt` for JWTs. 

Flow :
- `database.py` hashes and salts the passwords using `bcrypt`.
- `dependencies.py` creates the jwt tokens, and does the token validation (access and refresh).
- `auth.py` manages the user Session.

pytest :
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

### Audit logging
Goal: Create a tamper-evident SHA-256 hash chain where every entry contains `H(prev_hash || entry_data)`. Verification detects changed entries and broken links; deleting the end of the chain needs an external checkpoint to detect.

The routes log successful and failed logins, successful token refreshes, invalid access tokens, data reads and role/patient access denials. Entries record the actor, action and result without storing passwords or tokens. In `src/hospital/audit.py`, reusable functions write entries and verify the chain. TLS handshake failures happen before the API and are not recorded here.



#### Usage in other files
- Call `log_action(...)` inside the same `with Session(engine)` block after the database operation. It commits the audit entry and any pending changes together; do not commit separately.
- One process-wide lock protects reading the previous hash, adding the entry and committing. Run one server process, as in the start command above. Multiple workers or other database writers need database-level coordination before this guarantee can be extended to them.
- For denials, use `log_denial()` and then raise the HTTP exception.
- `log_action` also accepts anonymous actions such as failed logins. `log_denial` requires an authenticated `User` object and is used inside `RoleChecker` and object-level authorization checks.



`GET /api/dev/audit/verify` checks the chain. Like the other dev routes, it is disabled when `ENV=production`.

Pytest:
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
- Known Limitation (SR-D2): No periodic checkpoints/signing. In production, you would sign the chain head every N minutes with a key stored in an HSM and publish it to an external trust domain (WORM storage) to prevent truncation attacks.



### Rate limiting
This integration reuses Vass's SlowAPI limits and account throttle. It keeps
main's directory layout, database path and clients, plus the earlier mTLS and
audit transaction fixes. There is one IP limiter, with these default budgets:

| Endpoint | Requests per IP per minute |
| --- | --- |
| `POST /api/auth/login` | 10 |
| `POST /api/auth/refresh` | 10 |
| `GET /api/doctor/patients` | 60 |
| `GET /api/doctor/patient/{patient_id}/measurements` | 60 |
| `GET /api/researcher/anonymized-data` | 30 |
| `POST /ingest` | 60 |

Each endpoint has its own fixed window. Changing a patient ID does not create
a new budget. Different IPs have separate budgets; users sharing an IP share
its endpoint budget. Login, roles and patient permissions remain required.

Login also blocks a username after five failed attempts within 15 minutes,
even when the attempts come from different IPs. It reads the existing audit
log instead of keeping a second account counter. A login lock protects the
check through the committed result. Denials do not extend the waiting time.
Both limit types return 429 with `Retry-After` in seconds and log the denial.

Thresholds are configured in `src/hospital/config.py` using the existing
`RATE_LIMIT_*`, `LOGIN_FAILURE_THRESHOLD` and `LOGIN_FAILURE_WINDOW_MINUTES`
environment variables. `REDIS_URL` defaults to `memory://`, so the demo needs
no Redis server. Run one server process: the IP counters, login lock and audit
lock are local to that process. Redis can share IP counters, but does not make
the account check or audit transaction safe across multiple processes.

The tests force in-memory IP counters and use temporary databases. Run
`pytest tests/ -q` for the combined suite. The rate-limit tests check real
expiry using a controlled clock, concurrent requests, separate client budgets
and audit entries; they do not wait for real 15-minute windows.

### 2. Doctor API
Doctor can only access data for patients explicitly assigned to them in the database.

pytest:
- `test_doctor_sees_own_patients`: Verifies the API returns only the patients assigned to the logged-in doctor (Validates SR-C3).
- `test_doctor_access_authorized_patient`: Positive scenario; a doctor successfully fetches measurements for an assigned patient (Validates SR-C3).
- `test_doctor_blocked_from_unauthorized_patient`: Negative scenario; a doctor receives 403 Forbidden when trying to access a patient not in their assigned list (Validates SR-C3).
- `test_patient_cannot_access_doctor_routes`: Negative scenario; a user with a valid token but the wrong role (patient) is blocked from doctor-only routes (Validates SR-C3 / RBAC).

```bash
pytest tests/hospital/routes/test_doctor.py -v
```

### 3. Researcher API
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

### 4. Patient API
Patient API is minimal by design. It only allows patients to view their own medical measurements. 
-> aka smartphone can consult its own metrics.

pytest:
- `test_patient_sees_own_measurements`: Positive scenario; a patient successfully fetches their own data using the /me endpoint (Validates SR-C3).
- `test_patient_cannot_access_doctor_routes`: Negative scenario; a patient tries to hit the doctor's endpoint and is blocked with a 403 Forbidden (Validates SR-C3 / RBAC).
- `test_patient_route_ignores_manual_ids`: Proves the server ignores malicious URL parameters and strictly uses the identity from the verified token (Validates SR-C3).

```bash
pytest tests/hospital/routes/test_patient.py -v
```


### 5. Sensor ingestion through the smartphone

This selectively reuses the protocol, sensor and relay from `victor/smartphone-ble`.
The sensor encrypts `sensor_type`, `value` and Unix `measured_at` with AES-256-GCM
and a separate key per sensor. It sends `sensor_id`, `counter`, `nonce` and
`ciphertext` to the phone. Sensor ID and counter are authenticated too.
The sensor saves each counter before encryption, even if delivery later fails.
Never restore an old counter with the same key.

Sensor to smartphone is **local HTTP simulating BLE**, not real Bluetooth.
The smartphone forwards the ciphertext over mTLS with its own client certificate;
it has no sensor key. Hospital checks authentication, registered sensor type,
timestamp and the persisted replay counter. It derives patient ownership from
the registered sensor. No patient ID is accepted from the message.

Hospital takes the shared audit lock before its SQLite write transaction.
`log_action()` makes the only commit: measurement, research row, replay counter
and audit entry commit or roll back together. Only after commit does hospital
return a receipt whose MAC the sensor verifies. Replays return 409; changed
messages return 401. The existing limiter allows 60 ingest requests per IP per
minute, shared by sensors behind that relay. A 429 and its `Retry-After` pass
through the phone. Run **one hospital process** for audit-chain coordination.

**Storage encryption is not implemented in this integration.** Hospital stores
verified values in main's existing plaintext format; the current doctor client
reads them through the unchanged login and patient permissions.

PowerShell, from the repository root with the existing virtualenv active:

```powershell
# Terminal 1: create fresh temporary data, keys and certificates.
$demo = Join-Path $env:TEMP ("hospital-relay-" + [guid]::NewGuid().ToString("N"))
python -m src.hospital.sensor_keys $demo
python -m src.hospital.generate_demo_certs "$demo/tls"
$demo  # Copy this path to the other terminals.
$env:HOSPITAL_DB_PATH = "$demo/hospital.db"
$env:HOSPITAL_SENSOR_KEYS = "$demo/sensor-keys.json"
$env:ENV = "production"
python -m uvicorn src.hospital.main:app --host 127.0.0.1 --port 8000 --ssl-keyfile "$demo/tls/hospital.key" --ssl-certfile "$demo/tls/hospital.crt" --ssl-ca-certs "$demo/tls/ca.crt" --ssl-cert-reqs 2
```

Provisioning refuses an existing directory and creates no measurements. It uses
the existing seed accounts and assignments in a new database. Keep the hospital
key file on hospital and give each sensor only its own state file. Demo files
share your local OS account; this is not deployment isolation.

```powershell
# Terminal 2: forward encrypted messages; use the path printed above.
$demo = '<path from terminal 1>'
$env:HOSPITAL_TLS_DIR = "$demo/tls"
$env:HOSPITAL_URL = "https://localhost:8000/ingest"
python -m uvicorn src.smartphone.main:app --host 127.0.0.1 --port 8001
```

```powershell
# Terminal 3: send once, then read through the existing doctor client.
$demo = '<path from terminal 1>'
python -m src.sensor.main --state "$demo/sensor/sensor-abc-123.sqlite3"
$env:HOSPITAL_TLS_DIR = "$demo/tls"
python -m src.doctor.main
```

The sensor prints `Hospital receipt verified` and `status=stored`. In the doctor
client, press Enter twice for the seed account `dr_smith`; the new numeric
measurement appears under `patient_john`. Each sensor command sends one new
measurement. Stop each server with Ctrl+C. To repeat with the same data, retain
both the database and sensor state; certificate renewal uses a new directory.

```powershell
python -m pytest tests/ -q
```

Tests use temporary databases, keys and certificates. They cover the existing
hospital behavior, persistent sensor counters, modified messages, concurrent
replays, atomic rollback, and the real mTLS sensor/relay/doctor flow.

Remaining work:
- External audit checkpoints and write-once storage (SR-D2)
- Rate limiting across multiple server processes (SR-E1)
- Encryption of stored measurement values
- Real BLE transport
- Database rollback/deletion and user/assignment-table integrity.
### x. Doctor CLI (For Presentation)
To demonstrate the live flow, you can run the interactive Doctor CLI:

```bash
python src/doctor/main.py
```
(Press Enter to use the default dr_smith credentials).



---
---

## TODO (Remaining)
Requirements :
- Audit Logging (SR-D2): External checkpoints and write-once storage.
- Rate Limiting (SR-E1): Coordinate account limits across multiple server processes.
- Secure Transport (SR-A6): deployment certificate management and real BLE.
- Attacker Scripts: Write /attacker/main.py to demo negative scenarios live.

Presentation :
- use /doctor, /researcher... to add a small script/UI to show the flow of each user for the presentation
- use /attacker to add small scripts that try to break (can basically reuse pytests).



Dockerization: 
- Create Dockerfile and docker-compose.yml.










---
---

## Report

### Unreasonable requirements :
- `HSM / KMS (SR-B1)`: In a production system, encryption keys would be stored in an HSM. In our PoC, they are securely loaded via environment variables.
- `FIDO2/MFA (SR-C1)`: Our PoC uses passwords. In production, this would be extended with WebAuthn.
- `WORM Storage (SR-D2)`: The SQLite hash chain is implemented. A trusted external checkpoint and write-once storage remain future work.


### Preventing Privilege Escalation (SR-C3, SR-C4)
1. Cryptographic Integrity: If a user tries to modify the token to change their role, the cryptographic signature breaks. The server returns 401 Unauthorized before the request even reaches the route.

2. RoleChecker Class: For routes requiring specific privileges (e.g., /api/doctor/patients), the RoleChecker dependency intercepts the request. It loads the authenticated user from the database and checks the role stored there. If a patient sends their own valid JWT to a doctor's route, the RoleChecker sees "role": "patient", blocks the execution, and returns 403 Forbidden.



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





### Original implementation plan (historical; use the quickstart above)

1. Hospital Server
- Set up FastAPI in src/hospital/main.py
- Create a basic GET / endpoint just to see it run.

- Set up Database (src/hospital/database.py) Use SQLite. 
- Create tables for: Users (id, role, password_hash), Patients, Measurements (encrypted_blob), Logs (hash_chain).

- Add basic Auth (Mock login)
- Create a POST /login endpoint. Return a mock token based on the role (Doctor/Patient/Researcher).

2. BLE - smartphone
- Smartphone Relay (src/smartphone/main.py)
- Run a FastAPI server on port 8001.

- Create an endpoint POST /receive_ble_data. It just forwards the payload to the Hospital (http://localhost:8000/ingest).

- Sensor (src/sensor/sensor.py)
- Write a script that generates fake medical data.
- Encrypt it using AES-GCM with a separately provisioned random key per sensor.
- Send it via HTTP POST to the Smartphone (simulating BLE).

3. Hospital Ingestion (src/hospital/main.py)
- Create POST /ingest. Decrypt the data, check the counter (replay protection), and save it to the SQLite DB.
- Implement the basic Hash-Chain logger here.

4. Users & Access Control (RBAC)
- Simulate Users (src/doctor/main.py & src/patient/main.py)
Create simple Python CLI scripts that log in and request data.
- GET /api/patient/{id} in the hospital server.
- Security check: If a Doctor requests a patient they don't own, return 403 Forbidden. If a Researcher requests it, return only anonymized data.

5. The Attacker (src/attacker/exploit.py)
- Write a script that tries to replay an old sensor message.
- Write a script that tries to access a doctor's data without a token.
- Write a script that tampers with the database log directly.

6. Upgrades & Docker
- Hospital portal/client mTLS (SR-A7): see the local setup above.
- Smartphone transport (SR-A6): local mTLS relay; BLE is simulated.
- Dockerize : Create a Dockerfile for the Hospital, Phone, and Sensor.
-Create docker-compose.yml so you can run docker-compose up and everything spins up on one network.





---
### Project Guidelines : 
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
.



--- end
This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
*(Note: This is an academic Proof of Concept and not intended for production medical use).*
