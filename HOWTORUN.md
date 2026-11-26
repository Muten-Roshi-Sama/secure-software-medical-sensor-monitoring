# How to Run — Remote Patient Monitoring (Secure Software)





Consult [README.md](README.md) for design decisions and security notes.



## run with docker







# in case docker doesn't work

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


### 2. Consult the audit logs
Note : 
- this simulates the admin consulting the logs using the secured mTLS connection (admin can only connect using a trusted device). To demo this, we would need to export the certiciate and upload it manually to a browser.
- to make this easier, I created a tiny local proxy (small HTTP server) that fetches from the mTLS endpoint (using the doctor cert) and serves the HTML to the browser over plain HTTP.

```bash
# Launch the proxy 
python scripts/demo-audit/audit_proxy.py

# Open http://localhost:9001/api/dev/audit

# Run the simulation
python scripts/demo-audit/demo_audit.py
```

<img src="img/audit-log.png">


### Run all pytests (65 tests)
```bash
# All tests (uses temp in-memory DB, real mTLS handshakes)
pytest tests/ -v

# Specific suites
pytest tests/hospital/security/test_audit.py -v
pytest tests/hospital/routes/test_auth.py -v
pytest tests/hospital/test_tls.py -v
```





