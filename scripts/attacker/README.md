# Visual Security & Attacker Demo Scripts

This folder contains interactive attacker scripts designed to visually demonstrate **positive (legitimate) flows** and **negative (blocked attack) scenarios** across every security layer of the Remote Patient Monitoring System.

No external dependencies beyond the project's `requirements.txt` are required.

---

## Folder Structure

| File | Role |
| :--- | :--- |
| `run_demo.py` | **Main entry point.** Orchestrates all test suites, manages embedded TLS/mTLS servers in self-hosted mode (or connects to live servers), checks the audit log hash chain, and prints the final scorecard. |
| `attack_ingest.py` | **Section 1 — BLE Sensor & Smartphone Ingest.** Sends a valid AES-GCM + Ed25519 reading and executes 5 attacks against `/api/ingest` (can also be executed standalone). |
| `attack_hospital.py` | **Sections 2, 3 & 4 — Main Hospital Server.** Executes positive flows and attacks covering mTLS transport, JWT authentication, RBAC/IDOR authorization, and brute-force rate limiting. |
| `ui.py` | **Terminal UI helper.** Provides colorized ANSI output (compatible with Windows PowerShell and Linux/macOS), interactive `--step` pauses, and the final pass/fail scorecard. |

---

## How It Works

### 1. Self-Hosted Mode (Default — Zero Setup)
When launched without `--live`, `run_demo.py` automatically:
1. Generates ephemeral **trusted** and **rogue (untrusted)** certificates in a temporary directory using `src/hospital/security/generate_demo_certs.py`.
2. Boots two real local HTTPS `uvicorn` servers on free localhost ports:
   * **Hospital Edge Ingest Server** (`src/hospital/ingest_app.py`) — TLS-only (`CERT_NONE`), matching the untrusted smartphone channel.
   * **Main Hospital Server** (`src/hospital/main.py`) — Mutual TLS (`CERT_REQUIRED`), matching the trusted doctor/researcher channel.
3. Runs all selected scenarios, verifies that the SQLite `AuditLog` cryptographic hash chain remains intact, prints a summary scorecard, and cleanly shuts down both servers.

### 2. Live Mode (`--live`)
Targets servers you have already started manually (e.g., via `uvicorn` and `src/smartphone/main.py`) using the certificates in `.tls/mtls/`.

---

## Covered Scenarios (5 Positive Flows / 18 Attacks)

| Section | ID | Type | Scenario | Expected Result |
| :--- | :--- | :--- | :--- | :--- |
| **1. Ingest** (`/api/ingest`) | 1.1 | Positive | Valid AES-256-GCM encrypted & Ed25519 signed reading (`HR:85`) | `200 OK` — Ingested |
| | 1.2 | Attack | Unknown sensor UUID spoofing (`fake-sensor-999`) | `403` — Unauthorized sensor |
| | 1.3 | Attack | Untrusted smartphone ciphertext bit-flip tampering (SR-A1) | `400` — Decryption failed |
| | 1.4 | Attack | Insider with stolen AES key + forged Ed25519 signature (SR-A2) | `400` — Invalid signature |
| | 1.5 | Attack | Replay of a previously accepted packet (same monotonic counter) | `409` — Replay detected |
| | 1.6 | Attack | Delayed / stale packet (timestamp 10 min old, limit 5 min) | `409` — Message too old |
| **2. mTLS** (Main Server) | 2.1 | Positive | Mutual TLS handshake with trusted `doctor.crt` | `200 OK` — Healthy |
| | 2.2 | Attack | Missing client certificate (untrusted device on mTLS port) | TLS handshake rejected |
| | 2.3 | Attack | Client certificate signed by a rogue/untrusted CA | TLS handshake rejected |
| | 2.4 | Attack | Server-only certificate (`hospital.crt`) misused as client | TLS handshake rejected |
| | 2.5 | Attack | Hostname mismatch (`127.0.0.1` vs certificate SAN `localhost`) | `SSLError` on client |
| **3. Auth, JWT & RBAC/IDOR** | 3.1 | Positive | `dr_smith` logs in and reads assigned patients | `200 OK` |
| | 3.2 | Positive | `researcher_alice` logs in and reads anonymized dataset | `200 OK` |
| | 3.3 | Attack | Valid mTLS cert with missing JWT `Authorization` header | `401` — Not authenticated |
| | 3.4 | Attack | Tampered JWT signature (modified trailing character) | `401` — Invalid token |
| | 3.5 | Attack | Replaying an expired JWT access token | `401` — Token expired |
| | 3.6 | Attack | Token type confusion (refresh token sent as access token) | `401` — Invalid token type |
| | 3.7 | Attack | Vertical escalation (`researcher_alice` -> `/api/doctor/patients`) | `403` — Role denied |
| | 3.8 | Attack | Cross-role access (`dr_smith` -> `/api/researcher/anonymized-data`) | `403` — Role denied |
| | 3.9 | Attack | Horizontal IDOR (`dr_house` -> `dr_smith`'s `patient_jane`) | `403` — Not authorized |
| **4. Rate Limiting** | 4.1 | Attack | Account brute-force throttle after 5 failed logins (SR-C1) | `429` — Account throttled |
| | 4.2 | Attack | Credential stuffing with rotating usernames (IP limit 10/min, SR-E1) | `429` — IP rate limit |
| **5. Audit Chain** | 5.1 | Positive | Cryptographic hash-chain verification (`verify_log_chain()`) | Chain intact |

---

## Usage

Run all commands from the **project root** using the project's virtual environment.

### Full Demo (Recommended)
```bash
# Run all 5 sections automatically (self-hosted TLS + mTLS)
python -u scripts/attacker/run_demo.py

# Interactive mode: pause after each scenario (ideal for live presentation)
python -u scripts/attacker/run_demo.py --step