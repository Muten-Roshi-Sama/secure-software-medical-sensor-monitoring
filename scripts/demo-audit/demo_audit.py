"""Happy-path demo. Produces clean audit rows for the whole pipeline."""
import os
import sys, time
from pathlib import Path
import requests, urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ROOT = Path(__file__).resolve().parents[2]
TLS_DIR = Path(os.getenv("HOSPITAL_TLS_DIR", str(ROOT / ".tls/mtls")))
CA = str(TLS_DIR / "ca.crt")
CERT = (str(TLS_DIR / "doctor.crt"), str(TLS_DIR / "doctor.key"))
PORTAL = os.getenv("HOSPITAL_PORTAL_URL", "https://localhost:8000")
INGEST = os.getenv("HOSPITAL_INGEST_URL", "https://localhost:8443")
PHONE  = os.getenv("HOSPITAL_PHONE_URL",  "http://localhost:8001")

sys.path.insert(0, str(ROOT))
from src.sensor.simulate_ingest import generate_payload


def step(n, title):
    print(f"\n{'='*60}\n  {n}. {title}\n{'='*60}")

def login(user, pw):
    return requests.post(f"{PORTAL}/api/auth/login",
                         json={"username": user, "password": pw},
                         verify=CA, cert=CERT)

def login_edge(user, pw):
    return requests.post(f"{INGEST}/api/auth/login",
                         json={"username": user, "password": pw},
                         verify=CA)  # no client cert


def main():
    try:
        requests.get(f"{PORTAL}/", verify=CA, cert=CERT, timeout=2)
        requests.get(f"{INGEST}/", verify=CA, timeout=2)
        requests.get(f"{PHONE}/docs", timeout=2)
    except Exception as e:
        print(f"[!] Servers unreachable: {e}")
        sys.exit(1)

    print("[*] Resetting database...")
    requests.post(f"{PORTAL}/api/dev/reset", verify=CA, cert=CERT)
    time.sleep(0.3)

    # 1. Sensor -> phone -> hospital
    step(1, "Sensor sends a reading (end-to-end pipeline)")
    counter = int(time.time())
    payload = generate_payload("sensor-abc-123", reading="HR:78", counter=counter)
    r = requests.post(f"{PHONE}/ble", json=payload, timeout=5)
    print(f"    phone relay -> {r.status_code}")
    print(f"    counter = {counter}")
    time.sleep(0.3)

    # 2. Doctor reads
    step(2, "Doctor logs in and reads patient_john")
    r = login("dr_smith", "password123")
    print(f"    login: {r.status_code}")
    token = r.json()["access_token"]
    dr = {"Authorization": f"Bearer {token}"}
    r = requests.get(f"{PORTAL}/api/doctor/patients", headers=dr, verify=CA, cert=CERT)
    patients = r.json()["patients"]
    john_id = next(p["id"] for p in patients if p["username"] == "patient_john")
    print(f"    doctor sees {len(patients)} patients")
    r = requests.get(f"{PORTAL}/api/doctor/patient/{john_id}/measurements",
                     headers=dr, verify=CA, cert=CERT)
    print(f"    read patient_john: {r.status_code} ({len(r.json()['measurements'])} records)")
    time.sleep(0.3)

    # 3. Patient reads via TLS edge
    step(3, "Patient reads own data via /me (phone path, no client cert)")
    r = login_edge("patient_john", "password123")
    pt = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = requests.get(f"{INGEST}/api/patient/me/measurements", headers=pt, verify=CA)
    print(f"    status: {r.status_code} ({len(r.json()['measurements'])} records)")
    time.sleep(0.3)

    # 4. Researcher reads anonymized
    step(4, "Researcher reads anonymized dataset")
    r = login("researcher_alice", "password123")
    rs = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = requests.get(f"{PORTAL}/api/researcher/anonymized-data", headers=rs, verify=CA, cert=CERT)
    print(f"    status: {r.status_code} ({r.json()['total_records']} records)")

    print(f"\n{'='*60}")
    print("  DONE. Open http://localhost:9001/api/dev/audit")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()