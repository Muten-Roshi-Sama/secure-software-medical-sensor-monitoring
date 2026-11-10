# scripts/demo_audit.py
"""
Manual demo — exercises every audit-logging path against a live server.

Prerequisites:
  1. Server running:  uvicorn src.hospital.main:app --reload --port 8000
  2. Browser open at: http://127.0.0.1:8000/api/dev/audit
     (the page auto-refreshes every 10s)
  3. Fresh DB:        curl -X POST http://127.0.0.1:8000/api/dev/reset

Run:
  python scripts/demo_audit.py

If the script itself starts returning 429s:
  You've hit the login IP limit (10/min). Wait 60 seconds and re-run.
"""
import time
import sys
import requests

BASE = "http://127.0.0.1:8000"


def step(n, title):
    print()
    print("=" * 60)
    print(f"  {n}. {title}")
    print("=" * 60)


def login(username, password):
    return requests.post(f"{BASE}/api/auth/login",
                         json={"username": username, "password": password})


def main():
    if requests.get(BASE).status_code != 200:
        print(f"[!] server not running on {BASE}")
        sys.exit(1)

    # 1 — success
    step(1, "Successful login (dr_smith)")
    r = login("dr_smith", "password123")
    print(f"    status={r.status_code}  (expect 200)")
    token = r.json()["access_token"]
    dr_headers = {"Authorization": f"Bearer {token}"}
    time.sleep(0.3)

    # 2 — role denial
    step(2, "RBAC denial — dr_smith hits researcher endpoint")
    r = requests.get(f"{BASE}/api/researcher/anonymized-data", headers=dr_headers)
    print(f"    status={r.status_code}  (expect 403)")
    time.sleep(0.3)

    # 3 — object-level denial
    step(3, "Object-level denial — dr_house tries to read patient_jane")
    house_token = login("dr_house", "password123").json()["access_token"]
    house_headers = {"Authorization": f"Bearer {house_token}"}
    jane_id = next(p["id"] for p in
                   requests.get(f"{BASE}/api/doctor/patients", headers=dr_headers).json()["patients"]
                   if p["username"] == "patient_jane")
    r = requests.get(f"{BASE}/api/doctor/patient/{jane_id}/measurements", headers=house_headers)
    print(f"    status={r.status_code}  (expect 403)")
    time.sleep(0.3)

    # 4 — tampered token
    step(4, "Tampered token")
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    r = requests.get(f"{BASE}/api/doctor/patients",
                     headers={"Authorization": f"Bearer {tampered}"})
    print(f"    status={r.status_code}  (expect 401)")
    time.sleep(0.3)

    # 5 — failed login
    step(5, "Failed login — bad password")
    r = login("dr_smith", "wrongpassword")
    print(f"    status={r.status_code}  (expect 401)")
    time.sleep(0.3)

    # 6 — account throttle
    step(6, "Account throttle — 5 failures, then blocked")
    ghost = "ghost_user_demo"
    for i in range(5):
        r = login(ghost, "guess")
        print(f"    attempt {i+1}: status={r.status_code}")
        time.sleep(0.15)
    r = login(ghost, "guess")
    print(f"    blocked:    status={r.status_code}  (expect 429 from account layer)")

    print()
    print("=" * 60)
    print("  Done — check http://127.0.0.1:8000/api/dev/audit")
    print("=" * 60)


if __name__ == "__main__":
    main()