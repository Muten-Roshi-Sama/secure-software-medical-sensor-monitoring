"""Shared sensor/hospital format; the relay never needs a sensor key.

AEAD verifies a packet but does not remember it. The hospital separately enforces
durable replay protection and freshness before issuing a receipt.
"""

import base64
import binascii
from decimal import Decimal
import hashlib
import hmac
import json
import re
from typing import Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

MAX_COUNTER = 2**63 - 1
AAD_PREFIX = b"secsoft/ble/v1\0"
RECEIPT_INFO = b"secsoft/receipt/v1"


class AuthenticationError(ValueError):
    """Invalid or unauthenticated message; do not disclose crypto internals."""


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, revalidate_instances="always"
    )


class Header(StrictModel):
    sensor_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    counter: int = Field(ge=1, le=MAX_COUNTER)


def canonical_json(value: dict) -> bytes:
    """The exact bytes used for protocol hashes and MACs."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


def decode_base64(value: str) -> bytes:
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Invalid Base64.") from None
    if base64.b64encode(decoded).decode("ascii") != value:
        raise ValueError("Use canonical standard Base64.")
    return decoded


class Envelope(Header):
    nonce: str = Field(min_length=16, max_length=16, pattern=r"^[A-Za-z0-9+/]{16}$")
    ciphertext: str = Field(min_length=24, max_length=8192)

    @field_validator("ciphertext")
    @classmethod
    def validate_ciphertext(cls, value: str) -> str:
        if len(decode_base64(value)) < 17:
            raise ValueError("Ciphertext must contain data and a 16-byte GCM tag.")
        return value


class MeasurementPayload(StrictModel):
    sensor_type: Literal["heart_rate", "blood_pressure"]
    value: str = Field(min_length=1, max_length=64)
    measured_at: int = Field(ge=1, le=MAX_COUNTER)

    @model_validator(mode="after")
    def validate_value(self):
        # Demo input bounds; these are not medical assessment rules.
        if self.sensor_type == "heart_rate":
            if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", self.value):
                raise ValueError("Heart rate must be a decimal number string.")
            if not Decimal("1") <= Decimal(self.value) <= Decimal("300"):
                raise ValueError("Heart rate is outside the demo bounds.")
        else:
            match = re.fullmatch(r"([0-9]{2,3})/([0-9]{2,3})", self.value)
            if match is None:
                raise ValueError("Blood pressure must use systolic/diastolic format.")
            systolic, diastolic = map(int, match.groups())
            if not (50 <= systolic <= 300 and 30 <= diastolic <= 200 and diastolic < systolic):
                raise ValueError("Blood pressure is outside the demo bounds.")
        return self


class Receipt(Header):
    version: Literal[1]
    packet_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    status: Literal["stored"]
    mac: str = Field(min_length=44, max_length=44)

    @field_validator("version", mode="before")
    @classmethod
    def strict_version(cls, value):
        if type(value) is not int:
            raise ValueError("Receipt version must be an integer.")
        return value

    @field_validator("mac")
    @classmethod
    def validate_mac(cls, value: str) -> str:
        if len(decode_base64(value)) != 32:
            raise ValueError("Receipt MAC must contain 32 bytes.")
        return value


def validate_key(key: bytes) -> None:
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("AES-256-GCM needs a 32-byte secret key.")


def canonical_aad(sensor_id: str, counter: int) -> bytes:
    header = Header(sensor_id=sensor_id, counter=counter)
    return AAD_PREFIX + canonical_json(header.model_dump())


def encrypt_measurement(
    key: bytes, sensor_id: str, counter: int, payload: MeasurementPayload
) -> Envelope:
    """Caller must durably reserve a never-used counter for this key first."""
    validate_key(key)
    aad = canonical_aad(sensor_id, counter)
    payload = MeasurementPayload.model_validate(payload)
    nonce = counter.to_bytes(12, "big")
    ciphertext = AESGCM(key).encrypt(nonce, canonical_json(payload.model_dump()), aad)
    return Envelope(
        sensor_id=sensor_id,
        counter=counter,
        nonce=base64.b64encode(nonce).decode("ascii"),
        ciphertext=base64.b64encode(ciphertext).decode("ascii"),
    )


def decrypt_measurement(key: bytes, packet: Envelope) -> MeasurementPayload:
    """Authenticate/decrypt; replay/freshness checks remain hospital duties."""
    try:
        validate_key(key)
        packet = Envelope.model_validate(packet)
        nonce = decode_base64(packet.nonce)
        if nonce != packet.counter.to_bytes(12, "big"):
            raise ValueError("Nonce and counter mismatch.")
        plaintext = AESGCM(key).decrypt(
            nonce, decode_base64(packet.ciphertext), canonical_aad(packet.sensor_id, packet.counter)
        )
        return MeasurementPayload.model_validate_json(plaintext)
    except (InvalidTag, ValidationError, ValueError, TypeError):
        raise AuthenticationError("Invalid or unauthenticated message.") from None


def packet_digest(packet: Envelope) -> str:
    packet = Envelope.model_validate(packet)
    return hashlib.sha256(canonical_json(packet.model_dump())).hexdigest()


def _receipt_key(key: bytes) -> bytes:
    validate_key(key)
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=RECEIPT_INFO).derive(key)


def _receipt_body(packet: Envelope) -> dict:
    return {
        "version": 1,
        "sensor_id": packet.sensor_id,
        "counter": packet.counter,
        "packet_sha256": packet_digest(packet),
        "status": "stored",
    }


def make_receipt(key: bytes, packet: Envelope) -> Receipt:
    """Hospital calls this only after authentication and a durable DB commit.

    A shared-key MAC authenticates the hospital to this trusted sensor; it is
    not a publicly verifiable signature or proof against a compromised sensor.
    """
    packet = Envelope.model_validate(packet)
    body = _receipt_body(packet)
    mac = hmac.new(_receipt_key(key), canonical_json(body), hashlib.sha256).digest()
    return Receipt(**body, mac=base64.b64encode(mac).decode("ascii"))


def verify_receipt(key: bytes, packet: Envelope, receipt: Receipt | dict) -> None:
    """Accept only an authentic 'stored' receipt for this exact packet."""
    try:
        packet = Envelope.model_validate(packet)
        receipt = Receipt.model_validate(receipt)
        expected_body = _receipt_body(packet)
        body = receipt.model_dump(exclude={"mac"})
        if body != expected_body:
            raise ValueError("Receipt belongs to another packet.")
        expected_mac = hmac.new(
            _receipt_key(key), canonical_json(body), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected_mac, decode_base64(receipt.mac)):
            raise ValueError("Invalid receipt MAC.")
    except (ValidationError, ValueError, TypeError):
        raise AuthenticationError("No authentic hospital receipt for this packet.") from None
