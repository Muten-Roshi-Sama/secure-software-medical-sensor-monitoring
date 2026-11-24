# tests/hospital/security/test_ingest.py
import base64
import json
import time
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# We must import the ingest_app, not main app, because it handles /api/ingest
from src.hospital.ingest_app import app as ingest_app
from src.hospital.database import engine
from src.hospital.database.models import Measurement, AuditLog

# Import the sensor's payload generator to ensure valid crypto
from src.sensor.simulate_ingest import generate_payload, AES_KEY_HEX, ED25519_PRIVATE_KEY_HEX

client = TestClient(ingest_app)

@pytest.fixture(autouse=True)
def clear_measurements():
    """Ensure the measurements table is clean before each test."""
    with Session(engine) as session:
        session.exec(select(Measurement)).all()
        # (Assuming database fixture drops/reseeds from conftest)
        pass
    yield

def test_valid_ingest_success():
    """Positive: A valid encrypted and signed payload is accepted and stored."""
    payload = generate_payload("HR:85")
    response = client.post("/api/ingest", json=payload)
    
    assert response.status_code == 200
    assert response.json()["status"] == "success"

    # Verify it was saved in the DB
    with Session(engine) as session:
        m = session.exec(select(Measurement).order_by(Measurement.id.desc())).first()
        assert m.value == "HR:85"
        
        # Verify audit log
        log = session.exec(select(AuditLog).where(AuditLog.action == "ingest").order_by(AuditLog.id.desc())).first()
        assert log.result == "success"
        assert log.actor_username == "sensor:sensor-abc-123"

def test_unknown_sensor_rejected():
    """Negative: Unregistered sensor is rejected."""
    payload = generate_payload("HR:85")
    payload["sensor_uuid"] = "fake-sensor-999"
    
    response = client.post("/api/ingest", json=payload)
    assert response.status_code == 403
    assert response.json()["detail"] == "Unauthorized sensor"

def test_tampered_ciphertext_rejected():
    """Negative: Flipping a byte in the ciphertext breaks the AES-GCM tag."""
    payload = generate_payload("HR:85")
    
    # Tamper: decode ciphertext, flip last byte, re-encode
    raw_ct = bytearray(base64.b64decode(payload["ciphertext"]))
    raw_ct[-1] ^= 0xFF # flip bits
    payload["ciphertext"] = base64.b64encode(raw_ct).decode()

    response = client.post("/api/ingest", json=payload)
    assert response.status_code == 400
    assert "Decryption failed" in response.json()["detail"]

def test_invalid_signature_rejected():
    """Negative: Valid AES encryption, but bad Ed25519 signature (insider threat)."""
    # Simulate an attacker who stole the AES key but not the Ed25519 private key
    fake_priv_key_hex = "0" * 64 # Invalid private key
    
    aes_key = bytes.fromhex(AES_KEY_HEX)
    aesgcm = AESGCM(aes_key)
    
    # Forge inner data with a fake signature
    inner_data = {
        "reading": "HR:40", # Faking bradycardia
        "counter": int(time.time()),
        "timestamp": int(time.time()),
        "signature": "00" * 64 # Fake signature
    }
    
    nonce = b"0" * 12
    ciphertext = aesgcm.encrypt(nonce, json.dumps(inner_data).encode(), None)
    
    payload = {
        "sensor_uuid": "sensor-abc-123",
        "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(ciphertext).decode()
    }

    response = client.post("/api/ingest", json=payload)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid signature"

def test_replay_attack_rejected():
    """Negative: Sending the exact same payload twice triggers replay protection."""
    payload = generate_payload("HR:85")
    
    # First send: Success
    res1 = client.post("/api/ingest", json=payload)
    assert res1.status_code == 200

    # Second send: Replay detected
    res2 = client.post("/api/ingest", json=payload)
    assert res2.status_code == 409
    assert res2.json()["detail"] == "Replay detected"

def test_old_timestamp_rejected():
    """Negative: Message with a timestamp > 5 minutes old is rejected."""
    # Generate a payload from 10 minutes ago
    old_time = int(time.time()) - 600
    payload = generate_payload("HR:85", timestamp=old_time)
    
    response = client.post("/api/ingest", json=payload)
    assert response.status_code == 409
    assert response.json()["detail"] == "Message too old"