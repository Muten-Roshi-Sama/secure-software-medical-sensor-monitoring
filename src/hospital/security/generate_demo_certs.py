# src/hospital/generate_demo_certs.py
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def generate_certificates(directory, extra_server_names=()):
    directory = Path(directory)
    # Refuse even an existing empty directory: never replace an existing CA/key.
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Hospital Demo CA")])
    valid_from = datetime.now(timezone.utc) - timedelta(minutes=1)

    for name in ("ca", "hospital", "doctor", "researcher"):
        is_ca = name == "ca"
        key = ca_key if is_ca else rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = ca_name if is_ca else x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(ca_name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(valid_from)
            .not_valid_after(valid_from + timedelta(days=7 if is_ca else 1))
            .add_extension(x509.BasicConstraints(ca=is_ca, path_length=0 if is_ca else None), critical=True)
            .add_extension(x509.KeyUsage(
                digital_signature=not is_ca, content_commitment=False,
                key_encipherment=name == "hospital", data_encipherment=False,
                key_agreement=False, key_cert_sign=is_ca, crl_sign=is_ca,
                encipher_only=False, decipher_only=False,
            ), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        )
        if not is_ca:
            purpose = ExtendedKeyUsageOID.SERVER_AUTH if name == "hospital" else ExtendedKeyUsageOID.CLIENT_AUTH
            builder = builder.add_extension(x509.ExtendedKeyUsage([purpose]), critical=True)
        if name == "hospital":
            names = [x509.DNSName(name) for name in ("localhost", *extra_server_names)]
            builder = builder.add_extension(x509.SubjectAlternativeName(names), critical=False)
        certificate = builder.sign(ca_key, hashes.SHA256())

        keyfile = directory / f"{name}.key"
        with keyfile.open("xb") as output:
            keyfile.chmod(0o600)
            output.write(key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ))
        with (directory / f"{name}.crt").open("xb") as output:
            output.write(certificate.public_bytes(serialization.Encoding.PEM))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", default=".tls/mtls", type=Path)
    parser.add_argument("--server-name", action="append", default=[], help="Additional server DNS name")
    args = parser.parse_args()
    try:
        generate_certificates(args.directory, args.server_name)
    except FileExistsError:
        parser.exit(1, f"Refusing to overwrite existing directory or keys: {args.directory}\n")
    print(f"Demo CA (7 days) and server/client certificates (24 hours) created in {args.directory}")
