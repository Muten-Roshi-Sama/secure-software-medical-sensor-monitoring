# How to Run — Remote Patient Monitoring (Secure Software)


Two ways to run this project :
1. Docker
2. Python venv

Both methods will start the same 4 servers. The demo explanations are at the bottom so they apply to both.

---
# With Docker
## 1. **Start docker desktop**, open a terminal in the root of the project and run:
   ```bash
   # 1. Generate the TLS certificates, sensors keys... etc
   docker compose run --rm --build prepare

   # 2. Start all the 4 servers
   docker compose up --build -d --wait
   ```

## 2. **Other commands** :
   ```bash
   # REFRESH the certificates (expires after 24h):
   docker compose down
   docker compose run --rm prepare python -m src.hospital.security.generate_demo_certs /state/tls-next --server-name portal --server-name ingest
   DEMO_TLS_DIR=./.runtime/tls-next docker compose up --build -d --wait


   # RESET the database 
   docker compose down
   rm -f .runtime/docker-demo/hospital/hospital.db
   docker compose up --build -d --wait
   ```

## 3. Run the pytest suite (65 tests) :
   - Each test satisfies one or more requirements, see `README.md` where it is explained in detail.
   ```bash
   # All tests (uses temp in-memory DB, real mTLS handshakes)
   pytest tests/ -v

   # Specific suites
   pytest tests/hospital/security/test_audit.py -v
   pytest tests/hospital/routes/test_auth.py -v
   pytest tests/hospital/security/test_tls.py -v
   ```


## 4. Small Doctor CLI (mTLS + login + fetch data)
This is a very simple flow to show how the doctor logs in and fetches his patients data. Very minimal and optionnal to run.
   ```sh
   docker compose run --rm sensor
   docker compose run --rm doctor
   ```

The sensor prints HTTP 200 and `Data ingested securely`. Press Enter at both doctor prompts. Under `patient_john`, look for `Measurement: HR:85`.




## 5. **Run the demos:**
Skip to the [DEMO] chapter below.



The portal uses mTLS on port 8000 for doctor and researcher clients. The smartphone verifies the ingest server over TLS on port 8443. The simulated BLE hop uses HTTP on port 8001 inside Compose. The audit proxy serves HTTP on host loopback and uses the doctor certificate to fetch the audit page.


---
# Without Docker (venv)

## 1. Setup Python
```bash
python3 --version          # needs 3.11+
python3 -m venv venv
source venv/bin/activate   # Windows: .\venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```

## 2. Generate mTLS certificates
Creates a local CA, a server certificate, and client certificates for doctor
and researcher (valid 24h) in .tls/mtls/. Refuses to overwrite an existing
directory, so this step is safe to re-run.
```bash
python -m src.hospital.security.generate_demo_certs
```


## 3. Start hospital TLS + mTLS servers

|Terminal|	Server|	Port|	TLS mode|	Who connects|
|---------|-------|------|----------|----------------|
|1|	Portal|	8000|	mTLS (client cert required)	|doctor, researcher (trusted devices)|
|2|	Ingest|	8443|	TLS-only (server-auth only)	|smartphone (untrusted)|
|3|	Smartphone|	8001|	plain HTTP (simulates BLE)	|sensor (device on patient's body)|



```bash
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


# Terminal 3 — Smartphone relay (BLE simulation, port 8001
python src/smartphone/main.py

```

We have 2 hospital servers:
- The smartphone is patient-owned and untrusted, it cannot hold a client certificate. So its traffic goes to the TLS-only ingest server on 8443. 
- Doctors and researchers use hospital-issued laptops with client certificates, so they connect to the mTLS portal on 8000. 
- This also isolates ingestion traffic from the doctors' portal: a DDoS on one does not affect the other.



## 4. Demo

### 1. Small Doctor CLI (mTLS + login + fetch data)
This is a very simple flow to show how the doctor logs in and fetches his patients data. Very minimal and optionnal to run.
```bash
python scripts/doctor_client.py
# Press Enter twice for defaults (dr_smith / password123)
```
The CLI:
1. Presents its client certificate (mTLS handshake)
2. Verifies server CA + hostname
3. Logs in with username/password -> gets JWT
4. Fetches assigned patients + their measurements

> **Note:** The client certificate authenticates the device. The JWT authenticates the **user**.  A stolen laptop cert alone cannot impersonate a doctor without the password, and a stolen password alone cannot connect without the device cert.

### 2. Run all pytests (65 tests)
Each test satisfies one or more requirements, see [README.md](README.md)  for more details.
```bash
# All tests (uses temp in-memory DB, real mTLS handshakes)
pytest tests/ -v

# Specific suites
pytest tests/hospital/security/test_audit.py -v
pytest tests/hospital/routes/test_auth.py -v
pytest tests/hospital/test_tls.py -v
```



### 3. **Run the demos:**
```bash
# Launch the proxy 
python scripts/demo-audit/audit_proxy.py
```
-> explained bellow.







---



## [DEMO] Pipeline & Attacker scripts
<img src="img/audit-log.png">

-> First, Open the Audit log in a browser : http://localhost:9001/api/dev/audit

- this simulates the admin consulting the logs using the secured mTLS connection (admin can only connect using a trusted device). To demo this, we would **need to export the certiciate and upload it manually to a browser.**
- to make this easier, I created a tiny local proxy (small HTTP server) that fetches from the mTLS endpoint (using the doctor cert) and serves the HTML to the browser over plain HTTP. So to consult the logs, simply open this page.
- Dev note : currently, doctors are considered admins, so to connect to the audit page we use doctors certificates, in prod admins would have their own. Also this table is a demo one, not to be included in prod. Its here simply to make the demo easier and not have to import certificates manually in the browser. 

- Next up, we are going to run the `demo_audit.py` and `demo_attacks.py` scripts, and see what outputs in the logs, which are both explained bellow.

```bash
# DOCKER
docker compose run --rm auditdemo          # Functioning behaviour demo
docker compose run --rm demoattacks        # 8 attacks demo

# VENV
python scripts/demo-audit/demo_audit.py    # Functioning behaviour
python scripts/demo-audit/demo_attacks.py  # 8 attacks
```

---


A. `demo_audit.py`:
- _Shows the full functionnal pipeline, it resets the DB then executes the normal workflow._
- **Test 1 (sensor to hospital):** sensor generates reading, sign it with Ed25519, encrypts with AES-GCM, sends the ciphertext to the smartphone, which relays it to the hospital, decrypts, verifies signature, stores measurement, and logs it to the audit table.
- **Test 2, 3, 4 (JWT flow):** Doctor logs in, list his patients and read their measurements.
- **Test 5, 6 (Patient):** Patient login and reads their own data.
- **Test 7, 8 (Researcher):** Researcher login and read anonymized measurements.


B. `demo_attacks.py` 
- _Demonstrate 9 main Attacks we prevent._
- **Test 0 (mTLS bypass) :** without certfificate, the connection is dropped at TLS handshake (no logs, see terminal output).
- **Test 1 (wrong password):** using a correct certificate, the doctor puts in a wrong password. Audit records the actor, action, but not the password attempt (SR-D1)
- **Test 2 (JWT tampering):** 1st log in as patient, then try to impersonate a doctor by modifying the JWT token, but the signature is rejected. The token is rejected at the auth layer, so the RoleChecker never even runs (thats why 401 and not 403) ; auth before authorization.
- **Test 3 (try to access other role's routes):** patient tries to access the doctor's routes. Token is valid, but role is incorrect for this route (authorization failure) returns 403.
- **Test 4 (doctor can only read his patients data):** login as dr_house to get patient_jane' id. Log out and login as doctor_smith and try to access patient_jane's records. This mirrors a real attack where the attacker could learn the patient_id from some other channel (insurance records, DB leak..) the request is denied at the object level, not role level (SR-C3).
- **Test 5 (unknown sensor):** generate perfectly normal sensor reading, but then modify sensor UUID in the payload, the database doesn't find the sensor, and it rejects (403) before even trying to decrypt. Random UUID can't be used to spoof as a new device, server only accepts UUIDs already present in the DB (provisioned during factory enrollment, SR-A3).
- **Test 6 (Sensor replay):** compromised phone or if an attacker broke TLS, could record a valid encrpyted message and re-send it later, which can poison the patient's data. The `counter` is inside the encrypted payload, so it can't be changed without the AES key, and since it must be strictly greater than the last seen message from that sensor, it gets rejected.
- **Test 7 (Tampered ciphertext):** flips 1 single bit in the payload, which invalidates the AES authentication tag, this is why GCM (authenticated encryption) is better than CBC (no auth).
- **Test 8 (Brute force):** try to login 5times ith the wrong password (401), the 6th is rejected (429) by the account throttle (5 fails/15 min). All other Rate limits are tested in the pytest.



In addition :
- The Audit log page has a icon at the top showing whether the Log-chain is intact (not tamperd).
- verify what the smartphone sees at `http://localhost:8001/inspect`








## 5. Resumé of what to run :



### DOCKER
```bash
# 1. Generate the TLS certificates, sensors keys... etc
docker compose run --rm --build prepare

# 2. Start all the 4 servers
docker compose up --build -d --wait


# 3. Pytest
pytest tests/ -v

# ------ Demos -------
docker compose run --rm auditdemo      # Functioning behaviour demo
docker compose run --rm demoattacks    # 8 attacks demo
```





### VENV
```bash
# 0. Generate certificates
python -m src.hospital.security.generate_demo_certs


# Terminal 1: portal (mTLS)
python -m uvicorn src.hospital.main:app --host 127.0.0.1 --port 8000 \
   --ssl-keyfile .tls/mtls/hospital.key --ssl-certfile .tls/mtls/hospital.crt \
   --ssl-ca-certs .tls/mtls/ca.crt --ssl-cert-reqs 2

# Terminal 2: ingest (TLS-only)
python -m uvicorn src.hospital.ingest_app:app --host 127.0.0.1 --port 8443 \
   --ssl-keyfile .tls/mtls/hospital.key --ssl-certfile .tls/mtls/hospital.crt

# Terminal 3: phone relay
python src/smartphone/main.py

# Terminal 4: audit proxy server
python scripts/demo-audit/audit_proxy.py


# ------ Demos -------

# Pytest
pytest tests/ -v

# Open http://localhost:9001/api/dev/audit
python scripts/demo-audit/demo_audit.py
python scripts/demo-audit/demo_attacks.py

```

---





