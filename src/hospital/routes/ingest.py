# src/hospital/routes/ingest.py
import base64
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlmodel import Session, select
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
import json

from ..database import engine
from ..database.models import Sensor, Measurement, AuditLog, AnonymMeasurement
from ..security.audit import log_action
from ..security.rate_limit import limiter
from ..config import RATE_LIMIT_INGEST_PER_IP, RATE_LIMIT_INGEST_PER_SENSOR

router = APIRouter(prefix="/api", tags=["Ingestion"])

class IngestPayload(BaseModel):
    sensor_uuid: str
    nonce: str       # Base64
    ciphertext: str  # Base64

@router.post("/ingest")
@limiter.limit(f"{RATE_LIMIT_INGEST_PER_IP}/minute")
def ingest_measurement(request: Request, response: Response, payload: IngestPayload):
    """Receives encrypted data from the smartphone and stores it."""
    
    with Session(engine) as session:
        # 1. Verify the sensor exists and fetch its keys
        sensor = session.exec(select(Sensor).where(Sensor.sensor_uuid == payload.sensor_uuid)).first()
        if not sensor:
            log_action(session, actor=None, actor_username=f"sensor:{payload.sensor_uuid}",
                       action="ingest", result="denied", details="unregistered sensor")
            session.commit()
            raise HTTPException(status_code=403, detail="Unauthorized sensor")

        # --- Optional: Per-Sensor Rate Limiting ---
        # In a real app, you would query the audit log here to check if the sensor
        # has sent > RATE_LIMIT_INGEST_PER_SENSOR in the last minute, similar to the account throttle.
        # For this PoC, we will rely on the IP limit and the replay counter to prevent floods.
        
        try:
            # 2. Decrypt with AES-GCM (SR-A1)
            aes_key = bytes.fromhex(sensor.aes_key_hex)
            aesgcm = AESGCM(aes_key)
            nonce_bytes = base64.b64decode(payload.nonce)
            ciphertext_bytes = base64.b64decode(payload.ciphertext)
            
            decrypted_bytes = aesgcm.decrypt(nonce_bytes, ciphertext_bytes, None)
            inner_data = json.loads(decrypted_bytes.decode('utf-8'))
            
            # inner_data structure: {"reading": "HR:85", "counter": 1, "timestamp": 12345678, "signature": "hex"}
            
            # 3. Verify Ed25519 Signature (SR-A2)
            pub_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(sensor.ed25519_public_key_hex))
            sig_bytes = bytes.fromhex(inner_data["signature"])
            payload_to_verify = f"{inner_data['reading']}|{inner_data['counter']}|{inner_data['timestamp']}".encode('utf-8')
            
            try:
                pub_key.verify(sig_bytes, payload_to_verify)
            except InvalidSignature:
                log_action(session, actor=None, actor_username=f"sensor:{payload.sensor_uuid}",
                           action="ingest", result="failure", details="invalid signature")
                session.commit()
                raise HTTPException(status_code=400, detail="Invalid signature")

            # 4. Replay Protection (Counter + Timestamp)
            last_measurement = session.exec(
                select(Measurement)
                .where(Measurement.sensor_id == sensor.id)
                .order_by(Measurement.counter.desc())
            ).first()
            
            incoming_counter = int(inner_data["counter"])
            if last_measurement and incoming_counter <= last_measurement.counter:
                log_action(session, actor=None, actor_username=f"sensor:{payload.sensor_uuid}",
                           action="ingest", result="denied", details=f"replay detected (counter {incoming_counter})")
                session.commit()
                raise HTTPException(status_code=409, detail="Replay detected")

            incoming_time = datetime.fromtimestamp(inner_data["timestamp"], tz=timezone.utc)
            if datetime.now(timezone.utc) - incoming_time > timedelta(minutes=5):
                log_action(session, actor=None, actor_username=f"sensor:{payload.sensor_uuid}",
                           action="ingest", result="denied", details="message too old")
                session.commit()
                raise HTTPException(status_code=409, detail="Message too old")

            # 5. Save to database
            session.add(Measurement(
                sensor_id=sensor.id,
                value=inner_data["reading"],
                counter=incoming_counter,
                signature=inner_data["signature"],
            ))

            # Also write to the anonymized view (SR-C5).
            # No sensor_id, no patient_id — researcher cannot correlate back to a person.
            session.add(AnonymMeasurement(
                sensor_type=sensor.sensor_type,
                value=inner_data["reading"],
            ))
            
            # 6. Audit Logging
            log_action(session, actor=None, actor_username=f"sensor:{payload.sensor_uuid}",
                       action="ingest", resource_type="sensor", resource_id=sensor.id, result="success")
            session.commit()
            
            return {"status": "success", "message": "Data ingested securely"}
            
        except HTTPException:
            raise
        except Exception as e:
            # Decryption failed (tampered data) or JSON error
            log_action(session, actor=None, actor_username=f"sensor:{payload.sensor_uuid}",
                       action="ingest", result="failure", details=f"decryption/parsing failed: {str(e)}")
            session.commit()
            raise HTTPException(status_code=400, detail="Decryption failed. Data may be tampered with.")