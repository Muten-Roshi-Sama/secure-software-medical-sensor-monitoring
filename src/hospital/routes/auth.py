from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlmodel import Session, select
import bcrypt
import jwt
from ..database import engine
from ..models import User
from ..dependencies import create_access_token, create_refresh_token, SECRET_KEY, ALGORITHM
from ..audit import log_audit_event

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

class LoginRequest(BaseModel):
    username: str
    password: str

class RefreshRequest(BaseModel):
    refresh_token: str

@router.post("/login")
def login(request: LoginRequest):
    with Session(engine) as session:
        user = session.exec(select(User).where(User.username == request.username)).first()
        if not user or not bcrypt.checkpw(request.password.encode(), user.password_hash.encode()):
            log_audit_event(request.username, "LOGIN_FAILED", "/api/auth/login", 401, "Invalid credentials")
            raise HTTPException(status_code=401, detail="Invalid credentials")
        
        log_audit_event(user.username, "LOGIN_SUCCESS", "/api/auth/login", 200, f"Role: {user.role}")
        return {
            "access_token": create_access_token(user.id, user.role),
            "refresh_token": create_refresh_token(user.id),
            "token_type": "bearer",
            "role": user.role
        }

@router.post("/refresh")
def refresh_token(request: RefreshRequest):
    try:
        payload = jwt.decode(request.refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")
        
        user_id = payload.get("user_id")
        with Session(engine) as session:
            user = session.get(User, user_id)
            if not user:
                raise HTTPException(status_code=401, detail="User not found")
            
            log_audit_event(user.username, "TOKEN_REFRESHED", "/api/auth/refresh", 200)
            return {"access_token": create_access_token(user.id, user.role), "token_type": "bearer"}
    except jwt.ExpiredSignatureError:
        log_audit_event("unknown", "REFRESH_FAILED", "/api/auth/refresh", 401, "Refresh token expired")
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except jwt.InvalidTokenError:
        log_audit_event("unknown", "REFRESH_FAILED", "/api/auth/refresh", 401, "Invalid refresh token")
        raise HTTPException(status_code=401, detail="Invalid refresh token")