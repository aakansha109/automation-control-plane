import base64
import binascii
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import struct
import time
import os
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import APP_PASSWORD, APP_SECRET, APP_TOTP_SECRET
from .db import SessionLocal, User


bearer = HTTPBearer(auto_error=False)


def authenticate(password: str) -> bool:
    return hmac.compare_digest(password, APP_PASSWORD)


def verify_totp(code: str | None, secret_value: str | None = None) -> bool:
    secret_value = APP_TOTP_SECRET if secret_value is None else secret_value
    if not secret_value:
        return True
    if not code or not code.isdigit() or len(code) != 6:
        return False
    try:
        normalized = secret_value.upper().replace(" ", "")
        secret = base64.b32decode(normalized + "=" * (-len(normalized) % 8))
    except (ValueError, binascii.Error):
        return False
    counter = int(time.time()) // 30
    for step in (counter - 1, counter, counter + 1):
        digest = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        value = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1000000
        if hmac.compare_digest(f"{value:06d}", code):
            return True
    return False


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split(":", 1)
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=16384, r=8, p=1)
        return hmac.compare_digest(actual, bytes.fromhex(digest_hex))
    except (ValueError, TypeError):
        return False


@dataclass(frozen=True)
class Principal:
    username: str
    role: str
    permissions: frozenset[str]


PERMISSIONS = frozenset({"workflows_view", "workflows_create", "workflows_approve", "skillfelix_view", "skillfelix_create", "skillfelix_approve", "integrations_view", "research_use"})


def issue_token(username: str = "admin", version: int = 0) -> str:
    payload = {"sub": username, "ver": version, "exp": int((datetime.now(timezone.utc) + timedelta(hours=8)).timestamp())}
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).rstrip(b"=").decode()
    signature = hmac.new(APP_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{signature}"


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    try:
        body, signature = credentials.credentials.split(".", 1)
        expected = hmac.new(APP_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Invalid signature")
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if not isinstance(payload.get("sub"), str) or payload.get("exp", 0) <= datetime.now(timezone.utc).timestamp():
            raise ValueError("Expired token")
    except (ValueError, TypeError, json.JSONDecodeError, binascii.Error):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from None
    if payload["sub"] == "admin" and payload.get("ver") == 0:
        return Principal("admin", "admin", PERMISSIONS)
    with SessionLocal() as session:
        user = session.get(User, payload["sub"])
        if not user or not user.active or user.token_version != payload.get("ver"):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")
        return Principal(user.username, user.role, frozenset(user.permissions) & PERMISSIONS)


def require_admin(principal: Principal = Depends(current_user)) -> Principal:
    if principal.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return principal


def require_permission(permission: str):
    def check(principal: Principal = Depends(current_user)) -> Principal:
        if principal.role != "admin" and permission not in principal.permissions:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permission denied")
        return principal
    return check
