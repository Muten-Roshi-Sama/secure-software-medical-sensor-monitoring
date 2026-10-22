# tests/routes/test_researcher.py
from tests.conftest import RESEARCHER_ALICE, DOCTOR_SMITH, client

def test_researcher_accesses_anonymized_data(auth_headers):
    headers = auth_headers(RESEARCHER_ALICE)
    res = client.get("/api/researcher/anonymized-data", headers=headers)
    assert res.status_code == 200

def test_researcher_cannot_access_raw_patient_data(auth_headers, get_user_id):
    # Researcher tries to hit the doctor's patient endpoint
    headers = auth_headers(RESEARCHER_ALICE)
    john_id = get_user_id("patient_john")
    
    res = client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
    assert res.status_code == 403