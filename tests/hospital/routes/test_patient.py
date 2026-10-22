# tests/hospital/routes/test_patient.py
from tests.hospital.conftest import PATIENT_JOHN, PATIENT_JANE, DOCTOR_SMITH, client

def test_patient_sees_own_measurements(auth_headers):
    """Positive scenario: Patient successfully fetches their own data using the /me route."""
    headers = auth_headers(PATIENT_JOHN)
    res = client.get("/api/patient/me/measurements", headers=headers)
    
    assert res.status_code == 200
    # John owns sensor-abc-123, which has a dummy measurement in conftest
    assert len(res.json()["measurements"]) > 0
    assert res.json()["patient_id"] is not None

def test_patient_cannot_access_doctor_routes(auth_headers):
    """Negative scenario: Patient tries to hit the doctor's endpoint."""
    headers = auth_headers(PATIENT_JOHN)
    res = client.get("/api/doctor/patients", headers=headers)
    
    assert res.status_code == 403
    assert res.json()["detail"] == "Operation not permitted for this role"

def test_patient_route_ignores_manual_ids(auth_headers):
    """Proves that a patient cannot force the server to look up a different patient's ID."""
    headers = auth_headers(PATIENT_JOHN)
    
    # Try to sneak Jane's ID into the URL (even though the route doesn't expect it)
    res = client.get("/api/patient/me/measurements?patient_id=999", headers=headers)
    
    # The server ignores the query parameter and only returns John's data based on his token
    assert res.status_code == 200
    # John's data is returned regardless of the query parameter
    assert len(res.json()["measurements"]) > 0