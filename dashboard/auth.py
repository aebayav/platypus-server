"""Session-based authentication, password hashing, CSRF, and rate limiting.

No default password exists: credentials must be explicitly configured via
``DASHBOARD_PASSWORD_HASH`` or ``DASHBOARD_PASSWORD``, or generated as a
one-time runtime secret with ``platypus dashboard --generate-password``.
"""

from __future__ import annotations

import functools
import hmac
import os
import secrets
import threading
import time

from flask import jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

RATE_LIMIT_MAX_ATTEMPTS = 5
RATE_LIMIT_WINDOW_SECONDS = 60.0
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

_rate_lock = threading.Lock()
_failed_attempts: dict[str, list[float]] = {}
_GENERATED_RUNTIME_HASH: str | None = None


def get_secret_key() -> str:
    """Return configured ``DASHBOARD_SECRET_KEY`` or generate a random ephemeral key."""
    configured = os.environ.get("DASHBOARD_SECRET_KEY", "").strip()
    if configured:
        return configured
    return secrets.token_hex(32)


def has_configured_credentials() -> bool:
    """Return True when a password or password hash has been configured."""
    if os.environ.get("DASHBOARD_PASSWORD_HASH", "").strip():
        return True
    if os.environ.get("DASHBOARD_PASSWORD", ""):
        return True
    return bool(_GENERATED_RUNTIME_HASH)


def provision_runtime_password() -> str:
    """Generate a random one-time password, store its hash in memory, and return plaintext."""
    global _GENERATED_RUNTIME_HASH
    raw_password = secrets.token_urlsafe(18)
    _GENERATED_RUNTIME_HASH = generate_password_hash(raw_password)
    return raw_password


def using_default_credentials() -> bool:
    """Always False — hardcoded default credentials have been removed."""
    return False


USING_DEFAULT_CREDENTIALS = False


def reset_rate_limiter() -> None:
    """Clear login failure counters (used by tests)."""
    with _rate_lock:
        _failed_attempts.clear()


def is_rate_limited(client_ip: str, now: float | None = None) -> bool:
    ts = time.monotonic() if now is None else now
    cutoff = ts - RATE_LIMIT_WINDOW_SECONDS
    with _rate_lock:
        history = [t for t in _failed_attempts.get(client_ip, []) if t >= cutoff]
        if history:
            _failed_attempts[client_ip] = history
        else:
            _failed_attempts.pop(client_ip, None)
        return len(history) >= RATE_LIMIT_MAX_ATTEMPTS


def record_login_failure(client_ip: str, now: float | None = None) -> None:
    ts = time.monotonic() if now is None else now
    cutoff = ts - RATE_LIMIT_WINDOW_SECONDS
    with _rate_lock:
        history = [t for t in _failed_attempts.get(client_ip, []) if t >= cutoff]
        history.append(ts)
        _failed_attempts[client_ip] = history


def clear_login_failures(client_ip: str) -> None:
    with _rate_lock:
        _failed_attempts.pop(client_ip, None)


def is_authenticated() -> bool:
    return bool(session.get("authenticated"))


def ensure_csrf_token() -> str:
    """Return or initialize the session's CSRF token."""
    token = session.get("csrf_token")
    if not isinstance(token, str) or len(token) < 16:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def check_credentials(username: str, password: str) -> bool:
    """Constant-time username comparison + Werkzeug hash or constant-time password check.

    Fails closed (returns False) when no password or hash is configured.
    """
    expected_user = os.environ.get("DASHBOARD_USER", "admin")
    pw_hash = os.environ.get("DASHBOARD_PASSWORD_HASH", "").strip() or _GENERATED_RUNTIME_HASH
    expected_pw = os.environ.get("DASHBOARD_PASSWORD", "")

    user_ok = hmac.compare_digest(
        username.encode("utf-8"),
        expected_user.encode("utf-8"),
    )
    if pw_hash:
        pw_ok = check_password_hash(pw_hash, password)
    elif expected_pw:
        pw_ok = hmac.compare_digest(
            password.encode("utf-8"),
            expected_pw.encode("utf-8"),
        )
    else:
        pw_ok = False
    return bool(user_ok and pw_ok)


def login_required(f):
    """Decorator enforcing session auth and CSRF token on state-changing API calls."""
    @functools.wraps(f)
    def wrapper(*args, **kwargs):
        if not is_authenticated():
            if request.path.startswith("/api/"):
                return jsonify({"error": "unauthorized"}), 401
            return redirect(url_for("login_page"))

        if request.method in _MUTATING_METHODS and request.path.startswith("/api/"):
            expected = session.get("csrf_token") or ""
            provided = request.headers.get("X-CSRF-Token") or ""
            if not expected or not hmac.compare_digest(
                provided.encode("utf-8"),
                expected.encode("utf-8"),
            ):
                return jsonify({"error": "CSRF token missing or invalid"}), 403

        return f(*args, **kwargs)

    return wrapper
