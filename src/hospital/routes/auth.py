from datetime import datetime, timedelta, timezone
from math import ceil
from threading import Lock

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlmodel import Session, select
import bcrypt
import jwt
from ..database import engine
from ..models import AuditLog, User
from ..audit import log_action
from ..dependencies import create_access_token, create_refresh_token, SECRET_KEY, ALGORITHM
from ..rate_limit import limiter
from ..config import (
    LOGIN_FAILURE_THRESHOLD, LOGIN_FAILURE_WINDOW_MINUTES,
    RATE_LIMIT_LOGIN_PER_IP, RATE_LIMIT_REFRESH_PER_IP,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
# Keep the account check and its logged result together within one process.
_login_lock = Lock()

class LoginRequest(BaseModel):
    username: str
    password: str

class RefreshRequest(BaseModel):
    refresh_token: str


def _login_retry_after(session: Session, username: str) -> int:
    """Return seconds until this account has fewer than the allowed failures."""
    now = datetime.now(timezone.utc)
    window = timedelta(minutes=LOGIN_FAILURE_WINDOW_MINUTES)
    failures = session.exec(
        select(AuditLog.timestamp)
        .where(AuditLog.actor_username == username, AuditLog.action == "login",
               AuditLog.result == "failure", AuditLog.timestamp > (now - window).isoformat())
        .order_by(AuditLog.timestamp.desc())
        .limit(LOGIN_FAILURE_THRESHOLD)
    ).all()
    if len(failures) < LOGIN_FAILURE_THRESHOLD:
        return 0
    expires = datetime.fromisoformat(failures[-1]) + window
    return max(1, ceil((expires - now).total_seconds()))


@router.post("/login")
@limiter.limit(f"{RATE_LIMIT_LOGIN_PER_IP}/minute")
def login(request: Request, response: Response, body: LoginRequest):
    with _login_lock, Session(engine) as session:
        retry_after = _login_retry_after(session, body.username)
        if retry_after:
            # Denials do not add failures or extend the account's waiting time.
            log_action(session, actor_username=body.username, action="login",
                       result="denied", details="account throttled")
            raise HTTPException(
                status_code=429,
                detail="Too many failed attempts. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        user = session.exec(select(User).where(User.username == body.username)).first()

        # Check permissions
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

@router.post("/refresh")
@limiter.limit(f"{RATE_LIMIT_REFRESH_PER_IP}/minute")
def refresh_token(request: Request, response: Response, body: RefreshRequest):
    try:
        payload = jwt.decode(body.refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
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
