# Secure Software Project : Remote Patient Monitoring System.




### Architecture & Stack
- Language: Python 3.11+ 
- Hospital server: FastAPI (or Flask if you prefer something even simpler) 
- Database: SQLite (single file, no setup, easy to inspect) 
- Crypto: cryptography library (AES-GCM, secure random, etc.) 
- Password hashing: passlib with Argon2 or bcrypt 
- Validation: Pydantic (comes with FastAPI) 
- Containerisation: Docker Compose (optional but nice for team consistency) 
- Diagrams: Mermaid 



### Project Structure
```bash
/Diagrams        <- .mmd files
/ThreatModel     <- Excel or Markdown with assumptions, threats, requirements
/Report          <- Typst file, one per team, or shared
README.md        <- one paragraph on what the project is + how to run (TBD for now)
.gitignore       <- Python, Typst build artifacts, .venv, etc.
/src
├── /sensor
│   └── sensor.py            # Emulates the medical sensor. Encrypts & signs data.
├── /smartphone
│   └── relay.py             # Emulates the untrusted phone. Relays opaque ciphertext.
├── /hospital
│   ├── main.py              # FastAPI server (receives data, checks access control).
│   ├── database.py          # SQLite setup (users, data, logs).
│   ├── auth.py              # RBAC logic (doctor, patient, researcher).
│   └── logging_service.py   # Hash-chain logging.
├── /client
│   ├── doctor.py            # CLI to query data as a doctor.
│   └── researcher.py        # CLI to query anonymized data as a researcher.
├── /tests
│   └── test_security.py     # Pytest to show negative scenarios fail.
├── requirements.txt
├── docker-compose.yml
└── README.md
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


### Start the PoF
```bash
# Start the hospital webserver
uvicorn src.hospital.main:app --reload --port 8000
```











### Dev changelog

- V1.0 - 
- v0.2 - architecture: Every component acts as a microservice/Web Server. BLE simulated via HTTP.
- V0.1 - Initial file structure created, empty folders for all actors.
- v0.0 - Initial commit, README created.


TODO : 
- hospital flask server
- simulate user
- simulate ble
- encapsulate into docker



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
- Add HTTPS (SSL)
- Generate self-signed certificates using openssl (or mkcert).
- Configure FastAPI/Uvicorn to run on HTTPS (simulating TLS 1.3).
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

 






--- end