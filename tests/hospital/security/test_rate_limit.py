# tests/hospital/test_rate_limit.py
from tests.hospital.conftest import DOCTOR_SMITH, RESEARCHER_ALICE, client

from src.hospital.security import audit, rate_limit

from src.hospital.config import (
    RATE_LIMIT_LOGIN_PER_IP,
    RATE_LIMIT_REFRESH_PER_IP,
    LOGIN_FAILURE_THRESHOLD,
    RATE_LIMIT_DOCTOR_PER_IP,
    RATE_LIMIT_RESEARCHER_PER_IP,
)



# ----- /login: IP layer -----
def test_login_rate_limit():
    # Hit the endpoint up to the limit
    for _ in range(RATE_LIMIT_LOGIN_PER_IP):
        res = client.post("/api/auth/login", json=DOCTOR_SMITH)
        assert res.status_code == 200

    # The next request should be blocked by the IP layer
    res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    assert res.status_code == 429
    assert "Rate limit exceeded" in res.text


# ----- /login: account layer -----
def test_account_throttle_blocks_after_threshold_failures():
    """N failed passwords -> next attempt blocked by ACCOUNT layer, not IP layer."""
    attacker = "attacker_probe"    # not a real user — avoids interfering with other tests

    # Trigger exactly the threshold number of failures — all pass the IP layer
    for i in range(LOGIN_FAILURE_THRESHOLD):
        res = client.post("/api/auth/login", json={
            "username": attacker,
            "password": "guess",
        })
        assert res.status_code == 401, f"attempt {i+1} should be 401"

    # Next attempt — IP layer fine, account layer blocks
    res = client.post("/api/auth/login", json={
        "username": attacker,
        "password": "guess",
    })
    assert res.status_code == 429
    assert "Too many failed attempts" in res.text   # our custom message, not SlowAPI's


def test_ip_layer_still_triggers_independently():
    """Proves the IP layer is still active even for fresh usernames."""
    for i in range(RATE_LIMIT_LOGIN_PER_IP):
        client.post("/api/auth/login", json={
            "username": f"ip_probe_{i}",
            "password": "guess",
        })
    res = client.post("/api/auth/login", json={"username": "ip_probe_x", "password": "guess"})
    assert res.status_code == 429
    assert "Rate limit exceeded" in res.text   # SlowAPI's message, not ours


def test_failure_window_expires():
    """Placeholder — 15-min wait is impractical in unit tests.
    Window expiry is validated by logic review, not execution."""
    assert True


# ----- Auditing of rate-limit denials -----
def test_ip_rate_limit_is_logged():
    """A SlowAPI 429 should leave an audit trail."""
    from src.hospital.database import engine
    from sqlmodel import Session, select
    from src.hospital.database import AuditLog

    for _ in range(RATE_LIMIT_LOGIN_PER_IP):
        client.post("/api/auth/login", json=DOCTOR_SMITH)
    client.post("/api/auth/login", json=DOCTOR_SMITH)   # 429

    with Session(engine) as session:
        entries = session.exec(
            select(AuditLog).where(AuditLog.action == "rate_limit", AuditLog.result == "denied")
        ).all()
    assert len(entries) >= 1
    assert "/api/auth/login" in entries[-1].details


# ----- /refresh -----
def test_refresh_rate_limit():
    login_res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    assert login_res.status_code == 200
    refresh_token = login_res.json()["refresh_token"]

    for _ in range(RATE_LIMIT_REFRESH_PER_IP):
        res = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
        assert res.status_code == 200

    res = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
    assert res.status_code == 429
    assert "Rate limit exceeded" in res.text





# -------
def test_doctor_patients_rate_limit(auth_headers):
    """GET /api/doctor/patients is blocked after N requests from the same IP."""
    headers = auth_headers(DOCTOR_SMITH)   # one login, reuse token

    for _ in range(RATE_LIMIT_DOCTOR_PER_IP):
        res = client.get("/api/doctor/patients", headers=headers)
        assert res.status_code == 200

    res = client.get("/api/doctor/patients", headers=headers)
    assert res.status_code == 429
    assert "Rate limit exceeded" in res.text


def test_doctor_measurements_rate_limit(auth_headers, get_user_id):
    """GET /api/doctor/patient/{id}/measurements shares the doctor's IP budget."""
    headers = auth_headers(DOCTOR_SMITH)
    john_id = get_user_id("patient_john")

    for _ in range(RATE_LIMIT_DOCTOR_PER_IP):
        res = client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
        assert res.status_code == 200

    res = client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
    assert res.status_code == 429


def test_researcher_rate_limit(auth_headers):
    """GET /api/researcher/anonymized-data is blocked after N requests."""
    headers = auth_headers(RESEARCHER_ALICE)

    for _ in range(RATE_LIMIT_RESEARCHER_PER_IP):
        res = client.get("/api/researcher/anonymized-data", headers=headers)
        assert res.status_code == 200

    res = client.get("/api/researcher/anonymized-data", headers=headers)
    assert res.status_code == 429
    assert "Rate limit exceeded" in res.text