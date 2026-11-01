from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlmodel import Session, select
import bcrypt
import jwt
from ..database import engine
from ..models import User
from ..dependencies import create_access_token, create_refresh_token, decode_token

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

class LoginRequest(BaseModel):
    username: str
    password: str

class RefreshRequest(BaseModel):
    refresh_token: str

@router.post("/login")
def login(request: LoginRequest):
    # bcrypt rejects passwords longer than 72 bytes; return a normal auth error.
    if len(request.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    with Session(engine) as session:
        user = session.exec(select(User).where(User.username == request.username)).first()
        if not user or not bcrypt.checkpw(request.password.encode(), user.password_hash.encode()):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        
        return {
            "access_token": create_access_token(user.id, user.role),
            "refresh_token": create_refresh_token(user.id),
            "token_type": "bearer",
            "role": user.role
        }

@router.post("/refresh")
def refresh_token(request: RefreshRequest):
    try:
        payload = decode_token(request.refresh_token, "refresh")
        
        user_id = payload.get("user_id")
        with Session(engine) as session:
            user = session.get(User, user_id)
            if not user:
                raise HTTPException(status_code=401, detail="User not found")
            
            return {"access_token": create_access_token(user.id, user.role), "token_type": "bearer"}
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
