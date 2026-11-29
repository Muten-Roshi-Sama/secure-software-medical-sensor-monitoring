# tests/hospital/security/test_tls.py

# stdlib
import hashlib
import socket
import ssl
import threading
import time
import urllib3
from datetime import timedelta

# libs
import pytest
import requests
import uvicorn
from cryptography import x509
from sqlmodel import Session, select

# internal - app & clients
from src.hospital.main import app
from src.doctor import main as doctor_client

# internal - database
from src.hospital.database import engine, AuditLog

# internal - security
from src.hospital.security.audit import verify_log_chain
from src.hospital.security.generate_demo_certs import generate_certificates

# internal - tests
from tests.hospital.conftest import DOCTOR_HOUSE, DOCTOR_SMITH, PATIENT_JOHN, RESEARCHER_ALICE



@pytest.fixture(scope="module", autouse=True)
def clean_anonym_measurements(setup_database):
    """Reset AnonymMeasurement to known state before TLS tests."""
    from src.hospital.database import AnonymMeasurement, engine
    from sqlmodel import Session, delete
    with Session(engine) as session:
        session.exec(delete(AnonymMeasurement))
        session.add(AnonymMeasurement(sensor_type="heart_rate", value="85"))
        session.add(AnonymMeasurement(sensor_type="blood_pressure", value="120/80"))
        session.commit()
    yield


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    directory = tmp_path_factory.mktemp("hospital-tls") / "trusted"
    generate_certificates(directory)
    return directory


@pytest.fixture(scope="module")
def untrusted_certificates(tmp_path_factory):
    directory = tmp_path_factory.mktemp("hospital-tls") / "untrusted"
    generate_certificates(directory)
    return directory


@pytest.fixture(scope="module")
def tls_server(certificates, setup_database):
    # Use an OS-assigned port and a real TLS socket, not FastAPI's TestClient.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            app, ssl_certfile=str(certificates / "hospital.crt"),
            ssl_keyfile=str(certificates / "hospital.key"),
            ssl_ca_certs=str(certificates / "ca.crt"), ssl_cert_reqs=ssl.CERT_REQUIRED,
            log_level="error", lifespan="on", timeout_graceful_shutdown=2,
        ))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started, "HTTPS server did not start"
            yield f"https://localhost:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive(), "HTTPS server did not stop"


@pytest.fixture
def https_client(tls_server, certificates, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
    monkeypatch.setattr(doctor_client, "CA_CERT", str(certificates / "ca.crt"))
    monkeypatch.setattr(doctor_client, "CLIENT_CERT", (
        str(certificates / "doctor.crt"), str(certificates / "doctor.key"),
    ))
    monkeypatch.setattr(doctor_client, "BASE_URL", tls_server)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    with requests.Session() as session:
        session.trust_env = False
        session.verify = doctor_client.CA_CERT
        session.cert = doctor_client.CLIENT_CERT
        yield tls_server, session


def test_https_health_and_doctor_client(https_client, capsys):
    url, session = https_client
    response = session.get(url, timeout=5)
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "Hospital API"}

    doctor_client.run_doctor_client()
    output = capsys.readouterr().out
    assert "patient_john" in output
    assert "patient_jane" in output
    assert "Heart Rate 85" in output


def test_https_researcher_endpoint(https_client, certificates):
    url, session = https_client
    session.cert = (str(certificates / "researcher.crt"), str(certificates / "researcher.key"))
    login = session.post(f"{url}/api/auth/login", json=RESEARCHER_ALICE, timeout=5)
    assert login.status_code == 200
    response = session.get(
        f"{url}/api/researcher/anonymized-data",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        timeout=5,
    )
    assert response.status_code == 200
    assert response.json()["total_records"] == 2


def test_mtls_authorized_read_is_logged(https_client, get_user_id):
    url, session = https_client
    login = session.post(f"{url}/api/auth/login", json=DOCTOR_SMITH, timeout=5)
    assert login.status_code == 200
    patient_id = get_user_id("patient_john")
    doctor_id = get_user_id("dr_smith")
    statement = select(AuditLog).where(
        AuditLog.action == "read_measurements", AuditLog.resource_id == patient_id,
    ).order_by(AuditLog.id)
    with Session(engine) as db:
        before = len(db.exec(statement).all())

    response = session.get(
        f"{url}/api/doctor/patient/{patient_id}/measurements",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"}, timeout=5,
    )

    assert response.status_code == 200
    assert response.json()["patient_id"] == patient_id
    assert any(item["value"] == "Heart Rate 85" for item in response.json()["measurements"])
    with Session(engine) as db:
        entries = db.exec(statement).all()
        assert len(entries) == before + 1
        assert entries[-1].actor_id == doctor_id
        assert entries[-1].actor_username == "dr_smith"
        assert entries[-1].resource_type == "patient"
        assert entries[-1].result == "success"
    ok, message = verify_log_chain()
    assert ok, message


def test_doctor_rejects_untrusted_certificate(https_client, untrusted_certificates, monkeypatch):
    # Keep the valid client identity; only the trusted server CA changes.
    monkeypatch.setattr(doctor_client, "CA_CERT", str(untrusted_certificates / "ca.crt"))
    with pytest.raises(requests.exceptions.SSLError, match="CERTIFICATE_VERIFY_FAILED"):
        doctor_client.run_doctor_client()


def test_doctor_rejects_wrong_hostname(https_client, monkeypatch):
    url, _ = https_client
    # The certificate is trusted, but its SAN contains only localhost.
    monkeypatch.setattr(doctor_client, "BASE_URL", url.replace("localhost", "127.0.0.1"))
    with pytest.raises(requests.exceptions.SSLError, match="IP address mismatch"):
        doctor_client.run_doctor_client()


@pytest.mark.parametrize("identity", ["missing", "untrusted", "server-only"])
def test_hospital_rejects_invalid_client_certificate(https_client, untrusted_certificates, certificates, identity):
    url, session = https_client
    if identity == "missing":
        session.cert = None
    elif identity == "untrusted":
        session.cert = (str(untrusted_certificates / "doctor.crt"), str(untrusted_certificates / "doctor.key"))
    else:
        session.cert = (str(certificates / "hospital.crt"), str(certificates / "hospital.key"))
    # Depending on TLS/OpenSSL, rejection is reported as an SSL alert or a
    # closed/reset connection. No HTTP response (including a 403) is accepted.
    with pytest.raises(requests.exceptions.ConnectionError, match="(?i)(ssl|tls|certificate|closed connection|connection.*reset)"):
        session.get(url, timeout=5)
    response = requests.get(url, verify=session.verify, cert=doctor_client.CLIENT_CERT, timeout=5)
    assert response.status_code == 200  # Prove the server is still reachable.


def test_client_certificate_does_not_replace_login(https_client):
    url, session = https_client
    response = session.get(f"{url}/api/doctor/patients", timeout=5)
    assert response.status_code == 401
    response = session.post(
        f"{url}/api/auth/login", json={**DOCTOR_SMITH, "password": "wrongpassword"}, timeout=5,
    )
    assert response.status_code == 401


@pytest.mark.parametrize("credentials, endpoint", [
    (RESEARCHER_ALICE, "/api/doctor/patients"),
    (PATIENT_JOHN, "/api/doctor/patients"),
    (DOCTOR_SMITH, "/api/researcher/anonymized-data"),
])
def test_mtls_preserves_roles(https_client, credentials, endpoint):
    # Reuse a trusted client certificate: the login still determines the role.
    url, session = https_client
    login = session.post(f"{url}/api/auth/login", json=credentials, timeout=5)
    assert login.status_code == 200
    response = session.get(
        f"{url}{endpoint}", headers={"Authorization": f"Bearer {login.json()['access_token']}"}, timeout=5,
    )
    assert response.status_code == 403


def test_mtls_preserves_doctor_patient_permissions(https_client, get_user_id):
    url, session = https_client
    login = session.post(f"{url}/api/auth/login", json=DOCTOR_HOUSE, timeout=5)
    assert login.status_code == 200
    jane_id = get_user_id("patient_jane")
    response = session.get(
        f"{url}/api/doctor/patient/{jane_id}/measurements",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"}, timeout=5,
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Not authorized to view this patient."


def test_demo_certificates_are_short_lived(certificates):
    for name in ("hospital", "doctor", "researcher"):
        certificate = x509.load_pem_x509_certificate((certificates / f"{name}.crt").read_bytes())
        lifetime = certificate.not_valid_after_utc - certificate.not_valid_before_utc
        assert timedelta(0) < lifetime <= timedelta(days=1)


def test_certificate_generation_refuses_overwrite(certificates):
    before = {path.name: hashlib.sha256(path.read_bytes()).digest() for path in certificates.iterdir()}
    with pytest.raises(FileExistsError):
        generate_certificates(certificates)
    after = {path.name: hashlib.sha256(path.read_bytes()).digest() for path in certificates.iterdir()}
    assert after == before






# ─── Patient over TLS (no client cert) ───────────────────────────────

@pytest.fixture(scope="module")
def tls_ingest_server(certificates, setup_database):
    """Start the ingest app with TLS-only (no client cert required)."""
    from src.hospital.ingest_app import app as ingest_app

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            ingest_app,
            ssl_certfile=str(certificates / "hospital.crt"),
            ssl_keyfile=str(certificates / "hospital.key"),
            # NOTE: deliberately no ssl_ca_certs / no ssl_cert_reqs
            log_level="error", lifespan="on", timeout_graceful_shutdown=2,
        ))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started, "TLS ingest server did not start"
            yield f"https://localhost:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive(), "TLS ingest server did not stop"


def test_patient_reads_own_data_over_tls(tls_ingest_server, certificates):
    """A patient reaches the edge API via TLS only (no client certificate).

    The phone is patient-owned and cannot hold a hospital-issued cert.
    The edge API therefore accepts password + JWT over server-auth TLS.
    """
    # Session with CA verification but NO client certificate.
    with requests.Session() as session:
        session.trust_env = False
        session.verify = str(certificates / "ca.crt")

        login = session.post(f"{tls_ingest_server}/api/auth/login",
                             json=PATIENT_JOHN, timeout=5)
        assert login.status_code == 200
        token = login.json()["access_token"]

        r = session.get(f"{tls_ingest_server}/api/patient/me/measurements",
                        headers={"Authorization": f"Bearer {token}"}, timeout=5)
        assert r.status_code == 200
        assert r.json()["patient_id"] is not None
        assert "measurements" in r.json()


def test_patient_cannot_reach_portal_over_tls(tls_ingest_server):
    """Edge TLS does not expose doctor or researcher routes."""
    with requests.Session() as session:
        session.trust_env = False
        session.verify = False  # self-signed edge server, CA check not under test here
        urllib3.disable_warnings(urllib3.exceptions.InsecureVerificationWarning) \
            if hasattr(urllib3.exceptions, "InsecureVerificationWarning") else None

        r = session.get(f"{tls_ingest_server}/api/doctor/patients", timeout=5)
        assert r.status_code == 404

        r = session.get(f"{tls_ingest_server}/api/researcher/anonymized-data", timeout=5)
        assert r.status_code == 404