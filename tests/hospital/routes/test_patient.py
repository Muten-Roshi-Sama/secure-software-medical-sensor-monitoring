# tests/routes/test_patient.py
from tests.conftest import PATIENT_JOHN, PATIENT_JANE, DOCTOR_SMITH, client

def test_patient_sees_own_measurements(auth_headers):
    headers = auth_headers(PATIENT_JOHN)
    res = client.get("/api/patient/me/measurements", headers=headers)
    assert res.status_code == 200
    assert len(res.json()["measurements"]) > 0

def test_patient_cannot_access_doctor_routes(auth_headers):
    # Patient tries to hit the doctor's endpoint
    headers = auth_headers(PATIENT_JOHN)
    res = client.get("/api/doctor/patients", headers=headers)
    assert res.status_code == 403