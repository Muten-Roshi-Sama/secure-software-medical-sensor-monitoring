"""Set isolated test paths BEFORE importing any hospital module.

The inherited suite drops and reseeds its engine. It must never point at the
developer's working hospital database or private sensor state.
"""

import base64
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile

_DIRECTORY = tempfile.TemporaryDirectory(prefix="secsoft-tests-")
_ROOT = Path(_DIRECTORY.name)
_PRIVATE = _ROOT / "hospital"
_PRIVATE.mkdir(mode=0o700)
_KEYFILE = _PRIVATE / "secrets.json"
_KEYFILE.write_text(json.dumps({
    "version": 1,
    "jwt_secret": secrets.token_urlsafe(48),
    "storage_key": base64.b64encode(secrets.token_bytes(32)).decode("ascii"),
    "sensor_keys": {
        identity: base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        for identity in ("sensor-abc-123", "sensor-def-456", "sensor-ghi-789")
    },
}), encoding="utf-8")
_KEYFILE.chmod(0o600)
_OVERRIDES = {
    "SECURE_MONITORING_HOME": str(_ROOT),
    "HOSPITAL_DB_PATH": str(_PRIVATE / "hospital.db"),
    "HOSPITAL_SECRETS_FILE": str(_KEYFILE),
    "ENV": "production",
    "ENABLE_DEV_ENDPOINTS": "0",
}
_PREVIOUS = {name: os.environ.get(name) for name in _OVERRIDES}
os.environ.update(_OVERRIDES)


def pytest_sessionfinish(session, exitstatus):
    database = sys.modules.get("src.hospital.database")
    if database is not None:
        database.engine.dispose()
    for name, value in _PREVIOUS.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    _DIRECTORY.cleanup()
