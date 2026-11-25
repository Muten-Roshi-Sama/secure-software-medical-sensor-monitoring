
import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

import requests  # type: ignore[reportMissingModuleSource]
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.sensor.simulate_ingest import generate_payload, load_sensor_keys
from scripts.attacker.ui import CYAN, RED, YELLOW, GREEN, DemoTracker

SENSOR_UUID = "sensor-abc-123"


def _format_resp(resp: requests.Response) -> str:
    try:
        body = resp.json()
        detail = body.get("detail") or body.get("message") or str(body)
    except Exception:
        detail = resp.text.strip()[:80]
    return f"HTTP {resp.status_code} — {detail}"


def run_ingest_suite(
    tracker: DemoTracker,
    ingest_url: str,
    verify: str | bool = True,
    smartphone_url: str | None = None,
) -> None:
    endpoint = f"{ingest_url.rstrip('/')}/api/ingest"
    tracker.section(1, "BLE SENSOR -> UNTRUSTED SMARTPHONE -> HOSPITAL INGEST", endpoint)

    session = requests.Session()
    session.trust_env = False
    session.verify = verify

    # Monotonically increasing counter safe across repeated demo runs
    counter = int(time.time() * 10)
    keys = load_sensor_keys(SENSOR_UUID)

    
    counter += 1
    tracker.case_header(
        "1.1", "POSITIVE", "Legitimate encrypted & signed sensor reading",
        "Sensor signs (Ed25519) and encrypts (AES-256-GCM) 'HR:85'; smartphone relays opaque bytes.",
    )
    valid_payload = generate_payload(SENSOR_UUID, reading="HR:85", counter=counter)
    tracker.detail("Sensor UUID", SENSOR_UUID, CYAN)
    tracker.detail("Ciphertext (b64)", f"{valid_payload['ciphertext'][:36]}... (unreadable by phone)", CYAN)

    resp = session.post(endpoint, json=valid_payload, timeout=5)
    summary = _format_resp(resp)
    tracker.detail("Server response", summary, GREEN if resp.status_code == 200 else RED)
    tracker.record("INGEST", "Valid signed+encrypted reading", "POSITIVE", resp.status_code == 200, summary)

    # Optional: if live smartphone relay is running, also showcase /ble + /inspect
    if smartphone_url:
        try:
            counter += 1
            relay_payload = generate_payload(SENSOR_UUID, reading="HR:86", counter=counter)
            requests.post(f"{smartphone_url.rstrip('/')}/ble", json=relay_payload, timeout=5)
            insp = requests.get(f"{smartphone_url.rstrip('/')}/inspect", timeout=5).json()
            tracker.detail("Phone /inspect", f"Only sees ciphertext: {insp.get('ciphertext', '')[:28]}...", YELLOW)
        except Exception as exc:
            tracker.detail("Phone relay", f"Skipped ({exc})", YELLOW)

    
    counter += 1
    tracker.case_header(
        "1.2", "ATTACK", "Sensor Spoofing (Unknown sensor_uuid)",
        "Rogue BLE device injects fake measurement with unregistered UUID 'fake-sensor-999'.",
    )
    spoof_payload = generate_payload(SENSOR_UUID, reading="HR:210", counter=counter)
    spoof_payload["sensor_uuid"] = "fake-sensor-999"
    tracker.detail("Forged UUID", spoof_payload["sensor_uuid"], RED)

    resp = session.post(endpoint, json=spoof_payload, timeout=5)
    summary = _format_resp(resp)
    tracker.detail("Server response", summary, YELLOW)
    ok = resp.status_code == 403 and "Unauthorized sensor" in resp.text
    tracker.record("INGEST", "Unknown sensor spoofing", "ATTACK", ok, summary)

    
    counter += 1
    tracker.case_header(
        "1.3", "ATTACK", "Untrusted Smartphone Tampering (Bit-Flip in Ciphertext)",
        "Compromised smartphone modifies 1 byte of the encrypted BLE packet in transit (SR-A1).",
    )
    tampered = generate_payload(SENSOR_UUID, reading="HR:85", counter=counter)
    orig_ct = tampered["ciphertext"]
    raw_ct = bytearray(base64.b64decode(orig_ct))
    raw_ct[-1] ^= 0xFF
    tampered["ciphertext"] = base64.b64encode(raw_ct).decode("utf-8")

    tracker.detail("Original tail", f"...{orig_ct[-16:]}", CYAN)
    tracker.detail("Tampered tail", f"...{tampered['ciphertext'][-16:]} (last byte XOR 0xFF)", RED)

    resp = session.post(endpoint, json=tampered, timeout=5)
    summary = _format_resp(resp)
    tracker.detail("Server response", summary, YELLOW)
    ok = resp.status_code == 400 and "Decryption failed" in resp.text
    tracker.record("INGEST", "Smartphone ciphertext tampering", "ATTACK", ok, summary)

    
    counter += 1
    tracker.case_header(
        "1.4", "ATTACK", "Forged Ed25519 Signature (Insider with AES Key)",
        "Attacker steals symmetric AES key and encrypts fake 'HR:40', but lacks Ed25519 private key (SR-A2).",
    )
    aesgcm = AESGCM(bytes.fromhex(keys["aes_key_hex"]))
    inner_forged = {
        "reading": "HR:40",
        "counter": counter,
        "timestamp": int(time.time()),
        "signature": "00" * 64,
    }
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, json.dumps(inner_forged).encode("utf-8"), None)
    forged_payload = {
        "sensor_uuid": SENSOR_UUID,
        "nonce": base64.b64encode(nonce).decode("utf-8"),
        "ciphertext": base64.b64encode(ct).decode("utf-8"),
    }
    tracker.detail("Injected data", "reading='HR:40' (fake bradycardia), valid AES-GCM", RED)
    tracker.detail("Signature", "000000...000000 (forged 64-byte hex)", RED)

    resp = session.post(endpoint, json=forged_payload, timeout=5)
    summary = _format_resp(resp)
    tracker.detail("Server response", summary, YELLOW)
    ok = resp.status_code == 400 and "Invalid signature" in resp.text
    tracker.record("INGEST", "Stolen AES key + bad Ed25519 sig", "ATTACK", ok, summary)

    
    tracker.case_header(
        "1.5", "ATTACK", "Replay Attack (Re-sending Captured Valid Packet)",
        "Smartphone replays the exact valid packet from test 1.1 with the same monotonic counter.",
    )
    tracker.detail("Replayed counter", str(counter - 3), RED)

    resp = session.post(endpoint, json=valid_payload, timeout=5)
    summary = _format_resp(resp)
    tracker.detail("Server response", summary, YELLOW)
    ok = resp.status_code == 409 and "Replay detected" in resp.text
    tracker.record("INGEST", "Replay of valid BLE packet", "ATTACK", ok, summary)

    
    counter += 1
    tracker.case_header(
        "1.6", "ATTACK", "Delayed / Stale Packet (Timestamp 10 Minutes Old)",
        "Valid signature & fresh counter, but packet was held back > 5 min window.",
    )
    old_ts = int(time.time()) - 600
    stale_payload = generate_payload(SENSOR_UUID, reading="HR:85", counter=counter, timestamp=old_ts)
    tracker.detail("Packet timestamp", f"{old_ts} (600s in the past, limit=300s)", RED)

    resp = session.post(endpoint, json=stale_payload, timeout=5)
    summary = _format_resp(resp)
    tracker.detail("Server response", summary, YELLOW)
    ok = resp.status_code == 409 and "Message too old" in resp.text
    tracker.record("INGEST", "Stale timestamp (>5 min)", "ATTACK", ok, summary)
    session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run BLE/Smartphone Ingest attacker showcase.")
    parser.add_argument("--ingest-url", default="https://localhost:8443", help="Hospital ingest server URL")
    parser.add_argument("--ca-cert", default=str(ROOT_DIR / ".tls/mtls/ca.crt"), help="CA cert path (or 'none' for HTTP)")
    parser.add_argument("--smartphone-url", default=None, help="Optional running smartphone relay URL (e.g. http://127.0.0.1:8001)")
    parser.add_argument("--step", action="store_true", help="Pause after each scenario")
    args = parser.parse_args()

    verify_opt: str | bool = False if args.ca_cert.lower() == "none" else args.ca_cert
    tracker = DemoTracker(step_mode=args.step)
    tracker.banner("BLE SENSOR & SMARTPHONE INGEST — ATTACK SHOWCASE")
    run_ingest_suite(tracker, args.ingest_url, verify=verify_opt, smartphone_url=args.smartphone_url)
    sys.exit(tracker.print_summary())
# scripts/attacker/attack_ingest.py
"""
Visual positive & negative attack suite for the BLE Sensor -> Untrusted Smartphone
-> Hospital Edge Ingest server (/api/ingest).

Can be run via run_demo.py or standalone:
  python scripts/attacker/attack_ingest.py --ingest-url https://localhost:8443 --ca-cert .tls/mtls/ca.crt
"""