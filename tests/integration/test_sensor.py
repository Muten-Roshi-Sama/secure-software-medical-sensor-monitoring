"""Sensor/protocol security checks, isolated from the application's database."""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import httpx
from pydantic import ValidationError
import pytest

from src.common.protocol import (
    AuthenticationError,
    Envelope,
    MAX_COUNTER,
    MeasurementPayload,
    Receipt,
    canonical_aad,
    decrypt_measurement,
    encrypt_measurement,
    make_receipt,
    verify_receipt,
)
from src.sensor import device


@pytest.fixture
def key():
    return AESGCM.generate_key(bit_length=256)


@pytest.fixture
def payload():
    return MeasurementPayload(sensor_type="heart_rate", value="76", measured_at=1_793_500_000)


@pytest.fixture
def packet(key, payload):
    return encrypt_measurement(key, "sensor-abc-123", 1, payload)


@pytest.fixture
def state(tmp_path, key):
    path = tmp_path / "sensor.sqlite3"
    device.initialize_sensor(path, "sensor-abc-123", "heart_rate", key)
    return path


def changed(packet, **fields):
    return Envelope.model_validate({**packet.model_dump(), **fields})


def install_phone(monkeypatch, handler):
    real_client = httpx.AsyncClient

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        assert kwargs["timeout"] == 5.0
        assert kwargs["headers"]["Accept-Encoding"] == "identity"
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(device.httpx, "AsyncClient", client)


@pytest.mark.parametrize(
    ("sensor_type", "value"), [("heart_rate", "76.5"), ("blood_pressure", "120/80")]
)
def test_valid_measurement_round_trip(key, sensor_type, value):
    payload = MeasurementPayload(sensor_type=sensor_type, value=value, measured_at=1_793_500_000)
    packet = encrypt_measurement(key, "sensor-abc-123", 1, payload)
    assert decrypt_measurement(key, packet) == payload
    assert base64.b64decode(packet.nonce) == (1).to_bytes(12, "big")


def test_fixed_aad_contract():
    assert canonical_aad("sensor-abc-123", 1) == (
        b'secsoft/ble/v1\x00{"counter":1,"sensor_id":"sensor-abc-123"}'
    )


@pytest.mark.parametrize("position", [0, -1], ids=["ciphertext", "authentication-tag"])
def test_modified_ciphertext_is_rejected(key, packet, position):
    data = bytearray(base64.b64decode(packet.ciphertext))
    data[position] ^= 1
    forged = changed(packet, ciphertext=base64.b64encode(data).decode("ascii"))
    with pytest.raises(AuthenticationError):
        decrypt_measurement(key, forged)


def test_modified_identity_is_rejected(key, packet):
    with pytest.raises(AuthenticationError):
        decrypt_measurement(key, changed(packet, sensor_id="sensor-def-456"))


def test_counter_and_matching_nonce_cannot_be_changed(key, packet):
    forged = changed(packet, counter=2, nonce=base64.b64encode((2).to_bytes(12, "big")).decode("ascii"))
    with pytest.raises(AuthenticationError):
        decrypt_measurement(key, forged)


def test_modified_nonce_is_rejected(key, packet):
    forged = changed(packet, nonce=base64.b64encode(bytes([255]) * 12).decode("ascii"))
    with pytest.raises(AuthenticationError):
        decrypt_measurement(key, forged)


def test_wrong_key_is_rejected(packet):
    with pytest.raises(AuthenticationError):
        decrypt_measurement(AESGCM.generate_key(bit_length=256), packet)


def test_decryption_requires_separate_hospital_replay_state(key, packet, payload):
    # The hospital integration tests exercise the durable replay gate.
    assert decrypt_measurement(key, packet) == payload
    assert decrypt_measurement(key, packet) == payload


@pytest.mark.parametrize(
    "fields",
    [
        {"counter": True},
        {"counter": "1"},
        {"counter": 0},
        {"counter": MAX_COUNTER + 1},
        {"patient_id": 1},
        {"nonce": "A" * 15},
        {"nonce": "=" * 16},
        {"ciphertext": "!" * 24},
        {"ciphertext": base64.b64encode(bytes(16)).decode("ascii")},
        {"ciphertext": "A" * 8193},
        {"ciphertext": "A" * 22 + "B="},
    ],
)
def test_invalid_envelopes_are_rejected(packet, fields):
    with pytest.raises(ValidationError):
        changed(packet, **fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"value": 76},
        {"value": "NaN"},
        {"value": "1e2"},
        {"value": "301"},
        {"value": "0"},
        {"measured_at": True},
        {"measured_at": 0},
        {"patient_name": "Do not send identifying fields"},
        {"sensor_type": "blood_pressure", "value": "80/120"},
        {"sensor_type": "blood_pressure", "value": "120/20"},
        {"sensor_type": "blood_pressure", "value": "500/300"},
    ],
)
def test_invalid_measurements_are_rejected(payload, fields):
    with pytest.raises(ValidationError):
        MeasurementPayload.model_validate({**payload.model_dump(), **fields})


def test_authentic_receipt_verifies(key, packet):
    receipt = make_receipt(key, packet)
    assert receipt.status == "stored"
    verify_receipt(key, packet, receipt)
    verify_receipt(key, packet, receipt.model_dump())


@pytest.mark.parametrize(
    "fields",
    [
        {"version": True},
        {"status": "forwarded"},
        {"counter": 2},
        {"sensor_id": "sensor-def-456"},
        {"packet_sha256": "0" * 64},
        {"mac": base64.b64encode(bytes(32)).decode("ascii")},
        {"patient_name": "No untrusted extra data"},
    ],
)
def test_tampered_receipt_is_rejected(key, packet, fields):
    receipt = make_receipt(key, packet).model_dump()
    with pytest.raises(AuthenticationError):
        verify_receipt(key, packet, {**receipt, **fields})


def test_receipt_from_another_packet_is_rejected(key, packet, payload):
    other_packet = encrypt_measurement(key, packet.sensor_id, 2, payload)
    with pytest.raises(AuthenticationError):
        verify_receipt(key, packet, make_receipt(key, other_packet))


def test_receipt_digest_binds_every_ciphertext_byte(key, packet):
    receipt = make_receipt(key, packet)
    data = bytearray(base64.b64decode(packet.ciphertext))
    data[0] ^= 1
    forged = changed(packet, ciphertext=base64.b64encode(data).decode("ascii"))
    with pytest.raises(AuthenticationError):
        verify_receipt(key, forged, receipt)


def test_receipt_signed_with_another_key_is_rejected(key, packet):
    with pytest.raises(AuthenticationError):
        verify_receipt(key, packet, make_receipt(AESGCM.generate_key(bit_length=256), packet))


def test_receipt_cannot_be_missing(key, packet):
    with pytest.raises(AuthenticationError):
        verify_receipt(key, packet, {"status": "forwarded"})


def test_counter_persists_after_reopening(state, payload, key):
    first = device.build_packet(state, payload)
    second = device.build_packet(state, payload)
    assert (first.counter, second.counter) == (1, 2)
    assert first.nonce != second.nonce
    assert decrypt_measurement(key, second) == payload


def test_parallel_builds_reserve_different_nonces(state, payload):
    with ThreadPoolExecutor(max_workers=8) as workers:
        packets = list(workers.map(lambda _: device.build_packet(state, payload), range(16)))
    assert sorted(packet.counter for packet in packets) == list(range(1, 17))
    assert len({packet.nonce for packet in packets}) == 16


def test_failed_encryption_still_consumes_counter(state, payload, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Injected encryption failure")

    with monkeypatch.context() as scoped:
        scoped.setattr(device, "encrypt_measurement", fail)
        with pytest.raises(RuntimeError):
            device.build_packet(state, payload)
    assert device.build_packet(state, payload).counter == 2


def test_missing_state_is_never_recreated(tmp_path, payload):
    path = tmp_path / "missing.sqlite3"
    with pytest.raises(device.SensorStateError):
        device.build_packet(path, payload)
    assert not path.exists()


def test_corrupt_state_is_never_reset(tmp_path, payload):
    path = tmp_path / "corrupt.sqlite3"
    original = b"This is not a sensor database."
    path.write_bytes(original)
    with pytest.raises(device.SensorStateError):
        device.build_packet(path, payload)
    assert path.read_bytes() == original


def test_provisioning_cannot_overwrite_existing_sensor(state, payload, key):
    device.build_packet(state, payload)
    original = state.read_bytes()
    with pytest.raises(device.SensorStateError):
        device.initialize_sensor(state, "sensor-abc-123", "heart_rate", key)
    assert state.read_bytes() == original
    assert device.build_packet(state, payload).counter == 2


def test_counter_exhaustion_refuses_without_reset(state, payload):
    with sqlite3.connect(state) as connection:
        connection.execute("UPDATE sensor_state SET counter = ?", (MAX_COUNTER,))
    with pytest.raises(device.SensorStateError):
        device.build_packet(state, payload)
    assert device.sensor_info(state)[2] == MAX_COUNTER


def test_provisioned_type_cannot_change(state):
    blood_pressure = MeasurementPayload(sensor_type="blood_pressure", value="120/80", measured_at=1_793_500_000)
    with pytest.raises(device.SensorStateError):
        device.build_packet(state, blood_pressure)
    assert device.sensor_info(state)[2] == 0


def test_state_path_with_spaces_and_unicode_works(tmp_path, key, payload):
    path = tmp_path / "test space é" / "sensor & state.sqlite3"
    device.initialize_sensor(path, "sensor-abc-123", "heart_rate", key)
    assert decrypt_measurement(key, device.build_packet(path, payload)) == payload


@pytest.mark.parametrize("status_code", [200, 201])
def test_sender_requires_and_accepts_bound_receipt(state, payload, key, monkeypatch, status_code):
    calls = []

    def handler(request):
        assert str(request.url) == device.SMARTPHONE_URL
        assert request.method == "POST"
        packet = Envelope.model_validate_json(request.content)
        assert set(json.loads(request.content)) == {"sensor_id", "counter", "nonce", "ciphertext"}
        assert decrypt_measurement(key, packet) == payload
        calls.append(packet)
        return httpx.Response(status_code, json=make_receipt(key, packet).model_dump())

    install_phone(monkeypatch, handler)
    receipt = device.send_packet(state, payload)
    assert isinstance(receipt, Receipt)
    assert receipt.counter == 1
    assert len(calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"status": "forwarded"},
        {"status": "stored", "medical_data": "must never be echoed"},
        {},
    ],
)
def test_fake_success_from_phone_is_not_accepted(state, payload, monkeypatch, body):
    install_phone(monkeypatch, lambda request: httpx.Response(200, json=body))
    with pytest.raises(device.DeliveryError, match="authentic hospital receipt"):
        device.send_packet(state, payload)
    assert device.sensor_info(state)[2] == 1


def test_sender_rejects_forged_mac(state, payload, key, monkeypatch):
    def handler(request):
        packet = Envelope.model_validate_json(request.content)
        receipt = make_receipt(key, packet).model_dump()
        receipt["mac"] = base64.b64encode(bytes(32)).decode("ascii")
        return httpx.Response(200, json=receipt)

    install_phone(monkeypatch, handler)
    with pytest.raises(device.DeliveryError, match="authentic hospital receipt"):
        device.send_packet(state, payload)


def test_sender_bounds_response_before_json_parse(state, payload, monkeypatch):
    install_phone(monkeypatch, lambda request: httpx.Response(200, content=b"x" * 4097))
    with pytest.raises(device.DeliveryError, match="size limit"):
        device.send_packet(state, payload)


@pytest.mark.parametrize("status_code", [302, 400, 401, 403, 409, 422, 429, 500, 502])
def test_sender_rejects_errors_and_redirects_without_retry(state, payload, monkeypatch, status_code):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status_code, headers={"Location": "https://attacker.invalid/"})

    install_phone(monkeypatch, handler)
    with pytest.raises(device.DeliveryError):
        device.send_packet(state, payload)
    assert len(calls) == 1
    assert device.sensor_info(state)[2] == 1


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_transport_failure_does_not_reset_counter(state, payload, monkeypatch, error):
    def handler(request):
        raise error("Do not expose internal errors.", request=request)

    install_phone(monkeypatch, handler)
    with pytest.raises(device.DeliveryError):
        device.send_packet(state, payload)
    assert device.build_packet(state, payload).counter == 2


def test_unencrypted_remote_transport_is_refused_before_sending(state, payload):
    with pytest.raises(ValueError):
        device.send_packet(state, payload, phone_url="http://attacker.invalid/receive_ble_data")
    assert device.sensor_info(state)[2] == 0


def test_sender_rejects_compression_before_reading_body(state, payload, monkeypatch):
    class MustNotRead(httpx.AsyncByteStream):
        async def __aiter__(self):
            raise AssertionError("Compressed response body must not be read")
            yield b""

    install_phone(
        monkeypatch,
        lambda request: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=MustNotRead()),
    )
    with pytest.raises(device.DeliveryError, match="Compressed receipts"):
        device.send_packet(state, payload)


@pytest.mark.parametrize("stage", ["headers", "body"])
def test_total_deadline_stops_slow_phone(state, payload, monkeypatch, stage):
    class SlowBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            while True:
                await asyncio.sleep(0.01)
                yield b" "

    async def handler(request):
        if stage == "headers":
            await asyncio.sleep(10)
        return httpx.Response(200, stream=SlowBody())

    monkeypatch.setattr(device, "TOTAL_DELIVERY_SECONDS", 0.03)
    install_phone(monkeypatch, handler)
    with pytest.raises(device.DeliveryError, match="Overall delivery deadline"):
        device.send_packet(state, payload)
    assert device.sensor_info(state)[2] == 1
