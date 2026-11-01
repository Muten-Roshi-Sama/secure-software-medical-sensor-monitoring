"""Integration checks on private DB copies, never the tracked demo database."""

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import hashlib
import json
import shutil
import time
from types import SimpleNamespace

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event
from sqlmodel import Session, create_engine, select

from src.common.protocol import MeasurementPayload, encrypt_measurement, verify_receipt
from src.common.settings import load_hospital_secrets
from src.hospital import database, dependencies
from src.hospital.main import app
from src.hospital.models import AnonymMeasurement, Measurement, Sensor, SensorReplayState, User
from src.hospital.routes import auth, doctor, ingest, patient, researcher
from src.hospital.storage import StorageIntegrityError, read_value


@pytest.fixture(scope="module")
def prepared_database(tmp_path_factory):
    """Seed once; every test receives its own independent database copy."""
    path = tmp_path_factory.mktemp("ingest-baseline") / "hospital.sqlite3"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    event.listen(engine, "connect", database._configure_sqlite)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(database, "DB_PATH", path)
        patch.setattr(database, "engine", engine)
        database.seed_db()
        keys = load_hospital_secrets()["sensor_keys"]
        with Session(engine) as session:
            for sensor in session.exec(select(Sensor)).all():
                session.add(SensorReplayState(sensor_id=sensor.id, last_counter=0,
                    key_fingerprint=hashlib.sha256(keys[sensor.sensor_uuid]).hexdigest()))
            session.commit()
    engine.dispose()
    seed = json.loads(database.SEED_FILE_PATH.read_text(encoding="utf-8"))
    credentials = {u["username"]: {"username": u["username"], "password": u["password"]} for u in seed["users"]}
    return path, keys, credentials


@pytest.fixture
def hospital(tmp_path, monkeypatch, prepared_database):
    source, keys, credentials = prepared_database
    path = tmp_path / "hospital.sqlite3"
    shutil.copyfile(source, path)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 10})
    event.listen(engine, "connect", database._configure_sqlite)
    monkeypatch.setattr(database, "DB_PATH", path)
    for module in (database, dependencies, auth, doctor, patient, researcher, ingest):
        monkeypatch.setattr(module, "engine", engine)
    with TestClient(app) as client:
        yield SimpleNamespace(client=client, engine=engine, keys=keys, credentials=credentials)
    engine.dispose()


def packet_for(hospital, counter=1, sensor_id="sensor-abc-123", *, key=None,
               measured_at=None, sensor_type="heart_rate", value="85"):
    payload = MeasurementPayload(sensor_type=sensor_type, value=value,
        measured_at=int(time.time()) if measured_at is None else measured_at)
    return encrypt_measurement(hospital.keys[sensor_id] if key is None else key,
        sensor_id, counter, payload)


def ledger(hospital):
    with Session(hospital.engine) as session:
        sensor = session.exec(select(Sensor).where(Sensor.sensor_uuid == "sensor-abc-123")).one()
        state = session.get(SensorReplayState, sensor.id)
        return (len(session.exec(select(Measurement)).all()),
                len(session.exec(select(AnonymMeasurement)).all()),
                state.last_counter if state is not None else None)


def headers_for(hospital, username):
    result = hospital.client.post("/api/auth/login", json=hospital.credentials[username])
    assert result.status_code == 200
    return {"Authorization": "Bearer " + result.json()["access_token"]}


def test_valid_measurement_is_committed_encrypted_and_receipted(hospital):
    packet = packet_for(hospital)
    response = hospital.client.post("/ingest", json=packet.model_dump())
    assert response.status_code == 201
    verify_receipt(hospital.keys[packet.sensor_id], packet, response.json())
    assert ledger(hospital) == (1, 1, 1)
    with Session(hospital.engine) as session:
        raw = session.exec(select(Measurement)).one()
        anon = session.exec(select(AnonymMeasurement)).one()
        assert raw.value.startswith("enc:v1:") and anon.value.startswith("enc:v1:")
        assert raw.value != anon.value
        assert read_value(raw) == read_value(anon) == "85"
        assert anon.recorded_at.hour == anon.recorded_at.minute == 0


def test_duplicate_rejected_without_new_rows(hospital):
    packet = packet_for(hospital).model_dump()
    assert hospital.client.post("/ingest", json=packet).status_code == 201
    assert hospital.client.post("/ingest", json=packet).status_code == 409
    assert ledger(hospital) == (1, 1, 1)


def test_counter_gaps_allowed_but_older_packets_rejected(hospital):
    assert hospital.client.post("/ingest", json=packet_for(hospital, 3).model_dump()).status_code == 201
    assert hospital.client.post("/ingest", json=packet_for(hospital, 2).model_dump()).status_code == 409
    assert ledger(hospital) == (1, 1, 3)


def test_concurrent_copies_accepted_exactly_once(hospital):
    packet = packet_for(hospital).model_dump()
    with ThreadPoolExecutor(max_workers=6) as workers:
        statuses = list(workers.map(lambda _: hospital.client.post("/ingest", json=packet).status_code, range(8)))
    assert statuses.count(201) == 1 and statuses.count(409) == 7
    assert ledger(hospital) == (1, 1, 1)


@pytest.mark.parametrize("attack", ["ciphertext", "tag", "identity", "counter", "nonce"])
def test_tampering_does_not_consume_replay_state(hospital, attack):
    packet = packet_for(hospital)
    forged = packet.model_dump()
    if attack in {"ciphertext", "tag"}:
        raw = bytearray(base64.b64decode(forged["ciphertext"]))
        raw[0 if attack == "ciphertext" else -1] ^= 1
        forged["ciphertext"] = base64.b64encode(raw).decode("ascii")
    elif attack == "identity":
        forged["sensor_id"] = "sensor-ghi-789"
    elif attack == "counter":
        forged["counter"] = 500
        forged["nonce"] = base64.b64encode((500).to_bytes(12, "big")).decode("ascii")
    else:
        forged["nonce"] = base64.b64encode(bytes([255]) * 12).decode("ascii")
    assert hospital.client.post("/ingest", json=forged).status_code == 401
    assert ledger(hospital) == (0, 0, 0)
    assert hospital.client.post("/ingest", json=packet.model_dump()).status_code == 201


def test_wrong_sensor_key_rejected(hospital):
    forged = packet_for(hospital, key=AESGCM.generate_key(bit_length=256))
    assert hospital.client.post("/ingest", json=forged.model_dump()).status_code == 401
    assert ledger(hospital) == (0, 0, 0)


def test_unknown_sensor_rejected(hospital):
    forged = packet_for(hospital, sensor_id="unknown-sensor", key=AESGCM.generate_key(bit_length=256))
    assert hospital.client.post("/ingest", json=forged.model_dump()).status_code == 401
    assert ledger(hospital) == (0, 0, 0)


@pytest.mark.parametrize("offset", [-86401, 120])
def test_stale_or_future_measurements_rejected(hospital, offset):
    packet = packet_for(hospital, measured_at=int(time.time()) + offset)
    assert hospital.client.post("/ingest", json=packet.model_dump()).status_code == 422
    assert ledger(hospital) == (0, 0, 0)


def test_registered_sensor_type_is_authoritative(hospital):
    packet = packet_for(hospital, sensor_type="blood_pressure", value="120/80")
    assert hospital.client.post("/ingest", json=packet.model_dump()).status_code == 422
    assert ledger(hospital) == (0, 0, 0)


@pytest.mark.parametrize("damage", ["missing", "fingerprint"])
def test_provisioning_damage_does_not_initialize_replay_state(hospital, damage):
    with Session(hospital.engine) as session:
        sensor = session.exec(select(Sensor).where(Sensor.sensor_uuid == "sensor-abc-123")).one()
        state = session.get(SensorReplayState, sensor.id)
        if damage == "missing":
            session.delete(state)
        else:
            state.key_fingerprint = "0" * 64
            session.add(state)
        session.commit()
    assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 503
    assert ledger(hospital) == (0, 0, None if damage == "missing" else 0)


def test_storage_failure_rolls_back_rows_and_counter(hospital, monkeypatch):
    original = ingest.protect_value
    count = 0
    def fail_second_row(row, value):
        nonlocal count
        count += 1
        if count == 2:
            raise StorageIntegrityError("Injected storage failure")
        return original(row, value)
    with monkeypatch.context() as patch:
        patch.setattr(ingest, "protect_value", fail_second_row)
        assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 503
    assert ledger(hospital) == (0, 0, 0)
    assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 201


def test_new_server_lifespan_keeps_replay_state(hospital):
    packet = packet_for(hospital).model_dump()
    assert hospital.client.post("/ingest", json=packet).status_code == 201
    hospital.engine.dispose()
    with TestClient(app) as restarted_client:
        assert restarted_client.post("/ingest", json=packet).status_code == 409
    assert ledger(hospital) == (1, 1, 1)


def test_existing_role_routes_read_new_data(hospital):
    assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 201
    john = hospital.client.get("/api/patient/me/measurements", headers=headers_for(hospital, "patient_john")).json()
    jane = hospital.client.get("/api/patient/me/measurements", headers=headers_for(hospital, "patient_jane")).json()
    assert [item["value"] for item in john["measurements"]] == ["85"]
    assert jane["measurements"] == []
    doctor_response = hospital.client.get(f"/api/doctor/patient/{john['patient_id']}/measurements",
        headers=headers_for(hospital, "dr_smith"))
    assert doctor_response.status_code == 200 and doctor_response.json()["measurements"][0]["value"] == "85"
    researcher_headers = headers_for(hospital, "researcher_alice")
    research = hospital.client.get("/api/researcher/anonymized-data", headers=researcher_headers)
    assert research.status_code == 200 and research.json()["data"][0]["value"] == "85"
    assert set(research.json()["data"][0]) == {"sensor_type", "value", "time"}
    assert hospital.client.get(f"/api/doctor/patient/{john['patient_id']}/measurements", headers=researcher_headers).status_code == 403


def test_sensor_cannot_choose_patient_mapping(hospital):
    packet = packet_for(hospital, sensor_id="sensor-ghi-789", value="94")
    assert hospital.client.post("/ingest", json=packet.model_dump()).status_code == 201
    with Session(hospital.engine) as session:
        row = session.exec(select(Measurement)).one()
        owner = session.get(User, session.get(Sensor, row.sensor_id).patient_id)
        assert owner.username == "patient_jane"
    forged = packet_for(hospital).model_dump()
    forged["patient_id"] = 999
    assert hospital.client.post("/ingest", json=forged).status_code == 422


@pytest.mark.parametrize("change", ["plaintext", "ciphertext", "timestamp", "sensor_id"])
def test_altered_storage_fails_closed(hospital, change):
    assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 201
    with Session(hospital.engine) as session:
        row = session.exec(select(Measurement)).one()
        if change == "plaintext":
            row.value = "forged plaintext"
        elif change == "ciphertext":
            raw = bytearray(base64.b64decode(row.value.removeprefix("enc:v1:")))
            raw[-1] ^= 1
            row.value = "enc:v1:" + base64.b64encode(raw).decode("ascii")
        elif change == "timestamp":
            row.recorded_at += timedelta(seconds=1)
        else:
            row.sensor_id = session.exec(select(Sensor).where(Sensor.sensor_uuid == "sensor-def-456")).one().id
        session.add(row)
        session.commit()
    result = hospital.client.get("/api/patient/me/measurements", headers=headers_for(hospital, "patient_john"))
    assert result.status_code == 503 and "forged plaintext" not in result.text


def test_ciphertext_cannot_move_to_another_row(hospital):
    for counter in (1, 2):
        assert hospital.client.post("/ingest", json=packet_for(hospital, counter).model_dump()).status_code == 201
    with Session(hospital.engine) as session:
        rows = session.exec(select(Measurement).order_by(Measurement.id)).all()
        rows[1].value = rows[0].value
        session.add(rows[1])
        session.commit()
    assert hospital.client.get("/api/patient/me/measurements", headers=headers_for(hospital, "patient_john")).status_code == 503


def test_destructive_dev_routes_disabled(hospital):
    for method, path in [("delete", "/api/dev/delete"), ("post", "/api/dev/reset"), ("post", "/api/dev/seed")]:
        assert getattr(hospital.client, method)(path).status_code == 403
    assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 201


def test_overlong_password_returns_normal_auth_failure(hospital):
    response = hospital.client.post("/api/auth/login", json={"username": "patient_john", "password": "x" * 73})
    assert response.status_code == 401
