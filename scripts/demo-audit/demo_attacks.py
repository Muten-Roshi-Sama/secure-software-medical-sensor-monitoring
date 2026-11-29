"""Runs the main attacks. Each one produces a RED audit row."""
import os
import sys, time, base64, json
from pathlib import Path
import requests, urllib3


urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ROOT = Path(__file__).resolve().parents[2]

TLS_DIR = Path(os.getenv("HOSPITAL_TLS_DIR", str(ROOT / ".tls/mtls")))
CA = str(TLS_DIR / "ca.crt")
CERT = (str(TLS_DIR / "doctor.crt"), str(TLS_DIR / "doctor.key"))
PORTAL = os.getenv("HOSPITAL_PORTAL_URL", "https://localhost:8000")
INGEST = os.getenv("HOSPITAL_INGEST_URL", "https://localhost:8443")

sys.path.insert(0, str(ROOT))
from src.sensor.simulate_ingest import generate_payload


def step(n, title):
    print(f"\n{'='*60}\n  ATTACK {n}: {title}\n{'='*60}")


def login(user, pw):
    return requests.post(f"{PORTAL}/api/auth/login",
                         json={"username": user, "password": pw},
                         verify=CA, cert=CERT)


def get_token(user, pw):
    """Helper that fails loudly instead of throwing KeyError."""
    r = login(user, pw)
    if r.status_code != 200:
        raise RuntimeError(f"Login for {user} returned {r.status_code}: {r.text}")
    return r.json()["access_token"]


def main():
    try:
        requests.get(f"{PORTAL}/", verify=CA, cert=CERT, timeout=2)
        requests.get(f"{INGEST}/", verify=CA, timeout=2)
    except Exception as e:
        print(f"[!] Servers not reachable: {e}")
        sys.exit(1)

    # 1. mTLS bypass
    step(1, "mTLS bypass (no client cert)")
    try:
        requests.get(f"{PORTAL}/", verify=CA, timeout=3)
        print("  [!] Server let us in without a cert — that's a bug!")
    except (requests.exceptions.SSLError, requests.exceptions.ConnectionError):
        print("  [✓] Connection dropped at TLS handshake.")
        print("  [i] This attack never reaches HTTP, so it does NOT appear in the audit log.")

    # 2. wrong password
    step(2, "Wrong password (1 failure)")
    r = login("dr_smith", "wrongpassword")
    print(f"  status: {r.status_code}  (expect 401)")

    # 3. tampered JWT
    step(3, "JWT tampering (patient → doctor role)")
    token = get_token("patient_john", "password123")
    parts = token.split(".")
    payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    payload["role"] = "doctor"
    parts[1] = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    fake = ".".join(parts)
    r = requests.get(f"{PORTAL}/api/doctor/patients",
                     headers={"Authorization": f"Bearer {fake}"},
                     verify=CA, cert=CERT)
    print(f"  status: {r.status_code}  (expect 401)")

    # 4. patient -> doctor route
    step(4, "Patient hits doctor-only route with a valid token")
    token = get_token("patient_john", "password123")
    r = requests.get(f"{PORTAL}/api/doctor/patients",
                     headers={"Authorization": f"Bearer {token}"},
                     verify=CA, cert=CERT)
    print(f"  status: {r.status_code}  (expect 403)")

    # 4b. Patient tries to reach the portal from the edge API's TLS session
    step("4b", "Patient token from edge API → portal doctor route")
    edge_login = requests.post(f"{INGEST}/api/auth/login",
                            json={"username": "patient_john", "password": "password123"},
                            verify=CA)      # no cert
    edge_token = edge_login.json()["access_token"]
    r = requests.get(f"{PORTAL}/api/doctor/patients",
                    headers={"Authorization": f"Bearer {edge_token}"},
                    verify=CA, cert=CERT)     # still needs doctor cert to reach portal
    print(f"  status: {r.status_code}  (expect 403 — RoleChecker)")


    # 5. wrong doctor -> wrong patient
    step(5, "Dr. House reads patient_jane (not assigned)")
    house = {"Authorization": f"Bearer {get_token('dr_house', 'password123')}"}
    smith = {"Authorization": f"Bearer {get_token('dr_smith', 'password123')}"}
    r = requests.get(f"{PORTAL}/api/doctor/patients", headers=smith, verify=CA, cert=CERT)
    jane_id = next(p["id"] for p in r.json()["patients"] if p["username"] == "patient_jane")
    r = requests.get(f"{PORTAL}/api/doctor/patient/{jane_id}/measurements",
                     headers=house, verify=CA, cert=CERT)
    print(f"  status: {r.status_code}  (expect 403)")

    # 6. unknown sensor
    step(6, "Unknown sensor tries to send data")
    payload = generate_payload("sensor-abc-123", reading="HR:85", counter=int(time.time()) + 100)
    payload["sensor_uuid"] = "sensor-not-registered"
    r = requests.post(f"{INGEST}/api/ingest", json=payload, verify=CA)
    print(f"  status: {r.status_code}  (expect 403)")

    # 7. sensor replay
    step(7, "Sensor replay (send the same message twice)")
    payload = generate_payload("sensor-abc-123", reading="HR:85", counter=int(time.time()) + 200)
    r1 = requests.post(f"{INGEST}/api/ingest", json=payload, verify=CA)
    print(f"  first send:  {r1.status_code}  (expect 200)")
    r2 = requests.post(f"{INGEST}/api/ingest", json=payload, verify=CA)
    print(f"  replay:      {r2.status_code}  (expect 409)")

    # 8. tampered ciphertext
    step(8, "Tampered ciphertext (flip one byte)")
    payload = generate_payload("sensor-abc-123", reading="HR:40", counter=int(time.time()) + 300)
    raw = bytearray(base64.b64decode(payload["ciphertext"]))
    raw[-1] ^= 0xFF
    payload["ciphertext"] = base64.b64encode(raw).decode()
    r = requests.post(f"{INGEST}/api/ingest", json=payload, verify=CA)
    print(f"  status: {r.status_code}  (expect 400)")

    # 9. brute force (LAST — burns the IP rate limit for 60s)
    step(9, "Brute force: 6 wrong passwords on a fresh account")
    print("  [i] This attack exhausts the 10/min IP login budget.")
    victim = f"victim_{int(time.time())}"
    for i in range(6):
        r = login(victim, "wrong")
        status = r.status_code
        print(f"  attempt {i+1}: {status}")
        if status == 429:
            detail = r.json().get("detail", "").lower()
            if "failed attempts" in detail or "too many failed" in detail:
                print("  [✓] Blocked by ACCOUNT throttle (5 failures / 15 min).")
            else:
                print("  [✓] Blocked by IP rate limit (10 logins / min).")
                print("      (Earlier attacks consumed part of the IP budget.)")
            break
        time.sleep(0.1)

    print(f"\n{'='*60}")
    print("  DONE. Open http://localhost:9001/api/dev/audit")
    print("  You should see ~10 RED rows (denied / failure) — one per attack.")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()