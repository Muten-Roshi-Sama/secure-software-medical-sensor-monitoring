# src/hospital/audit.py
import hashlib
from datetime import datetime, timezone
from typing import Optional
from sqlmodel import Session, select
from .database import engine
from .models import AuditLog

GENESIS_HASH = "0" * 64

def _compute_hash(
    timestamp: str,
    actor: str,
    action: str,
    resource: str,
    status: int,
    details: str,
    prev_hash: str,
) -> str:
    payload = f"{timestamp}|{actor}|{action}|{resource}|{status}|{details}|{prev_hash}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

def log_audit_event(
    actor: str,
    action: str,
    resource: str,
    status: int,
    details: str = "",
) -> AuditLog:
    """Enregistre un événement dans la Hash-Chain SQLite (SR-D1 & SR-D2)."""
    with Session(engine) as session:
        last_log = session.exec(select(AuditLog).order_by(AuditLog.id.desc())).first()
        prev_hash = last_log.curr_hash if last_log else GENESIS_HASH
        timestamp = datetime.now(timezone.utc).isoformat()

        curr_hash = _compute_hash(
            timestamp=timestamp,
            actor=actor,
            action=action,
            resource=resource,
            status=status,
            details=details,
            prev_hash=prev_hash,
        )

        entry = AuditLog(
            timestamp=timestamp,
            actor=actor,
            action=action,
            resource=resource,
            status=status,
            details=details,
            prev_hash=prev_hash,
            curr_hash=curr_hash,
        )
        session.add(entry)
        session.commit()
        session.refresh(entry)
        return entry

def verify_audit_chain() -> tuple[bool, Optional[int], str]:
    """Vérifie toute la chaîne de hachage depuis le bloc Genesis."""
    with Session(engine) as session:
        logs = session.exec(select(AuditLog).order_by(AuditLog.id.asc())).all()
        expected_prev_hash = GENESIS_HASH

        for log in logs:
            if log.prev_hash != expected_prev_hash:
                return False, log.id, f"Chain broken before log ID {log.id} (deletion detected)"

            recalculated = _compute_hash(
                timestamp=log.timestamp,
                actor=log.actor,
                action=log.action,
                resource=log.resource,
                status=log.status,
                details=log.details,
                prev_hash=log.prev_hash,
            )
            if log.curr_hash != recalculated:
                return False, log.id, f"Hash mismatch at log ID {log.id} (tampering detected)"

            expected_prev_hash = log.curr_hash

        return True, None, f"Chain intact ({len(logs)} entries verified)"