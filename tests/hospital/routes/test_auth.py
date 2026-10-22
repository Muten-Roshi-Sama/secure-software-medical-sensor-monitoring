# tests/routes/test_auth.py
from fastapi.testclient import TestClient
from src.hospital.main import app
from tests.hospital.conftest import DOCTOR_SMITH, client

def test_login_success():
    response = client.post("/api/auth/login", json=DOCTOR_SMITH)
    assert response.status_code == 200
    assert "access_token" in response.json()
    assert "refresh_token" in response.json()

def test_login_wrong_password():
    wrong_creds = {"username": DOCTOR_SMITH["username"], "password": "wrongpassword"}
    response = client.post("/api/auth/login", json=wrong_creds)
    assert response.status_code == 401

def test_refresh_token_flow():
    login_res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    refresh_token = login_res.json()["refresh_token"]
    
    refresh_res = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
    assert refresh_res.status_code == 200
    assert "access_token" in refresh_res.json()

def test_cannot_use_access_token_as_refresh():
    login_res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    access_token = login_res.json()["access_token"]
    
    refresh_res = client.post("/api/auth/refresh", json={"refresh_token": access_token})
    assert refresh_res.status_code == 401