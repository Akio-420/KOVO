"""
Regression tests for the security hardening pass — HTTP/WebSocket layer.

Builds a minimal FastAPI app with the real setup + dashboard routers mounted
behind the auth dependency (mirroring gateway/main.py), and exercises the auth
boundary with Starlette's TestClient. We deliberately do NOT import
gateway.main / routes here because routes.py pulls python-telegram-bot.
"""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.gateway.auth import require_auth
from src.gateway.setup import router as setup_router
from src.dashboard.api import router as dashboard_router

TOKEN = "test-secret-token-ABC123"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.include_router(setup_router, dependencies=[Depends(require_auth)])
    app.include_router(dashboard_router, dependencies=[Depends(require_auth)])
    return TestClient(app)


# ── C1/C8/C9: every control-plane route requires the token ────────────────────
@pytest.mark.parametrize("method,path", [
    ("get", "/api/status"),
    ("get", "/api/env"),
    ("get", "/api/logs"),
    ("get", "/api/setup/status"),
    ("post", "/api/service/restart"),
    ("post", "/api/update/apply"),
    ("get", "/api/agents"),
    ("get", "/api/skills"),
])
def test_routes_require_auth(client, method, path):
    resp = getattr(client, method)(path)
    assert resp.status_code == 401, f"{method.upper()} {path} was reachable without a token!"


def test_valid_token_passes_auth(client):
    # With a valid token the request must clear the auth gate (not 401).
    resp = client.get("/api/status", headers=AUTH)
    assert resp.status_code != 401


def test_setup_save_requires_auth(client):
    resp = client.post("/api/setup/save", json={
        "telegram_bot_token": "x", "owner_telegram_id": "1",
    })
    assert resp.status_code == 401


# ── C5/C9: /env/reveal endpoint was removed entirely ──────────────────────────
def test_env_reveal_removed(client):
    # Even with a valid token, the reveal endpoint must not exist (404).
    resp = client.post("/api/env/reveal", json={"key": "TELEGRAM_BOT_TOKEN"}, headers=AUTH)
    assert resp.status_code == 404


# ── C2: chat WebSocket enforces the token ─────────────────────────────────────
def test_ws_chat_rejects_without_token(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/ws/chat") as ws:
            ws.receive_text()


def test_ws_chat_accepts_with_token(client):
    # Valid token → handshake accepted; first frame is the chat history.
    with client.websocket_connect(f"/api/ws/chat?token={TOKEN}") as ws:
        frame = ws.receive_json()
        assert frame.get("type") == "history"


# ── H4: ownership-key change requires confirm (after auth) ────────────────────
def test_env_update_owner_requires_confirm(client):
    resp = client.post("/api/env/update",
                        json={"key": "OWNER_TELEGRAM_ID", "value": "999"},
                        headers=AUTH)
    assert resp.status_code == 409  # confirm required


# ── H3: /security/fix only accepts fixed actions, no free-form commands ───────
def test_security_fix_rejects_free_form(client):
    resp = client.post("/api/security/fix",
                       json={"action": "grep secret /opt/kovo/config/.env"},
                       headers=AUTH)
    # Unknown action → handled, not executed.
    assert resp.status_code == 200
    assert resp.json().get("ok") is False
