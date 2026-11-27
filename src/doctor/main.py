# /src/doctor/main.py
import os
from pathlib import Path

import requests

BASE_URL = os.getenv("HOSPITAL_PORTAL_URL", "https://localhost:8000")
TLS_DIR = Path(os.getenv("HOSPITAL_TLS_DIR", ".tls/mtls"))
CA_CERT = str(TLS_DIR / "ca.crt")
CLIENT_CERT = (str(TLS_DIR / "doctor.crt"), str(TLS_DIR / "doctor.key"))

def run_doctor_client():
    print("--- DOCTOR CLIENT ---")
    username = input("Username (default: dr_smith): ")
    if not username:
        username = "dr_smith"
        
    password = input("Password (default: password123): ")
    if not password:
        password = "password123"
    
    # 1. Login
    res = requests.post(f"{BASE_URL}/api/auth/login", json={"username": username, "password": password},
                        verify=CA_CERT, cert=CLIENT_CERT)
    if res.status_code != 200:
        print("Login failed!")
        return
    
    token = res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    # 2. Fetch Patients
    print("\nFetching patient list...")
    res = requests.get(f"{BASE_URL}/api/doctor/patients", headers=headers, verify=CA_CERT, cert=CLIENT_CERT)
    patients = res.json()["patients"]
    
    for p in patients:
        print(f"- Patient ID: {p['id']} | Name: {p['username']}")
        
        # 3. Fetch Measurements
        res_data = requests.get(f"{BASE_URL}/api/doctor/patient/{p['id']}/measurements", headers=headers,
                                verify=CA_CERT, cert=CLIENT_CERT)
        measurements = res_data.json()["measurements"]
        
        for m in measurements:
            print(f"    * Measurement: {m['value']}")

if __name__ == "__main__":
    run_doctor_client()
