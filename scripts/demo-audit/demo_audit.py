# scripts/demo-audit/demo_audit.py
import os
import sys
import time
from pathlib import Path
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 2 levels up: scripts/demo-audit/ -> scripts/ -> project root
ROOT = Path(__file__).resolve().parents[2]
TLS_DIR = Path(os.getenv("HOSPITAL_TLS_DIR", ROOT / ".tls/mtls"))
CA = str(TLS_DIR / "ca.crt")
CERT = (str(TLS_DIR / "doctor.crt"), str(TLS_DIR / "doctor.key"))
BASE = os.getenv("HOSPITAL_PORTAL_URL", "https://localhost:8000")


def step(n, title):
    print()
    print("=" * 60)
    print(f"  {n}. {title}")
    print("=" * 60)


def login(username, password):
    return requests.post(
        f"{BASE}/api/auth/login",
        json={"username": username, "password": password},
        verify=CA, cert=CERT,
    )


def main():
    print(f"[*] Checking server at {BASE}...")
    try:
        requests.get(f"{BASE}/", verify=CA, cert=CERT, timeout=3)
    except Exception as e:
        print(f"[!] Server unreachable: {e}")
        print("[!] Start the portal with the mTLS uvicorn command.")
        sys.exit(1)

    # 1 - success
    step(1, "Successful login (dr_smith)")
    r = login("dr_smith", "password123")
    print(f"    status={r.status_code}  (expect 200)")
    token = r.json()["access_token"]
    dr_headers = {"Authorization": f"Bearer {token}"}
    time.sleep(0.3)

    # 2 - role denial
    step(2, "RBAC denial: dr_smith hits researcher endpoint")
    r = requests.get(f"{BASE}/api/researcher/anonymized-data",
                     headers=dr_headers, verify=CA, cert=CERT)
    print(f"    status={r.status_code}  (expect 403)")
    time.sleep(0.3)

    # 3 - object-level denial
    step(3, "Object-level denial: dr_house tries to read patient_jane")
    house_token = login("dr_house", "password123").json()["access_token"]
    house_headers = {"Authorization": f"Bearer {house_token}"}
    res = requests.get(f"{BASE}/api/doctor/patients", headers=dr_headers, verify=CA, cert=CERT)
    jane_id = next(p["id"] for p in res.json()["patients"] if p["username"] == "patient_jane")
    r = requests.get(f"{BASE}/api/doctor/patient/{jane_id}/measurements",
                     headers=house_headers, verify=CA, cert=CERT)
    print(f"    status={r.status_code}  (expect 403)")
    time.sleep(0.3)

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
