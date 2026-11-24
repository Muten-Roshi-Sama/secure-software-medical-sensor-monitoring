"""Sensor ingestion with temporary files and the existing mTLS test server."""

import base64
from concurrent.futures import ThreadPoolExecutor
import json
import socket
import threading
import time
from types import SimpleNamespace

import limits.storage.memory
import slowapi.extension
import pytest
import requests
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, create_engine, select

from src.common.protocol import MeasurementPayload, encrypt_measurement, verify_receipt
from src.doctor import main as doctor_client
from src.hospital import config
from src.hospital.database import database
from src.hospital.security import audit, dependencies, rate_limit, sensor_keys
from src.hospital.config import RATE_LIMIT_INGEST_PER_IP
from src.hospital.main import app
from src.hospital.database import AuditLog, Measurement, AnonymMeasurement, SensorReplayState, User
from src.hospital.routes import auth, doctor, ingest, patient, researcher
from src.sensor.device import send_packet, sensor_info
from src.smartphone.main import create_app
from tests.hospital.security.test_tls import certificates, untrusted_certificates, tls_server, https_client


@pytest.fixture
def hospital(tmp_path, monkeypatch):
    directory = tmp_path / "demo"
    sensor_keys.provision(directory)
    monkeypatch.setattr(config, "HOSPITAL_SENSOR_KEYS", directory / "sensor-keys.json")
    test_engine = create_engine(f"sqlite:///{directory / 'hospital.db'}")
    for module in (database, audit, dependencies, rate_limit, auth, doctor, patient, researcher, ingest):
        monkeypatch.setattr(module, "engine", test_engine)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield SimpleNamespace(
                client=client, engine=test_engine, directory=directory,
                keys=sensor_keys.load_sensor_keys(),
                state=directory / "sensor" / "sensor-abc-123.sqlite3",
            )
    finally:
        test_engine.dispose()


def packet_for(hospital, counter=1, **fields):
    payload = MeasurementPayload(**{
        "sensor_type": "heart_rate", "value": "85", "measured_at": int(time.time()), **fields,
    })
    return encrypt_measurement(hospital.keys["sensor-abc-123"], "sensor-abc-123", counter, payload)


def ledger(hospital):
    with Session(hospital.engine) as session:
        return (
            [(row.sensor_id, row.value, row.recorded_at) for row in session.exec(select(Measurement)).all()],
            [(row.sensor_type, row.value) for row in session.exec(select(AnonymMeasurement)).all()],
            [(row.sensor_id, row.last_counter) for row in session.exec(select(SensorReplayState)).all()],
        )


def test_valid_measurement_and_receipt(hospital):
    packet = packet_for(hospital)
    commits = []
    event.listen(hospital.engine, "commit", lambda connection: commits.append(True))
    response = hospital.client.post("/ingest", json=packet.model_dump())
    assert response.status_code == 201
    assert len(commits) == 1
    verify_receipt(hospital.keys[packet.sensor_id], packet, response.json())
    with Session(hospital.engine) as session:
        row = session.exec(select(Measurement)).one()
        assert row.value == "85"  # Main's current storage is plaintext.
        assert session.get(SensorReplayState, row.sensor_id).last_counter == 1
        entry = session.exec(select(AuditLog)).one()
        assert (entry.action, entry.result, entry.resource_id) == ("ingest", "success", row.sensor_id)
        assert entry.actor_username == "sensor:sensor-abc-123"
        assert entry.details == "counter=1"
    assert audit.verify_log_chain()[0]


def test_concurrent_replays_and_other_audit_writes(hospital):
    packet = packet_for(hospital).model_dump()

    def write(index):
        if index % 2:
            with Session(hospital.engine) as session:
                audit.log_action(session, action="test_read")
            return 200
        return hospital.client.post("/ingest", json=packet).status_code

    with ThreadPoolExecutor(max_workers=8) as workers:
        futures = [workers.submit(write, index) for index in range(16)]
        statuses = [future.result(timeout=15) for future in futures]
    assert statuses.count(201) == 1
    assert statuses.count(409) == 7
    assert len(ledger(hospital)[0]) == 1
    assert audit.verify_log_chain()[0]


@pytest.mark.parametrize("attack", ["ciphertext", "tag", "counter", "nonce", "identity"])
def test_tampering_preserves_existing_measurement_and_counter(hospital, attack):
    assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 201
    before = ledger(hospital)
    valid = packet_for(hospital, 2, value="94").model_dump()
    forged = dict(valid)
    if attack in {"ciphertext", "tag"}:
        raw = bytearray(base64.b64decode(forged["ciphertext"]))
        raw[0 if attack == "ciphertext" else -1] ^= 1
        forged["ciphertext"] = base64.b64encode(raw).decode("ascii")
    elif attack == "counter":
        forged["counter"] = 500
        forged["nonce"] = base64.b64encode((500).to_bytes(12, "big")).decode("ascii")
    elif attack == "nonce":
        forged["nonce"] = base64.b64encode(b"x" * 12).decode("ascii")
    else:
        forged["sensor_id"] = "sensor-ghi-789"
    assert hospital.client.post("/ingest", json=forged).status_code == 401
    assert ledger(hospital) == before
    assert hospital.client.post("/ingest", json=valid).status_code == 201
    assert audit.verify_log_chain()[0]


@pytest.mark.parametrize("reason", ["replay", "old_counter", "stale", "future", "type"])
def test_rejected_message_preserves_data(hospital, reason):
    packet = packet_for(hospital, 3)
    assert hospital.client.post("/ingest", json=packet.model_dump()).status_code == 201
    before = ledger(hospital)
    if reason == "old_counter":
        packet = packet_for(hospital, 2)
    elif reason in {"stale", "future"}:
        packet = packet_for(hospital, 4, measured_at=int(time.time()) + (-86401 if reason == "stale" else 120))
    elif reason == "type":
        packet = packet_for(hospital, 4, sensor_type="blood_pressure", value="120/80")
    expected = 409 if reason in {"replay", "old_counter"} else 422
    assert hospital.client.post("/ingest", json=packet.model_dump()).status_code == expected
    assert ledger(hospital) == before


@pytest.mark.parametrize("stage", ["audit_insert", "commit"])
def test_storage_failure_rolls_back_measurement_counter_and_audit(hospital, stage):
    before = ledger(hospital)
    packet = packet_for(hospital).model_dump()

    def fail_audit(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO audit_log"):
            raise SQLAlchemyError("Injected audit failure")

    def fail_commit(connection):
        raise SQLAlchemyError("Injected commit failure")

    name, handler = ("before_cursor_execute", fail_audit) if stage == "audit_insert" else ("commit", fail_commit)
    event.listen(hospital.engine, name, handler)
    try:
        assert hospital.client.post("/ingest", json=packet).status_code == 503
    finally:
        event.remove(hospital.engine, name, handler)
    assert ledger(hospital) == before
    with Session(hospital.engine) as session:
        assert session.exec(select(AuditLog)).all() == []
    assert hospital.client.post("/ingest", json=packet).status_code == 201
    assert audit.verify_log_chain()[0]


def test_restart_preserves_replay_state_and_setup_refuses_overwrite(hospital):
    packet = packet_for(hospital).model_dump()
    assert hospital.client.post("/ingest", json=packet).status_code == 201
    before = ledger(hospital)
    keys_before = (hospital.directory / "sensor-keys.json").read_bytes()
    with pytest.raises(FileExistsError):
        sensor_keys.provision(hospital.directory)
    hospital.engine.dispose()
    with TestClient(app) as restarted:
        assert restarted.post("/ingest", json=packet).status_code == 409
    assert ledger(hospital) == before
    assert (hospital.directory / "sensor-keys.json").read_bytes() == keys_before


@pytest.mark.parametrize("damage", ["missing", "fingerprint"])
def test_ingest_never_resets_damaged_replay_state(hospital, damage):
    with Session(hospital.engine) as session:
        state = session.exec(select(SensorReplayState)).first()
        if damage == "missing":
            session.delete(state)
        else:
            state.key_fingerprint = "0" * 64
            session.add(state)
        session.commit()
    before = ledger(hospital)
    assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 503
    assert ledger(hospital) == before


def test_distinct_keys_are_required(hospital):
    path = hospital.directory / "sensor-keys.json"
    keys = json.loads(path.read_text())
    assert len(set(keys.values())) == len(keys) == 3
    keys["sensor-ghi-789"] = keys["sensor-abc-123"]
    path.write_text(json.dumps(keys))
    before = ledger(hospital)
    assert hospital.client.post("/ingest", json=packet_for(hospital).model_dump()).status_code == 503
    assert ledger(hospital) == before


def test_ingest_rate_limit_and_recovery(hospital, monkeypatch):
    now = time.time()
    clock = SimpleNamespace(time=lambda: now, mktime=time.mktime)
    monkeypatch.setattr(limits.storage.memory, "time", clock)
    monkeypatch.setattr(slowapi.extension, "time", clock)
    packet = packet_for(hospital).model_dump()
    assert hospital.client.post("/ingest", json=packet).status_code == 201
    for _ in range(RATE_LIMIT_INGEST_PER_IP - 1):
        assert hospital.client.post("/ingest", json=packet).status_code == 409
    before = ledger(hospital)
    blocked = hospital.client.post("/ingest", json=packet)
    assert blocked.status_code == 429
    retry = int(blocked.headers["Retry-After"])
    assert 0 < retry <= 61
    assert ledger(hospital) == before
    now += retry + 1
    assert hospital.client.post("/ingest", json=packet_for(hospital, 2).model_dump()).status_code == 201
    assert audit.verify_log_chain()[0]


@pytest.fixture
def phone_server(hospital, tls_server, certificates):
    phone = create_app(
        hospital_url=f"{tls_server}/ingest", ca_file=certificates / "ca.crt",
        client_cert=certificates / "smartphone.crt", client_key=certificates / "smartphone.key",
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(phone, log_level="error", timeout_graceful_shutdown=2))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started
            yield f"http://127.0.0.1:{port}/receive_ble_data"
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def test_sensor_relay_mtls_and_existing_doctor_client(hospital, phone_server, https_client, capsys):
    payload = MeasurementPayload(sensor_type="heart_rate", value="87.5", measured_at=int(time.time()))
    receipt = send_packet(hospital.state, payload, phone_url=phone_server)
    assert receipt.counter == sensor_info(hospital.state)[2] == 1
    assert receipt.status == "stored"
    assert [row[1] for row in ledger(hospital)[0]] == ["87.5"]
    doctor_client.run_doctor_client()
    output = capsys.readouterr().out
    assert "patient_john" in output and "Measurement: 87.5" in output
    with Session(hospital.engine) as session:
        john = session.exec(select(User).where(User.username == "patient_john")).one()
        entries = session.exec(select(AuditLog).where(AuditLog.action == "read_measurements")).all()
        assert any(entry.actor_username == "dr_smith" and entry.resource_id == john.id for entry in entries)
    assert audit.verify_log_chain()[0]


@pytest.mark.parametrize("identity", ["missing", "untrusted", "server-only"])
def test_ingest_refuses_invalid_smartphone_certificate(hospital, tls_server, certificates, untrusted_certificates, identity):
    before = ledger(hospital)
    packet = packet_for(hospital).model_dump()
    if identity == "missing":
        with requests.Session() as session:
            session.trust_env = False
            with pytest.raises(requests.exceptions.ConnectionError):
                session.post(f"{tls_server}/ingest", json=packet, verify=str(certificates / "ca.crt"), timeout=5)
    else:
        directory = untrusted_certificates if identity == "untrusted" else certificates
        name = "smartphone" if identity == "untrusted" else "hospital"
        phone = create_app(
            hospital_url=f"{tls_server}/ingest", ca_file=certificates / "ca.crt",
            client_cert=directory / f"{name}.crt", client_key=directory / f"{name}.key",
        )
        with TestClient(phone) as client:
            assert client.post("/receive_ble_data", json=packet).status_code == 502
    assert ledger(hospital) == before
    with Session(hospital.engine) as session:
        assert session.exec(select(AuditLog)).all() == []  # TLS failed before the API.


def test_phone_refuses_start_without_its_certificate(certificates, tmp_path):
    phone = create_app(
        ca_file=certificates / "ca.crt", client_cert=tmp_path / "missing.crt",
        client_key=tmp_path / "missing.key",
    )
    with pytest.raises(FileNotFoundError):
        with TestClient(phone):
            pytest.fail("A real relay must load its client certificate.")
