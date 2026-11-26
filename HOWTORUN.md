




Consult [[README.md]] for design implementations and dev notes.











## in case docker doesn't work


1. Create python venv
```bash
python3 -m venv venv
source venv/bin/activate   # Windows: .\venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```


2. Generate mTLS Certificates
```bash
python -m src.hospital.security.generate_demo_certs
```


3. Start hospital TLS + mTLS servers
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
```

Note :
- Hospital TLS server (for doctor, research ~ trusted devices) : `https://localhost:8000/`
- Hospital mTLS server (for smartphone ~ untrusted devices) : `https://localhost:8443/`
- Smartphone Server (~ BLE connection) : `https://localhost:8001/`



### Demo

1. Run a client (doctor)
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


2. Consult the audit logs
Note : 
- this is a demo for the admin using the mTLS connection. Meaning we would need to export the certiciate and upload it manually to a browser.
- to make this easier, I created a tiny local proxy (small HTTP server) that fetches from the mTLS endpoint (using the doctor cert under the hood) and serves the HTML to the browser over plain HTTP.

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







Consult [[README.md]] for design implementations and dev notes.











## in case docker doesn't work


1. Create python venv
```bash
python3 -m venv venv
source venv/bin/activate   # Windows: .\venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```


2. Generate mTLS Certificates
```bash
python -m src.hospital.security.generate_demo_certs
```


3. Start hospital TLS + mTLS servers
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
```

Note :
- Hospital TLS server (for doctor, research ~ trusted devices) : `https://localhost:8000/`
- Hospital mTLS server (for smartphone ~ untrusted devices) : `https://localhost:8443/`
- Smartphone Server (~ BLE connection) : `https://localhost:8001/`



### Demo

1. Run a client (doctor)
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


2. Consult the audit logs






### Run all pytests (65 tests)
```bash
# All tests (uses temp in-memory DB, real mTLS handshakes)
pytest tests/ -v

# Specific suites
pytest tests/hospital/security/test_audit.py -v
pytest tests/hospital/routes/test_auth.py -v
pytest tests/hospital/test_tls.py -v
```


