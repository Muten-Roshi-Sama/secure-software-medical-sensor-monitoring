# src/sensor/simulate_ingest.py
import base64
import json
import os
import time
import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

# 1. Provisioned Keys (SR-A3)
SENSOR_UUID = "sensor-abc-123"
AES_KEY_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
ED25519_PRIVATE_KEY_HEX = "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"

# The Smartphone Relay acts as the BLE receiver
SMARTPHONE_URL = "http://localhost:8001/ble"

def generate_payload(reading: str, counter: int = None, timestamp: int = None):
    """Generates the encrypted and signed payload."""
    if counter is None:
        counter = int(time.time())
    if timestamp is None:
        timestamp = int(time.time())

    # 1. Create the plaintext payload
    inner_data = {
        "reading": reading,
        "counter": counter,
        "timestamp": timestamp
    }
    
    # 2. Sign the payload (SR-A2)
    priv_key_bytes = bytes.fromhex(ED25519_PRIVATE_KEY_HEX)
    priv_key = Ed25519PrivateKey.from_private_bytes(priv_key_bytes)
    payload_to_sign = f"{reading}|{counter}|{timestamp}".encode('utf-8')
    signature = priv_key.sign(payload_to_sign)
    
    inner_data["signature"] = signature.hex()
    plaintext_json = json.dumps(inner_data).encode('utf-8')

    # 3. Encrypt with AES-GCM (SR-A1)
    aes_key = bytes.fromhex(AES_KEY_HEX)
    aesgcm = AESGCM(aes_key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext_json, None)

    # 4. Return opaque payload
    return {
        "sensor_uuid": SENSOR_UUID,
        "nonce": base64.b64encode(nonce).decode('utf-8'),
        "ciphertext": base64.b64encode(ciphertext).decode('utf-8')
    }

def send_reading():
    payload = generate_payload(reading="HR:85")
    print(f"[Sensor] Sending encrypted reading to smartphone (BLE)...")
    
    try:
        response = requests.post(SMARTPHONE_URL, json=payload)
        print(f"[Sensor] Smartphone responded: {response.status_code} {response.text}")
    except Exception as e:
        print(f"[Sensor] Failed to reach smartphone: {e}")

if __name__ == "__main__":
    send_reading()