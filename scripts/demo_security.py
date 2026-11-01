"""Run the real sensor -> phone -> TLS hospital chain in a disposable demo.

Only newly started loopback servers are targeted. Existing databases, keys,
running services and the user's normal demo are left alone.
"""

import base64
from contextlib import closing
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time

import httpx

from src.common.protocol import (
    AuthenticationError, Envelope, MeasurementPayload, Receipt,
    encrypt_measurement, verify_receipt,
)
from src.sensor.device import build_packet, send_packet

PROJECT = Path(__file__).resolve().parents[1]


class Service:
    def __init__(self, name: str, port: int, environment: dict, log: Path):
        self.name, self.port, self.environment, self.log = name, port, environment, log
        self.process = None
        self.output = None

    def start(self):
        self.output = self.log.open("ab")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "scripts.run", self.name, "--port", str(self.port)],
            cwd=PROJECT, env=self.environment, stdout=self.output, stderr=subprocess.STDOUT,
        )

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            if os.name == "nt":
                # Windows venv python.exe can be a launcher with a child
                # interpreter. Terminating only the launcher leaves the real
                # server running, holding its log and database open.
                result = subprocess.run(
                    ["taskkill.exe", "/PID", str(self.process.pid), "/T", "/F"],
                    capture_output=True, timeout=10,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if result.returncode and self.process.poll() is None:
                    raise RuntimeError(f"Could not stop the disposable {self.name} process tree.")
                self.process.wait(timeout=7)
            else:
                self.process.terminate()
                try:
                    self.process.wait(timeout=7)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=3)
        if self.output is not None:
            self.output.close()
            self.output = None


def wait_ready(service: Service, client: httpx.Client, route: str) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if service.process.poll() is not None:
            raise RuntimeError(f"{service.name} could not start; inspect its demo log.")
        try:
            if client.get(route).status_code == 200:
                return
        except httpx.RequestError:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"{service.name} did not become ready.")


def free_ports() -> tuple[int, int]:
    with socket.socket() as first, socket.socket() as second:
        first.bind(("127.0.0.1", 0))
        second.bind(("127.0.0.1", 0))
        return first.getsockname()[1], second.getsockname()[1]


def run_demo() -> int:
    passed = 0

    def check(condition: bool, label: str):
        nonlocal passed
        if not condition:
            raise RuntimeError(f"FAIL: {label}")
        passed += 1
        print(f"PASS {passed:02d}: {label}", flush=True)

    with tempfile.TemporaryDirectory(prefix="team9-real-flow-") as temporary:
        temp = Path(temporary)
        root = temp / "runtime"
        environment = os.environ.copy()
        for name in ("HOSPITAL_DB_PATH", "HOSPITAL_SECRETS_FILE", "HOSPITAL_URL", "HOSPITAL_CA_CERT"):
            environment.pop(name, None)
        environment.update(SECURE_MONITORING_HOME=str(root), ENV="production", ENABLE_DEV_ENDPOINTS="0", PYTHONUNBUFFERED="1")
        print("Preparing an isolated demo with fresh keys and certificates...", flush=True)
        setup = subprocess.run(
            [sys.executable, "-m", "scripts.setup_demo"], cwd=PROJECT, env=environment,
            capture_output=True, text=True, timeout=45,
        )
        if setup.returncode:
            raise RuntimeError("Fresh demo setup failed: " + setup.stderr[-3000:])

        hospital_port, phone_port = free_ports()
        hospital_url = f"https://127.0.0.1:{hospital_port}"
        phone_url = f"http://127.0.0.1:{phone_port}"
        environment["HOSPITAL_URL"] = hospital_url + "/ingest"
        services = [
            Service("hospital", hospital_port, environment, temp / "hospital.log"),
            Service("smartphone", phone_port, environment, temp / "smartphone.log"),
        ]
        context = ssl.create_default_context(cafile=str(root / "public" / "ca.crt"))
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        config = json.loads((root / "hospital" / "secrets.json").read_text())
        key = base64.b64decode(config["sensor_keys"]["sensor-abc-123"])
        accounts = json.loads((root / "hospital" / "demo-accounts.json").read_text())
        state = root / "sensor" / "sensor-abc-123.sqlite3"

        def measurement(value="83", age=0):
            return MeasurementPayload(sensor_type="heart_rate", value=value, measured_at=int(time.time()) - age)

        try:
            for service in services:
                service.start()
            with httpx.Client(base_url=hospital_url, verify=context, trust_env=False, timeout=5) as hospital, \
                 httpx.Client(base_url=phone_url, trust_env=False, timeout=5) as phone:
                wait_ready(services[0], hospital, "/")
                wait_ready(services[1], phone, "/health")
                check(hospital.get("/").status_code == 200, "Hospital reachable with verified TLS 1.3")
                check(phone.get("/health").status_code == 200, "Smartphone relay reachable")

                refused = False
                try:
                    with httpx.Client(trust_env=False, timeout=3) as wrong_ca:
                        wrong_ca.get(hospital_url + "/")
                except httpx.ConnectError:
                    refused = True
                check(refused, "Untrusted hospital certificate refused")

                legacy_tls = ssl.create_default_context(cafile=str(root / "public" / "ca.crt"))
                legacy_tls.minimum_version = legacy_tls.maximum_version = ssl.TLSVersion.TLSv1_2
                refused = False
                try:
                    with httpx.Client(verify=legacy_tls, trust_env=False, timeout=3) as legacy:
                        legacy.get(hospital_url + "/")
                except httpx.ConnectError:
                    refused = True
                check(refused, "TLS 1.2 connection refused by the TLS 1.3 hospital")

                packet = build_packet(state, measurement())
                accepted = phone.post("/receive_ble_data", json=packet.model_dump())
                check(accepted.status_code == 200, "Valid encrypted measurement travels through the phone")
                receipt = Receipt.model_validate(accepted.json())
                verify_receipt(key, packet, receipt)
                check(True, "Sensor authenticates the hospital receipt for this exact packet")

                forged_receipt = receipt.model_dump()
                bad_mac = bytearray(base64.b64decode(forged_receipt["mac"]))
                bad_mac[0] ^= 1
                forged_receipt["mac"] = base64.b64encode(bad_mac).decode("ascii")
                refused = False
                try:
                    verify_receipt(key, packet, forged_receipt)
                except AuthenticationError:
                    refused = True
                check(refused, "Forged phone success receipt rejected by the sensor")
                check(phone.post("/receive_ble_data", json=packet.model_dump()).status_code == 409,
                      "Replay of an accepted packet rejected")

                next_packet = build_packet(state, measurement("84"))
                modified = next_packet.model_dump()
                ciphertext = bytearray(base64.b64decode(modified["ciphertext"]))
                ciphertext[0] ^= 1
                modified["ciphertext"] = base64.b64encode(ciphertext).decode("ascii")
                check(phone.post("/receive_ble_data", json=modified).status_code == 401,
                      "Modified ciphertext rejected")
                header_change = next_packet.model_dump()
                header_change["counter"] += 1000
                header_change["nonce"] = base64.b64encode(header_change["counter"].to_bytes(12, "big")).decode("ascii")
                check(phone.post("/receive_ble_data", json=header_change).status_code == 401,
                      "Changed counter and nonce cannot bypass authentication")
                identity_change = {**next_packet.model_dump(), "sensor_id": "sensor-ghi-789"}
                check(phone.post("/receive_ble_data", json=identity_change).status_code == 401,
                      "Changing the sensor identity cannot move a measurement to another patient")
                unknown = {**next_packet.model_dump(), "sensor_id": "unknown-sensor"}
                check(phone.post("/receive_ble_data", json=unknown).status_code == 401,
                      "Unknown sensor rejected")
                forged = encrypt_measurement(os.urandom(32), next_packet.sensor_id, next_packet.counter, measurement())
                check(phone.post("/receive_ble_data", json=forged.model_dump()).status_code == 401,
                      "Packet made with a different key rejected")
                accepted_next = phone.post("/receive_ble_data", json=next_packet.model_dump())
                check(accepted_next.status_code == 200, "Rejected forgeries do not advance the hospital replay counter")
                verify_receipt(key, next_packet, accepted_next.json())

                old = build_packet(state, measurement(age=25 * 60 * 60))
                check(phone.post("/receive_ble_data", json=old.model_dump()).status_code == 422,
                      "Authentic but expired measurement rejected")
                check(phone.post("/receive_ble_data", json={}).status_code == 422, "Malformed packet rejected")
                check(phone.post("/receive_ble_data", content=b"x" * 16385).status_code == 413,
                      "Oversized message rejected by the phone")
                check(hospital.post("/ingest", content=b"x" * 16385).status_code == 413,
                      "Oversized message rejected independently by the hospital")
                check(hospital.post("/api/dev/reset").status_code == 403, "Destructive development route disabled")
                check(hospital.get("/api/doctor/patients").status_code == 401, "Medical access without a token refused")

                def headers(username):
                    response = hospital.post("/api/auth/login", json={"username": username, "password": accounts[username]["password"]})
                    if response.status_code != 200:
                        raise RuntimeError("Demo account login failed.")
                    return {"Authorization": "Bearer " + response.json()["access_token"]}

                smith = headers("dr_smith")
                john = accounts["patient_john"]["id"]
                jane = accounts["patient_jane"]["id"]
                data = hospital.get(f"/api/doctor/patient/{john}/measurements", headers=smith)
                check(data.status_code == 200 and any(row["value"] == "83" for row in data.json()["measurements"]),
                      "Existing doctor API reads the actual ingested value after authorization")
                house = headers("dr_house")
                check(hospital.get(f"/api/doctor/patient/{jane}/measurements", headers=house).status_code == 403,
                      "Doctor is still blocked from an unassigned patient")
                patient = headers("patient_john")
                data = hospital.get("/api/patient/me/measurements", headers=patient)
                check(data.status_code == 200 and any(row["value"] == "83" for row in data.json()["measurements"]),
                      "Existing patient API reads its own ingested value")
                researcher = headers("researcher_alice")
                data = hospital.get("/api/researcher/anonymized-data", headers=researcher)
                check(data.status_code == 200 and any(row["value"] == "83" for row in data.json()["data"])
                      and all(set(row) == {"sensor_type", "value", "time"} for row in data.json()["data"]),
                      "Research API returns the ingested value without direct patient or sensor IDs")

                with closing(sqlite3.connect(root / "hospital" / "hospital.db")) as database:
                    values = database.execute("SELECT value FROM measurements UNION ALL SELECT value FROM anonym_measurements").fetchall()
                check(bool(values) and all(value.startswith("enc:v1:") for (value,) in values),
                      "Medical values are encrypted in both hospital tables")

                services[0].stop()
                services[0].start()
                wait_ready(services[0], hospital, "/")
                check(phone.post("/receive_ble_data", json=packet.model_dump()).status_code == 409,
                      "Replay remains rejected after an actual hospital process restart")
                final_receipt = send_packet(state, measurement("86"), phone_url + "/receive_ble_data")
                check(final_receipt.status == "stored", "Real sensor sender verifies a new receipt after hospital restart")

            print(f"\n{passed}/{passed} live checks passed. Only the disposable local demo was used.", flush=True)
            return 0
        except Exception:
            for service in services:
                if service.log.exists():
                    print(f"--- {service.name} diagnostic log ---", file=sys.stderr)
                    print(service.log.read_text(errors="replace")[-4000:], file=sys.stderr)
            raise
        finally:
            for service in reversed(services):
                service.stop()


def main() -> int:
    try:
        return run_demo()
    except (RuntimeError, OSError, ValueError, httpx.RequestError, subprocess.SubprocessError) as error:
        print(f"Demo stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
