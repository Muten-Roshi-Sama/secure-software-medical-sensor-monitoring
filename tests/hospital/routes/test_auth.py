# tests/routes/test_auth.py
from fastapi.testclient import TestClient
import base64
from src.hospital.main import app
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
    
    # Modify actual signature bytes, not merely unused Base64 padding bits.
    header, payload, signature = valid_token.split(".")
    altered = bytearray(base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)))
    altered[0] ^= 1
    changed_signature = base64.urlsafe_b64encode(altered).decode("ascii").rstrip("=")
    tampered_token = f"{header}.{payload}.{changed_signature}"
    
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

