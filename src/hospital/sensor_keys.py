"""Load private sensor keys and provision a fresh, separate demo database."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets

from sqlmodel import Session, create_engine, select

from src.common.protocol import Header, decode_base64, validate_key
from .database import seed_db
from .models import Sensor, SensorReplayState


def load_sensor_keys() -> dict[str, bytes]:
    """Require a separate key per sensor; never use a default secret."""
    try:
        with open(os.environ["HOSPITAL_SENSOR_KEYS"], "rb") as source:
            raw = source.read(131073)
        if len(raw) > 131072:
            raise ValueError("Sensor key file is too large.")
        registry = json.loads(raw)
        if not isinstance(registry, dict) or not 1 <= len(registry) <= 1000:
            raise ValueError("Invalid sensor registry.")
        keys = {}
        for identity, value in registry.items():
            Header(sensor_id=identity, counter=1)
            if not isinstance(value, str):
                raise ValueError("Invalid sensor key.")
            key = decode_base64(value)
            validate_key(key)
            keys[identity] = key
        if len(set(keys.values())) != len(keys):
            raise ValueError("Each sensor needs its own key.")
        return keys
    except (OSError, KeyError, ValueError, TypeError):
        raise RuntimeError("Hospital sensor keys are missing or invalid.") from None


def provision(directory: Path) -> None:
    """Create new demo state only; never reset existing keys, counters or data."""
    from src.sensor.device import initialize_sensor

    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    (directory / "sensor").mkdir(mode=0o700)
    demo_engine = create_engine(f"sqlite:///{directory / 'hospital.db'}")
    try:
        seed_db(demo_engine)
        keys = {}
        with Session(demo_engine) as session:
            for sensor in session.exec(select(Sensor)).all():
                key = secrets.token_bytes(32)
                keys[sensor.sensor_uuid] = base64.b64encode(key).decode("ascii")
                initialize_sensor(
                    directory / "sensor" / f"{sensor.sensor_uuid}.sqlite3",
                    sensor.sensor_uuid, sensor.sensor_type, key,
                )
                session.add(SensorReplayState(
                    sensor_id=sensor.id, key_fingerprint=hashlib.sha256(key).hexdigest(),
                ))
            # Only hospital reads this file; the relay gets no sensor key.
            key_path = directory / "sensor-keys.json"
            with key_path.open("x", encoding="utf-8") as output:
                key_path.chmod(0o600)
                json.dump(keys, output)
            session.commit()
    finally:
        demo_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        provision(args.directory)
    except (FileExistsError, RuntimeError) as error:
        parser.exit(1, f"Provisioning stopped: {error}\n")
    print(f"Demo database, separate sensor keys and counters created in {args.directory}")
