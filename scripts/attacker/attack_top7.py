# scripts/attacker/attack_top7.py
"""
Focused 7-attack showcase (SR-A7, SR-C1, SR-C3, SR-A2, SR-A1) mapped directly
to the project's Security Requirements and pytest suite.

Run via:
  python -u scripts/attacker/run_demo.py --suite top7 --step
"""

import base64
import json
import sys
import time
from pathlib import Path
from typing import Callable, Optional

import requests

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.hospital.config import LOGIN_FAILURE_THRESHOLD
from src.sensor.simulate_ingest import generate_payload
from scripts.attacker.ui import CYAN, GREEN, RED, YELLOW, DemoTracker

DOCTOR_SMITH = {"username": "dr_smith", "password": "password123"}
DOCTOR_HOUSE = {"username": "dr_house", "password": "password123"}
PATIENT_JOHN = {"username": "patient_john", "password": "password123"}
SENSOR_UUID = "sensor-abc-123"


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _format_resp(resp: requests.Response) -> str:
    try:
        body = resp.json()
        detail = body.get("detail") or body.get("message") or body.get("status") or str(body)
    except Exception:
        detail = resp.text.strip()[:80]
    return f"HTTP {resp.status_code} — {detail}"


def _make_session(ca_cert: str | bool, client_cert: tuple[str, str] | None) -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    s.verify = ca_cert
    s.cert = client_cert
    return s


def run_top7_suite(
    tracker: DemoTracker,
    hospital_url: str,
    ingest_url: str,
    certs_dir: Path,
    reset_limiter_fn: Optional[Callable[[], None]] = None,
) -> None:
    ca_crt = str(certs_dir / "ca.crt")
    doctor_cert = (str(certs_dir / "doctor.crt"), str(certs_dir / "doctor.key"))
    base = hospital_url.rstrip("/")
    ingest_ep = f"{ingest_url.rstrip('/')}/api/ingest"

    tracker.section(1, "TOP 7 RECOMMENDED SECURITY ATTACKS (POSITIVE & NEGATIVE)", f"{base}  &  {ingest_ep}")

    # ==================================================================
    # ATTACK #1 — mTLS Bypass (No Client Certificate) [SR-A7]
    # ==================================================================
    tracker.case_header(
        "#1 [SR-A7]", "ATTACK", "mTLS Bypass — Missing Client Certificate",
        "Baseline: doctor.crt succeeds (200). Attack: attacker connects with NO client cert -> instant TLS failure.",
    )
    with _make_session(ca_crt, doctor_cert) as s_ok:
        pos = s_ok.get(base, timeout=5)
    tracker.detail("Baseline (mTLS)", _format_resp(pos), GREEN if pos.status_code == 200 else RED)

    blocked, msg = False, ""
    with _make_session(ca_crt, None) as s_no_cert:
        try:
            r = s_no_cert.get(base, timeout=5)
            msg = f"Unexpectedly succeeded: {_format_resp(r)}"
        except requests.exceptions.RequestException as exc:
            blocked = True
            msg = f"TLS Handshake failed immediately ({type(exc).__name__})"
    tracker.detail("Attack (no cert)", msg, YELLOW if blocked else RED)
    tracker.record("SR-A7", "#1 mTLS bypass (no client cert)", "ATTACK", blocked and pos.status_code == 200, msg)

    with _make_session(ca_crt, doctor_cert) as s:
        # Log in patient_john once for Attacks #2 and #3
        login_john = s.post(f"{base}/api/auth/login", json=PATIENT_JOHN, timeout=5)
        john_token = login_john.json()["access_token"]

        # ==============================================================
        # ATTACK #2 — JWT Role Tampering (Payload Before / After) [SR-C1]
        # ==============================================================
        tracker.case_header(
            "#2 [SR-C1]", "ATTACK", "JWT Role Tampering (Modified Payload Without Secret Key)",
            "patient_john decodes his JWT, changes role to 'doctor', re-encodes payload -> signature invalid (401).",
        )
        header_b64, payload_b64, sig_b64 = john_token.split(".")
        orig_payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        tampered_payload = dict(orig_payload)
        tampered_payload["role"] = "doctor"

        new_payload_b64 = _b64url_encode(
            json.dumps(tampered_payload, separators=(",", ":")).encode("utf-8")
        )
        forged_token = f"{header_b64}.{new_payload_b64}.{sig_b64}"

        tracker.detail("Payload BEFORE", json.dumps(orig_payload), CYAN)
        tracker.detail("Payload AFTER", json.dumps(tampered_payload), RED)

        r = s.get(
            f"{base}/api/doctor/patients",
            headers={"Authorization": f"Bearer {forged_token}"},
            timeout=5,
        )
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        tracker.record("SR-C1", "#2 JWT role tampering", "ATTACK", r.status_code == 401, summary)

        # ==============================================================
        # ATTACK #3 — Patient -> Doctor Route (RBAC) [SR-C3]
        # ==============================================================
        tracker.case_header(
            "#3 [SR-C3]", "ATTACK", "Privilege Escalation — Patient Calls Doctor Route",
            "patient_john sends his valid (untampered) JWT to GET /api/doctor/patients -> clean 403.",
        )
        tracker.detail("Authenticated as", "patient_john (role=patient)", CYAN)
        tracker.detail("Target endpoint", "GET /api/doctor/patients", RED)

        r = s.get(
            f"{base}/api/doctor/patients",
            headers={"Authorization": f"Bearer {john_token}"},
            timeout=5,
        )
        summary = _format_resp(r)
        tracker.detail("Server response", summary, YELLOW)
        tracker.record("SR-C3", "#3 Patient -> doctor route", "ATTACK", r.status_code == 403, summary)

        # ==============================================================
        # ATTACK #4 — Wrong Doctor -> Unauthorized Patient (IDOR) [SR-C3]
        # ==============================================================
        tracker.case_header(
            "#4 [SR-C3]", "ATTACK", "Object-Level Authorization — Wrong Doctor Accesses Patient",
            "dr_smith sees patient_jane (200); dr_house tries to read patient_jane's measurements -> 403.",
        )
        smith_token = s.post(f"{base}/api/auth/login", json=DOCTOR_SMITH, timeout=5).json()["access_token"]
        house_token = s.post(f"{base}/api/auth/login", json=DOCTOR_HOUSE, timeout=5).json()["access_token"]

        smith_patients = s.get(
            f"{base}/api/doctor/patients",
            headers={"Authorization": f"Bearer {smith_token}"},
            timeout=5,
        ).json()["patients"]
        jane_id = next(p["id"] for p in smith_patients if p["username"] == "patient_jane")

        r_ok = s.get(
            f"{base}/api/doctor/patient/{jane_id}/measurements",
            headers={"Authorization": f"Bearer {smith_token}"},
            timeout=5,
        )
        r_atk = s.get(
            f"{base}/api/doctor/patient/{jane_id}/measurements",
            headers={"Authorization": f"Bearer {house_token}"},
            timeout=5,
        )
        summary = _format_resp(r_atk)
        tracker.detail("dr_smith (owner)", _format_resp(r_ok), GREEN if r_ok.status_code == 200 else RED)
        tracker.detail("dr_house (wrong)", f"GET /api/doctor/patient/{jane_id}/measurements -> {summary}", YELLOW)
        tracker.record("SR-C3", "#4 Wrong doctor -> patient (IDOR)", "ATTACK", r_ok.status_code == 200 and r_atk.status_code == 403, summary)

        # ==============================================================
        # ATTACK #5 — Password Brute Force (5 failures -> 429) [SR-C1]
        # ==============================================================
        if reset_limiter_fn:
            reset_limiter_fn()
        victim = f"brute_demo_{int(time.time())}"
        tracker.case_header(
            "#5 [SR-C1]", "ATTACK", f"Password Brute Force — Account Throttle ({LOGIN_FAILURE_THRESHOLD} failures -> 429)",
            f"Attacker sends {LOGIN_FAILURE_THRESHOLD} wrong passwords (401), then 6th is blocked by layered defense (429).",
        )
        attempts = []
        for i in range(LOGIN_FAILURE_THRESHOLD):
            resp_try = s.post(f"{base}/api/auth/login", json={"username": victim, "password": f"bad_{i}"}, timeout=5)
            attempts.append(str(resp_try.status_code))
        r_429 = s.post(f"{base}/api/auth/login", json={"username": victim, "password": "bad_final"}, timeout=5)
        summary = _format_resp(r_429)
        tracker.detail("Attempts 1..5", ", ".join(attempts), CYAN)
        tracker.detail("Attempt 6", summary, YELLOW)
        ok = r_429.status_code == 429 and "Too many failed attempts" in r_429.text
        tracker.record("SR-C1", "#5 Password brute force (5 -> 429)", "ATTACK", ok, summary)

    # ==================================================================
    # ATTACK #6 — Sensor Replay Attack [SR-A2]
    # ==================================================================
    counter = int(time.time() * 10) + 1
    with _make_session(ca_crt, None) as s_ing:
        tracker.case_header(
            "#6 [SR-A2]", "ATTACK", "BLE Sensor Replay Attack (Duplicate Monotonic Counter)",
            "Valid Ed25519+AES-GCM packet accepted once (200); smartphone replays exact same packet -> 409.",
        )
        valid_pkt = generate_payload(SENSOR_UUID, reading="HR:85", counter=counter)
        r_first = s_ing.post(ingest_ep, json=valid_pkt, timeout=5)
        r_replay = s_ing.post(ingest_ep, json=valid_pkt, timeout=5)
        summary = _format_resp(r_replay)
        tracker.detail("Packet counter", str(counter), CYAN)
        tracker.detail("1st send (valid)", _format_resp(r_first), GREEN if r_first.status_code == 200 else RED)
        tracker.detail("2nd send (replay)", summary, YELLOW)
        ok = r_first.status_code == 200 and r_replay.status_code == 409 and "Replay detected" in r_replay.text
        tracker.record("SR-A2", "#6 Sensor replay attack", "ATTACK", ok, summary)

        # ==============================================================
        # ATTACK #7 — Tampered Ciphertext (AES-GCM Tag Failure) [SR-A1]
        # ==============================================================
        counter += 1
        tracker.case_header(
            "#7 [SR-A1]", "ATTACK", "Tampered Ciphertext — AES-GCM Authentication Tag Fails",
            "Untrusted smartphone flips 1 byte in encrypted BLE payload -> AES-GCM rejects decryption (400).",
        )
        pkt = generate_payload(SENSOR_UUID, reading="HR:85", counter=counter)
        orig_ct = pkt["ciphertext"]
        raw_ct = bytearray(base64.b64decode(orig_ct))
        raw_ct[-1] ^= 0xFF
        pkt["ciphertext"] = base64.b64encode(raw_ct).decode("utf-8")

        tracker.detail("Ciphertext BEFORE", f"...{orig_ct[-18:]}", CYAN)
        tracker.detail("Ciphertext AFTER", f"...{pkt['ciphertext'][-18:]} (last byte XOR 0xFF)", RED)
        r_tamp = s_ing.post(ingest_ep, json=pkt, timeout=5)
        summary = _format_resp(r_tamp)
        tracker.detail("Server response", summary, YELLOW)
        ok = r_tamp.status_code == 400 and "Decryption failed" in r_tamp.text
        tracker.record("SR-A1", "#7 Tampered ciphertext (AES-GCM)", "ATTACK", ok, summary)