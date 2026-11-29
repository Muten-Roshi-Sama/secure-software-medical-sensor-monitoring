# Docker Quick Start
# How to Run — Remote Patient Monitoring (Secure Software)

Start Docker Desktop in Linux container mode. Open a terminal in the project folder containing `compose.yaml`.

1. **Prepare the demo once.** This builds the image and creates fresh sensor keys, TLS certificates and a seed file in `.runtime/docker-demo/`. An existing demo is kept.

   ```sh
   docker compose run --rm --build prepare
   ```

   On first use, expect `Prepared /state/docker-demo`.

2. **Start all servers.** Compose waits until Redis, the portal, ingest, the smartphone and the local audit proxy are healthy.
Consult [README.md](README.md) for design decisions and security notes.



## run with docker

   ```sh
   docker compose up --build -d --wait
   ```

3. **Send a reading and read it back.**

   ```sh
   docker compose run --rm sensor
   docker compose run --rm doctor
   ```

   The sensor prints HTTP 200 and `Data ingested securely`. Press Enter at both doctor prompts. Under `patient_john`, look for `Measurement: HR:85`.

4. **View the audit log.** Open [the local audit viewer](http://localhost:9001/api/dev/audit). Run Vass' demo and watch the page refresh.

   ```sh
   docker compose run --rm auditdemo
   ```

   Expect a successful login (200), two access denials (403), rejected credentials (401) and a final throttled login (429). The viewer shows the entries and `Chain intact`.

5. **Stop and resume.** Keep the same project folder, demo directory and Redis volume. The doctor can read the same measurement after restart.

   ```sh
   docker compose down
   docker compose up --build -d --wait
   ```

The portal uses mTLS on port 8000 for doctor and researcher clients. The smartphone verifies the ingest server over TLS on port 8443. The simulated BLE hop uses HTTP on port 8001 inside Compose. The audit proxy serves HTTP on host loopback and uses the doctor certificate to fetch the audit page.

**After the 24-hour certificates expire**, stop the demo and issue fresh certificates in a new directory. In PowerShell, run the following from the project folder. Use a fresh directory name for each renewal and keep the same `DEMO_TLS_DIR` setting for subsequent Compose commands, including in new terminals.

```powershell
docker compose down
docker compose run --rm prepare python -m src.hospital.security.generate_demo_certs /state/tls-next --server-name portal --server-name ingest
$env:DEMO_TLS_DIR = "./.runtime/tls-next"
docker compose up --build -d --wait
# in case docker doesn't work

## 1. Setup Python
```bash
python3 --version          # needs 3.11+
python3 -m venv venv
source venv/bin/activate   # Windows: .\venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```

## Without Docker

See the [README](README.md) for design and development notes.

1. Create a Python virtual environment and install the dependencies. Activate the environment in each terminal.

   ```bash
   python3 -m venv venv
   source venv/bin/activate   # Windows PowerShell: .\venv\Scripts\Activate.ps1
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

2. Generate the demo certificates.

   ```bash
   python -m src.hospital.security.generate_demo_certs
   ```

3. Start each server in a separate terminal.

   ```sh
   # Doctor/researcher portal at https://localhost:8000 (mTLS)
   python -m uvicorn src.hospital.main:app --host 127.0.0.1 --port 8000 --ssl-keyfile .tls/mtls/hospital.key --ssl-certfile .tls/mtls/hospital.crt --ssl-ca-certs .tls/mtls/ca.crt --ssl-cert-reqs 2

   # Smartphone ingest at https://localhost:8443 (server TLS)
   python -m uvicorn src.hospital.ingest_app:app --host 127.0.0.1 --port 8443 --ssl-keyfile .tls/mtls/hospital.key --ssl-certfile .tls/mtls/hospital.crt

   # Simulated BLE receiver at http://localhost:8001/ble
   python -m src.smartphone.main
   ```

4. Send a reading and run the doctor client.

   ```sh
   python -m src.sensor.simulate_ingest
   python -m src.doctor.main
   ```

   Press Enter for the defaults (`dr_smith` / `password123`). The client verifies the server and presents its device certificate. Login supplies the JWT used to read the doctor's assigned patients and their measurements.

5. Start the audit proxy and open [the local audit viewer](http://localhost:9001/api/dev/audit). The proxy presents the doctor certificate on the browser's behalf.

   ```sh
   python scripts/demo-audit/audit_proxy.py
   ```

   Run the simulation in another terminal.

   ```sh
   python scripts/demo-audit/demo_audit.py
   ```

   ![Hospital audit log](img/audit-log.png)

### Tests

Run the full suite or select the audit, authentication or TLS tests. The suite uses an isolated database and exercises real mTLS handshakes.

```sh
python -m pytest tests/ -v
python -m pytest tests/hospital/security/test_audit.py -v
python -m pytest tests/hospital/routes/test_auth.py -v
python -m pytest tests/hospital/security/test_tls.py -v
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

> Why two hospital servers? 
The smartphone is patient-owned and untrusted,
it cannot hold a client certificate. So its traffic goes to the TLS-only ingest server on 8443. Doctors and researchers use hospital-issued laptops with client certificates, so they connect to the mTLS portal on 8000. This also isolates ingestion traffic from the doctors' portal: a DDoS on one does not affect the other.



## 4. Demo

### 1. Small Doctor CLI (mTLS + login + fetch data)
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




### 3. Consult the audit logs
Note : 
- this simulates the admin consulting the logs using the secured mTLS connection (admin can only connect using a trusted device). To demo this, we would need to export the certiciate and upload it manually to a browser.
- to make this easier, I created a tiny local proxy (small HTTP server) that fetches from the mTLS endpoint (using the doctor cert) and serves the HTML to the browser over plain HTTP.

```bash
# Launch the proxy 
python scripts/demo-audit/audit_proxy.py

# Open http://localhost:9001/api/dev/audit
```

<img src="img/audit-log.png">


### 4. Pipeline & Attacker scripts

`demo_audit.py` : 
- **Test 1 (sensor to hospital):** sensor generates reading, sign it with Ed25519, encrypts with AES-GCM, sends the ciphertext to the smartphone, which relays it to the hospital, decrypts, verifies signature, stores measurement, and logs it to the audit table.
- **Test 2, 3, 4 (JWT flow):** Doctor logs in, list his patients and read their measurements.
- **Test 5, 6 (Patient):** Patient login and reads their own data.
- **Test 7, 8 (Researcher):** Researcher login and read anonymized measurements.

Note : 
- verify what the smartphone sees at `http://localhost:8001/inspect`





.

`demo_attacks.py` : 8 attacks
- **Test 0 (mTLS bypass) :** without certfificate, the connection is dropped at TLS handshake (no logs, see terminal output).
- **Test 1 (wrong password):** using a correct certificate, the doctor puts in a wrong password. Audit records the actor, action, but not the password attempt (SR-D1)
- **Test 2 (JWT tampering):** 1st log in as patient, then try to impersonate a doctor by modifying the JWT token, but the signature is rejected. The token is rejected at the auth layer, so the RoleChecker never even runs (thats why 401 and not 403) ; auth before authorization.
- **Test 3 (try to access other role's routes):** patient tries to access the doctor's routes. Token is valid, but role is incorrect for this route (authorization failure) returns 403.
- **Test 4 (doctor can only read his patients data):** login as dr_house to get patient_jane' id. Log out and login as doctor_smith and try to access patient_jane's records. This mirrors a real attack where the attacker could learn the patient_id from some other channel (insurance records, DB leak..) the request is denied at the object level, not role level (SR-C3).
- **Test 5 (unknown sensor):** generate perfectly normal sensor reading, but then modify sensor UUID in the payload, the database doesn't find the sensor, and it rejects (403) before even trying to decrypt. Random UUID can't be used to spoof as a new device, server only accepts UUIDs already present in the DB (provisioned during factory enrollment, SR-A3).
- **Test 6 (Sensor replay):** compromised phone or if an attacker broke TLS, could record a valid encrpyted message and re-send it later, which can poison the patient's data. The `counter` is inside the encrypted payload, so it can't be changed without the AES key, and since it must be strictly greater than the last seen message from that sensor, it gets rejected.
- **Test 7 (Tampered ciphertext):** flips 1 single bit in the payload, which invalidates the AES authentication tag, this is why GCM (authenticated encryption) is better than CBC (no auth).
- **Test 8 (Brute force):** try to login 5times ith the wrong password (401), the 6th is rejected (429) by the account throttle (5 fails/15 min). All other Rate limits are tested in the pytest.







```bash
# Functioning behaviour
python scripts/demo-audit/demo_audit.py

# 8 attacks
python scripts/demo-audit/demo_attacks.py
```






## 5. Resumé of what to run :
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

# Open http://localhost:9001/api/dev/audit
python scripts/demo-audit/demo_audit.py
python scripts/demo-audit/demo_attacks.py

```



### To go further 


Hardware attack on the doctor's laptop


Phishing doctors














