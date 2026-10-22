# tests/hospital/routes/test_doctor.py
from tests.hospital.conftest import DOCTOR_SMITH, DOCTOR_HOUSE, PATIENT_JOHN, client

def get_patient_id_from_api(auth_headers, doctor_creds, target_patient_username):
    """Helper to simulate a real client: gets the ID from the API response."""
    headers = auth_headers(doctor_creds)
    res = client.get("/api/doctor/patients", headers=headers)
    assert res.status_code == 200
    
    for patient in res.json()["patients"]:
        if patient["username"] == target_patient_username:
            return patient["id"]
    return None

def test_doctor_sees_own_patients(auth_headers):
    """Validates that a doctor only sees their assigned patients in the list."""
    headers = auth_headers(DOCTOR_SMITH)
    res = client.get("/api/doctor/patients", headers=headers)
    
    assert res.status_code == 200
    patients = res.json()["patients"]
    
    # dr_smith is assigned to john and jane
    assert len(patients) == 2
    usernames = [p["username"] for p in patients]
    assert "patient_john" in usernames
    assert "patient_jane" in usernames

def test_doctor_access_authorized_patient(auth_headers):
    """Positive scenario: Doctor accesses a patient assigned to them."""
    # 1. Get John's ID via the API
    john_id = get_patient_id_from_api(auth_headers, DOCTOR_SMITH, "patient_john")
    assert john_id is not None
    
    # 2. Fetch his measurements
    headers = auth_headers(DOCTOR_SMITH)
    res = client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
    
    assert res.status_code == 200
    assert "measurements" in res.json()
    # We injected 1 dummy measurement in conftest
    assert len(res.json()["measurements"]) == 1 

def test_doctor_blocked_from_unauthorized_patient(auth_headers):
    """Negative scenario: Doctor tries to access a patient NOT assigned to them."""
    # dr_house is assigned to John, but NOT Jane. 
    # Let's find Jane's ID (using dr_smith who DOES have access)
    jane_id = get_patient_id_from_api(auth_headers, DOCTOR_SMITH, "patient_jane")
    
    # Now login as dr_house and try to access Jane
    headers = auth_headers(DOCTOR_HOUSE)
    res = client.get(f"/api/doctor/patient/{jane_id}/measurements", headers=headers)
    
    assert res.status_code == 403
    assert res.json()["detail"] == "Not authorized to view this patient."

def test_patient_cannot_access_doctor_routes(auth_headers):
    """Negative scenario: A patient tries to use doctor endpoints."""
    headers = auth_headers(PATIENT_JOHN) # Valid token, but wrong role
    res = client.get("/api/doctor/patients", headers=headers)
    
    assert res.status_code == 403
    assert res.json()["detail"] == "Operation not permitted for this role"