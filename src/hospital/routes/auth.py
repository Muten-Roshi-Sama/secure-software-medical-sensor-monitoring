from fastapi import APIRouter, HTTPException, Depends, Request, Response
from pydantic import BaseModel
from sqlmodel import Session, select
import bcrypt
import jwt
from ..database import engine
from ..models import User
from ..audit import log_action
from ..dependencies import create_access_token, create_refresh_token, SECRET_KEY, ALGORITHM
from ..rate_limit import limiter

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

class LoginRequest(BaseModel):
    username: str
    password: str

class RefreshRequest(BaseModel):
    refresh_token: str


@router.post("/login")
@limiter.limit("5/minute")
def login(request: Request, response: Response, body: LoginRequest):
    with Session(engine) as session:
        user = session.exec(select(User).where(User.username == body.username)).first()

        # Check permissions
        if not user or not bcrypt.checkpw(body.password.encode(), user.password_hash.encode()):

            # 1. Log failed login (user exists or not)
            log_action(session, actor=None, actor_username=body.username,
                        action="login", result="failure",
                        details="invalid credentials")
            session.commit()
            raise HTTPException(status_code=401, detail="Invalid credentials")

        # 2. Log success
        log_action(session, actor=user, action="login", result="success")
        session.commit()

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
            log_action(session, actor=user, action="token_refresh", result="success")
            session.commit()
            return {"access_token": create_access_token(user.id, user.role), "token_type": "bearer"}
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")