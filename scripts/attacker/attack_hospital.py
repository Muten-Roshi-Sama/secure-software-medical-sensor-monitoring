# scripts/attacker/attack_hospital.py
"""
Visual positive & negative attack suite for the main Hospital Server:
  - Section 2: mTLS Transport Security (client/server cert validation)
  - Section 3: Authentication, JWT Integrity & RBAC / IDOR Authorization
  - Section 4: Brute-Force Protection (Account Throttle + IP Rate Limiting)
"""

import base64
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

import jwt
import requests

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.hospital.config import (
    JWT_ALGORITHM,
    JWT_SECRET_KEY,
    LOGIN_FAILURE_THRESHOLD,
    RATE_LIMIT_LOGIN_PER_IP,
)
from scripts.attacker.ui import CYAN, GREEN, RED, YELLOW, DemoTracker

DOCTOR_SMITH = {"username": "dr_smith", "password": "password123"}
DOCTOR_HOUSE = {"username": "dr_house", "password": "password123"}
PATIENT_JOHN = {"username": "patient_john", "password": "password123"}
RESEARCHER_ALICE = {"username": "researcher_alice", "password": "password123"}


def _format_resp(resp: requests.Response) -> str:
    try:
        body = resp.json()
        detail = body.get("detail") or body.get("error") or body.get("status") or str(body)
    except Exception:
        detail = resp.text.strip()[:80]
    return f"HTTP {resp.status_code} — {detail}"


def _make_session(ca_cert: str | bool, client_cert: tuple[str, str] | None) -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    s.verify = ca_cert
    s.cert = client_cert
    return s


def run_mtls_suite(
    tracker: DemoTracker,
    hospital_url: str,
    certs_dir: Path,
    untrusted_certs_dir: Path,
) -> None:
    tracker.section(2, "mTLS TRANSPORT SECURITY (MAIN HOSPITAL SERVER)", hospital_url)

    ca_crt = str(certs_dir / "ca.crt")
    doctor_cert = (str(certs_dir / "doctor.crt"), str(certs_dir / "doctor.key"))
    untrusted_doc_cert = (str(untrusted_certs_dir / "doctor.crt"), str(untrusted_certs_dir / "doctor.key"))
    server_only_cert = (str(certs_dir / "hospital.crt"), str(certs_dir / "hospital.key"))

    # 2.1 POSITIVE — Trusted Doctor mTLS connection
    tracker.case_header(
        "2.1", "POSITIVE", "Mutual TLS with Trusted Doctor Client Certificate",
        "Hospital verifies doctor.crt against Hospital CA; doctor verifies hospital.crt.",
    )
    with _make_session(ca_crt, doctor_cert) as s:
        resp = s.get(hospital_url, timeout=5)
    summary = _format_resp(resp)
    tracker.detail("Client cert", "doctor.crt (signed by trusted Hospital CA)", CYAN)
    tracker.detail("Server response", summary, GREEN if resp.status_code == 200 else RED)
    tracker.record("mTLS", "Valid mutual TLS handshake", "POSITIVE", resp.status_code == 200, summary)

    # 2.2 ATTACK — Untrusted smartphone / attacker connects with NO client cert [SR-A7]
    tracker.case_header(
        "2.2", "ATTACK", "Missing Client Certificate — mTLS Bypass (SR-A7)",
        "Untrusted smartphone attempts to connect directly to the mTLS Hospital API without a cert.",
    )
    blocked, msg = False, ""
    with _make_session(ca_crt, None) as s:
        try:
            r = s.get(hospital_url, timeout=5)
            msg = f"Unexpectedly succeeded: {_format_resp(r)}"
        except requests.exceptions.RequestException as exc:
            blocked = True
            msg = f"TLS Handshake rejected ({type(exc).__name__})"
    tracker.detail("Result", msg, YELLOW if blocked else RED)
    tracker.record("mTLS", "No client certificate rejected (SR-A7)", "ATTACK", blocked, msg)

    # 2.3 ATTACK — Rogue self-signed / untrusted CA client certificate
    tracker.case_header(
        "2.3", "ATTACK", "Untrusted Client Certificate (Attacker Rogue CA)",
        "Attacker generates their own CA and doctor.crt to impersonate a doctor.",
    )
    blocked, msg = False, ""
    with _make_session(ca_crt, untrusted_doc_cert) as s:
        try:
            r = s.get(hospital_url, timeout=5)
            msg = f"Unexpectedly succeeded: {_format_resp(r)}"
        except requests.exceptions.RequestException as exc:
            blocked = True
            msg = f"TLS Handshake rejected ({type(exc).__name__})"
    tracker.detail("Result", msg, YELLOW if blocked else RED)
    tracker.record("mTLS", "Untrusted CA client cert rejected", "ATTACK", blocked, msg)

    # 2.4 ATTACK — Wrong Extended Key Usage (server-only cert presented as client)
    tracker.case_header(
        "2.4", "ATTACK", "Certificate Misuse (Server-Only Cert Used as Client)",
        "Attacker presents hospital.crt (serverAuth only) to authenticate as a client.",
    )
    blocked, msg = False, ""
    with _make_session(ca_crt, server_only_cert) as s:
        try:
            r = s.get(hospital_url, timeout=5)
            msg = f"Unexpectedly succeeded: {_format_resp(r)}"
        except requests.exceptions.RequestException as exc:
            blocked = True
            msg = f"TLS Handshake rejected ({type(exc).__name__})"
    tracker.detail("Result", msg, YELLOW if blocked else RED)
    tracker.record("mTLS", "Server-only cert rejected as client", "ATTACK", blocked, msg)

    # 2.5 ATTACK — MITM / Hostname Mismatch (127.0.0.1 vs SAN=localhost)
    tracker.case_header(
        "2.5", "ATTACK", "Hostname Mismatch / MITM Check (127.0.0.1 vs localhost)",
        "Client refuses connection when server hostname does not match certificate SAN.",
    )
    wrong_host_url = hospital_url.replace("localhost", "127.0.0.1")
    blocked, msg = False, ""
    with _make_session(ca_crt, doctor_cert) as s:
        try:
            r = s.get(wrong_host_url, timeout=5)
            msg = f"Unexpectedly succeeded: {_format_resp(r)}"
        except requests.exceptions.SSLError:
            blocked = True
            msg = "SSLError — IP/hostname mismatch rejected by client"
    tracker.detail("Attempted URL", wrong_host_url, RED)
    tracker.detail("Result", msg, YELLOW if blocked else RED)
    tracker.record("mTLS", "Wrong hostname rejected by client", "ATTACK", blocked, msg)


def run_auth_rbac_suite(
    tracker: DemoTracker,
    hospital_url: str,
    ca_cert: str | bool,
    client_cert: tuple[str, str] | None,
) -> None:
    tracker.section(3, "AUTHENTICATION, JWT INTEGRITY & RBAC / IDOR", hospital_url)
    base = hospital_url.rstrip("/")

    with _make_session(ca_cert, client_cert) as s:
        # 3.1 POSITIVE — Valid login + doctor reads own patients
        tracker.case_header(
            "3.1", "POSITIVE", "Authenticated Doctor Reads Assigned Patients",
            "dr_smith logs in, receives JWT access token, and accesses /api/doctor/patients.",
        )
        login_smith = s.post(f"{base}/api/auth/login", json=DOCTOR_SMITH, timeout=5)
        smith_access = login_smith.json()["access_token"]
        smith_refresh = login_smith.json()["refresh_token"]
        smith_headers = {"Authorization": f"Bearer {smith_access}"}

        patients_resp = s.get(f"{base}/api/doctor/patients", headers=smith_headers, timeout=5)
        patients = patients_resp.json().get("patients", []) if patients_resp.status_code == 200 else []
        summary = f"HTTP {patients_resp.status_code} — {len(patients)} assigned patients returned"
        tracker.detail("User", "dr_smith (role=doctor)", CYAN)
        tracker.detail("Server response", summary, GREEN if patients_resp.status_code == 200 else RED)
        tracker.record("AUTH/RBAC", "Doctor reads own patients", "POSITIVE", patients_resp.status_code == 200, summary)

        # 3.2 POSITIVE — Researcher reads anonymized data
        tracker.case_header(
            "3.2", "POSITIVE", "Authenticated Researcher Reads Anonymized Dataset",
            "researcher_alice logs in and accesses /api/researcher/anonymized-data.",
        )
        login_alice = s.post(f"{base}/api/auth/login", json=RESEARCHER_ALICE, timeout=5)
        alice_headers = {"Authorization": f"Bearer {login_alice.json()['access_token']}"}
        anon_resp = s.get(f"{base}/api/researcher/anonymized-data", headers=alice_headers, timeout=5)
        summary = _format_resp(anon_resp)
        tracker.detail("Server response", summary, GREEN if anon_resp.status_code == 200 else RED)
        tracker.record("AUTH/RBAC", "Researcher reads anonymized data", "POSITIVE", anon_resp.status_code == 200, summary)

        # 3.3 ATTACK — Valid mTLS cert but NO JWT token
        tracker.case_header(
            "3.3", "ATTACK", "Missing JWT Token (mTLS Does Not Bypass Login)",
            "Client holds a valid mTLS cert but sends no Authorization header.",
        )
        r = s.get(f"{base}/api/doctor/patients", timeout=5)
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        tracker.record("AUTH/RBAC", "Missing JWT token rejected", "ATTACK", r.status_code == 401, summary)

        # 3.4 ATTACK — JWT Role Tampering (show payload before/after -> 401) [SR-C1]
        tracker.case_header(
            "3.4", "ATTACK", "JWT Role Tampering — Payload Before/After (SR-C1)",
            "patient_john decodes JWT payload, edits role to 'doctor', keeps old signature -> 401.",
        )
        login_john = s.post(f"{base}/api/auth/login", json=PATIENT_JOHN, timeout=5)
        john_access = login_john.json()["access_token"]
        john_headers = {"Authorization": f"Bearer {john_access}"}

        h_b64, p_b64, sig_b64 = john_access.split(".")
        orig_payload = json.loads(
            base64.urlsafe_b64decode(p_b64 + "=" * (-len(p_b64) % 4)).decode("utf-8")
        )
        tampered_payload = {**orig_payload, "role": "doctor"}
        new_p_b64 = base64.urlsafe_b64encode(
            json.dumps(tampered_payload, separators=(",", ":")).encode("utf-8")
        ).rstrip(b"=").decode("ascii")
        tampered_tok = f"{h_b64}.{new_p_b64}.{sig_b64}"

        tracker.detail("Payload BEFORE", json.dumps(orig_payload), CYAN)
        tracker.detail("Payload AFTER", json.dumps(tampered_payload), RED)
        r = s.get(f"{base}/api/doctor/patients", headers={"Authorization": f"Bearer {tampered_tok}"}, timeout=5)
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        tracker.record("AUTH/RBAC", "JWT role tampering rejected (SR-C1)", "ATTACK", r.status_code == 401, summary)

        # 3.5 ATTACK — Expired JWT token
        tracker.case_header(
            "3.5", "ATTACK", "Expired JWT Replay",
            "Attacker replays an access token whose 'exp' claim is 10 minutes in the past.",
        )
        smith_uid = jwt.decode(smith_access, options={"verify_signature": False})["user_id"]
        expired_tok = jwt.encode(
            {"user_id": smith_uid, "type": "access", "exp": datetime.now(timezone.utc) - timedelta(minutes=10)},
            JWT_SECRET_KEY,
            algorithm=JWT_ALGORITHM,
        )
        r = s.get(f"{base}/api/doctor/patients", headers={"Authorization": f"Bearer {expired_tok}"}, timeout=5)
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        ok = r.status_code == 401 and "expired" in r.text.lower()
        tracker.record("AUTH/RBAC", "Expired JWT rejected", "ATTACK", ok, summary)

        # 3.6 ATTACK — Token type confusion (refresh token used as access token)
        tracker.case_header(
            "3.6", "ATTACK", "JWT Type Confusion (Refresh Token Used as Access Token)",
            "Attacker submits a refresh_token as Bearer token on a protected API route.",
        )
        r = s.get(f"{base}/api/doctor/patients", headers={"Authorization": f"Bearer {smith_refresh}"}, timeout=5)
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        ok = r.status_code == 401 and "Invalid token type" in r.text
        tracker.record("AUTH/RBAC", "Refresh token rejected as access", "ATTACK", ok, summary)

        # 3.7 ATTACK — Patient -> Doctor route [SR-C3]
        tracker.case_header(
            "3.7", "ATTACK", "Privilege Escalation — Patient Calls Doctor Route (SR-C3)",
            "patient_john uses a valid patient JWT to request /api/doctor/patients -> 403.",
        )
        r = s.get(f"{base}/api/doctor/patients", headers=john_headers, timeout=5)
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        tracker.record("AUTH/RBAC", "Patient blocked from doctor API (SR-C3)", "ATTACK", r.status_code == 403, summary)

        # 3.8 ATTACK — Role-Based Access Control (Researcher -> Doctor route)
        tracker.case_header(
            "3.8", "ATTACK", "Vertical Privilege Escalation (Researcher -> Doctor Route)",
            "researcher_alice attempts to read raw patient identities via /api/doctor/patients.",
        )
        r = s.get(f"{base}/api/doctor/patients", headers=alice_headers, timeout=5)
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        tracker.record("AUTH/RBAC", "Researcher blocked from doctor API", "ATTACK", r.status_code == 403, summary)

        # 3.9 ATTACK — Role-Based Access Control (Doctor -> Researcher route)
        tracker.case_header(
            "3.9", "ATTACK", "Cross-Role Violation (Doctor -> Researcher Route)",
            "dr_smith attempts to query /api/researcher/anonymized-data.",
        )
        r = s.get(f"{base}/api/researcher/anonymized-data", headers=smith_headers, timeout=5)
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        tracker.record("AUTH/RBAC", "Doctor blocked from researcher API", "ATTACK", r.status_code == 403, summary)

        # 3.10 ATTACK — Horizontal Privilege Escalation / IDOR (dr_house -> dr_smith's patient_jane) [SR-C3]
        tracker.case_header(
            "3.10", "ATTACK", "Horizontal Privilege Escalation / IDOR — Wrong Doctor (SR-C3)",
            "dr_house attempts to read measurements of patient_jane (assigned only to dr_smith).",
        )
        login_house = s.post(f"{base}/api/auth/login", json=DOCTOR_HOUSE, timeout=5)
        house_headers = {"Authorization": f"Bearer {login_house.json()['access_token']}"}
        jane_id = next((p["id"] for p in patients if p["username"] == "patient_jane"), None)
        if jane_id is not None:
            r = s.get(f"{base}/api/doctor/patient/{jane_id}/measurements", headers=house_headers, timeout=5)
            summary = _format_resp(r)
            tracker.detail("Target patient", f"patient_jane (id={jane_id})", RED)
            tracker.detail("Server response", summary, YELLOW)
            tracker.record("AUTH/RBAC", "IDOR: dr_house -> patient_jane (SR-C3)", "ATTACK", r.status_code == 403, summary)
        else:
            tracker.record("AUTH/RBAC", "IDOR: dr_house -> patient_jane (SR-C3)", "ATTACK", False, "patient_jane not found in DB")


def run_ratelimit_suite(
    tracker: DemoTracker,
    hospital_url: str,
    ca_cert: str | bool,
    client_cert: tuple[str, str] | None,
    reset_limiter_fn: Optional[Callable[[], None]] = None,
) -> None:
    tracker.section(4, "BRUTE-FORCE PROTECTION (ACCOUNT THROTTLE + IP RATE LIMIT)", hospital_url)
    base = hospital_url.rstrip("/")

    with _make_session(ca_cert, client_cert) as s:
        # 4.1 ATTACK — Account-level brute-force throttle (SR-C1)
        if reset_limiter_fn:
            reset_limiter_fn()
        target_user = f"victim_demo_{int(time.time())}"
        tracker.case_header(
            "4.1", "ATTACK", f"Credential Brute-Force — Account Throttle (Threshold={LOGIN_FAILURE_THRESHOLD}, SR-C1)",
            f"Attacker sends {LOGIN_FAILURE_THRESHOLD} bad passwords for '{target_user}', then tries a {LOGIN_FAILURE_THRESHOLD + 1}th.",
        )
        statuses = []
        for i in range(LOGIN_FAILURE_THRESHOLD):
            r = s.post(f"{base}/api/auth/login", json={"username": target_user, "password": f"guess_{i}"}, timeout=5)
            statuses.append(str(r.status_code))
        r_blocked = s.post(f"{base}/api/auth/login", json={"username": target_user, "password": "guess_final"}, timeout=5)
        summary = _format_resp(r_blocked)
        tracker.detail("First attempts", ", ".join(statuses) + " (rejected as 401)", CYAN)
        tracker.detail("Next attempt", summary, YELLOW)
        ok = r_blocked.status_code == 429 and "Too many failed attempts" in r_blocked.text
        tracker.record("RATELIMIT", "Account throttle blocks brute-force (SR-C1)", "ATTACK", ok, summary)

        # 4.2 ATTACK — IP-level rate limit (SR-E1) with rotating usernames (credential stuffing)
        if reset_limiter_fn:
            reset_limiter_fn()
        tracker.case_header(
            "4.2", "ATTACK", f"Credential Stuffing — IP Rate Limit ({RATE_LIMIT_LOGIN_PER_IP} req/min, SR-E1)",
            "Attacker rotates usernames to evade account throttle; IP layer stops the flood.",
        )
        hit_429 = None
        for i in range(RATE_LIMIT_LOGIN_PER_IP + 2):
            r = s.post(
                f"{base}/api/auth/login",
                json={"username": f"ip_stuff_{int(time.time())}_{i}", "password": "wrong"},
                timeout=5,
            )
            if r.status_code == 429:
                hit_429 = (i + 1, r)
                break
        if hit_429:
            attempt_no, r_ip = hit_429
            summary = f"Blocked at request #{attempt_no}: {_format_resp(r_ip)}"
            ok = "Rate limit exceeded" in r_ip.text
        else:
            summary = "Did not trigger 429"
            ok = False
        tracker.detail("Server response", summary, YELLOW if ok else RED)
        tracker.record("RATELIMIT", "IP rate limit stops stuffing (SR-E1)", "ATTACK", ok, summary)