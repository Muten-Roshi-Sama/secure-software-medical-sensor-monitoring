# tests/routes/test_auth.py
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from src.hospital.database import engine
from src.hospital.security.dependencies import JWT_ALGORITHM as ALGORITHM, JWT_SECRET_KEY as SECRET_KEY
from src.hospital.main import app
from src.hospital.database import AuditLog
from tests.hospital.conftest import DOCTOR_SMITH, client


# =================== LOGINS ==================
def test_login_success():
    response = client.post("/api/auth/login", json=DOCTOR_SMITH)
    assert response.status_code == 200
    assert "access_token" in response.json()
    assert "refresh_token" in response.json()

def test_login_wrong_password():
    wrong_creds = {"username": DOCTOR_SMITH["username"], "password": "wrongpassword"}
    response = client.post("/api/auth/login", json=wrong_creds)
    assert response.status_code == 401


# ================ REFRESH TOKEN ===============
def test_refresh_token_flow():
    login_res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    refresh_token = login_res.json()["refresh_token"]
    
    refresh_res = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
    assert refresh_res.status_code == 200
    assert "access_token" in refresh_res.json()



# ================ ACCESS TOKEN =====================
def test_cannot_use_access_token_as_refresh():
    login_res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    access_token = login_res.json()["access_token"]
    
    refresh_res = client.post("/api/auth/refresh", json={"refresh_token": access_token})
    assert refresh_res.status_code == 401

def test_access_token_flow():
    """Proves a token from login can be used to access a protected route."""
    # 1. Login to get the access token
    login_res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    access_token = login_res.json()["access_token"]
    
    # 2. Use the token to access a protected route (Doctor's patient list)
    headers = {"Authorization": f"Bearer {access_token}"}
    res = client.get("/api/doctor/patients", headers=headers)
    
    # 3. Assert success
    assert res.status_code == 200
    assert "patients" in res.json()

def test_tampered_access_token_rejected():
    """Proves that modifying the token invalidates the signature."""
    # 1. Login to get a valid token
    login_res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    valid_token = login_res.json()["access_token"]
    
    # 2. Tamper with the token (change the last character)
    # JWTs are signed. Changing even one character breaks the signature.
    tampered_token = valid_token[:-1] + ("A" if valid_token[-1] != "A" else "B")
    
    # 3. Try to use it
    headers = {"Authorization": f"Bearer {tampered_token}"}
    res = client.get("/api/doctor/patients", headers=headers)
    
    # 4. Assert rejection (401 Unauthorized)
    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid token"

def test_missing_token_rejected():
    """Proves that routes require authentication."""
    res = client.get("/api/doctor/patients")
    
    # FastAPI's HTTPBearer returns 401 when credentials are missing
    assert res.status_code == 401 


@pytest.mark.parametrize("token_kind, response_detail, audit_detail", [
    ("invalid", "Invalid token", "invalid signature"),
    ("expired", "Token expired", "expired"),
    ("refresh", "Invalid token type", "wrong type"),
])
def test_bad_access_token_is_rejected_and_logged(
    get_user_id, token_kind, response_detail, audit_detail,
):
    expires = datetime.now(timezone.utc) + timedelta(minutes=5)
    if token_kind == "expired":
        expires -= timedelta(minutes=10)
    token = jwt.encode({
        "user_id": get_user_id("dr_smith"),
        "type": "refresh" if token_kind == "refresh" else "access",
        "exp": expires,
    }, "wrong-signing-key-for-audit-tests-only" if token_kind == "invalid" else SECRET_KEY,
       algorithm=ALGORITHM)
    statement = select(AuditLog).where(AuditLog.action == "authenticate").order_by(AuditLog.id)
    with Session(engine) as session:
        before = len(session.exec(statement).all())

    response = client.get("/api/doctor/patients", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["detail"] == response_detail
    with Session(engine) as session:
        entries = session.exec(statement).all()
        assert len(entries) == before + 1
        assert entries[-1].actor_id is None
        assert entries[-1].actor_username == "unknown"
        assert entries[-1].result == "failure"
        assert entries[-1].details == audit_detail

