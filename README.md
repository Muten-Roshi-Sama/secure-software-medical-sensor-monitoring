# Remote Patient Monitoring Demo

## What the application does

This group project sends a fictitious sensor measurement to a hospital and lets
an assigned doctor read it. It demonstrates encrypted messages, mutual TLS
(mTLS), login, patient permissions, auditing and rate limiting. Use only fake
data. This is a local teaching demo, not a production medical system.

The patient and researcher APIs also exist. The researcher client is currently
empty; tests exercise its API. Research rows omit direct patient identifiers,
but that alone does not establish anonymity.

## Architecture: sensor → smartphone → hospital → SQLite → doctor

```text
Sensor     -- encrypted message / local HTTP --> Smartphone
Smartphone -- same ciphertext / mTLS ----------> Hospital
Hospital   -- verified plaintext value --------> SQLite (local file)
Doctor     -- mTLS + login + patient check ----> Hospital <-- SQLite
```

The doctor reads through hospital, never directly from SQLite.

| Component | Responsibility |
| --- | --- |
| Sensor | Generate one fake measurement; save a new counter; encrypt with its own AES-256-GCM key. |
| Smartphone | Forward ciphertext without a sensor key; use its own mTLS client certificate. Local HTTP simulates BLE. |
| Hospital | Check the message, sensor registration, timestamp and replay counter. Store the measurement, research row, counter and audit entry in one transaction. |
| SQLite | Store local data. Measurement values are currently **unencrypted**. There is no database network connection for mTLS. |
| Doctor | Present a client certificate, log in, and read only assigned patients through the existing API. |

The message contains `sensor_id`, `counter`, `nonce` and `ciphertext`. The
ciphertext contains `sensor_type`, `value` and Unix `measured_at`. The hospital
returns an authenticated receipt only after commit; the sensor verifies it.
AES-GCM and the receipt MAC are **not digital sensor signatures**.

## Setup and dependencies

Use Python 3.11 and Windows PowerShell (checked with Python 3.11.2).
Open the repository folder in VS Code. Run every command below from that folder,
where `README.md` and `requirements.txt` are located.

```powershell
python --version
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

This reuses an existing `.venv`. The commands below call its Python directly,
so you do not need to activate it or change PowerShell's script policy.
Dependencies are listed in
[requirements.txt](requirements.txt): FastAPI/Uvicorn for the servers,
SQLModel/SQLite for storage, cryptography for encryption and certificates,
requests/httpx for clients, PyJWT/bcrypt for login, SlowAPI for limits, and
pytest for tests. SQLite is local; the default demo needs no Redis server.

## Run the application

Use **three terminals** in the same repository folder.
Start hospital first, then the relay, then the sensor/doctor.

### Terminal 1: prepare a new temporary demo and start hospital

```powershell
$demo = Join-Path $env:TEMP ("hospital-relay-" + [guid]::NewGuid().ToString("N"))
.\.venv\Scripts\python.exe -m src.hospital.sensor_keys $demo
if ($LASTEXITCODE -ne 0) { throw "Sensor setup failed." }
.\.venv\Scripts\python.exe -m src.hospital.generate_demo_certs "$demo/tls"
if ($LASTEXITCODE -ne 0) { throw "Certificate setup failed." }
$demo
```

Stop if either setup command fails. Both tools refuse to overwrite existing
state. The new directory holds a separate hospital database, a hospital sensor
key file, each sensor's key/counter file, and fresh certificates. Existing
`src/hospital/hospital.db` and `.tls` files are not used by these commands.

**Copy the full printed path.** Terminals have separate variables: `$demo` is not
shared automatically. In terminals 2 and 3, replace the placeholder with that
exact path, inside quotes. Do not generate a different path in those terminals.

```powershell
$env:HOSPITAL_DB_PATH = "$demo/hospital.db"
$env:HOSPITAL_SENSOR_KEYS = "$demo/sensor-keys.json"
$env:ENV = "production"
$env:REDIS_URL = "memory://"
.\.venv\Scripts\python.exe -m uvicorn src.hospital.main:app --host 127.0.0.1 --port 8000 --workers 1 --ssl-keyfile "$demo/tls/hospital.key" --ssl-certfile "$demo/tls/hospital.crt" --ssl-ca-certs "$demo/tls/ca.crt" --ssl-cert-reqs 2
```

Wait for `Application startup complete`. `--ssl-cert-reqs 2` requires a trusted
client certificate. Keep **one hospital process** and do not use `--reload`.
`ENV=production` only blocks the development routes; it does not make the demo
production-ready. Keep the explicit database path to protect the repository DB.

### Terminal 2: start the smartphone relay

```powershell
$demo = '<paste the full path printed in terminal 1>'
$env:HOSPITAL_TLS_DIR = "$demo/tls"
$env:HOSPITAL_URL = "https://localhost:8000/ingest"
.\.venv\Scripts\python.exe -m uvicorn src.smartphone.main:app --host 127.0.0.1 --port 8001 --workers 1
```

Wait for `Application startup complete`. The relay loads `ca.crt`,
`smartphone.crt` and `smartphone.key`. It does not load `sensor-keys.json`.

### Terminal 3: send one measurement and run the doctor client

```powershell
$demo = '<paste the same full path printed in terminal 1>'
.\.venv\Scripts\python.exe -m src.sensor.main --state "$demo/sensor/sensor-abc-123.sqlite3"
$env:HOSPITAL_TLS_DIR = "$demo/tls"
$env:NO_PROXY = "localhost,127.0.0.1"
.\.venv\Scripts\python.exe -m src.doctor.main
```

At the doctor prompts, press Enter twice to use the seed account `dr_smith`
with password `password123`. These are public demo credentials, never real
credentials. Run the sensor command once for each new measurement. Stop each
server with Ctrl+C when finished.

## Expected output

On a successful first attempt from a new sensor state:

```text
Hospital receipt verified: sensor=sensor-abc-123, counter=1, status=stored
```

The doctor lists `patient_john` and shows `Measurement: <value>` underneath.
The default heart-rate simulation picks an integer from 70 through 95. The
check on 2026-11-17 returned **73**; your new run can return another value.
The counter increases on each attempt, including failed delivery attempts.

To resume the same demo, reuse its path, database, sensor files and valid
certificates; skip provisioning. Never reset or restore an old sensor counter
with the same key. The temporary directory may be cleaned by the OS, so it is
not a durable deployment. If it is lost, create an entirely fresh demo.

## Run the tests

In terminal 3, after the doctor client exits:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

The fixtures in [tests/conftest.py](tests/conftest.py) and the integration tests
use temporary databases, keys and certificates. They do not reset the repository
database. Tests cover authentication, access rights, auditing, limits, replay
rejection, rollback, and real mTLS connections through the relay and doctor.

**Fresh check on 2026-11-17:** all **209 tests passed** in 140.68 seconds, with
one Starlette/httpx deprecation warning. This used Python 3.11.2 and the existing
`.venv`, against application commit `320d544`. Provisioning, both server commands,
the sensor command and the doctor client were also run with a new temporary
database and fresh certificates. The repository database's hash stayed unchanged.
`pip check` found no broken dependencies; a clean dependency install was not retested.

The 209-pass result from 2026-11-12 is historical; the result above is a separate
run. Passing these tests does not complete all 27 Excel requirements.

## Configuration

Set variables in the terminal that starts the relevant process. Python reads
most settings at startup, so restart the process after changing them. `$demo`
is a PowerShell path variable, not an application setting.

| Variable | Used by / purpose | Setting for this local demo |
| --- | --- | --- |
| `HOSPITAL_DB_PATH` | Hospital SQLite file | `$demo/hospital.db`; without it, hospital uses `src/hospital/hospital.db`. |
| `HOSPITAL_SENSOR_KEYS` | Hospital's private per-sensor key registry | `$demo/sensor-keys.json`; no default key is provided. |
| `HOSPITAL_TLS_DIR` | Relay and doctor certificate directory | `$demo/tls`; default is `.tls/mtls`. Hospital uses explicit TLS CLI paths instead. |
| `HOSPITAL_URL` | Relay's hospital destination | `https://localhost:8000/ingest` (also the default). |
| `ENV` | Enable/disable `/api/dev/*` routes | `production` disables them, including reset/delete and audit verification. Default `dev` is unsafe for shared use. |
| `REDIS_URL` | IP rate-limit storage | `memory://`; counters are local to one process. |
| `RATE_LIMIT_LOGIN_PER_IP` | Login requests per IP per minute | Leave at default `10`. |
| `RATE_LIMIT_REFRESH_PER_IP` | Refresh requests per IP per minute | Leave at default `10`. |
| `RATE_LIMIT_DOCTOR_PER_IP` | Each doctor endpoint's requests per IP per minute | Leave at default `60`. Changing patient ID does not create a new budget. |
| `RATE_LIMIT_RESEARCHER_PER_IP` | Research requests per IP per minute | Leave at default `30`. |
| `RATE_LIMIT_INGEST_PER_IP` | Ingest requests per IP per minute | Leave at default `60`; sensors behind one relay share it. |
| `LOGIN_FAILURE_THRESHOLD` | Failed logins before blocking a username | Leave at default `5`. |
| `LOGIN_FAILURE_WINDOW_MINUTES` | Account failure window | Leave at default `15`. |
| `NO_PROXY` | Requests library: bypass proxies for local doctor connections | `localhost,127.0.0.1`. |

IP limits have separate endpoint budgets. Login also has a per-username
throttle across IPs. Limit failures return 429 with `Retry-After` in seconds.
Redis alone would not make audit and login coordination safe across processes.
The patient-read route currently has no rate-limit decorator.

The doctor's base URL is fixed at `https://localhost:8000`; the sensor's local
relay URL is fixed at `http://127.0.0.1:8001/receive_ble_data`. These are not
controlled by `HOSPITAL_URL`. The known demo JWT signing key stays in
[dependencies.py](src/hospital/dependencies.py) for this local PoC. It is not
read from an environment variable. Anyone who knows it and has a trusted client
certificate can forge another user's token. This limits the login and patient
access demonstration (SR-C2, SR-C3, SR-F3); it is not production-ready.

## Limitations and troubleshooting

The demo uses local HTTP as a **BLE simulation**, plaintext measurement values
in SQLite, file-based keys and public seed credentials. It lacks MFA, sensor
digital signatures, certificate pinning, protected backups and independent audit
checkpoints. A hash chain cannot prove that a complete database rollback did not
happen. Rate limiting is not complete DDoS protection. Each sensor run sends only
one reading: there is no continuous monitoring, durable retry queue or alert when
a patient's stream stops.

The relay sets a TLS 1.3 minimum, but the hospital start command and doctor client
do not enforce TLS 1.3-only operation. mTLS itself does not prove that property.
All components run under your local OS account; file paths alone do not isolate
a compromised phone process from hospital/sensor secrets.

| Problem | What to check |
| --- | --- |
| Python/module not found | Use the repository root, create `.venv` if needed, and install `requirements.txt` with its Python. The commands do not need `Activate.ps1`. |
| Port 8000 or 8001 is busy | Stop your previous demo with Ctrl+C. Do not start a second hospital process or stop an unrelated service. |
| Certificate or hostname error | Use `localhost` for hospital, the same demo CA for all components, and the correct client certificate/key. Never disable verification. |
| Expired certificates | Client/server certificates last 24 hours; the CA lasts 7 days. Check the clock. Generate into a new directory, such as `.\.venv\Scripts\python.exe -m src.hospital.generate_demo_certs "$demo/tls-next"`; restart hospital with its three new TLS paths and update both clients' `HOSPITAL_TLS_DIR`. Keep the database and sensor state. |
| Setup refuses an existing directory | This protects keys and counters. Reuse the existing demo without provisioning, or choose a new demo path. Do not delete files to force reuse. |
| Sensor receives 401, 409 or 422 | Authentication failed, the message was already used/out of order, or its time/type is invalid. Keep the counter; check that the sensor and hospital belong to the same demo. |
| 429 or doctor fails after many requests | Wait for `Retry-After` or the account failure window. The doctor CLI does not handle every error response gracefully. |
| Relay returns 502/504 | Check hospital startup, CA/client certificates, destination and expiry. |
| Ingest returns 503 | Check `HOSPITAL_SENSOR_KEYS`, database and provisioned replay state. Do not reset replay state on a live key. |
| Doctor sees no measurement | Wait for a verified sensor receipt, use the same demo, and read `patient_john` as `dr_smith`. |

Keep private keys, databases and generated demo data out of Git. On a real
separated setup, each client should receive only its own certificate/key and the
public CA certificate; the CA key stays with its issuer.

## Security requirements

See [REQUIREMENTS.md](REQUIREMENTS.md) for all 27 Excel requirements, their
original category and priority, code/test evidence, remaining gaps and proposed
next tasks. No Excel requirement has been waived.

Project license: [LICENSE](LICENSE).
