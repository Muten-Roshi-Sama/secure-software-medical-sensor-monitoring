"""Private configuration for the local team-9 proof of concept.

Only hospital code calls load_hospital_secrets(). The relay uses public CA
material. File permissions still require separate OS identities in a deployment.
"""

import base64
import binascii
import json
import os
from pathlib import Path
import re


class ConfigurationError(RuntimeError):
    pass


def runtime_root() -> Path:
    value = os.getenv("SECURE_MONITORING_HOME")
    return Path(value).expanduser().resolve() if value else Path.home() / ".secsoft" / "team9"


def hospital_secrets_path() -> Path:
    return Path(os.getenv("HOSPITAL_SECRETS_FILE", str(runtime_root() / "hospital" / "secrets.json")))


def _decode_key(value: object) -> bytes:
    if not isinstance(value, str):
        raise ValueError("invalid key format")
    key = base64.b64decode(value, validate=True)
    if len(key) != 32 or base64.b64encode(key).decode("ascii") != value:
        raise ValueError("invalid key format")
    return key


def load_hospital_secrets() -> dict:
    """Read trusted private configuration, with no hardcoded fallback."""
    try:
        with hospital_secrets_path().open("rb") as source:
            raw = source.read(131073)
        if len(raw) > 131072:
            raise ValueError("configuration too large")
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {"version", "jwt_secret", "storage_key", "sensor_keys"}:
            raise ValueError("invalid configuration")
        if type(data["version"]) is not int or data["version"] != 1:
            raise ValueError("invalid version")
        jwt_secret = data["jwt_secret"]
        if not isinstance(jwt_secret, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", jwt_secret):
            raise ValueError("invalid signing secret")
        registry = data["sensor_keys"]
        if not isinstance(registry, dict) or not 1 <= len(registry) <= 1000:
            raise ValueError("invalid registry")
        if any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) for name in registry):
            raise ValueError("invalid sensor identity")
        keys = {name: _decode_key(value) for name, value in registry.items()}
        storage_key = _decode_key(data["storage_key"])
        if len(set(keys.values())) != len(keys) or storage_key in keys.values():
            raise ValueError("keys must have separate purposes")
        return {"jwt_secret": jwt_secret, "storage_key": storage_key, "sensor_keys": keys}
    except (OSError, ValueError, TypeError, KeyError, binascii.Error):
        raise ConfigurationError(
            "Private hospital configuration is missing or invalid. Run the documented setup; never use a default secret."
        ) from None
