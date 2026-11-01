"""Send one simulated BLE measurement from an already provisioned sensor."""

import argparse
from pathlib import Path
import secrets
import sys
import time

from pydantic import ValidationError

from src.common.protocol import Header, MeasurementPayload
from src.sensor.device import DeliveryError, SensorStateError, send_packet, sensor_info


def _fake_payload(sensor_type: str) -> MeasurementPayload:
    if sensor_type == "heart_rate":
        value = str(70 + secrets.randbelow(26))
    else:
        value = f"{115 + secrets.randbelow(11)}/{75 + secrets.randbelow(11)}"
    return MeasurementPayload(sensor_type=sensor_type, value=value, measured_at=int(time.time()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send one encrypted simulated BLE measurement.")
    parser.add_argument("--sensor-id", default="sensor-abc-123")
    parser.add_argument("--state", type=Path, help="Explicit private sensor state path (for isolated tests).")
    args = parser.parse_args(argv)

    try:
        Header(sensor_id=args.sensor_id, counter=1)  # Reject path-like sensor IDs.
        if args.state is None:
            from src.common.settings import runtime_root
            state = Path(runtime_root()) / "sensor" / f"{args.sensor_id}.sqlite3"
        else:
            state = args.state
        sensor_id, sensor_type, _ = sensor_info(state)
        if sensor_id != args.sensor_id:
            raise SensorStateError("Requested sensor ID does not match this private state file.")
        receipt = send_packet(state, _fake_payload(sensor_type))
        print(f"Hospital receipt verified: sensor={receipt.sensor_id}, counter={receipt.counter}, status=stored")
    except (SensorStateError, DeliveryError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (ValidationError, ValueError):
        print("Error: invalid sensor configuration or measurement.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
