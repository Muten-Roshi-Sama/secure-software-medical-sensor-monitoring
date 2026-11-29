# src/smartphone/main.py
import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import requests
import uvicorn
import urllib3
import os

# Suppress self-signed cert warnings for the PoC (since we use our own CA)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = FastAPI(title="Smartphone Relay (Untrusted)")

# The Hospital Edge Ingest endpoint (TLS-only, no client certs)
# Resolve paths dynamically so it works from the project root
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
CA_CERT = os.getenv("HOSPITAL_CA_CERT", os.path.join(ROOT_DIR, ".tls/mtls/ca.crt"))
HOSPITAL_URL = os.getenv("HOSPITAL_INGEST_URL", "https://localhost:8443/api/ingest")

class BLEData(BaseModel):
    sensor_uuid: str
    nonce: str
    ciphertext: str

# Keep the last received packet in memory just for the demo presentation
last_received = {}

@app.post("/ble")
def receive_ble(data: BLEData):
    global last_received
    last_received = data.model_dump()
    
    print("\n[Phone] Received BLE packet!")
    print(f"[Phone] Opaque payload: {data.ciphertext[:20]}...")
    print("[Phone] I have no AES key, so I cannot read this.")
    
    # Forward to the hospital
    print("[Phone] Forwarding to Hospital Edge API...")
    try:
        # verify=CA_CERT ensures the phone verifies the server (SR-A6)
        res = requests.post(HOSPITAL_URL, json=data.model_dump(), verify=CA_CERT, timeout=10)
        res.raise_for_status()
        return {"status": "relayed", "hospital_response": res.json()}
    except requests.HTTPError as e:
        raise HTTPException(status_code=e.response.status_code, detail="Hospital rejected the reading.") from e
    except Exception as e:
        print(f"[Phone] Hospital unreachable: {e}")
        raise HTTPException(status_code=502, detail="Hospital unreachable")

# Demo Endpoint: Proves the phone cannot read the data
@app.get("/inspect")
def inspect():
    if not last_received:
        return {"message": "No data received yet"}
    return {
        "message": "This is all the phone sees. Good luck reading it.",
        "sensor_uuid": last_received["sensor_uuid"],
        "ciphertext": last_received["ciphertext"]
    }

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
