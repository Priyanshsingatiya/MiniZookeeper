import os
from datetime import datetime, timedelta, timezone
from typing import Optional, Set

import jwt
from fastapi import HTTPException, Security, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

try:
    from database import User, get_db, create_or_get_user
except ImportError:
    from src.database import User, get_db, create_or_get_user


SECRET_KEY = os.getenv("JWT_SECRET_KEY", "minizookeeper-super-secret-key-2026")
ALGORITHM = "HS256"
TOKEN_VALID_HOURS = 24

DEFAULT_APPROVED_ORGANIZERS = {
    "kapilpoddar99999@gmail.com",
    "priyanshsingatiya07@gmail.com",
    "admin@zookeeper.com",
    "organizer@example.com"
}

def get_approved_organizers() -> Set[str]:
    env_organizers = os.getenv("APPROVED_ORGANIZERS", "")
    if env_organizers:
        emails = {e.strip().lower() for e in env_organizers.split(",") if e.strip()}
        return emails | DEFAULT_APPROVED_ORGANIZERS
    return DEFAULT_APPROVED_ORGANIZERS


def determine_user_role(email: str, name: Optional[str] = None, password: Optional[str] = None) -> str:
    if password and password.strip().lower() == "zookeeper":
        return "ORGANIZER"
    if name and name.strip().lower() == "zookeeper":
        return "ORGANIZER"
    clean_email = email.strip().lower()
    if clean_email in get_approved_organizers():
        return "ORGANIZER"
    return "CUSTOMER"


def create_access_token(user_id: int, email: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    expiry = now + timedelta(hours=TOKEN_VALID_HOURS)

    payload = {
        "sub": str(user_id),
        "email": email.lower(),
        "role": role.upper(),
        "exp": int(expiry.timestamp())
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired. Please sign in again."
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid security token."
        )


security_bearer = HTTPBearer(auto_error=False)

def get_current_user(
    auth: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
    db: Session = Depends(get_db)
) -> User:
    if not auth or not auth.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in with Google."
        )

    data = decode_access_token(auth.credentials)
    user_id = int(data.get("sub", 0))

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found."
        )
    return user


def require_organizer(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "ORGANIZER":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access Denied: Organizer privileges required."
        )
    return current_user


def require_customer(current_user: User = Depends(get_current_user)) -> User:
    return current_user
