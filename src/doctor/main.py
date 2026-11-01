"""The team's doctor client, using the same verified HTTPS hospital."""

from getpass import getpass
import os
import ssl
from urllib.parse import urlsplit

import httpx

from src.common.settings import runtime_root


def run_doctor_client():
    base_url = os.getenv("DOCTOR_HOSPITAL_URL", "https://127.0.0.1:8000").rstrip("/")
    parsed = urlsplit(base_url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("De dokterclient vereist een HTTPS-adres zonder ingebouwde inloggegevens.")
    certificate = os.getenv("HOSPITAL_CA_CERT", str(runtime_root() / "public" / "ca.crt"))
    context = ssl.create_default_context(cafile=certificate)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    print("--- DOCTOR CLIENT ---")
    username = input("Username [dr_smith]: ").strip() or "dr_smith"
    password = getpass("Password: ")
    if not password:
        print("Vul het demo-wachtwoord in; er is geen standaardwachtwoord.")
        return
    with httpx.Client(base_url=base_url, verify=context, timeout=5,
                      trust_env=False, follow_redirects=False) as client:
        response = client.post("/api/auth/login", json={"username": username, "password": password})
        if response.status_code != 200:
            print("Login geweigerd.")
            return
        headers = {"Authorization": "Bearer " + response.json()["access_token"]}
        response = client.get("/api/doctor/patients", headers=headers)
        response.raise_for_status()
        for patient in response.json()["patients"]:
            print(f"- Patient ID: {patient['id']} | Name: {patient['username']}")
            data = client.get(f"/api/doctor/patient/{patient['id']}/measurements", headers=headers)
            data.raise_for_status()
            for measurement in data.json()["measurements"]:
                print(f"    * Measurement: {measurement['value']}")


if __name__ == "__main__":
    try:
        run_doctor_client()
    except (httpx.RequestError, httpx.HTTPStatusError, OSError, ValueError):
        print("De beveiligde verbinding of het verzoek is mislukt. Controleer server en CA-certificaat.")
