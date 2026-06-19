"""
FastAPI routes: /health and Telegram webhook endpoint.
"""
import logging

from fastapi import APIRouter, Header, HTTPException, Request
from telegram import Update

from src.gateway.auth import webhook_secret_matches

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
async def health(request: Request) -> dict:
    app_state = request.app.state
    ollama_ok = False
    if hasattr(app_state, "ollama"):
        try:
            ollama_ok = await app_state.ollama.is_available()
        except Exception:
            pass
    return {
        "status": "ok",
        "ollama": ollama_ok,
        "telegram": "webhook",
    }


@router.post("/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict:
    """Receive Telegram updates via webhook and dispatch to the bot.

    SECURITY (H6): verify Telegram's secret-token header. Without this, anyone
    who can reach /webhook could POST a forged update spoofing the owner's user
    id and drive the privileged agent.
    """
    if not webhook_secret_matches(x_telegram_bot_api_secret_token):
        log.warning("Rejected webhook with bad/missing secret token")
        raise HTTPException(status_code=403, detail="Invalid webhook secret token")
    tg_app = request.app.state.tg_app
    data = await request.json()
    update = Update.de_json(data, tg_app.bot)
    await tg_app.process_update(update)
    return {"ok": True}
