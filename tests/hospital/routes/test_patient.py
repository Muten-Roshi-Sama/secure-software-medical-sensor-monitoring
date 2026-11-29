# tests/hospital/routes/test_patient.py
from fastapi.testclient import TestClient

from src.hospital.main import app as main_app
from src.hospital.ingest_app import app as ingest_app
from tests.hospital.conftest import PATIENT_JOHN

ingest_client = TestClient(ingest_app)
main_client = TestClient(main_app)


def _patient_token():
    r = ingest_client.post("/api/auth/login", json=PATIENT_JOHN)
    assert r.status_code == 200, f"Login failed: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_patient_sees_own_measurements():
    """Positive: patient fetches their own data via the edge (TLS) API."""
    headers = _patient_token()
    res = ingest_client.get("/api/patient/me/measurements", headers=headers)
    assert res.status_code == 200
    assert len(res.json()["measurements"]) > 0
    assert res.json()["patient_id"] is not None


def test_patient_cannot_access_doctor_routes():
    """Negative: patient JWT is rejected on the portal's doctor routes."""
    headers = _patient_token()
    # The patient tries to reach the doctor route on the mTLS portal.
    res = main_client.get("/api/doctor/patients", headers=headers)
    assert res.status_code == 403
    assert res.json()["detail"] == "Operation not permitted for this role"


def test_patient_route_ignores_manual_ids():
    """Negative: patient's /me route ignores ID parameters in the URL."""
    headers = _patient_token()
    res = ingest_client.get("/api/patient/me/measurements?patient_id=999", headers=headers)
    assert res.status_code == 200
    # Still returns the caller's own data, not patient 999
    assert len(res.json()["measurements"]) > 0


def test_patient_routes_not_mounted_on_portal():
    """Proves the patient endpoint no longer exists on the mTLS portal."""
    headers = _patient_token()
    # Even with a valid JWT, the route doesn't exist on main_app
    res = main_client.get("/api/patient/me/measurements", headers=headers)
    assert res.status_code == 404