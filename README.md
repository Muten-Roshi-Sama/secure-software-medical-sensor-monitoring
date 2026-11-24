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
├── hospital.db              # SQLite database (auto-created, gitignored)
└── seed.json                # Initial users, sensors, and assignments

/scripts
└── demo_audit.py            # Manual demo: exercises every audit path live

/src
└── /hospital
    ├── config.py            # Centralized config (env-var driven, 12-factor)
    ├── main.py              # FastAPI entry point & Lifespan
    │
    ├── /database            # Persistence layer
    │   ├── database.py      # Engine, seed_db, drop_db, init
    │   └── models.py        # SQLModel tables (User, Sensor, Measurement, AuditLog…)
    │
    ├── /security            # Security-critical code (isolated for auditability)
    │   ├── dependencies.py  # JWT validation & RoleChecker
    │   ├── audit.py         # Hash-chain logging + verification
    │   └── rate_limit.py    # SlowAPI limiter + 429 audit handler
    │
    └── /routes              # HTTP surface (thin controllers)
        ├── auth.py          # Login & Refresh (rate limited, account throttle)
        ├── doctor.py        # Doctor endpoints (RBAC + object-level auth)
        ├── patient.py       # Patient endpoints (/me)
        └── researcher.py    # Researcher endpoints (anonymized data)

/tests
└── /hospital
    ├── conftest.py          # Pytest fixtures (DB setup, client, auth headers)
    ├── test_database.py
    ├── test_tls.py          # Real mTLS handshake tests
    └── /routes
        └── ...

/src
├── /attacker                # Scripts to demo negative security scenarios
├── /doctor                  # CLI Client: mTLS + login + fetch patient data
├── /researcher              # CLI Client (empty; route covered by tests)
├── /sensor
│   └── simulate_ingest.py   # Simulates the sensor encrypting and sending data
├── /smartphone              # TODO: Emulates untrusted relay
└── /hospital
    ├── main.py              # FastAPI entry point & Lifespan
    ├── generate_demo_certs.py  # Creates local demo CA + server/client certs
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

### Architectural layers
The hospital server is split into three layers, which keeps security-critical code in one auditable place:
- **`database/`** — persistence only. No auth, no HTTP logic.
- **`security/`** — every enforcement point (JWT, RBAC, audit, rate limit) lives here.
- **`routes/`** — HTTP surface. Thin controllers that call into the two layers above.



### Setup venv
```bash
python3 --version
python3 -m venv venv
source venv/bin/activate
# (on Windows, use: .\venv\Scripts\activate)
pip install --upgrade pip
pip install -r requirements.txt
```




## Start the Server (with mTLS)

Both the server and clients are authenticated with certificates. Login and
role checks still apply on top.

**Step 1 — generate certificates.** Creates a local demo CA (7 days), a
`localhost` server certificate, and doctor/researcher client certificates
(24 hours each) in `.tls/mtls/`. It refuses an existing output directory and
never overwrites keys. To renew, pass a new directory (e.g. `.tls/mtls-next`)
and update the server paths plus the client's `HOSPITAL_TLS_DIR`.

```bash
python -m src.hospital.security.generate_demo_certs
```

**Step 2 — start uvicorn with client-cert verification.**

```bash
python -m uvicorn src.hospital.main:app \
    --host 127.0.0.1 --port 8000 \
    --ssl-keyfile .tls/mtls/hospital.key \
    --ssl-certfile .tls/mtls/hospital.crt \
    --ssl-ca-certs .tls/mtls/ca.crt \
    --ssl-cert-reqs 2
```

The API is at `https://localhost:8000`.


Run all tests :
```bash
pytest /tests v
```



**Step 3 — run a client** (second terminal, venv activated):

```bash
python -m src.doctor.main
```

The doctor client presents its client certificate, verifies the server's CA
and hostname, then logs in with username/password. The JWT and existing
role/patient assignments still govern access — a client certificate grants no
user role by itself.


### TLS Design
Normal TLS authenticates only the server. We use **mTLS**: both the server and
the client present certificates. Uvicorn serves HTTPS by terminating TLS. Both the server and the clients present certificates signed by a local demo CA, enforcing mutual TLS (mTLS).


Flow :
- `generate_demo_certs.py` creates the local CA, a server certificate for localhost, and client certificates for the doctor and researcher.
- Uvicorn is started with --ssl-cert-reqs 2 (CERT_REQUIRED), rejecting connections that lack a valid client certificate.
- Clients (the doctor CLI and the test session) verify the server's CA and hostname, and present their own client certificate.
- The TLS layer authenticates the device. It does not replace the JWT login; role checks and object-level authorizations remain enforced after the handshake.

| Requirement | Channel | Mechanism |
| --- | --- | --- |
| SR-A6 | Phone ↔ server | TLS 1.3, server authenticated. No client cert — the phone is patient-owned and untrusted. |
| SR-A7 | Portals ↔ server | mTLS. Both sides are trusted internal components. |

The distinction matters: a doctor's laptop is trusted enough to hold a client
certificate; a smartphone is not.


- `generate_demo_certs.py` acts as our own internal CA,
- the CA certificate is used to sign the Server certificate (`hospital.crt` and `hospital.key`) and the client certificates (`doctor.crt` and `researcher.crt`). Both are valid for only 24h.

**Out of scope :**
- CA management (automated renewal, revocation, OCSP/CRL)
- Key custody in an HSM / KMS
- Certificate pinning (SR-A6 requirement, smartphone branch)
- Network segmentation
- TLS version floor enforcement (uvicorn negotiates 1.2/1.3)


pytest :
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

The system creates a log of every action taken by any actor, including its results, parameters, and the identity of the actor. 

In `src/hospital/audit.py`, we define reusable functions to write to the log table and verify the hash chain's integrity.



#### Usage in other files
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
- Known Limitation (SR-D2): No periodic checkpoints/signing. In production, we would sign the chain head every N minutes with a key stored in an HSM and publish it to an external trust domain (WORM storage) to prevent truncation attacks.







### Rate Limiting
There are 2 types of attacks we need to manage ([Source - Login Rate Limiting and Brute-Force Protection in FastAPI](https://dhairyasenjaliya.com/blog/fastapi-login-rate-limiting-brute-force-protection)) : 
- **Brute force** : One IP, many passwords on one account. Solved by adding a per-account counter (e.g., 5 failures / 15 min)

- **Credential stuffing** : Many IPs, one password across many accounts	Solved by adding a per-IP counter (e.g., 10 attempts / min)


#### limits implemented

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



#### Dependencies & Implementation
add to `requirements.txt` :
```bash
slowapi[redis]
redis
```


#### Usage in other files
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



---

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


### 5. TODO: Data Ingestion (Sensor Simulation)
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
- Secure Transport (SR-A6): HTTPS / TLS configuration.
- Attacker Scripts: Write /attacker/main.py to demo negative scenarios live.

Presentation :
- use /doctor, /researcher... to add a small script/UI to show the flow of each user for the presentation
- use /attacker to add small scripts that try to break (reuse pytests but add visual).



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
