import datetime
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlmodel import Session, select
from .database import engine
from .models import User
from .audit import log_denial, log_action


from src.config import JWT_SECRET_KEY, JWT_ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS
# JWT_SECRET_KEY = "super_secret_poc_key_do_not_use_in_prod"
# JWT_ALGORITHM = "HS256"
# ACCESS_TOKEN_EXPIRE_MINUTES = 15
# REFRESH_TOKEN_EXPIRE_DAYS = 7

security = HTTPBearer()

def create_access_token(user_id: int, role: str):
    expire = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode({"user_id": user_id, "role": role, "type": "access", "exp": expire}, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

def create_refresh_token(user_id: int):
    expire = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    return jwt.encode({"user_id": user_id, "type": "refresh", "exp": expire}, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)



def _log_bad_token(reason: str):
    with Session(engine) as session:
        log_action(session, actor=None, actor_username="unknown",
                    action="authenticate", result="failure", details=reason)
        session.commit()


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "access":
            _log_bad_token("wrong type")
            raise HTTPException(status_code=401, detail="Invalid token type")
        user_id = payload.get("user_id")
    except jwt.ExpiredSignatureError:
        _log_bad_token("expired")
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        _log_bad_token("invalid signature")
        raise HTTPException(status_code=401, detail="Invalid token")
    
    with Session(engine) as session:
        user = session.get(User, user_id)
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return user



# Custom dependency to check roles
class RoleChecker:
    def __init__(self, allowed_roles: list):
        self.allowed_roles = allowed_roles

    def __call__(self, user: User = Depends(get_current_user)):
        if user.role not in self.allowed_roles:
            # Log BEFORE raising — this survives the HTTPException
            log_denial(
                user,
                action="role_check",
                details=f"required={self.allowed_roles}, actual={user.role}",
            )
            raise HTTPException(status_code=403, detail="Operation not permitted for this role")
        return user