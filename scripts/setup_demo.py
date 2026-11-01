"""One-time local provisioning. Never replaces an existing demo or sensor key."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from src.common.settings import runtime_root


def _write_new(path: Path, data: bytes, *, public: bool = False) -> None:
    with path.open("xb") as output:
        output.write(data)
    path.chmod(0o644 if public else 0o600)


def create_tls(root: Path) -> None:
    """Generate a local CA and localhost server certificate; discard CA key."""
    now = datetime.now(timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Team 9 local demo CA")])
    ca = (
        x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
        .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
            key_encipherment=False, data_encipherment=False, key_agreement=False,
            key_cert_sign=True, crl_sign=True, encipher_only=None, decipher_only=None), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    server_key = ec.generate_private_key(ec.SECP256R1())
    server_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    certificate = (
        x509.CertificateBuilder().subject_name(server_name).issuer_name(ca.subject)
        .public_key(server_key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=90))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
            x509.IPAddress(ipaddress.ip_address("::1")),
        ]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
            key_encipherment=False, data_encipherment=False, key_agreement=False,
            key_cert_sign=False, crl_sign=False, encipher_only=None, decipher_only=None), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    _write_new(root / "public" / "ca.crt", ca.public_bytes(serialization.Encoding.PEM), public=True)
    _write_new(root / "hospital" / "server.crt", certificate.public_bytes(serialization.Encoding.PEM), public=True)
    _write_new(root / "hospital" / "server.key", server_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))


def provision() -> Path:
    root = runtime_root()
    # The whole directory is a provisioning unit. No reset/force flag is offered.
    if root.exists():
        raise RuntimeError("Deze demo bestaat al. Gebruik de startcommando's; de sleutels en tellers worden niet overschreven.")
    # Reject external database/key overrides: setup must not touch another app.
    for variable in ("HOSPITAL_DB_PATH", "HOSPITAL_SECRETS_FILE"):
        if os.getenv(variable):
            raise RuntimeError(f"Verwijder {variable} uit deze setup-terminal; setup gebruikt uitsluitend de nieuwe demomap.")
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.mkdir(mode=0o700)
    for directory in ("hospital", "sensor", "public"):
        (root / directory).mkdir(mode=0o700)

    seed_path = Path(__file__).resolve().parents[1] / "data" / "seed.json"
    seeds = json.loads(seed_path.read_text(encoding="utf-8"))
    sensor_keys = {row["sensor_uuid"]: secrets.token_bytes(32) for row in seeds["sensors"]}
    config = {
        "version": 1,
        "jwt_secret": secrets.token_urlsafe(48),
        "storage_key": base64.b64encode(secrets.token_bytes(32)).decode("ascii"),
        "sensor_keys": {identity: base64.b64encode(key).decode("ascii") for identity, key in sensor_keys.items()},
    }
    _write_new(root / "hospital" / "secrets.json", json.dumps(config, indent=2).encode("utf-8"))
    create_tls(root)

    # Import database modules only after private configuration has been written.
    import bcrypt
    from sqlmodel import Session, select
    from src.hospital import main as hospital_main  # Registers every table/router.
    from src.hospital.database import engine, seed_db
    from src.hospital.models import Sensor, SensorReplayState, User
    from src.sensor.device import initialize_sensor

    seed_db()
    accounts = {}
    with Session(engine) as session:
        for user in session.exec(select(User)).all():
            password = secrets.token_urlsafe(18)
            user.password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")
            session.add(user)
            accounts[user.username] = {"password": password, "role": user.role, "id": user.id}
        for registration in session.exec(select(Sensor)).all():
            key = sensor_keys[registration.sensor_uuid]
            session.add(SensorReplayState(
                sensor_id=registration.id, last_counter=0,
                key_fingerprint=hashlib.sha256(key).hexdigest(),
            ))
        session.commit()
    _write_new(root / "hospital" / "demo-accounts.json", json.dumps(accounts, indent=2).encode("utf-8"))
    for registration in seeds["sensors"]:
        identity = registration["sensor_uuid"]
        initialize_sensor(root / "sensor" / f"{identity}.sqlite3", identity,
                          registration["sensor_type"], sensor_keys[identity])
    engine.dispose()
    for database in (root / "hospital").glob("*.db"):
        database.chmod(0o600)
    _write_new(root / "READY", b"Provisioned; keep all keys and counters together. Never roll back a sensor state.\n")
    return root


def main() -> int:
    try:
        root = provision()
    except (RuntimeError, OSError, ValueError) as error:
        print(f"Setup gestopt: {error}", file=sys.stderr)
        return 1
    print("Demo aangemaakt met nieuwe sleutels, certificaten en willekeurige demo-wachtwoorden.")
    print(f"Privemap buiten Git: {root}")
    print("Start nu: python -m scripts.run hospital")
    print("En in een tweede terminal: python -m scripts.run smartphone")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
