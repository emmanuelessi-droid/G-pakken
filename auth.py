import hashlib
import hmac
import logging
import secrets
import threading
import time
from collections import defaultdict

import config

logger = logging.getLogger(__name__)


_login_attempts = defaultdict(list)
_login_lock = threading.Lock()
_csrf_tokens = {}
_csrf_lock = threading.Lock()


def is_ip_locked(ip: str) -> bool:
    with _login_lock:
        attempts = _login_attempts.get(ip, [])
        now = time.time()
        recent = [a for a in attempts if now - a < config.LOGIN_LOCKOUT_SECONDS]
        _login_attempts[ip] = recent
        return len(recent) >= config.MAX_LOGIN_ATTEMPTS


def record_login_attempt(ip: str, success: bool):
    with _login_lock:
        now = time.time()
        if success:
            _login_attempts[ip] = []
        else:
            _login_attempts[ip].append(now)


def generate_csrf_token(user_id: int) -> str:
    token = secrets.token_hex(32)
    with _csrf_lock:
        _csrf_tokens[token] = {"user_id": user_id, "expires": time.time() + config.SESSION_TTL}
    return token


def validate_csrf_token(token: str, user_id: int) -> bool:
    with _csrf_lock:
        entry = _csrf_tokens.get(token)
        if not entry:
            return False
        if time.time() > entry["expires"]:
            del _csrf_tokens[token]
            return False
        if entry["user_id"] != user_id:
            return False
        return True


def cleanup_expired_csrf_tokens():
    with _csrf_lock:
        now = time.time()
        expired = [t for t, e in _csrf_tokens.items() if now > e["expires"]]
        for t in expired:
            del _csrf_tokens[t]


CSRF_INPUT_HTML = '<input type="hidden" name="_csrf_token" value="{token}">'


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, hashed = stored.split("$", 1)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return hmac.compare_digest(digest.hex(), hashed)


def sign_session(user_id: int, role: str, school_id: int = 1) -> str:
    now = str(int(time.time()))
    payload = f"{user_id}:{role}:{school_id}:{now}"
    sig = hmac.new(config.SECRET_KEY, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{user_id}:{role}:{school_id}:{now}:{sig}"


def parse_session(value: str | None):
    if not value:
        return None
    try:
        parts = value.split(":")
        if len(parts) != 5:
            return None
        user_id, role, school_id, timestamp, sig = parts
        payload = f"{user_id}:{role}:{school_id}:{timestamp}"
        expected_sig = hmac.new(config.SECRET_KEY, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if sig != expected_sig:
            return None
        if int(timestamp) + config.SESSION_TTL < int(time.time()):
            return None
        return {"id": int(user_id), "role": role, "school_id": int(school_id)}
    except Exception:
        return None


def write_audit_log(action: str, details: str, user: str = "", ip: str = ""):
    from db import db_connection
    try:
        conn = db_connection()
        conn.execute(
            "INSERT INTO audit_log(action, user, ip, details, created_at) VALUES (?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%S', 'now'))",
            (action, user, ip, details),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning("Audit log failed: %s", e)
