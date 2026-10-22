# tests/routes/test_doctor.py
from tests.hospital.conftest import DOCTOR_SMITH, DOCTOR_HOUSE, client

def test_doctor_sees_own_patients(auth_headers):
    headers = auth_headers(DOCTOR_SMITH)
    res = client.get("/api/doctor/patients", headers=headers)
    assert res.status_code == 200
    assert len(res.json()["patients"]) == 2 # John and Jane

def test_doctor_access_authorized_patient(auth_headers, get_user_id):
    headers = auth_headers(DOCTOR_SMITH)
    john_id = get_user_id("patient_john")
    
    res = client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
    assert res.status_code == 200
    assert len(res.json()["measurements"]) == 1

def test_doctor_blocked_from_unauthorized_patient(auth_headers, get_user_id):
    # dr_house is only assigned to John. Try to access Jane.
    headers = auth_headers(DOCTOR_HOUSE)
    jane_id = get_user_id("patient_jane")
    
    res = client.get(f"/api/doctor/patient/{jane_id}/measurements", headers=headers)
    assert res.status_code == 403
    assert res.json()["detail"] == "Not authorized to view this patient."