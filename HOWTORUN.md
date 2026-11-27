# Docker Quick Start

Start Docker Desktop in Linux container mode. Open a terminal in the project folder containing `compose.yaml`.

1. **Prepare the demo once.** This builds the image and creates fresh sensor keys, TLS certificates and a seed file in `.runtime/docker-demo/`. An existing demo is kept.

   ```sh
   docker compose run --rm --build prepare
   ```

   On first use, expect `Prepared /state/docker-demo`.

2. **Start all servers.** Compose waits until Redis, the portal, ingest, the smartphone and the local audit proxy are healthy.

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
