# tests/hospital/routes/test_audit.py
from sqlmodel import Session, select
from src.hospital.database import engine
from src.hospital.models import AuditLog
from src.hospital.audit import verify_audit_chain, log_audit_event
from tests.hospital.conftest import (
    DOCTOR_SMITH,
    DOCTOR_HOUSE,
    PATIENT_JOHN,
    RESEARCHER_ALICE,
    client,
)

def test_api_events_are_logged_in_hash_chain(auth_headers, get_user_id):
    """Validates SR-D1 & SR-D2: Real API actions (200, 401, 403) are recorded and chained."""
    # 1. Failed login (401)
    client.post("/api/auth/login", json={"username": "dr_smith", "password": "wrongpassword"})

    # 2. Unauthorized patient access by dr_house on patient_jane (403)
    jane_id = get_user_id("patient_jane")
    house_headers = auth_headers(DOCTOR_HOUSE)
    client.get(f"/api/doctor/patient/{jane_id}/measurements", headers=house_headers)

    # 3. Role violation by patient_john on doctor route (403)
    john_headers = auth_headers(PATIENT_JOHN)
    client.get("/api/doctor/patients", headers=john_headers)

    # 4. Valid researcher access (200)
    alice_headers = auth_headers(RESEARCHER_ALICE)
    client.get("/api/researcher/anonymized-data", headers=alice_headers)

    # Verify logs exist and hash chain is cryptographically intact
    with Session(engine) as session:
        logs = session.exec(select(AuditLog)).all()
        assert len(logs) >= 4
        is_valid, failed_id, msg = verify_audit_chain(session)
        assert is_valid is True, f"Chain verification failed: {msg}"
        assert failed_id is None

def test_tampered_sqlite_log_detected():
    """Validates SR-D2: Directly modifying an audit log in SQLite breaks the hash chain."""
    with Session(engine) as session:
        entry = log_audit_event(
            session, "dr_house", "UNAUTHORIZED_PATIENT_ACCESS", "/api/doctor/patient/2/measurements", "403"
        )
        log_audit_event(
            session, "patient_john", "READ_OWN_MEASUREMENTS", "/api/patient/me/measurements", "200"
        )

        # Simulate attacker modifying SQLite directly to cover their tracks
        log_to_tamper = session.exec(select(AuditLog).where(AuditLog.id == entry.id)).first()
        log_to_tamper.status = "200"
        log_to_tamper.action = "READ_PATIENT_MEASUREMENTS"
        session.add(log_to_tamper)
        session.commit()

        is_valid, failed_id, msg = verify_audit_chain(session)
        assert is_valid is False
        assert failed_id == entry.id