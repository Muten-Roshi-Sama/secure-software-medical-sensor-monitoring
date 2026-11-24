# tests/hospital/security/test_ingest.py
import base64
import json
import os
import time
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.hospital.ingest_app import app as ingest_app
from src.hospital.database import engine
from src.hospital.database.models import Measurement, AuditLog
from src.sensor.simulate_ingest import generate_payload

client = TestClient(ingest_app)

# Load the AES key from the simulated secure hardware
# (tests/hospital/security/ → 3 levels up to project root)
SENSORS_FILE = os.path.join(os.path.dirname(__file__), "../../../data/sensors.json")
with open(SENSORS_FILE, "r") as f:
    _SENSOR_KEYS = json.load(f)
    AES_KEY_HEX = _SENSOR_KEYS["sensor-abc-123"]["aes_key_hex"]


def test_valid_ingest_success():
    """Positive: A valid encrypted and signed payload is accepted and stored."""
    payload = generate_payload("sensor-abc-123", reading="HR:85", counter=1000)
    response = client.post("/api/ingest", json=payload)
    
    assert response.status_code == 200
    assert response.json()["status"] == "success"

    with Session(engine) as session:
        m = session.exec(select(Measurement).order_by(Measurement.id.desc())).first()
        assert m.value == "HR:85"
        assert m.counter == 1000  # Verify the counter was saved
        
        log = session.exec(
            select(AuditLog).where(AuditLog.action == "ingest").order_by(AuditLog.id.desc())
        ).first()
        assert log.result == "success"
        assert log.actor_username == "sensor:sensor-abc-123"

def test_unknown_sensor_rejected():
    """Negative: Unregistered sensor is rejected."""
    payload = generate_payload("sensor-abc-123", reading="HR:85")
    payload["sensor_uuid"] = "fake-sensor-999"
    
    response = client.post("/api/ingest", json=payload)
    assert response.status_code == 403
    assert response.json()["detail"] == "Unauthorized sensor"

    with Session(engine) as session:
        log = session.exec(
            select(AuditLog).where(AuditLog.action == "ingest").order_by(AuditLog.id.desc())
        ).first()
        assert log.result == "denied"
        assert log.actor_username == "sensor:fake-sensor-999"


def test_tampered_ciphertext_rejected():
    """Negative: Flipping a byte in the ciphertext breaks the AES-GCM tag."""
    payload = generate_payload("sensor-abc-123", reading="HR:85")
    
    raw_ct = bytearray(base64.b64decode(payload["ciphertext"]))
    raw_ct[-1] ^= 0xFF
    payload["ciphertext"] = base64.b64encode(raw_ct).decode()

    response = client.post("/api/ingest", json=payload)
    assert response.status_code == 400
    assert "Decryption failed" in response.json()["detail"]

    with Session(engine) as session:
        log = session.exec(
            select(AuditLog).where(AuditLog.action == "ingest").order_by(AuditLog.id.desc())
        ).first()
        assert log.result == "failure"


def test_invalid_signature_rejected():
    """Negative: Valid AES encryption, but bad Ed25519 signature (insider threat).
    Simulates an attacker who stole the AES key but not the Ed25519 private key."""
    aes_key = bytes.fromhex(AES_KEY_HEX)
    aesgcm = AESGCM(aes_key)
    
    counter = int(time.time())
    timestamp = int(time.time())
    
    inner_data = {
        "reading": "HR:40",  # Faked bradycardia
        "counter": counter,
        "timestamp": timestamp,
        "signature": "00" * 64  # Fake signature
    }
    
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, json.dumps(inner_data).encode(), None)
    
    payload = {
        "sensor_uuid": "sensor-abc-123",
        "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(ciphertext).decode()
    }

    response = client.post("/api/ingest", json=payload)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid signature"

    with Session(engine) as session:
        log = session.exec(
            select(AuditLog).where(AuditLog.action == "ingest").order_by(AuditLog.id.desc())
        ).first()
        assert log.result == "failure"
        assert "invalid signature" in log.details.lower()


def test_replay_attack_rejected():
    """Negative: Sending the exact same payload twice triggers replay protection."""
    # Use a unique counter to avoid collision with other tests
    payload = generate_payload("sensor-abc-123", reading="HR:85", counter=2000)
    
    res1 = client.post("/api/ingest", json=payload)
    assert res1.status_code == 200

    res2 = client.post("/api/ingest", json=payload)
    assert res2.status_code == 409
    assert res2.json()["detail"] == "Replay detected"

    with Session(engine) as session:
        log = session.exec(
            select(AuditLog).where(AuditLog.action == "ingest").order_by(AuditLog.id.desc())
        ).first()
        assert log.result == "denied"
        assert "replay detected" in log.details.lower()


def test_old_timestamp_rejected():
    """Negative: Message with a timestamp > 5 minutes old is rejected."""
    old_time = int(time.time()) - 600  # 10 minutes in the past
    # Use a unique counter (higher than previous tests) so it passes replay check
    payload = generate_payload("sensor-abc-123", reading="HR:85", counter=3000, timestamp=old_time)
    
    response = client.post("/api/ingest", json=payload)
    assert response.status_code == 409
    assert response.json()["detail"] == "Message too old"

    with Session(engine) as session:
        log = session.exec(
            select(AuditLog).where(AuditLog.action == "ingest").order_by(AuditLog.id.desc())
        ).first()
        assert log.result == "denied"
        assert "too old" in log.details.lower()