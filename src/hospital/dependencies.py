import os
import datetime
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlmodel import Session
from .database import engine
from .models import User
from .audit import log_audit_event

SECRET_KEY = "super_secret_poc_key_do_not_use_in_prod"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7

security = HTTPBearer()

def create_access_token(user_id: int, role: str):
    expire = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode({"user_id": user_id, "role": role, "type": "access", "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)

def create_refresh_token(user_id: int):
    expire = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    return jwt.encode({"user_id": user_id, "type": "refresh", "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        # Security check: Ensure this is an ACCESS token, not a REFRESH token
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user_id = payload.get("user_id")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

    with Session(engine) as session:
        user = session.get(User, user_id)
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return user
# def get_current_user(request: Request, credentials: HTTPAuthorizationCredentials = Depends(security)):
#     token = credentials.credentials
#     path = request.url.path
#     try:
#         payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
#         if payload.get("type") != "access":
#             log_audit_event("unknown", "INVALID_TOKEN_TYPE", path, 401, "Non-access token used")
#             raise HTTPException(status_code=401, detail="Invalid token type")
#         user_id = payload.get("user_id")
#     except jwt.ExpiredSignatureError:
#         log_audit_event("unknown", "TOKEN_EXPIRED", path, 401, "Expired JWT")
#         raise HTTPException(status_code=401, detail="Token expired")
#     except jwt.InvalidTokenError:
#         log_audit_event("unknown", "INVALID_TOKEN", path, 401, "Tampered or malformed JWT")
#         raise HTTPException(status_code=401, detail="Invalid token")

#     with Session(engine) as session:s
#         user = session.get(User, user_id)
#         if not user:
#             log_audit_event(f"user_id:{user_id}", "USER_NOT_FOUND", path, 401, "Token user does not exist")
#             raise HTTPException(status_code=401, detail="User not found")
#         return user
# Custom dependency to check roles
class RoleChecker:
    def __init__(self, allowed_roles: list):
        self.allowed_roles = allowed_roles

    def __call__(self, user: User = Depends(get_current_user)):
        if user.role not in self.allowed_roles:
            raise HTTPException(status_code=403, detail="Operation not permitted for this role")
        return user

# class RoleChecker:
#     def __init__(self, allowed_roles: list):
#         self.allowed_roles = allowed_roles

#     def __call__(self, request: Request, user: User = Depends(get_current_user)):
#         if user.role not in self.allowed_roles:
#             log_audit_event(
#                 actor=user.username,
#                 action="RBAC_DENIED",
#                 resource=request.url.path,
#                 status=403,
#                 details=f"Role '{user.role}' not in {self.allowed_roles}"
#             )
#             raise HTTPException(status_code=403, detail="Operation not permitted for this role")
#         return user
