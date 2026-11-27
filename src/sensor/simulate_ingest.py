# src/sensor/simulate_ingest.py
import base64
import json
import os
import time
import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

# Load sensor keys from the simulated secure hardware
SENSORS_FILE = os.getenv("SENSOR_KEYS_FILE", os.path.join(os.path.dirname(__file__), "../../data/sensors.json"))
SMARTPHONE_URL = os.getenv("SMARTPHONE_URL", "http://localhost:8001/ble")

def load_sensor_keys(sensor_uuid: str):
    with open(SENSORS_FILE, "r") as f:
        data = json.load(f)
        return data[sensor_uuid]

def generate_payload(sensor_uuid: str, reading: str, counter: int = None, timestamp: int = None):
    """Generates the encrypted and signed payload."""
    keys = load_sensor_keys(sensor_uuid)
    
    if counter is None:
        counter = int(time.time())
    if timestamp is None:
        timestamp = int(time.time())

    inner_data = {
        "reading": reading,
        "counter": counter,
        "timestamp": timestamp
    }
    
    # 1. Sign the payload (SR-A2)
    priv_key_bytes = bytes.fromhex(keys["ed25519_private_key_hex"])
    priv_key = Ed25519PrivateKey.from_private_bytes(priv_key_bytes)
    payload_to_sign = f"{reading}|{counter}|{timestamp}".encode('utf-8')
    signature = priv_key.sign(payload_to_sign)
    
    inner_data["signature"] = signature.hex()
    plaintext_json = json.dumps(inner_data).encode('utf-8')

    # 2. Encrypt with AES-GCM (SR-A1)
    aes_key = bytes.fromhex(keys["aes_key_hex"])
    aesgcm = AESGCM(aes_key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext_json, None)

    return {
        "sensor_uuid": sensor_uuid,
        "nonce": base64.b64encode(nonce).decode('utf-8'),
        "ciphertext": base64.b64encode(ciphertext).decode('utf-8')
    }

def send_reading():
    sensor_uuid = "sensor-abc-123"
    payload = generate_payload(sensor_uuid, reading="HR:85")
    print(f"[Sensor] Sending encrypted reading to smartphone (BLE)...")
    
    try:
        response = requests.post(SMARTPHONE_URL, json=payload, timeout=15)
        response.raise_for_status()
        print(f"[Sensor] Smartphone responded: {response.status_code} {response.text}")
    except requests.RequestException as e:
        raise SystemExit(f"[Sensor] Delivery failed: {e}") from e

if __name__ == "__main__":
    send_reading()
