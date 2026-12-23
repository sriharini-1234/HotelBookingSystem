import base64
import hashlib
import hmac
import os

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text

from .database import engine

SESSION_COOKIE = "hotel_session"
PASSWORD_ROUNDS = 310_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ROUNDS)
    return "pbkdf2_sha256${}${}${}".format(
        PASSWORD_ROUNDS,
        base64.urlsafe_b64encode(salt).decode(),
        base64.urlsafe_b64encode(digest).decode(),
    )


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, rounds, salt, expected = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.urlsafe_b64decode(salt), int(rounds)
        )
        return hmac.compare_digest(actual, base64.urlsafe_b64decode(expected))
    except (ValueError, TypeError):
        return False


def session_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def user_for_token(token: str):
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT u.id, u.username, u.display_name, u.role
            FROM app_sessions s JOIN app_users u ON u.id = s.user_id
            WHERE s.session_hash = :session_hash AND s.expires_at > now()
        """), {"session_hash": session_digest(token)}).mappings().first()
    return dict(row) if row else None


def current_user(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    user = user_for_token(token) if token else None
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


def admin_user(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Administrator access required.")
    return user
