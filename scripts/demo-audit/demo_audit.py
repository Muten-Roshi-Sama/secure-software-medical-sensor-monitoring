"""Happy-path demo. Produces clean audit rows for the whole pipeline."""
import sys, time
from pathlib import Path
import requests, urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ROOT = Path(__file__).resolve().parents[2]
TLS_DIR = Path(os.getenv("HOSPITAL_TLS_DIR", ROOT / ".tls/mtls"))
CA = str(TLS_DIR / "ca.crt")
CERT = (str(TLS_DIR / "doctor.crt"), str(TLS_DIR / "doctor.key"))
BASE = os.getenv("HOSPITAL_PORTAL_URL", "https://localhost:8000")


def step(n, title):
    print(f"\n{'='*60}\n  {n}. {title}\n{'='*60}")

def login(user, pw):
    return requests.post(f"{PORTAL}/api/auth/login", json={"username": user, "password": pw}, verify=CA, cert=CERT)


def login_edge(user, pw):
    return requests.post(f"{INGEST}/api/auth/login",
                        json={"username": user, "password": pw},
                        verify=CA)                # patient login on TLS, no cert


def main():
    # sanity
    try:
        requests.get(f"{PORTAL}/", verify=CA, cert=CERT, timeout=2)
        requests.get(f"{INGEST}/", verify=CA, timeout=2)
        requests.get(f"{PHONE}/docs", timeout=2)
    except Exception as e:
        print(f"[!] One or more servers are not running: {e}")
        print("[!] You need: portal :8000, ingest :8443, phone :8001")
        sys.exit(1)

    # reset the DB
    print("[*] Resetting database...")
    requests.post(f"{PORTAL}/api/dev/reset", verify=CA, cert=CERT)
    time.sleep(0.3)

    # 1. sensor -> phone -> hospital
    step(1, "Sensor sends a reading (end-to-end pipeline)")
    counter = int(time.time())
    payload = generate_payload("sensor-abc-123", reading="HR:78", counter=counter)
    r = requests.post(f"{PHONE}/ble", json=payload, timeout=5)
    print(f"    phone relay -> {r.status_code}")
    print(f"    counter = {counter}")
    time.sleep(0.3)

    # 2. doctor login + read
    step(2, "Doctor logs in and reads patient_john")
    r = login("dr_smith", "password123")
    print(f"    login: {r.status_code}")
    token = r.json()["access_token"]
    dr = {"Authorization": f"Bearer {token}"}

    r = requests.get(f"{PORTAL}/api/doctor/patients", headers=dr, verify=CA, cert=CERT)
    patients = r.json()["patients"]
    john_id = next(p["id"] for p in patients if p["username"] == "patient_john")
    print(f"    doctor sees {len(patients)} patients")

    r = requests.get(f"{PORTAL}/api/doctor/patient/{john_id}/measurements", headers=dr, verify=CA, cert=CERT)
    print(f"    read patient_john measurements: {r.status_code} ({len(r.json()['measurements'])} records)")
    time.sleep(0.3)

    # step 3 — patient reads own data via the phone path (no client cert)
    step(3, "Patient reads own data via /me (phone path, no client cert)")
    r = login_edge("patient_john", "password123")
    pt = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = requests.get(f"{INGEST}/api/patient/me/measurements",
                    headers=pt, verify=CA)            # ← no cert
    print(f"    status: {r.status_code} ({len(r.json()['measurements'])} records)")

    # 4. researcher reads anonymized data
    step(4, "Researcher reads anonymized dataset")
    r = login("researcher_alice", "password123")
    rs = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = requests.get(f"{PORTAL}/api/researcher/anonymized-data", headers=rs, verify=CA, cert=CERT)
    print(f"    status: {r.status_code} ({r.json()['total_records']} records)")

    # 4 - tampered token
    step(4, "Tampered token")
    # A and Q differ in a significant bit even in the final base64url character.
    tampered = token[:-1] + ("A" if token[-1] != "A" else "Q")
    r = requests.get(f"{BASE}/api/doctor/patients",
                     headers={"Authorization": f"Bearer {tampered}"},
                     verify=CA, cert=CERT)
    print(f"    status={r.status_code}  (expect 401)")
    time.sleep(0.3)

    # 5 - failed login
    step(5, "Failed login: bad password")
    r = login("dr_smith", "wrongpassword")
    print(f"    status={r.status_code}  (expect 401)")
    time.sleep(0.3)

    # 6 - account throttle
    step(6, "Account throttle: 5 failures, then blocked")
    ghost = f"ghost_{int(time.time())}"
    for i in range(5):
        r = login(ghost, "guess")
        print(f"    attempt {i+1}: status={r.status_code}")
        time.sleep(0.15)
    r = login(ghost, "guess")
    print(f"    blocked:    status={r.status_code}  (expect 429)")

    print()
    print("=" * 60)
    print("  Done. Open http://localhost:9001/api/dev/audit")
    print("  (requires scripts/demo-audit/audit_proxy.py running)")
    print("=" * 60)


if __name__ == "__main__":
    main()
