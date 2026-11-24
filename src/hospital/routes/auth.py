# auth.py
# stdlib
from datetime import datetime, timezone, timedelta

# libs
import bcrypt
import jwt
from fastapi import APIRouter, HTTPException, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import Session, select
from threading import Lock

# db
from ..database import engine, User, AuditLog

# security
from ..security.audit import log_action
from ..security.dependencies import create_access_token, create_refresh_token
from ..security.rate_limit import limiter

# config
from src.hospital.config import (
    JWT_SECRET_KEY, JWT_ALGORITHM,
    LOGIN_FAILURE_WINDOW_MINUTES, LOGIN_FAILURE_THRESHOLD,
    RATE_LIMIT_REFRESH_PER_IP,
    RATE_LIMIT_LOGIN_PER_IP,
)


router = APIRouter(prefix="/api/auth", tags=["Authentication"])
# Keep the account check and its logged result together within one process.
_login_lock = Lock()

class LoginRequest(BaseModel):
    username: str
    password: str

class RefreshRequest(BaseModel):
    refresh_token: str



# ----- Rate Limiting helper -------
def _count_recent_login_failures(session, username: str) -> int:
    '''count recent failures for a username by looking at the audit log
    single source of truth — no separate counter table to drift from reality
    '''
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=LOGIN_FAILURE_WINDOW_MINUTES)).isoformat()
    return session.exec(
        select(func.count(AuditLog.id))
        .where(AuditLog.actor_username == username)
        .where(AuditLog.action == "login")
        .where(AuditLog.result == "failure")
        .where(AuditLog.timestamp >= cutoff)
    ).one()


# ----------- Login ---------------
@router.post("/login")
@limiter.limit(f"{RATE_LIMIT_LOGIN_PER_IP}/minute")
def login(request: Request, response: Response, body: LoginRequest):
    with Session(engine) as session:

        # 0. Account throttle: block botnets
        if _count_recent_login_failures(session, body.username) >= LOGIN_FAILURE_THRESHOLD:

            # note: log "denied" not "failure" - otherwise this block feeds its own counter
            # and the account stays locked forever even after the 15 min window
            log_action(session, actor=None, actor_username=body.username,
                        action="login", result="denied",
                        details="account throttled")
            session.commit()

            # Change error message, otherwise attackers can enumerate valid usernames
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed attempts. Try again in {LOGIN_FAILURE_WINDOW_MINUTES} minutes."
            )

        # Check permissions
        user = session.exec(select(User).where(User.username == body.username)).first()
        if not user or not bcrypt.checkpw(body.password.encode(), user.password_hash.encode()):

            # 1. Log failed login (user exists or not)
            log_action(session, actor=None, actor_username=body.username,
                        action="login", result="failure",
                        details="invalid credentials")
            raise HTTPException(status_code=401, detail="Invalid credentials")

        # 2. Log success
        log_action(session, actor=user, action="login", result="success")

        return {
            "access_token": create_access_token(user.id, user.role),
            "refresh_token": create_refresh_token(user.id),
            "token_type": "bearer",
            "role": user.role
        }



# ----------- Refresh --------------
@router.post("/refresh")
@limiter.limit(f"{RATE_LIMIT_REFRESH_PER_IP}/minute")
def refresh_token(request: Request, response: Response, body: RefreshRequest):
    try:
        payload = jwt.decode(body.refresh_token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user_id = payload.get("user_id")

        with Session(engine) as session:
            user = session.get(User, user_id)
            if not user:
                raise HTTPException(status_code=401, detail="User not found")

            log_action(session, actor=user, action="token_refresh", result="success")
            return {"access_token": create_access_token(user.id, user.role), "token_type": "bearer"}
    
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")




### end
