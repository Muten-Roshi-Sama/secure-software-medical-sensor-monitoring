import datetime

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlmodel import Session

from src.common.settings import load_hospital_secrets
from .database import engine
from .models import User

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7
security = HTTPBearer()


def get_jwt_secret() -> str:
    return load_hospital_secrets()["jwt_secret"]


def create_access_token(user_id: int, role: str):
    expire = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode({"user_id": user_id, "role": role, "type": "access", "exp": expire}, get_jwt_secret(), algorithm=ALGORITHM)


def create_refresh_token(user_id: int):
    expire = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    return jwt.encode({"user_id": user_id, "type": "refresh", "exp": expire}, get_jwt_secret(), algorithm=ALGORITHM)


def decode_token(token: str, expected_type: str) -> dict:
    try:
        payload = jwt.decode(token, get_jwt_secret(), algorithms=[ALGORITHM], options={"require": ["exp", "user_id", "type"]})
    except (ValueError, TypeError, OverflowError):
        raise jwt.InvalidTokenError("Invalid claims") from None
    if payload.get("type") != expected_type:
        raise HTTPException(status_code=401, detail="Invalid token type")
    if type(payload.get("user_id")) is not int or payload["user_id"] < 1:
        raise jwt.InvalidTokenError("Invalid subject")
    if type(payload.get("exp")) not in (int, float) or not 0 < payload["exp"] < 2**63:
        raise jwt.InvalidTokenError("Invalid expiry")
    return payload


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = decode_token(credentials.credentials, "access")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token") from None
    with Session(engine) as session:
        user = session.get(User, payload["user_id"])
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return user


class RoleChecker:
    def __init__(self, allowed_roles: list):
        self.allowed_roles = allowed_roles

    def __call__(self, user: User = Depends(get_current_user)):
        if user.role not in self.allowed_roles:
            raise HTTPException(status_code=403, detail="Operation not permitted for this role")
        return user
