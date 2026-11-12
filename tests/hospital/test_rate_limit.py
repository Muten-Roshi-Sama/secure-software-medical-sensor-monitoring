# tests/hospital/test_rate_limit.py
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from types import SimpleNamespace
import time

import pytest
import limits.storage.memory
import slowapi.extension
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine, select

from src.hospital import audit, rate_limit
from src.hospital.database import engine
from src.hospital.main import app
from src.hospital.models import AuditLog
from src.hospital.routes import auth
from tests.hospital.conftest import DOCTOR_SMITH, RESEARCHER_ALICE, client
from src.hospital.config import (
    RATE_LIMIT_LOGIN_PER_IP,
    RATE_LIMIT_REFRESH_PER_IP,
    LOGIN_FAILURE_THRESHOLD,
    LOGIN_FAILURE_WINDOW_MINUTES,
    RATE_LIMIT_DOCTOR_PER_IP,
    RATE_LIMIT_RESEARCHER_PER_IP,
)


@pytest.fixture
def rate_limit_clock(monkeypatch):
    """Advance limiter and audit time without sleeping through real windows."""
    clock = SimpleNamespace(value=time.time())
    fake_time = SimpleNamespace(time=lambda: clock.value, mktime=time.mktime)
    monkeypatch.setattr(limits.storage.memory, "time", fake_time)
    monkeypatch.setattr(slowapi.extension, "time", fake_time)

    class TestDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(clock.value, tz)

    monkeypatch.setattr(auth, "datetime", TestDatetime)
    monkeypatch.setattr(audit, "datetime", TestDatetime)
    return clock


@pytest.fixture
def concurrent_database(tmp_path, monkeypatch):
    """Concurrent login tests need separate SQLite connections, like the server."""
    test_engine = create_engine(f"sqlite:///{tmp_path / 'rate-limit.db'}")
    SQLModel.metadata.create_all(test_engine)
    for module in (auth, audit, rate_limit):
        monkeypatch.setattr(module, "engine", test_engine)
    yield test_engine
    test_engine.dispose()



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
    assert int(res.headers["Retry-After"]) > 0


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
    assert 0 < int(res.headers["Retry-After"]) <= LOGIN_FAILURE_WINDOW_MINUTES * 60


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


def test_failure_window_expires(rate_limit_clock):
    credentials = {"username": "window_probe", "password": "guess"}
    for _ in range(LOGIN_FAILURE_THRESHOLD):
        assert client.post("/api/auth/login", json=credentials).status_code == 401
    blocked = client.post("/api/auth/login", json=credentials)
    assert blocked.status_code == 429
    retry_after = int(blocked.headers["Retry-After"])
    assert retry_after == LOGIN_FAILURE_WINDOW_MINUTES * 60

    rate_limit_clock.value += retry_after - 1
    blocked = client.post("/api/auth/login", json=credentials)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) == 1
    rate_limit_clock.value += 1

    # The login is processed again; these deliberately wrong credentials give 401.
    assert client.post("/api/auth/login", json=credentials).status_code == 401
    with Session(engine) as session:
        entries = session.exec(select(AuditLog).where(
            AuditLog.actor_username == "window_probe", AuditLog.result == "failure",
        )).all()
        assert len(entries) == LOGIN_FAILURE_THRESHOLD + 1
    assert audit.verify_log_chain()[0]


# ----- Auditing of rate-limit denials -----
def test_ip_rate_limit_is_logged():
    """A SlowAPI 429 should leave an audit trail."""
    for _ in range(RATE_LIMIT_LOGIN_PER_IP):
        client.post("/api/auth/login", json=DOCTOR_SMITH)
    client.post("/api/auth/login", json=DOCTOR_SMITH)   # 429

    with Session(engine) as session:
        entries = session.exec(
            select(AuditLog).where(AuditLog.action == "rate_limit", AuditLog.result == "denied")
        ).all()
    assert len(entries) >= 1
    assert "/api/auth/login" in entries[-1].details
    assert entries[-1].actor_username == "ip:testclient"
    assert audit.verify_log_chain()[0]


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
    assert int(res.headers["Retry-After"]) > 0





# -------
def test_doctor_patients_rate_limit(auth_headers, get_user_id):
    """GET /api/doctor/patients is blocked after N requests from the same IP."""
    headers = auth_headers(DOCTOR_SMITH)   # one login, reuse token

    for _ in range(RATE_LIMIT_DOCTOR_PER_IP):
        res = client.get("/api/doctor/patients", headers=headers)
        assert res.status_code == 200

    res = client.get("/api/doctor/patients", headers=headers)
    assert res.status_code == 429
    assert "Rate limit exceeded" in res.text
    assert int(res.headers["Retry-After"]) > 0
    # The other endpoint has its own budget.
    john_id = get_user_id("patient_john")
    assert client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers).status_code == 200


def test_doctor_measurements_rate_limit(auth_headers, get_user_id):
    """Changing patient IDs does not create a new measurements budget."""
    headers = auth_headers(DOCTOR_SMITH)
    john_id = get_user_id("patient_john")

    for _ in range(RATE_LIMIT_DOCTOR_PER_IP):
        res = client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
        assert res.status_code == 200

    res = client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
    assert res.status_code == 429
    assert int(res.headers["Retry-After"]) > 0
    jane_id = get_user_id("patient_jane")
    assert client.get(f"/api/doctor/patient/{jane_id}/measurements", headers=headers).status_code == 429


def test_researcher_rate_limit(auth_headers):
    """GET /api/researcher/anonymized-data is blocked after N requests."""
    headers = auth_headers(RESEARCHER_ALICE)

    for _ in range(RATE_LIMIT_RESEARCHER_PER_IP):
        res = client.get("/api/researcher/anonymized-data", headers=headers)
        assert res.status_code == 200

    res = client.get("/api/researcher/anonymized-data", headers=headers)
    assert res.status_code == 429
    assert "Rate limit exceeded" in res.text
    assert int(res.headers["Retry-After"]) > 0


def test_ip_window_expires(rate_limit_clock):
    for index in range(RATE_LIMIT_LOGIN_PER_IP):
        credentials = {"username": f"ip_window_{index}", "password": "guess"}
        assert client.post("/api/auth/login", json=credentials).status_code == 401
    blocked = client.post("/api/auth/login", json=DOCTOR_SMITH)
    assert blocked.status_code == 429
    retry_after = int(blocked.headers["Retry-After"])
    assert 0 < retry_after <= 61

    rate_limit_clock.value += retry_after
    assert client.post("/api/auth/login", json=DOCTOR_SMITH).status_code == 200
    assert audit.verify_log_chain()[0]


def test_different_ips_have_separate_budgets():
    first = TestClient(app, client=("192.0.2.1", 50000))
    second = TestClient(app, client=("192.0.2.2", 50000))
    for index in range(RATE_LIMIT_LOGIN_PER_IP):
        response = first.post("/api/auth/login", json={
            "username": f"isolated_ip_{index}", "password": "guess",
        })
        assert response.status_code == 401
    assert first.post("/api/auth/login", json=DOCTOR_SMITH).status_code == 429
    assert second.post("/api/auth/login", json=DOCTOR_SMITH).status_code == 200


def test_account_throttle_is_shared_across_ips_but_not_usernames():
    credentials = {"username": "shared_account_probe", "password": "guess"}
    for index in range(LOGIN_FAILURE_THRESHOLD):
        caller = TestClient(app, client=(f"192.0.2.{index + 10}", 50000))
        assert caller.post("/api/auth/login", json=credentials).status_code == 401
    caller = TestClient(app, client=("192.0.2.99", 50000))
    blocked = caller.post("/api/auth/login", json=credentials)
    assert blocked.status_code == 429
    assert "Too many failed attempts" in blocked.text
    assert int(blocked.headers["Retry-After"]) > 0
    assert caller.post("/api/auth/login", json=DOCTOR_SMITH).status_code == 200
    assert audit.verify_log_chain()[0]


def test_concurrent_ip_requests_respect_limit(concurrent_database):
    count = RATE_LIMIT_LOGIN_PER_IP + 4
    start = Barrier(count)

    def attempt(index):
        caller = TestClient(app, client=("192.0.2.150", 50000))
        start.wait(timeout=10)
        return caller.post("/api/auth/login", json={
            "username": f"concurrent_ip_{index}", "password": "guess",
        })

    with ThreadPoolExecutor(max_workers=count) as workers:
        responses = list(workers.map(attempt, range(count)))
    assert [response.status_code for response in responses].count(401) == RATE_LIMIT_LOGIN_PER_IP
    assert [response.status_code for response in responses].count(429) == 4
    assert all(int(response.headers["Retry-After"]) > 0 for response in responses if response.status_code == 429)
    with Session(concurrent_database) as session:
        assert len(session.exec(select(AuditLog)).all()) == count
    assert audit.verify_log_chain()[0]


def test_concurrent_account_failures_respect_threshold(concurrent_database, monkeypatch):
    count = LOGIN_FAILURE_THRESHOLD + 3
    start = Barrier(count)
    original_check = auth._login_retry_after

    def slow_check(session, username):
        retry_after = original_check(session, username)
        time.sleep(0.02)  # Expose overlapping account checks if the login lock is removed.
        return retry_after

    monkeypatch.setattr(auth, "_login_retry_after", slow_check)

    def attempt(index):
        caller = TestClient(app, client=(f"192.0.2.{index + 170}", 50000))
        start.wait(timeout=10)
        return caller.post("/api/auth/login", json={
            "username": "concurrent_account", "password": "guess",
        })

    with ThreadPoolExecutor(max_workers=count) as workers:
        responses = list(workers.map(attempt, range(count)))
    assert [response.status_code for response in responses].count(401) == LOGIN_FAILURE_THRESHOLD
    assert [response.status_code for response in responses].count(429) == 3
    assert all(int(response.headers["Retry-After"]) > 0 for response in responses if response.status_code == 429)
    with Session(concurrent_database) as session:
        entries = session.exec(select(AuditLog)).all()
        assert len(entries) == count
        assert sum(entry.result == "failure" for entry in entries) == LOGIN_FAILURE_THRESHOLD
        assert sum(entry.result == "denied" for entry in entries) == 3
    assert audit.verify_log_chain()[0]
