# Secure Software Project : Remote Patient Monitoring System.

Current group review: [project status, 5 November 2026](docs/PROJECT-STATUS.md).
The complete suite passed again (165 tests), and the disposable security demo
passed all 27 live checks. The status report distinguishes tested functionality
from the audit, database-integrity, key-management and deployment work still open.

## Smartphone / BLE integration — 1 November 2026

The sensor, untrusted phone relay and hospital `/ingest` are now connected.
Use [the Windows quickstart](docs/VICTOR-START-NL.md) for the tested commands,
[the protocol and security boundary](docs/SMARTPHONE-BLE.md) for the design,
and [verification](docs/VERIFICATION.md) for the observed results.

Quick verification from the repository root (PowerShell):

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m scripts.demo_security
```

The last command creates a disposable local demo and starts/stops both services.
It does not use your working hospital database. For persistent manual use,
run `python -m scripts.setup_demo` once, then `python -m scripts.run hospital`
and `python -m scripts.run smartphone` in separate terminals.
Sensor command: `python -m src.sensor.main --sensor-id sensor-abc-123`.

Setup creates private keys, random demo account passwords and a separate database
under `~/.secsoft/team9/`, outside Git. The old tracked `src/hospital/hospital.db`
is not opened by this configuration. Never reset/restore a sensor counter while
retaining its old key. BLE remains simulated HTTP on loopback; the phone-to-hospital
connection uses verified TLS 1.3. The integration preserves the existing API shapes.

Remaining **team** work includes the audit-log design, full database rollback and
authorization-table integrity, deployment isolation and broader account/DoS
hardening. Removing direct IDs from research records is not proof of anonymity.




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
        ├── test_auth.py
        ├── test_doctor.py
        ├── test_patient.py
        └── test_researcher.py

/src
├── /attacker                # Scripts to demo negative security scenarios
├── /doctor
│   └── main.py              # CLI Client: Logs in and fetches patient data
├── /researcher              # CLI Client: Fetches anonymized data
├── /sensor
│   └── simulate_ingest.py   # Simulates the sensor encrypting and sending data
├── /smartphone              # (For teammate: Emulates untrusted relay)
└── /hospital
    ├── main.py              # FastAPI entry point & Lifespan
    ├── database.py          # SQLite engine & seeding logic
    ├── models.py            # SQLModel tables (Users, Sensors, Measurements...)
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
```bash
# First time only: provision new private state outside Git
python -m scripts.setup_demo
# Start the hospital with its generated certificate and TLS 1.3
python -m scripts.run hospital
```
The hospital is at `https://127.0.0.1:8000`; clients must trust the generated public
CA at `~/.secsoft/team9/public/ca.crt`. Do not disable certificate verification.
The phone's local test page is at `http://127.0.0.1:8001/docs` after starting it.


### Pytest
```bash
# Run all tests
pytest tests/ -v
```


---


## Hospital Server :

### Datbase Model
Defined using SQLModel in `src/hospital/models.py`.
TODO : explain and justify choices.

### Dev routes 
Manage the database using /data/seed.json:
```bash
curl -X POST http://127.0.0.1:8000/api/dev/seed
curl -X POST http://127.0.0.1:8000/api/dev/delete
curl -X POST http://127.0.0.1:8000/api/dev/reset

# Pytest uses its own temporary database, never the working demo database.
pytest tests/hospital/test_database.py -v
```
Dev routes are disabled by default. Explicit trusted development requires
`ENABLE_DEV_ENDPOINTS=1` and an `ENV` other than `production`. The provided runners
always disable them. `/api/dev/delete` uses DELETE, not POST.



### Authentification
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

### Doctor API
Doctor can only access data for patients explicitly assigned to them in the database.

pytest:
- `test_doctor_sees_own_patients`: Verifies the API returns only the patients assigned to the logged-in doctor (Validates SR-C3).
- `test_doctor_access_authorized_patient`: Positive scenario; a doctor successfully fetches measurements for an assigned patient (Validates SR-C3).
- `test_doctor_blocked_from_unauthorized_patient`: Negative scenario; a doctor receives 403 Forbidden when trying to access a patient not in their assigned list (Validates SR-C3).
- `test_patient_cannot_access_doctor_routes`: Negative scenario; a user with a valid token but the wrong role (patient) is blocked from doctor-only routes (Validates SR-C3 / RBAC).

```bash
pytest tests/hospital/routes/test_doctor.py -v
```

### Researcher API
Researchers can access a separate dataset without direct patient or sensor IDs.
Timestamps are rounded to UTC days, but individual values remain visible; this
does not establish anonymity against re-identification using other information.

pytest:
- `test_researcher_accesses_anonymized_data`: Positive scenario; a researcher successfully retrieves the anonymized dataset (Validates SR-C5).
- `test_researcher_cannot_access_raw_patient_data`: Negative scenario; a researcher tries to access identifiable data via the doctor's routes and is blocked with a 403 Forbidden (Validates SR-C5 / RBAC).
- `test_doctor_cannot_access_anonymized_data`: Negative scenario; a doctor tries to access the research data and is blocked (Validates role separation).

```bash
pytest tests/hospital/routes/test_researcher.py -v
```

### Patient API
Patient API is minimal by design. It only allows patients to view their own medical measurements. 
-> aka smartphone can consult its own metrics.

pytest:
- `test_patient_sees_own_measurements`: Positive scenario; a patient successfully fetches their own data using the /me endpoint (Validates SR-C3).
- `test_patient_cannot_access_doctor_routes`: Negative scenario; a patient tries to hit the doctor's endpoint and is blocked with a 403 Forbidden (Validates SR-C3 / RBAC).
- `test_patient_route_ignores_manual_ids`: Proves the server ignores malicious URL parameters and strictly uses the identity from the verified token (Validates SR-C3).

```bash
pytest tests/hospital/routes/test_patient.py -v
```


### Audit Logging


TODO :
- Audit Logging (SR-D1, SR-D2)
- Broader account and network rate limiting (SR-E1); the relay already has body,
  response, deadline and concurrency limits.
- Database rollback/deletion and user/assignment-table integrity.

- use /doctor, /researcher... to add a small script/UI to show the flow of each user for the presentation
- use /attacker to add small scripts that try to break (can basically reuse pytests).

- Dockerization


Unreasonable requirements :
- `HSM / KMS (SR-B1)`: The PoC loads keys from provisioned private files outside Git. Stronger host isolation/key protection remains a deployment task.
- `FIDO2/MFA (SR-C1)`: Our PoC uses passwords. In production, this would be extended with WebAuthn.
- `WORM Storage (SR-D2)`: A tamper-evident audit chain and trusted external anchor are not implemented in this branch yet.


### Preventing Privilege Escalation (SR-C3, SR-C4)
1. Cryptographic Integrity: If a user tries to modify the token to change their role, the cryptographic signature breaks. The server returns 401 Unauthorized before the request even reaches the route.

2. RoleChecker Class: For routes requiring specific privileges (e.g., /api/doctor/patients), the RoleChecker dependency intercepts the request. It loads the authenticated user from the database and checks the role stored there. If a patient sends their own valid JWT to a doctor's route, the RoleChecker sees "role": "patient", blocks the execution, and returns 403 Forbidden.



---
### Dev changelog

- V1.0 - Core Hospital Backend complete. Implemented modular routing (/auth, /doctor), JWT access/refresh tokens, bcrypt password hashing, and Doctor RBAC with object-level authorization. Added dedicated Pytest suites for DB, Auth, and Doctor routes.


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
- Add HTTPS (SSL)
- Generate self-signed certificates using openssl (or mkcert).
- Configure FastAPI/Uvicorn to run on HTTPS with TLS 1.3.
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
