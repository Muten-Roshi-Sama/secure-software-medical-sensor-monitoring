# tests/hospital/test_audit.py
from sqlmodel import Session, select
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
    # Tamper: alter an existing log's result field directly in the DB
    with Session(engine) as session:
        entry = session.exec(select(AuditLog).order_by(AuditLog.id)).first()
        entry.result = "forged"
        session.add(entry)
        session.commit()

    ok, msg = verify_log_chain()
    assert not ok
    assert "mismatch" in msg.lower() or "broken" in msg.lower()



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