import socket
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
import requests
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from src.doctor import main as doctor_client
from src.hospital.main import app
from tests.hospital.conftest import RESEARCHER_ALICE


@pytest.fixture(scope="module")
def tls_server(tmp_path_factory, setup_database):
    directory = tmp_path_factory.mktemp("hospital-tls")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    certfile = directory / "hospital.crt"
    keyfile = directory / "hospital.key"
    certfile.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    keyfile.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))

    # Use an OS-assigned port and a real TLS socket, not FastAPI's TestClient.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            app, ssl_certfile=str(certfile), ssl_keyfile=str(keyfile),
            log_level="error", lifespan="on",
        ))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started, "HTTPS server did not start"
            yield f"https://localhost:{port}", str(certfile)
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive(), "HTTPS server did not stop"


@pytest.fixture
def https_client(tls_server, monkeypatch):
    url, certfile = tls_server
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", certfile)
    monkeypatch.setattr(doctor_client, "BASE_URL", url)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    return url


def test_https_health_and_doctor_client(https_client, capsys):
    response = requests.get(https_client, timeout=5)
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "Hospital API"}

    doctor_client.run_doctor_client()
    output = capsys.readouterr().out
    assert "patient_john" in output
    assert "patient_jane" in output
    assert "Heart Rate 85" in output


def test_https_researcher_endpoint(https_client):
    login = requests.post(f"{https_client}/api/auth/login", json=RESEARCHER_ALICE, timeout=5)
    assert login.status_code == 200
    response = requests.get(
        f"{https_client}/api/researcher/anonymized-data",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        timeout=5,
    )
    assert response.status_code == 200
    assert response.json()["total_records"] == 2


def test_doctor_rejects_untrusted_certificate(https_client, monkeypatch):
    monkeypatch.delenv("REQUESTS_CA_BUNDLE")
    monkeypatch.delenv("CURL_CA_BUNDLE", raising=False)
    with pytest.raises(requests.exceptions.SSLError, match="CERTIFICATE_VERIFY_FAILED"):
        doctor_client.run_doctor_client()


def test_doctor_rejects_wrong_hostname(https_client, monkeypatch):
    # The certificate is trusted, but its SAN contains only localhost.
    monkeypatch.setattr(doctor_client, "BASE_URL", https_client.replace("localhost", "127.0.0.1"))
    with pytest.raises(requests.exceptions.SSLError, match="IP address mismatch"):
        doctor_client.run_doctor_client()
