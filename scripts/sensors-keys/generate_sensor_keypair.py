import argparse
import json
import os
from pathlib import Path
import secrets

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization


def generate_keypair():
    priv = Ed25519PrivateKey.generate()
    private = priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    public = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return private.hex(), public.hex()


def prepare_demo(directory, template):
    from src.hospital.security.generate_demo_certs import generate_certificates

    seed = json.loads(template.read_text(encoding="utf-8"))
    # Reserve the entire directory before writing keys or creating the database.
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    hospital = directory / "hospital"
    hospital.mkdir(mode=0o700)
    keys = {}
    for sensor in seed["sensors"]:
        private, public = generate_keypair()
        aes = secrets.token_hex(32)
        sensor.update(aes_key_hex=aes, ed25519_public_key_hex=public)
        keys[sensor["sensor_uuid"]] = {"aes_key_hex": aes, "ed25519_private_key_hex": private}

    (hospital / "seed.json").write_text(json.dumps(seed), encoding="utf-8")
    (directory / "sensors.json").write_text(json.dumps(keys), encoding="utf-8")
    (directory / "jwt.key").write_text(secrets.token_hex(32), encoding="ascii")
    generate_certificates(directory / "tls", ("portal", "ingest"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare-demo", type=Path)
    parser.add_argument("--template", type=Path, default=Path("data/seed.json"))
    args = parser.parse_args()
    if args.prepare_demo:
        os.umask(0o077)
        try:
            prepare_demo(args.prepare_demo, args.template)
        except FileExistsError:
            parser.exit(1, f"Demo directory already exists. Keeping existing data: {args.prepare_demo}\n")
        print(f"Prepared {args.prepare_demo}")
    else:
        private, public = generate_keypair()
        print("PRIVATE:", private)
        print("PUBLIC: ", public)
