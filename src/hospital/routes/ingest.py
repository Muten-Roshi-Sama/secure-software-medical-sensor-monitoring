"""Authenticate sensor messages independently of the smartphone relay."""

from datetime import datetime, timezone
import hashlib
import hmac
import time

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from src.common.protocol import AuthenticationError, Envelope, decrypt_measurement, make_receipt
from ..security.audit import audit_lock, log_action
from ..config import RATE_LIMIT_INGEST_PER_IP
from ..database import engine, AnonymMeasurement, Measurement, Sensor, SensorReplayState
from ..security.rate_limit import limiter
from ..security.sensor_keys import load_sensor_keys

router = APIRouter(tags=["Sensor ingestion"])
MAX_AGE_SECONDS = 24 * 60 * 60
MAX_FUTURE_SECONDS = 60


@router.post("/ingest", status_code=201)
@limiter.limit(f"{RATE_LIMIT_INGEST_PER_IP}/minute")
def ingest(packet: Envelope, request: Request, response: Response):
    try:
        try:
            key = load_sensor_keys().get(packet.sensor_id)
        except RuntimeError:
            raise HTTPException(503, "Sensor provisioning needs administrator attention.") from None
        if key is None:
            raise HTTPException(401, "Sensor authentication failed.")
        try:
            measurement = decrypt_measurement(key, packet)
        except AuthenticationError:
            raise HTTPException(401, "Sensor authentication failed.") from None

        now = int(time.time())
        if not now - MAX_AGE_SECONDS <= measurement.measured_at <= now + MAX_FUTURE_SECONDS:
            raise HTTPException(422, "Measurement timestamp is outside the allowed window.")

        # Take the audit lock before the SQLite write lock, never the reverse.
        with audit_lock, Session(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            sensor = session.exec(select(Sensor).where(Sensor.sensor_uuid == packet.sensor_id)).first()
            if sensor is None:
                raise HTTPException(401, "Sensor authentication failed.")
            if sensor.sensor_type != measurement.sensor_type:
                raise HTTPException(422, "Measurement type does not match the registered sensor.")

            state = session.get(SensorReplayState, sensor.id)
            fingerprint = hashlib.sha256(key).hexdigest()
            if state is None or not hmac.compare_digest(state.key_fingerprint, fingerprint):
                raise HTTPException(503, "Sensor provisioning or replay state needs administrator attention.")
            if type(state.last_counter) is not int or not 0 <= state.last_counter < 2**63:
                raise HTTPException(503, "Sensor replay state is invalid.")
            if packet.counter <= state.last_counter:
                raise HTTPException(409, "Repeated or out-of-order sensor message.")

            instant = datetime.fromtimestamp(measurement.measured_at, tz=timezone.utc)
            session.add(Measurement(sensor_id=sensor.id, value=measurement.value, recorded_at=instant))
            # Keep main's storage format and separate research data.
            session.add(AnonymMeasurement(
                sensor_type=measurement.sensor_type, value=measurement.value,
                recorded_at=instant.replace(hour=0, minute=0, second=0, microsecond=0),
            ))
            state.last_counter = packet.counter
            session.add(state)
            # This is the only commit: measurement, counter and audit entry together.
            log_action(
                session, actor_username=f"sensor:{packet.sensor_id}", action="ingest",
                resource_type="sensor", resource_id=sensor.id,
                details=f"counter={packet.counter}",
            )
    except HTTPException as error:
        # Any ingestion transaction has rolled back before logging the denial.
        with Session(engine) as session:
            log_action(
                session, actor_username=f"sensor:{packet.sensor_id}", action="ingest",
                result="denied", details=f"status={error.status_code}",
            )
        raise
    except SQLAlchemyError:
        raise HTTPException(503, "Measurement could not be stored.") from None

    return make_receipt(key, packet).model_dump()
