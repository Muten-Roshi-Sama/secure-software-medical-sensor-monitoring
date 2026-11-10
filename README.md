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
    ├── conftest.py          # Shared fixtures: DB reset, client, auth_headers
    ├── test_database.py     # Schema + seeding
    ├── test_auth.py         # Login, JWT, tampering, expiry
    ├── test_audit.py        # Audit log entries + hash-chain integrity
    ├── test_rate_limit.py   # IP + account throttles, 429 audit
    └── /routes
        ├── test_doctor.py
        ├── test_patient.py
        └── test_researcher.py

pytest.ini                   # pythonpath fix (so `src.*` imports work)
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


### Start the Project
```bash
# Start the hospital webserver
uvicorn src.hospital.main:app --reload --port 8000
```
See all endpoints at `http://127.0.0.1:8000/docs`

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

### Audit logging
Goal: Create a tamper-evident hash chain where every entry contains `H(prev_hash || entry_data)`. If anyone modifies or deletes a record, the chain breaks and verification fails.

The system creates a log of every action taken by any actor, including its results, parameters, and the identity of the actor. 

In `src/hospital/audit.py`, we define reusable functions to write to the log table and verify the hash chain's integrity.



#### Usage in other files
- For every action that needs to be logged, the pattern is to call `log_action(...)` inside the same `with Session(engine)` block as the database operation, then commit (ensuring atomicity).
- For denials, use `log_denial()` and then raise the HTTP exception.
- Use `log_action` for all actions (including anonymous actions like failed logins or sensor ingestion). `log_denial` requires an authenticated `User` object and is used inside `RoleChecker` and object-level authorization checks.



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


Run: 
```bash
pytest tests/hospital/test_audit.py -v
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
Timestamps are rounded to UTC days, but individual values remain visible; this
does not establish anonymity against re-identification using other information.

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


### TODO :
- Broader account and network rate limiting (SR-E1); the relay already has body,
  response, deadline and concurrency limits.
- Database rollback/deletion and user/assignment-table integrity.

- use /doctor, /researcher... to add a small script/UI to show the flow of each user for the presentation
- use /attacker to add small scripts that try to break (reuse pytests but add visual).

- Dockerization


Unreasonable requirements :
- `HSM / KMS (SR-B1)`: The PoC loads keys from provisioned private files outside Git. Stronger host isolation/key protection remains a deployment task.
- `FIDO2/MFA (SR-C1)`: Our PoC uses passwords. In production, this would be extended with WebAuthn.
- `WORM Storage (SR-D2)`: A tamper-evident audit chain and trusted external anchor are not implemented in this branch yet.


### Preventing Privilege Escalation (SR-C3, SR-C4)
1. Cryptographic Integrity: If a user tries to modify the token to change their role, the cryptographic signature breaks. The server returns 401 Unauthorized before the request even reaches the route.

2. RoleChecker Class: For routes requiring specific privileges (e.g., /api/doctor/patients), the RoleChecker dependency intercepts the request. It loads the authenticated user from the database and checks the role stored there. If a patient sends their own valid JWT to a doctor's route, the RoleChecker sees "role": "patient", blocks the execution, and returns 403 Forbidden.


### Other
- SR-F3 (Secure server development), all secrets, cryptographic keys, and rate-limiting thresholds are externalized into `src/config.py`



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
