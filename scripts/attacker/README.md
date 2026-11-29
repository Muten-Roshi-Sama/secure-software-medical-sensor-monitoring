# Visual Security & Attacker Demo Scripts

This folder contains interactive attacker scripts designed to visually demonstrate **positive (legitimate) flows** and **negative (blocked attack) scenarios** across every security layer of the Remote Patient Monitoring System.

No external dependencies beyond the project's `requirements.txt` are required.

---

## Folder Structure

| File | Role |
| :--- | :--- |
| `run_demo.py` | **Main entry point.** Orchestrates all test suites (`top7`, `all`, `ingest`, `mtls`, `auth`, `ratelimit`), manages embedded TLS/mTLS servers in self-hosted mode (or connects to live servers), verifies the audit log hash chain, and prints the final scorecard. |
| `attack_top7.py` | **Top 7 SR Showcase (`--suite top7`).** Runs the 7 recommended high-impact visual attacks mapped directly to Security Requirements (`SR-A7`, `SR-C1`, `SR-C3`, `SR-A2`, `SR-A1`) alongside their legitimate baselines. |
| `attack_ingest.py` | **Section 1 — BLE Sensor & Smartphone Ingest.** Sends a valid AES-GCM + Ed25519 reading and executes 5 attacks against `/api/ingest` (can also be executed standalone). |
| `attack_hospital.py` | **Sections 2, 3 & 4 — Main Hospital Server.** Executes positive flows and attacks covering mTLS transport, JWT authentication & role tampering, RBAC/IDOR authorization, and brute-force rate limiting. |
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

## Top 7 Recommended Attacks (`--suite top7`)

Focused presentation mode mapping each live attack directly to a Security Requirement and an existing `pytest` test:

| # | SR | Attack Scenario | Visual Proof & Expected Result |
| :--- | :--- | :--- | :--- |
| **1** | `SR-A7` | **mTLS Bypass (No Client Cert)** | `doctor.crt` succeeds (`200`); attacker without a client cert fails immediately at TLS handshake. |
| **2** | `SR-C1` | **JWT Role Tampering** | Prints decoded `patient_john` payload **before** (`role: "patient"`) and **after** (`role: "doctor"`) $\rightarrow$ `401 Invalid token`. |
| **3** | `SR-C3` | **Patient $\rightarrow$ Doctor Route** | `patient_john` uses a valid patient JWT on `GET /api/doctor/patients` $\rightarrow$ `403 Operation not permitted for this role`. |
| **4** | `SR-C3` | **Wrong Doctor $\rightarrow$ Patient (IDOR)** | `dr_smith` reads `patient_jane` (`200`); `dr_house` requests the same patient $\rightarrow$ `403 Not authorized to view this patient.` |
| **5** | `SR-C1` | **Password Brute Force** | 5 wrong passwords return `401`; 6th attempt triggers account throttle $\rightarrow$ `429 Too many failed attempts`. |
| **6** | `SR-A2` | **BLE Sensor Replay Attack** | Valid Ed25519 + AES-GCM packet accepted once (`200`); replaying the exact packet $\rightarrow$ `409 Replay detected`. |
| **7** | `SR-A1` | **Tampered Ciphertext** | Flips 1 byte (`XOR 0xFF`) in encrypted BLE payload; AES-GCM auth tag fails $\rightarrow$ `400 Decryption failed`. |
| **5.1** | Audit | **Audit Log Hash Chain** | Verifies all logged actions and blocked attacks form an untampered cryptographic hash chain. |

---

## Full Suite Scenarios (`--suite all` — 5 Positive Flows / 19 Attacks)

| Section | ID | Type | Scenario | Expected Result |
| :--- | :--- | :--- | :--- | :--- |
| **1. Ingest** (`/api/ingest`) | 1.1 | Positive | Valid AES-256-GCM encrypted & Ed25519 signed reading (`HR:85`) | `200 OK` — Ingested |
| | 1.2 | Attack | Unknown sensor UUID spoofing (`fake-sensor-999`) | `403` — Unauthorized sensor |
| | 1.3 | Attack | Untrusted smartphone ciphertext bit-flip tampering (`SR-A1`) | `400` — Decryption failed |
| | 1.4 | Attack | Insider with stolen AES key + forged Ed25519 signature (`SR-A2`) | `400` — Invalid signature |
| | 1.5 | Attack | Replay of a previously accepted packet (same monotonic counter, `SR-A2`) | `409` — Replay detected |
| | 1.6 | Attack | Delayed / stale packet (timestamp 10 min old, limit 5 min) | `409` — Message too old |
| **2. mTLS** (Main Server) | 2.1 | Positive | Mutual TLS handshake with trusted `doctor.crt` | `200 OK` — Healthy |
| | 2.2 | Attack | Missing client certificate — mTLS bypass (`SR-A7`) | TLS handshake rejected |
| | 2.3 | Attack | Client certificate signed by a rogue/untrusted CA | TLS handshake rejected |
| | 2.4 | Attack | Server-only certificate (`hospital.crt`) misused as client | TLS handshake rejected |
| | 2.5 | Attack | Hostname mismatch (`127.0.0.1` vs certificate SAN `localhost`) | `SSLError` on client |
| **3. Auth, JWT & RBAC/IDOR** | 3.1 | Positive | `dr_smith` logs in and reads assigned patients | `200 OK` |
| | 3.2 | Positive | `researcher_alice` logs in and reads anonymized dataset | `200 OK` |
| | 3.3 | Attack | Valid mTLS cert with missing JWT `Authorization` header | `401` — Not authenticated |
| | 3.4 | Attack | JWT role tampering (`patient_john` edits `role` to `doctor`, `SR-C1`) | `401` — Invalid token |
| | 3.5 | Attack | Replaying an expired JWT access token | `401` — Token expired |
| | 3.6 | Attack | Token type confusion (refresh token sent as access token) | `401` — Invalid token type |
| | 3.7 | Attack | Privilege escalation: `patient_john` $\rightarrow$ `/api/doctor/patients` (`SR-C3`) | `403` — Role denied |
| | 3.8 | Attack | Vertical escalation: `researcher_alice` $\rightarrow$ `/api/doctor/patients` | `403` — Role denied |
| | 3.9 | Attack | Cross-role access: `dr_smith` $\rightarrow$ `/api/researcher/anonymized-data` | `403` — Role denied |
| | 3.10 | Attack | Horizontal IDOR: `dr_house` $\rightarrow$ `dr_smith`'s `patient_jane` (`SR-C3`) | `403` — Not authorized |
| **4. Rate Limiting** | 4.1 | Attack | Account brute-force throttle after 5 failed logins (`SR-C1`) | `429` — Account throttled |
| | 4.2 | Attack | Credential stuffing with rotating usernames (IP limit 10/min, `SR-E1`) | `429` — IP rate limit |
| **5. Audit Chain** | 5.1 | Positive | Cryptographic hash-chain verification (`verify_log_chain()`) | Chain intact |

---

## Usage

Run all commands from the **project root** using the project's virtual environment.

### Teacher Presentation — Top 7 Attacks (Recommended)
```bash
# Run the 7 recommended SR attacks automatically (self-hosted TLS + mTLS)
python -u scripts/attacker/run_demo.py --suite top7

# Interactive mode: pause after each attack to explain live
python -u scripts/attacker/run_demo.py --suite top7 --step