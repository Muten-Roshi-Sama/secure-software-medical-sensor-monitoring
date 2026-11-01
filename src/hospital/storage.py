"""Authenticated at-rest values, decrypted only after route authorization.

This protects value/row binding, not deletion, full DB rollback or changes to
users/assignments. Those need the team's separate integrity and audit design.
"""

import base64
import binascii
from datetime import datetime, timezone
import json
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.common.settings import load_hospital_secrets
from .models import AnonymMeasurement, Measurement

PREFIX = "enc:v1:"


class StorageIntegrityError(RuntimeError):
    """Never return a value whose authenticated storage check failed."""


def _metadata(row: Measurement | AnonymMeasurement) -> bytes:
    if row.id is None or type(row.id) is not int or row.id < 1:
        raise ValueError("Flush the new row before encrypting its value.")
    instant = row.recorded_at
    if not isinstance(instant, datetime):
        raise ValueError("Stored timestamp is invalid.")
    # SQLite stores naive UTC datetimes; normalize before and after reload.
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    timestamp = instant.astimezone(timezone.utc).isoformat(timespec="microseconds")
    if isinstance(row, Measurement):
        fields = {"table": "measurements", "id": row.id, "sensor_id": row.sensor_id, "recorded_at": timestamp}
    elif isinstance(row, AnonymMeasurement):
        fields = {"table": "anonym_measurements", "id": row.id, "sensor_type": row.sensor_type, "recorded_at": timestamp}
    else:
        raise ValueError("Unsupported storage row.")
    return b"secsoft/storage/v1\0" + json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def protect_value(row: Measurement | AnonymMeasurement, plaintext: str) -> str:
    """Assign and return the encrypted value after a row has its database ID."""
    if not isinstance(plaintext, str) or not 1 <= len(plaintext.encode("utf-8")) <= 4096:
        raise ValueError("Measurement value must be nonempty bounded text.")
    key = load_hospital_secrets()["storage_key"]
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), _metadata(row))
    row.value = PREFIX + base64.b64encode(nonce + ciphertext).decode("ascii")
    return row.value


def read_value(row: Measurement | AnonymMeasurement) -> str:
    try:
        if not isinstance(row.value, str) or not row.value.startswith(PREFIX) or len(row.value) > 8192:
            raise ValueError("Unprotected or oversized value.")
        encoded = row.value[len(PREFIX):]
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) < 29 or base64.b64encode(raw).decode("ascii") != encoded:
            raise ValueError("Invalid protected value.")
        key = load_hospital_secrets()["storage_key"]
        plaintext = AESGCM(key).decrypt(raw[:12], raw[12:], _metadata(row))
        return plaintext.decode("utf-8")
    except (InvalidTag, ValueError, TypeError, binascii.Error):
        raise StorageIntegrityError("Stored measurement integrity check failed.") from None
