"""Authenticated sensor ingestion, independent of the untrusted relay."""

from datetime import datetime, timezone
import hashlib
import hmac
import time

from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlmodel import Session, select

from src.common.protocol import AuthenticationError, Envelope, decrypt_measurement, make_receipt
from src.common.settings import load_hospital_secrets
from ..database import engine
from ..models import AnonymMeasurement, Measurement, Sensor, SensorReplayState
from ..storage import protect_value

router = APIRouter(tags=["Sensor ingestion"])
MAX_AGE_SECONDS = 24 * 60 * 60
MAX_FUTURE_SECONDS = 60


@router.post("/ingest", status_code=201)
def ingest(packet: Envelope):
    key = load_hospital_secrets()["sensor_keys"].get(packet.sensor_id)
    if key is None:
        raise HTTPException(401, "Sensor authentication failed.")
    try:
        measurement = decrypt_measurement(key, packet)
    except AuthenticationError:
        raise HTTPException(401, "Sensor authentication failed.") from None

    now = int(time.time())
    if not now - MAX_AGE_SECONDS <= measurement.measured_at <= now + MAX_FUTURE_SECONDS:
        raise HTTPException(422, "Measurement timestamp is outside the allowed window.")

    with Session(engine) as session:
        # Serialize the check + update: concurrent copies cannot both pass.
        session.execute(text("BEGIN IMMEDIATE"))
        sensor = session.exec(select(Sensor).where(Sensor.sensor_uuid == packet.sensor_id)).first()
        if sensor is None:
            raise HTTPException(401, "Sensor authentication failed.")
        if sensor.sensor_type != measurement.sensor_type:
            raise HTTPException(422, "Measurement type does not match the registered sensor.")

        state = session.get(SensorReplayState, sensor.id)
        fingerprint = hashlib.sha256(key).hexdigest()
        if state is None or not isinstance(state.key_fingerprint, str) or not hmac.compare_digest(state.key_fingerprint, fingerprint):
            raise HTTPException(503, "Sensor provisioning or replay state needs administrator attention.")
        if type(state.last_counter) is not int or not 0 <= state.last_counter < 2**63:
            raise HTTPException(503, "Sensor replay state is invalid.")
        if packet.counter <= state.last_counter:
            raise HTTPException(409, "Repeated or out-of-order sensor message.")

        instant = datetime.fromtimestamp(measurement.measured_at, tz=timezone.utc)
        raw_row = Measurement(sensor_id=sensor.id, value="", recorded_at=instant)
        # Removing direct identity links does not establish strong anonymity.
        research_row = AnonymMeasurement(
            sensor_type=measurement.sensor_type,
            value="",
            recorded_at=instant.replace(hour=0, minute=0, second=0, microsecond=0),
        )
        session.add(raw_row)
        session.add(research_row)
        session.flush()
        protect_value(raw_row, measurement.value)
        protect_value(research_row, measurement.value)
        state.last_counter = packet.counter
        session.add(raw_row)
        session.add(research_row)
        session.add(state)
        session.commit()

    # Only an actually committed measurement gets an authenticated receipt.
    return make_receipt(key, packet).model_dump()
