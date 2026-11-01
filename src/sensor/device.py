"""Persistent sensor state and opaque delivery through the untrusted phone.

Sensor state is trusted. Never clone/restore an old counter with its old key;
reprovision a new key/identity after state loss or suspected compromise.
"""

import asyncio
import os
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from src.common.protocol import (
    AuthenticationError,
    Envelope,
    Header,
    MAX_COUNTER,
    MeasurementPayload,
    Receipt,
    encrypt_measurement,
    validate_key,
    verify_receipt,
)

SMARTPHONE_URL = "http://127.0.0.1:8001/receive_ble_data"
MAX_RECEIPT_BYTES = 4096
TOTAL_DELIVERY_SECONDS = 10.0
SENSOR_TYPES = {"heart_rate", "blood_pressure"}


class SensorStateError(RuntimeError):
    """Do not silently recreate a missing key or reset a counter."""


class DeliveryError(RuntimeError):
    """The hospital has not authentically confirmed durable receipt."""


def initialize_sensor(state_path: Path, sensor_id: str, sensor_type: str, key: bytes) -> None:
    """Provision exclusively into a new file; setup supplies a fresh per-sensor key."""
    Header(sensor_id=sensor_id, counter=1)
    validate_key(key)
    if sensor_type not in SENSOR_TYPES:
        raise ValueError("Unsupported sensor type.")
    state_path = Path(state_path).expanduser().absolute()
    try:
        state_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(state_path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        os.close(descriptor)
    except FileExistsError:
        raise SensorStateError("Sensor state already exists; provisioning never overwrites it.") from None
    except OSError:
        raise SensorStateError("Cannot create private sensor state.") from None

    connection = None
    try:
        connection = sqlite3.connect(state_path, isolation_level=None)
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """CREATE TABLE sensor_state (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                sensor_id TEXT NOT NULL,
                sensor_type TEXT NOT NULL,
                key BLOB NOT NULL CHECK (length(key) = 32),
                counter INTEGER NOT NULL CHECK (counter >= 0 AND counter <= 9223372036854775807)
            )"""
        )
        connection.execute(
            "INSERT INTO sensor_state VALUES (1, ?, ?, ?, 0)",
            (sensor_id, sensor_type, key),
        )
        connection.commit()
    except sqlite3.Error:
        # Leave a partial file closed rather than silently reusing/resetting state.
        raise SensorStateError("Sensor provisioning failed; this state must not be used.") from None
    finally:
        if connection is not None:
            connection.close()


def _open_state(state_path: Path) -> sqlite3.Connection:
    path = Path(state_path).expanduser().absolute()
    return sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=10, isolation_level=None)


def _read_state(connection: sqlite3.Connection) -> tuple[str, str, bytes, int]:
    rows = connection.execute(
        "SELECT singleton, sensor_id, sensor_type, key, counter FROM sensor_state"
    ).fetchmany(2)
    if len(rows) != 1 or rows[0][0] != 1:
        raise SensorStateError("Invalid sensor state.")
    _, sensor_id, sensor_type, key, counter = rows[0]
    Header(sensor_id=sensor_id, counter=1)
    validate_key(key)
    if sensor_type not in SENSOR_TYPES or type(counter) is not int or not 0 <= counter <= MAX_COUNTER:
        raise SensorStateError("Invalid sensor type or persistent counter.")
    return sensor_id, sensor_type, key, counter


def sensor_info(state_path: Path) -> tuple[str, str, int]:
    """Return non-secret metadata for the CLI; do not return the key."""
    connection = None
    try:
        connection = _open_state(state_path)
        sensor_id, sensor_type, _, counter = _read_state(connection)
        return sensor_id, sensor_type, counter
    except (sqlite3.Error, OSError, ValidationError, ValueError):
        raise SensorStateError("Sensor state is missing, invalid or inaccessible; run setup for a new demo.") from None
    finally:
        if connection is not None:
            connection.close()


def _build_packet_with_key(state_path: Path, payload: MeasurementPayload) -> tuple[Envelope, bytes]:
    payload = MeasurementPayload.model_validate(payload)
    connection = None
    try:
        connection = _open_state(state_path)
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("BEGIN IMMEDIATE")
        sensor_id, sensor_type, key, previous_counter = _read_state(connection)
        if payload.sensor_type != sensor_type:
            raise SensorStateError("Measurement type does not match the provisioned sensor.")
        if previous_counter == MAX_COUNTER:
            raise SensorStateError("Sensor counter exhausted; reprovision with a new key.")
        counter = previous_counter + 1
        connection.execute("UPDATE sensor_state SET counter = ? WHERE singleton = 1", (counter,))
        connection.commit()
    except (sqlite3.Error, OSError, ValidationError, ValueError):
        raise SensorStateError("Sensor state is missing, invalid or inaccessible; no counter was reset.") from None
    finally:
        if connection is not None:
            connection.close()

    # The counter remains consumed after a crash, encryption error or network error.
    return encrypt_measurement(key, sensor_id, counter, payload), key


def build_packet(state_path: Path, payload: MeasurementPayload) -> Envelope:
    packet, _ = _build_packet_with_key(state_path, payload)
    return packet


def _check_phone_url(phone_url: str) -> None:
    parsed = urlsplit(phone_url)
    if not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Invalid smartphone URL.")
    if parsed.scheme == "https":
        return
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Plain HTTP is allowed only for the local BLE simulation.")


async def _exchange(packet: Envelope, phone_url: str) -> bytes:
    """Bound the entire request, including a peer that slowly trickles bytes."""
    try:
        async with asyncio.timeout(TOTAL_DELIVERY_SECONDS):
            async with httpx.AsyncClient(
                timeout=5.0,
                trust_env=False,
                follow_redirects=False,
                headers={"Accept-Encoding": "identity"},
            ) as client:
                async with client.stream("POST", phone_url, json=packet.model_dump()) as response:
                    if not 200 <= response.status_code < 300:
                        raise DeliveryError(
                            f"Delivery not confirmed (HTTP {response.status_code}); check the phone and hospital."
                        )
                    if response.headers.get("Content-Encoding", "").strip().lower() not in {"", "identity"}:
                        raise DeliveryError("Compressed receipts are not accepted.")
                    # Mock transports can supply already-buffered responses. Real
                    # network responses are streamed raw, without decompression.
                    if response.is_stream_consumed:
                        if len(response.content) > MAX_RECEIPT_BYTES:
                            raise DeliveryError("Receipt exceeds the response size limit.")
                        return response.content
                    body = bytearray()
                    async for chunk in response.aiter_raw(chunk_size=1024):
                        if len(body) + len(chunk) > MAX_RECEIPT_BYTES:
                            raise DeliveryError("Receipt exceeds the response size limit.")
                        body.extend(chunk)
                    return bytes(body)
    except TimeoutError:
        raise DeliveryError("Overall delivery deadline exceeded; hospital storage is not confirmed.") from None


def send_packet(
    state_path: Path,
    payload: MeasurementPayload,
    phone_url: str = SMARTPHONE_URL,
) -> Receipt:
    """Synchronous CLI API: send once, require a MACed receipt for this packet."""
    _check_phone_url(phone_url)
    packet, key = _build_packet_with_key(state_path, payload)
    try:
        body = asyncio.run(_exchange(packet, phone_url))
        receipt = Receipt.model_validate_json(bytes(body))
        verify_receipt(key, packet, receipt)
        return receipt
    except httpx.TimeoutException:
        raise DeliveryError("Delivery timed out; hospital storage is not confirmed.") from None
    except httpx.RequestError:
        raise DeliveryError("Cannot reach the smartphone; hospital storage is not confirmed.") from None
    except (ValidationError, AuthenticationError, ValueError):
        raise DeliveryError("The smartphone did not return an authentic hospital receipt.") from None
