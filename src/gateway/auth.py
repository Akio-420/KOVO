"""
Authentication for the Kovo HTTP / WebSocket control plane.

Before hardening the dashboard + setup APIs (and the chat WebSocket) were
completely unauthenticated and bound to 0.0.0.0 — any host on the network
could read secrets and reach RCE-class endpoints. This module introduces a
single bearer token that gates every dashboard/setup route and the chat
WebSocket.

Token lifecycle
---------------
* Source of truth: the ``KOVO_DASHBOARD_TOKEN`` env var if set, otherwise a
  random token persisted at ``config/.dashboard_token`` (created 0600 on first
  run).
* Operators read the token from that file on the host (they already have local
  access during setup) and supply it as:
    - REST:      ``Authorization: Bearer <token>``
    - WebSocket: ``?token=<token>`` query parameter
* Comparison is constant-time (``hmac.compare_digest``).

Combined with the new default 127.0.0.1 bind, the control plane is reachable
only from localhost (or an authenticating reverse proxy / VPN) AND requires a
credential.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import stat

from fastapi import HTTPException, status
from starlette.requests import HTTPConnection

from src.utils.platform import config_path

log = logging.getLogger(__name__)

ENV_OVERRIDE = "KOVO_DASHBOARD_TOKEN"
_TOKEN_FILE = config_path() / ".dashboard_token"
_cached_token: str | None = None


def _token_file() -> "os.PathLike[str]":
    return _TOKEN_FILE


def _read_file_token() -> str | None:
    try:
        if _TOKEN_FILE.exists():
            val = _TOKEN_FILE.read_text(encoding="utf-8").strip()
            return val or None
    except Exception as e:  # pragma: no cover - defensive
        log.warning("Could not read dashboard token file: %s", e)
    return None


def _write_file_token(token: str) -> None:
    _TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Create with 0600 from the start (umask-independent).
    fd = os.open(str(_TOKEN_FILE), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (token + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    try:
        os.chmod(str(_TOKEN_FILE), stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def ensure_token() -> str:
    """Return the active dashboard token, generating + persisting one if needed.

    Call once at startup. The env override always wins so deployments can inject
    a secret without touching disk.
    """
    global _cached_token
    env = os.environ.get(ENV_OVERRIDE, "").strip()
    if env:
        _cached_token = env
        return env
    existing = _read_file_token()
    if existing:
        _cached_token = existing
        return existing
    token = secrets.token_urlsafe(32)
    _write_file_token(token)
    _cached_token = token
    log.warning(
        "Generated a new dashboard auth token at %s — read it on the host to log in "
        "(or set %s).", _TOKEN_FILE, ENV_OVERRIDE,
    )
    return token


def get_token() -> str:
    """Return the cached token, loading/generating it on first access."""
    if _cached_token is not None:
        return _cached_token
    return ensure_token()


def token_matches(candidate: str | None) -> bool:
    """Constant-time comparison of a presented token against the active one."""
    if not candidate:
        return False
    expected = get_token()
    if not expected:
        return False
    return hmac.compare_digest(str(candidate), str(expected))


def require_auth(conn: HTTPConnection) -> None:
    """FastAPI dependency — enforce ``Authorization: Bearer <token>`` on a route.

    Apply at the router level: ``include_router(r, dependencies=[Depends(require_auth)])``.

    Accepts either an HTTP request or a WebSocket connection (both subclass
    ``HTTPConnection``). WebSocket handshakes can't carry an Authorization header
    in the browser, so the token travels as a ``?token=`` query parameter and is
    verified inside the WebSocket handler — this dependency lets WS connections
    through and only gates HTTP routes here.
    """
    if conn.scope.get("type") == "websocket":
        return
    authorization = conn.headers.get("authorization")
    token: str | None = None
    if authorization:
        parts = authorization.split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            token = parts[1].strip()
        else:
            token = authorization.strip()
    if not token_matches(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid dashboard token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def webhook_secret() -> str:
    """Secret token for the Telegram webhook (SECURITY H6).

    Telegram echoes this in the ``X-Telegram-Bot-Api-Secret-Token`` header on
    every webhook delivery; we verify it so forged updates (spoofing the owner's
    user id) cannot drive the agent. Charset is Telegram-safe (hex).
    """
    env = os.environ.get("KOVO_WEBHOOK_SECRET", "").strip()
    if env:
        return env
    return hashlib.sha256(("kovo-webhook:" + get_token()).encode("utf-8")).hexdigest()


def webhook_secret_matches(candidate: str | None) -> bool:
    if not candidate:
        return False
    return hmac.compare_digest(str(candidate), webhook_secret())


def allowed_cors_origins() -> list[str]:
    """Restrictive CORS origins (loopback only by default).

    Override with ``KOVO_CORS_ORIGINS`` (comma-separated) when fronting the
    dashboard with a known host behind a proxy/VPN.
    """
    env = os.environ.get("KOVO_CORS_ORIGINS", "").strip()
    if env:
        return [o.strip() for o in env.split(",") if o.strip()]
    return [
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
