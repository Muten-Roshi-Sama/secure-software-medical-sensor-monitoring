# tests/hospital/routes/test_researcher.py
from tests.hospital.conftest import RESEARCHER_ALICE, DOCTOR_SMITH, client

def test_researcher_accesses_anonymized_data(auth_headers):
    """Positive scenario: Researcher successfully queries anonymized data."""
    headers = auth_headers(RESEARCHER_ALICE)
    res = client.get("/api/researcher/anonymized-data", headers=headers)
    
    assert res.status_code == 200
    assert res.json()["total_records"] == 2
    assert "sensor_type" in res.json()["data"][0]
    assert "value" in res.json()["data"][0]

def test_researcher_cannot_access_raw_patient_data(auth_headers, get_user_id):
    """Negative scenario: Researcher tries to access raw, identifiable data via doctor routes."""
    # The researcher has a valid token, but the WRONG role for this endpoint
    headers = auth_headers(RESEARCHER_ALICE)
    john_id = get_user_id("patient_john")
    
    res = client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
    
    assert res.status_code == 403
    assert res.json()["detail"] == "Operation not permitted for this role"

def test_doctor_cannot_access_anonymized_data(auth_headers):
    """Negative scenario: A doctor tries to access the researcher's endpoint."""
    headers = auth_headers(DOCTOR_SMITH)
    res = client.get("/api/researcher/anonymized-data", headers=headers)
    
    assert res.status_code == 403
    assert res.json()["detail"] == "Operation not permitted for this role"