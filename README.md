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
│   └── simulate_ingest.py   # Simulates the sensor encrypting and sending data
├── /smartphone              # TODO : Emulates untrusted relay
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
SR-A6 belongs to the separate smartphone branch and is not integrated here.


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
Researchers can only access an anonymized dataset that contains no links to patient identities or specific sensors.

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


### 5. TODO: Data Ingestion (Sensor Simulation)
The smartphone relays opaque ciphertext. The hospital decrypts it using a shared AES-GCM key (SR-A1, SR-A2, SR-A3).

Run the simulation (sends data to the running server):


TODO :
- Audit Logging (SR-D1, SR-D2)
- Rate Limiting (SR-E1)
- Data Ingestion Endpoint (SR-A1, SR-A2, SR-A3)
- Smartphone transport (SR-A6): separate smartphone branch
### x. Doctor CLI (For Presentation)
To demonstrate the live flow, you can run the interactive Doctor CLI:

```bash
python src/doctor/main.py
```
(Press Enter to use the default dr_smith credentials).



### x. Audit Logging




---
---

## TODO (Remaining)
Requirements :
- Audit Logging (SR-D1, SR-D2): Hash-chain logging for reads/writes.
- Rate Limiting (SR-E1): Protect login endpoint from brute force.
- Secure Transport (SR-A6): HTTPS / TLS configuration.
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
- `WORM Storage (SR-D2)`: Our PoC uses a hash-chain in SQLite. In production, this would write to an immutable cloud storage bucket.


### Preventing Privilege Escalation (SR-C3, SR-C4)
1. Cryptographic Integrity: If a user tries to modify the token to change their role, the cryptographic signature breaks. The server returns 401 Unauthorized before the request even reaches the route.

2. RoleChecker Class: For routes requiring specific privileges (e.g., /api/doctor/patients), the RoleChecker dependency intercepts the request. It extracts the verified role from the token. If a patient sends their own valid JWT to a doctor's route, the RoleChecker sees "role": "patient", blocks the execution, and returns 403 Forbidden.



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
.
.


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
- Encrypt it using AES-GCM (using a hardcoded shared key for now).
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
- Smartphone transport (SR-A6) remains separate.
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
