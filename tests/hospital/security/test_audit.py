# tests/hospital/test_audit.py
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import time

from sqlmodel import SQLModel, Session, create_engine, select

from src.hospital.security import audit
from tests.hospital.conftest import (
    DOCTOR_SMITH,
    DOCTOR_HOUSE,
    PATIENT_JOHN,
    RESEARCHER_ALICE,
    client
)
from src.hospital.database import engine
from src.hospital.database import AuditLog
from src.hospital.security.audit import verify_log_chain, log_action


def test_docker_audit_view_keeps_other_dev_routes_disabled(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("DEMO_AUDIT_VIEW", raising=False)
    assert client.get("/api/dev/audit").status_code == 403

    monkeypatch.setenv("DEMO_AUDIT_VIEW", "1")
    assert client.get("/api/dev/audit").status_code == 200
    assert client.get("/api/dev/audit/verify").status_code == 403
    assert client.post("/api/dev/seed").status_code == 403
    assert client.post("/api/dev/reset").status_code == 403
    assert client.delete("/api/dev/delete").status_code == 403


def test_login_writes_audit_entry():
    client.post("/api/auth/login", json=DOCTOR_SMITH)
    with Session(engine) as session:
        entries = session.exec(select(AuditLog).where(AuditLog.action == "login")).all()
    assert len(entries) >= 1
    assert any(e.result == "success" for e in entries)

def test_failed_login_logged_with_username():
    client.post("/api/auth/login", json={"username": DOCTOR_SMITH["username"], "password": "wrong"})
    with Session(engine) as session:
        entries = session.exec(
            select(AuditLog).where(AuditLog.action == "login", AuditLog.result == "failure")
        ).all()
    assert len(entries) >= 1
    assert entries[-1].actor_username == DOCTOR_SMITH["username"]
    assert entries[-1].actor_id is None

def test_doctor_read_logs_success(auth_headers, get_user_id):
    headers = auth_headers(DOCTOR_SMITH)
    john_id = get_user_id("patient_john")
    client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
    with Session(engine) as session:
        entries = session.exec(
            select(AuditLog).where(AuditLog.action == "read_measurements",
                                   AuditLog.resource_id == john_id)
        ).all()
    assert any(e.result == "success" for e in entries)

def test_doctor_denial_logged(auth_headers, get_user_id):
    headers = auth_headers(DOCTOR_HOUSE)
    jane_id = get_user_id("patient_jane")
    client.get(f"/api/doctor/patient/{jane_id}/measurements", headers=headers)
    with Session(engine) as session:
        entries = session.exec(
            select(AuditLog).where(AuditLog.action == "read_measurements",
                                   AuditLog.resource_id == jane_id,
                                   AuditLog.result == "denied")
        ).all()
    assert len(entries) >= 1

def test_chain_is_intact_after_activity(auth_headers, get_user_id):
    headers = auth_headers(DOCTOR_SMITH)
    john_id = get_user_id("patient_john")
    client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)
    ok, _ = verify_log_chain()
    assert ok

def test_chain_detects_tampering():
    # Create this test's entry, then restore it so other tests keep a valid chain.
    with Session(engine) as session:
        entry = log_action(session, actor_username="test", action="tampering_test")
        entry_id = entry.id
        entry.result = "forged"
        session.add(entry)
        session.commit()

    try:
        ok, msg = verify_log_chain()
        assert not ok
        assert "mismatch" in msg.lower() or "broken" in msg.lower()
    finally:
        with Session(engine) as session:
            entry = session.get(AuditLog, entry_id)
            entry.result = "success"
            session.add(entry)
            session.commit()



def test_role_check_denial_is_logged(auth_headers):
    headers = auth_headers(PATIENT_JOHN)
    client.get("/api/doctor/patients", headers=headers)   # 403 by RoleChecker
    with Session(engine) as session:
        entries = session.exec(
            select(AuditLog).where(
                AuditLog.action == "role_check",
                AuditLog.result == "denied",
                AuditLog.actor_username == "patient_john",
            )
        ).all()
    assert len(entries) >= 1
    assert "required=" in entries[-1].details

def test_researcher_denial_on_doctor_route_is_logged(auth_headers, get_user_id):
    headers = auth_headers(RESEARCHER_ALICE)
    john_id = get_user_id("patient_john")
    client.get(f"/api/doctor/patient/{john_id}/measurements", headers=headers)  # 403
    with Session(engine) as session:
        entries = session.exec(
            select(AuditLog).where(
                AuditLog.action == "role_check",
                AuditLog.actor_username == "researcher_alice",
                AuditLog.result == "denied",
            )
        ).all()
    assert len(entries) >= 1


def test_concurrent_audit_writes_keep_chain_valid(tmp_path, monkeypatch):
    # Use separate connections, as the real file-backed server does.
    test_engine = create_engine(f"sqlite:///{tmp_path / 'audit.db'}")
    SQLModel.metadata.create_all(test_engine)
    monkeypatch.setattr(audit, "engine", test_engine)
    start = Barrier(6)
    original_commit = Session.commit

    def slow_commit(session):
        # Give another writer time to read while this commit is pending.
        time.sleep(0.01)
        original_commit(session)

    monkeypatch.setattr(Session, "commit", slow_commit)

    def write_entries(worker):
        start.wait(timeout=10)
        for index in range(5):
            with Session(test_engine) as session:
                log_action(session, actor_username=f"worker-{worker}",
                           action="concurrent_test", details=str(index))

    try:
        with ThreadPoolExecutor(max_workers=6) as workers:
            list(workers.map(write_entries, range(6)))
        with Session(test_engine) as session:
            entries = session.exec(select(AuditLog)).all()
            assert len(entries) == 30
            assert len({(entry.actor_username, entry.details) for entry in entries}) == 30
        ok, message = verify_log_chain()
        assert ok, message
    finally:
        test_engine.dispose()
