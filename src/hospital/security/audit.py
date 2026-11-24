# src/hospital/security/audit.py
# stdlib
import hashlib
import threading
from datetime import datetime, timezone
from typing import Optional

# libs
from sqlmodel import Session, select

# db
from ..database import engine, AuditLog, User




# Ingest holds this lock across its database write and the nested log_action call.
audit_lock = threading.RLock()

ZERO_HASH = "0" * 64

def _write_log(session: Session, *, actor: Optional[User], actor_username: Optional[str],
               action: str, resource_type: Optional[str], resource_id: Optional[int],
               result: str, details: Optional[str]) -> AuditLog:
    with audit_lock:
        last = session.exec(select(AuditLog).order_by(AuditLog.id.desc())).first()
        prev_hash = last.entry_hash if last else ZERO_HASH

        ts = datetime.now(timezone.utc).isoformat()
        username = actor.username if actor else (actor_username or "anonymous")
        actor_id = actor.id if actor else None

        payload = "|".join([
            prev_hash,
            ts,
            username,
            action,
            resource_type or "",
            str(resource_id) if resource_id is not None else "",
            result,
            details or "",
        ])
        entry_hash = hashlib.sha256(payload.encode()).hexdigest()

        log = AuditLog(
            timestamp=ts,
            actor_id=actor_id,
            actor_username=username,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            result=result,
            details=details,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        session.add(log)
        try:
            session.commit()
        except Exception:
            session.rollback()
            raise
        return log

def log_action(session: Session, *, actor: Optional[User] = None, actor_username: Optional[str] = None,
               action: str, resource_type: Optional[str] = None, resource_id: Optional[int] = None,
               result: str = "success", details: Optional[str] = None) -> AuditLog:
    """Add an audit entry and commit the caller's pending changes together."""
    return _write_log(session, actor=actor, actor_username=actor_username, action=action,
                      resource_type=resource_type, resource_id=resource_id,
                      result=result, details=details)

def log_denial(actor: User, action: str, resource_type: Optional[str] = None,
               resource_id: Optional[int] = None, details: Optional[str] = None) -> None:
    """Log a denied request in its own transaction, so it survives the caller's HTTPException."""
    with Session(engine) as session:
        _write_log(session, actor=actor, actor_username=None, action=action,
                   resource_type=resource_type, resource_id=resource_id,
                   result="denied", details=details)

def verify_log_chain() -> tuple[bool, str]:
    """Walk the chain and confirm every entry's hash matches. Returns (ok, message)."""
    with Session(engine) as session:
        logs = session.exec(select(AuditLog).order_by(AuditLog.id)).all()
        prev_hash = ZERO_HASH
        for log in logs:
            if log.prev_hash != prev_hash:
                return False, f"Chain broken at id={log.id}: prev_hash mismatch"
            payload = "|".join([
                prev_hash,
                log.timestamp,
                log.actor_username,
                log.action,
                log.resource_type or "",
                str(log.resource_id) if log.resource_id is not None else "",
                log.result,
                log.details or "",
            ])
            expected = hashlib.sha256(payload.encode()).hexdigest()
            if log.entry_hash != expected:
                return False, f"Hash mismatch at id={log.id}: entry was tampered with"
            prev_hash = log.entry_hash
    return True, f"Chain intact ({len(logs)} entries)"
