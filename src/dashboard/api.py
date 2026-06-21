"""
Dashboard REST API — all endpoints under /api/
Includes WebSocket /api/ws/chat for the browser chat interface.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from src.utils.tz import today as _tz_today, now as _tz_now


from typing import List

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from src.utils.platform import kovo_dir, service_restart_cmd, service_status as _platform_service_status, get_ram_info, get_disk_info

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

# Read KOVO version from bootstrap.sh
def _read_version() -> str:
    try:
        bs = (kovo_dir() / "bootstrap.sh").read_text()
        m = re.search(r'KOVO_VERSION="([^"]+)"', bs)
        return m.group(1) if m else "0.0.0"
    except Exception:
        return "0.0.0"

_KOVO_VERSION = _read_version()


# In-memory chat history for the dashboard chat (dashboard user_id = 0)
_chat_history: List[dict] = []
_MAX_HISTORY = 200


# ── helpers ──────────────────────────────────────────────────────────────────

def _app_state(request: Request):
    return request.app.state


def _get_memory(request: Request):
    """Get MemoryManager from app.state or tg_app.bot_data."""
    state = _app_state(request)
    mem = getattr(state, "memory", None)
    if mem:
        return mem
    tg_app = getattr(state, "tg_app", None)
    if tg_app:
        return tg_app.bot_data.get("memory")
    return None


def _get_bot_data(request: Request, key: str):
    """Resolve a shared dependency from tg_app.bot_data OR app.state (local mode)."""
    state = _app_state(request)
    tg_app = getattr(state, "tg_app", None)
    if tg_app:
        v = tg_app.bot_data.get(key)
        if v is not None:
            return v
    return getattr(state, key, None)


# ── Status / Overview ─────────────────────────────────────────────────────────

@router.get("/status")
async def get_status(request: Request):
    state = _app_state(request)
    ollama = getattr(state, "ollama", None)
    try:
        ollama_ok = await ollama.is_available() if ollama else False
    except Exception:
        ollama_ok = False

    tg_app = getattr(state, "tg_app", None)

    skills = _get_bot_data(request, "skills")
    heartbeat = _get_bot_data(request, "heartbeat")
    tool_registry = getattr(state, "tool_registry", None)
    sub_agent_runner = getattr(state, "sub_agent_runner", None)
    agent = getattr(state, "agent", None)

    return {
        "status": "ok",
        "version": _KOVO_VERSION,
        "ollama": ollama_ok,
        "telegram": bool(tg_app),
        "mode": "telegram" if tg_app else ("local" if agent else "dashboard-only"),
        "agent_ready": bool(agent),
        "heartbeat_running": bool(heartbeat and heartbeat._started),
        "sub_agent_count": len(sub_agent_runner.all()) if sub_agent_runner else 0,
        "skill_count": len(skills.all()) if skills else 0,
        "tool_count": len(tool_registry.all()) if tool_registry else 0,
        "tools_ready": sum(1 for t in tool_registry.available()) if tool_registry else 0,
    }


# ── Tools ─────────────────────────────────────────────────────────────────────

@router.get("/tools")
async def get_tools(request: Request):
    state = _app_state(request)
    tool_registry = getattr(state, "tool_registry", None)
    if not tool_registry:
        return {"tools": []}
    return {
        "tools": [
            {
                "name": t.name,
                "status": t.status,
                "description": t.description,
                "available": t.available,
                "install_command": t.install_command,
                "config_needed": t.config_needed,
            }
            for t in tool_registry.all()
        ]
    }


class InstallToolRequest(BaseModel):
    name: str


@router.post("/tools/{name}/install")
async def install_tool(request: Request, name: str):
    """Mark a tool as installed (after manual install) and update TOOLS.md."""
    state = _app_state(request)
    tool_registry = getattr(state, "tool_registry", None)
    if not tool_registry:
        raise HTTPException(503, "Tool registry not available")
    t = tool_registry.get(name)
    if not t:
        raise HTTPException(404, f"Tool not found: {name}")
    tool_registry.update_status(name, "installed")
    return {"updated": True, "name": name, "status": "installed"}


# ── Agents (sub-agents) ───────────────────────────────────────────────────────

@router.get("/agents")
async def get_agents(request: Request):
    state = _app_state(request)
    sub_agent_runner = getattr(state, "sub_agent_runner", None)
    if not sub_agent_runner:
        return {"main_agent": "kovo", "sub_agents": []}
    return {
        "main_agent": "kovo",
        "sub_agents": [
            {
                "name": a.name,
                "purpose": a.purpose,
                "tools": a.tools,
                "soul_preview": a.soul[:300] + "…" if len(a.soul) > 300 else a.soul,
            }
            for a in sub_agent_runner.all()
        ],
    }


class CreateSubAgentRequest(BaseModel):
    name: str
    soul: str
    tools: list[str] = []
    purpose: str = ""


@router.post("/agents")
async def create_sub_agent(request: Request, payload: CreateSubAgentRequest):
    state = _app_state(request)
    sub_agent_runner = getattr(state, "sub_agent_runner", None)
    if not sub_agent_runner:
        raise HTTPException(503, "Sub-agent runner not available")
    try:
        agent = sub_agent_runner.create(
            name=payload.name,
            soul_content=payload.soul,
            tools=payload.tools,
            purpose=payload.purpose,
        )
        return {"created": True, "name": agent.name}
    except ValueError as e:  # SECURITY (C3): invalid/traversal name
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(500, str(e))


# ── Skills ────────────────────────────────────────────────────────────────────

@router.get("/skills")
async def get_skills(request: Request):
    skills_reg = _get_bot_data(request, "skills")
    if not skills_reg:
        return {"skills": []}
    return {
        "skills": [
            {
                "name": s.name,
                "description": s.description,
                "tools": s.tools,
                "triggers": s.triggers,
                "path": str(s.path),
            }
            for s in skills_reg.all()
        ]
    }


@router.post("/skills/reload")
async def reload_skills(request: Request):
    """Reload skill registry from disk without restarting the service."""
    skills_reg = _get_bot_data(request, "skills")
    if not skills_reg:
        return {"ok": False, "error": "skill registry not available"}
    skills_reg.reload()
    return {"ok": True, "count": len(skills_reg.all()), "names": skills_reg.names()}


class CreateSkillRequest(BaseModel):
    name: str
    description: str
    tools: list[str] = []
    triggers: list[str]
    body: str


@router.post("/skills")
async def create_skill(request: Request, payload: CreateSkillRequest):
    creator = _get_bot_data(request, "creator")
    if not creator:
        raise HTTPException(503, "Skill creator not available")
    try:
        skill = creator.create(
            name=payload.name,
            description=payload.description,
            tools=payload.tools,
            triggers=payload.triggers,
            body=payload.body,
        )
        return {"created": True, "skill": {"name": skill.name, "triggers": skill.triggers}}
    except ValueError as e:  # SECURITY (C3): invalid/traversal name
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(500, str(e))


@router.delete("/skills/{name}")
async def delete_skill(request: Request, name: str):
    creator = _get_bot_data(request, "creator")
    if not creator:
        raise HTTPException(503, "Skill creator not available")
    deleted = creator.delete(name)
    return {"deleted": deleted}


# ── Memory ────────────────────────────────────────────────────────────────────

@router.get("/memory/files")
async def list_memory_files(request: Request):
    memory = _get_memory(request)
    if not memory:
        return {"files": []}
    memory_dir = memory.workspace / "memory"
    files = []
    for f in sorted(memory_dir.glob("*.md"), reverse=True)[:30]:
        files.append({"name": f.name, "size": f.stat().st_size, "date": f.stem})
    return {"files": files}


@router.get("/memory/today")
async def get_today_log(request: Request):
    memory = _get_memory(request)
    if not memory:
        return {"date": str(_tz_today()), "content": ""}
    return {"date": str(_tz_today()), "content": memory.daily_log()}


@router.get("/memory/{filename}")
async def get_memory_file(request: Request, filename: str):
    memory = _get_memory(request)
    if not memory:
        raise HTTPException(503, "Memory not available")
    # SECURITY (M2): reject path separators / traversal before building a path.
    # The sibling /workspace routes already do this; /memory previously did not.
    if ".." in filename or "/" in filename or "\\" in filename or filename.startswith("."):
        raise HTTPException(400, "Invalid filename")
    # Allow workspace root files too
    safe_names = {
        "MEMORY.md", "SOUL.md", "USER.md",
        "AGENTS.md", "TOOLS.md", "HEARTBEAT.md",
    }
    if filename in safe_names:
        path = memory.workspace / filename
    else:
        path = memory.workspace / "memory" / filename
    # Defense-in-depth: resolve and confine inside the workspace.
    try:
        path.resolve().relative_to(Path(memory.workspace).resolve())
    except ValueError:
        raise HTTPException(403, "Path outside workspace")
    if not path.exists():
        raise HTTPException(404, f"File not found: {filename}")
    return {"filename": filename, "content": path.read_text(encoding="utf-8")}


class FlushRequest(BaseModel):
    learnings: str = ""


@router.post("/memory/flush")
async def flush_memory(request: Request, payload: FlushRequest):
    memory = _get_memory(request)
    if not memory:
        raise HTTPException(503, "Memory not available")

    learnings = payload.learnings

    if not learnings:
        today_log = memory.daily_log()
        if not today_log:
            return {"flushed": False, "error": "Nothing to flush — today's log is empty. Send some messages first."}

        # Try summarising with the agent (Claude); fall back to raw log tail
        state = _app_state(request)
        agent = getattr(state, "agent", None)
        if agent:
            try:
                result = await agent.handle(
                    message=(
                        "Summarise the key learnings and facts from today's agent log "
                        "in 3-5 concise bullet points. Focus on decisions made, "
                        "problems solved, and information worth remembering.\n\n"
                        f"{today_log[-2000:]}"
                    ),
                    user_id=0,
                    force_complexity="medium",
                )
                learnings = result.get("text", "").strip()
            except Exception as e:
                log.warning("Agent summarisation failed during flush: %s", e)
                learnings = ""

        if not learnings:
            # Plain fallback — store the raw tail so the button always works
            learnings = today_log[-800:].strip()

    memory.flush_to_memory(learnings)
    return {"flushed": True, "learnings": learnings[:500]}


# ── Heartbeat ─────────────────────────────────────────────────────────────────

@router.get("/heartbeat/status")
async def heartbeat_status(request: Request):
    state = _app_state(request)
    tg_app = getattr(state, "tg_app", None)
    heartbeat = tg_app.bot_data.get("heartbeat") if tg_app else None
    if not heartbeat:
        return {"running": False, "jobs": []}

    jobs = []
    for job in heartbeat._scheduler.get_jobs():
        next_run = job.next_run_time
        jobs.append({
            "id": job.id,
            "next_run": next_run.isoformat() if next_run else None,
        })
    return {"running": heartbeat._started, "jobs": jobs}


@router.post("/heartbeat/check")
async def run_health_check(request: Request):
    state = _app_state(request)
    tg_app = getattr(state, "tg_app", None)
    heartbeat = tg_app.bot_data.get("heartbeat") if tg_app else None
    if not heartbeat:
        raise HTTPException(503, "Heartbeat not available")
    report = await heartbeat.run_quick_check_now()
    return {"report": report}


@router.post("/heartbeat/full")
async def run_full_report(request: Request):
    state = _app_state(request)
    tg_app = getattr(state, "tg_app", None)
    heartbeat = tg_app.bot_data.get("heartbeat") if tg_app else None
    if not heartbeat:
        raise HTTPException(503, "Heartbeat not available")
    report = await heartbeat.run_full_report_now()
    return {"report": report}


# ── Logs ──────────────────────────────────────────────────────────────────────

@router.get("/logs")
async def get_logs(lines: int = 200):
    lines = min(max(lines, 1), 2000)  # cap to prevent OOM
    log_file = kovo_dir() / "logs" / "gateway.log"
    if not log_file.exists():
        return {"lines": []}
    try:
        all_lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
        return {"lines": all_lines[-lines:]}
    except Exception as e:
        raise HTTPException(500, str(e))


# ── Tools — edit ──────────────────────────────────────────────────────────────

class UpdateToolRequest(BaseModel):
    status: str | None = None
    config_needed: str | None = None
    description: str | None = None


@router.put("/tools/{name}")
async def update_tool(request: Request, name: str, payload: UpdateToolRequest):
    """Update tool fields (status, config_needed, description) in TOOLS.md."""
    state = _app_state(request)
    tool_registry = getattr(state, "tool_registry", None)
    if not tool_registry:
        raise HTTPException(503, "Tool registry not available")
    t = tool_registry.get(name)
    if not t:
        raise HTTPException(404, f"Tool not found: {name}")
    fields = {k: v for k, v in payload.dict().items() if v is not None}
    tool_registry.update_tool(name, **fields)
    return {"updated": True, "name": name}


# ── Workspace file save ────────────────────────────────────────────────────────

_WORKSPACE_ROOT = kovo_dir() / "workspace"
_WORKSPACE_WRITEABLE = {
    "MEMORY.md", "SOUL.md", "USER.md",
    "AGENTS.md", "TOOLS.md", "HEARTBEAT.md",
}


class SaveFileRequest(BaseModel):
    content: str


@router.get("/workspace/{filepath:path}")
async def get_workspace_file(filepath: str):
    """Read a file from the workspace (same path rules as PUT)."""
    if ".." in filepath or filepath.startswith("/"):
        raise HTTPException(400, "Invalid file path")
    target = _WORKSPACE_ROOT / filepath
    try:
        target.resolve().relative_to(_WORKSPACE_ROOT.resolve())
    except ValueError:
        raise HTTPException(403, "Path outside workspace")
    if not target.exists():
        raise HTTPException(404, f"File not found: {filepath}")
    return {"filepath": filepath, "content": target.read_text(encoding="utf-8")}


@router.put("/workspace/{filepath:path}")
async def save_workspace_file(filepath: str, payload: SaveFileRequest):
    """Save a file within the workspace. Accepts workspace root files and memory/*.md."""
    # Prevent path traversal
    if ".." in filepath or filepath.startswith("/"):
        raise HTTPException(400, "Invalid file path")
    target = _WORKSPACE_ROOT / filepath
    # Must be within workspace
    try:
        target.resolve().relative_to(_WORKSPACE_ROOT.resolve())
    except ValueError:
        raise HTTPException(403, "Path outside workspace")
    # Allow workspace root whitelisted files + anything under memory/
    parts = Path(filepath).parts
    if len(parts) == 1:
        if filepath not in _WORKSPACE_WRITEABLE:
            raise HTTPException(403, f"File not editable: {filepath}")
    elif parts[0] != "memory":
        raise HTTPException(403, "Only workspace root files and memory/ logs are editable")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(payload.content, encoding="utf-8")
    return {"saved": True, "filepath": filepath}


# ── Settings ──────────────────────────────────────────────────────────────────

_SETTINGS_PATH = kovo_dir() / "config" / "settings.yaml"
_ENV_PATH = kovo_dir() / "config" / ".env"


@router.get("/settings")
async def get_settings():
    if not _SETTINGS_PATH.exists():
        return {"content": ""}
    return {"content": _SETTINGS_PATH.read_text(encoding="utf-8")}


class SaveSettingsRequest(BaseModel):
    content: str


@router.put("/settings")
async def save_settings(payload: SaveSettingsRequest):
    import yaml as _yaml
    try:
        _yaml.safe_load(payload.content)  # validate YAML before saving
    except Exception as e:
        raise HTTPException(400, f"Invalid YAML: {e}")
    _SETTINGS_PATH.write_text(payload.content, encoding="utf-8")
    # Invalidate cached config so get() re-reads from disk
    try:
        from src.gateway.config import reload as _reload_config
        _reload_config()
    except Exception:
        pass
    return {"saved": True}


class UpdateEnvRequest(BaseModel):
    key: str
    value: str
    confirm: bool = False  # SECURITY (H4): required to change ownership keys


# Keys that can be written via the dashboard — blocks LD_PRELOAD, PATH, etc.
_ALLOWED_ENV_KEYS = {
    "TELEGRAM_BOT_TOKEN", "OWNER_TELEGRAM_ID", "WEBHOOK_URL",
    "TELEGRAM_API_ID", "TELEGRAM_API_HASH",
    "GROQ_API_KEY", "GITHUB_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN", "GOOGLE_CREDENTIALS_PATH",
}


# SECURITY (H4): changing these re-roots trust (owner identity, bot identity,
# update destination) and requires an explicit confirm flag in addition to auth.
_OWNERSHIP_KEYS = {"OWNER_TELEGRAM_ID", "TELEGRAM_BOT_TOKEN", "WEBHOOK_URL"}


@router.post("/env/update")
async def update_env(payload: UpdateEnvRequest):
    """Update a single .env key-value pair. Creates the key if it doesn't exist."""
    key = payload.key.strip().upper()
    if key not in _ALLOWED_ENV_KEYS:
        raise HTTPException(403, f"Key not allowed: {key}. Only KOVO configuration keys can be set via the dashboard.")
    if key in _OWNERSHIP_KEYS and not getattr(payload, "confirm", False):
        raise HTTPException(
            409,
            f"Changing {key} re-roots trust (owner/bot/update target). Re-submit with confirm=true.",
        )
    _env = kovo_dir() / "config" / ".env"
    if not _env.exists():
        _env.write_text(f"{key}={payload.value}\n")
        return {"updated": True, "key": key}

    lines = _env.read_text().splitlines()
    found = False
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            # Check if it's a commented-out version of this key
            uncommented = stripped.lstrip("# ")
            if "=" in uncommented and uncommented.split("=", 1)[0].strip() == key:
                # Replace commented-out line with the new value
                new_lines.append(f"{key}={payload.value}")
                found = True
                continue
        if "=" in stripped and not stripped.startswith("#"):
            k, _, _ = stripped.partition("=")
            if k.strip() == key:
                new_lines.append(f"{key}={payload.value}")
                found = True
                continue
        new_lines.append(line)

    if not found:
        new_lines.append(f"{key}={payload.value}")

    _env.write_text("\n".join(new_lines) + "\n")
    return {"updated": True, "key": key}


@router.get("/env")
async def get_env():
    """Return .env entries with values masked. Use POST /api/env/reveal to get actual values."""
    if not _ENV_PATH.exists():
        return {"entries": []}
    entries = []
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            entries.append({"type": "comment", "raw": line})
            continue
        if "=" in line:
            key, _, val = line.partition("=")
            val = val.strip()
            has_value = bool(val) and not val.startswith("#")
            entries.append({"type": "var", "key": key.strip(), "masked": "•" * min(len(val), 12), "has_value": has_value})
        else:
            entries.append({"type": "comment", "raw": line})
    return {"entries": entries}


# SECURITY (C5/C9): the POST /env/reveal endpoint was REMOVED. It returned the
# plaintext value of any secret (bot token, GitHub PAT, Groq key, Telegram API
# hash, Google creds) and was unauthenticated. Secrets are now write-only via
# the dashboard: GET /env returns masked values only, and there is no reveal
# API. Operators who need a value read config/.env on the host.


# ── Service controls ──────────────────────────────────────────────────────────

@router.post("/service/restart")
async def restart_service():
    """Restart the kovo service with a 2s delay so the API can respond first."""
    try:
        subprocess.Popen(
            service_restart_cmd(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"restarted": True, "service": "kovo"}
    except Exception as e:
        return {"restarted": False, "error": str(e)}


@router.get("/service/status")
async def service_status():
    return _platform_service_status()


# ── System info ───────────────────────────────────────────────────────────────

@router.get("/system/info")
async def system_info():
    info: dict = {}
    info["python"] = sys.version.split()[0]
    try:
        r = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=5)
        info["node"] = r.stdout.strip().lstrip("v") if r.returncode == 0 else "unavailable"
    except Exception:
        info["node"] = "unavailable"
    try:
        usage = shutil.disk_usage(str(kovo_dir()))
        info["disk_total_gb"] = round(usage.total / 1e9, 1)
        info["disk_used_gb"] = round(usage.used / 1e9, 1)
        info["disk_free_gb"] = round(usage.free / 1e9, 1)
        info["disk_pct"] = round(usage.used / usage.total * 100, 1)
    except Exception:
        pass
    info.update(get_ram_info())
    return info


# ── Ollama test ───────────────────────────────────────────────────────────────

@router.post("/ollama/test")
async def test_ollama(request: Request):
    state = _app_state(request)
    ollama = getattr(state, "ollama", None)
    if not ollama:
        return {"ok": False, "error": "Ollama client not initialised"}
    try:
        ok = await ollama.is_available()
        return {"ok": ok, "url": getattr(ollama, "base_url", "?")}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ── WebSocket Chat ─────────────────────────────────────────────────────────────

@router.get("/chat/history")
async def get_chat_history():
    """Return the in-memory dashboard chat history."""
    return {"messages": _chat_history}


@router.post("/chat/clear")
async def clear_chat_history():
    """Clear the in-memory dashboard chat history."""
    _chat_history.clear()
    return {"cleared": True}


@router.websocket("/ws/chat")
async def chat_websocket(websocket: WebSocket):
    """
    WebSocket endpoint for the dashboard chat interface.
    Connects to Kovo (user_id=0 for dashboard).

    Hardening: the WebSocket is NOT covered by the router-level HTTP auth
    dependency, so it enforces the dashboard token itself before accepting the
    connection. The token is supplied as a `?token=<token>` query parameter.
    """
    from src.gateway.auth import token_matches
    if not token_matches(websocket.query_params.get("token", "")):
        await websocket.close(code=1008)  # policy violation
        log.warning("Rejected unauthenticated chat WebSocket connection")
        return
    await websocket.accept()

    # Everything after accept() is wrapped so any startup error is logged
    # rather than causing a silent immediate disconnect.
    try:
        # Resolve agent from app state — scope["app"] is the FastAPI instance.
        state = websocket.scope["app"].state
        agent = getattr(state, "agent", None)

        # Send existing history on connect
        await websocket.send_json({"type": "history", "messages": _chat_history})

        while True:
            data = await websocket.receive_text()
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                payload = {"message": data}

            message = (payload.get("message") or "").strip()
            if not message:
                continue

            # Add user message to history
            user_msg = {"role": "user", "content": message}
            _chat_history.append(user_msg)
            if len(_chat_history) > _MAX_HISTORY:
                _chat_history.pop(0)

            # Echo user message back to confirm receipt
            await websocket.send_json({"type": "message", **user_msg})

            # Signal typing
            await websocket.send_json({"type": "typing"})

            if agent is None:
                response_text = "Agent not available — system still starting up."
                model_used = "none"
            else:
                try:
                    result = await agent.handle(message=message, user_id=0)
                    response_text = result.get("text", "(no response)")
                    model_used = result.get("model_used", "?")
                except Exception as e:
                    log.error("Chat agent error: %s", e)
                    response_text = f"Error: {e}"
                    model_used = "error"

            # Add assistant reply to history
            assistant_msg = {
                "role": "assistant",
                "content": response_text,
                "model": model_used,
            }
            _chat_history.append(assistant_msg)
            if len(_chat_history) > _MAX_HISTORY:
                _chat_history.pop(0)

            await websocket.send_json({"type": "message", **assistant_msg})

    except WebSocketDisconnect:
        log.info("Dashboard chat disconnected")
    except Exception as e:
        log.error("Chat WebSocket error: %s", e)
        try:
            await websocket.close()
        except Exception:
            pass


# ── Storage purge ─────────────────────────────────────────────────────────────

@router.post("/storage/purge")
async def storage_purge(request: Request):
    """Run tier-1 auto-purge (tmp, audio, screenshots)."""
    state = _app_state(request)
    storage = getattr(state, "storage", None)
    if not storage:
        # Fallback: create a temporary StorageManager
        try:
            from src.tools.storage import StorageManager
            storage = StorageManager()
        except Exception as e:
            return {"ok": False, "error": f"StorageManager not available: {e}"}
    try:
        result = storage.auto_purge()
        return {
            "ok": True,
            "deleted": result.get("deleted", 0),
            "freed_bytes": result.get("freed_bytes", 0),
            "details": result.get("details", []),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ── Security ──────────────────────────────────────────────────────────────────

_SEC_DIR = kovo_dir() / "data" / "security"
_SEC_LATEST = _SEC_DIR / "latest.json"
_SEC_HISTORY = _SEC_DIR / "history.json"
_SEC_BASELINE = _SEC_DIR / "baseline.json"


def _sec_read(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def _sec_append_history(entry: dict) -> None:
    _SEC_DIR.mkdir(parents=True, exist_ok=True)
    hist = _sec_read(_SEC_HISTORY).get("history", [])
    hist.insert(0, entry)
    hist = hist[:50]  # keep last 50
    _SEC_HISTORY.write_text(json.dumps({"history": hist}, indent=2))


@router.get("/security/latest")
async def security_latest():
    data = _sec_read(_SEC_LATEST)
    if not data:
        return {}
    return data


@router.get("/security/history")
async def security_history():
    return _sec_read(_SEC_HISTORY) or {"history": []}


@router.post("/security/run")
async def security_run():
    """Run security checks (ClamAV, chkrootkit, rkhunter) and save results."""
    import asyncio

    async def _run_audit():
        results = {}
        findings = []
        timestamp = _tz_now().isoformat()

        # ── System baseline checks ────────────────────────────────
        # Package count
        pkg_count = 0
        try:
            r = subprocess.run(["dpkg", "--get-selections"], capture_output=True, text=True, timeout=10)
            pkg_count = len([l for l in r.stdout.splitlines() if "\tinstall" in l])
            results["packages"] = {"status": "clean", "output": f"{pkg_count} packages installed"}
        except Exception:
            results["packages"] = {"status": "error", "output": "Could not count packages"}

        # SUID binaries
        suid_count = 0
        try:
            r = subprocess.run(
                ["find", "/usr", "/bin", "/sbin", "/lib", "-perm", "-4000", "-type", "f"],
                capture_output=True, text=True, timeout=30,
            )
            suid_files = [l for l in r.stdout.splitlines() if l.strip()]
            suid_count = len(suid_files)
            results["suid_binaries"] = {"status": "clean", "output": f"{suid_count} SUID binaries found"}
        except Exception:
            results["suid_binaries"] = {"status": "error", "output": "Could not scan SUID binaries"}

        # Failed SSH logins (last 24h)
        failed_logins = 0
        try:
            r = subprocess.run(
                ["grep", "-c", "Failed password", "/var/log/auth.log"],
                capture_output=True, text=True, timeout=10,
            )
            failed_logins = int(r.stdout.strip()) if r.returncode == 0 else 0
            status = "warning" if failed_logins > 20 else "clean"
            if failed_logins > 20:
                findings.append(f"{failed_logins} failed login attempts detected")
            results["failed_logins"] = {"status": status, "output": f"{failed_logins} failed login attempts"}
        except Exception:
            results["failed_logins"] = {"status": "clean", "output": "0 failed logins (no auth.log)"}

        # Listening ports
        try:
            r = subprocess.run(
                ["ss", "-tlnp"],
                capture_output=True, text=True, timeout=10,
            )
            ports = [l for l in r.stdout.splitlines()[1:] if l.strip()]
            results["listening_ports"] = {"status": "clean", "output": f"{len(ports)} listening ports"}
        except Exception:
            results["listening_ports"] = {"status": "error", "output": "Could not check ports"}

        # .env permissions
        env_path = kovo_dir() / "config" / ".env"
        try:
            import stat
            if env_path.exists():
                mode = env_path.stat().st_mode
                is_loose = bool(mode & (stat.S_IRGRP | stat.S_IWGRP | stat.S_IROTH | stat.S_IWOTH))
                if is_loose:
                    findings.append(f".env has loose permissions ({oct(mode & 0o777)})")
                    results["env_permissions"] = {"status": "warning", "output": f"Permissions: {oct(mode & 0o777)} — should be 600"}
                else:
                    results["env_permissions"] = {"status": "clean", "output": f"Permissions: {oct(mode & 0o777)}"}
        except Exception:
            results["env_permissions"] = {"status": "error", "output": "Could not check .env"}

        # Executable files in /tmp
        try:
            r = subprocess.run(
                ["find", "/tmp", "/dev/shm", "-type", "f", "-executable", "-not", "-path", "*/systemd*"],
                capture_output=True, text=True, timeout=10,
            )
            exec_files = [l for l in r.stdout.splitlines() if l.strip()]
            if exec_files:
                findings.append(f"Executable files found in /tmp ({len(exec_files)})")
                results["tmp_executables"] = {"status": "warning", "output": f"{len(exec_files)} executable files in /tmp"}
            else:
                results["tmp_executables"] = {"status": "clean", "output": "No executable files in /tmp"}
        except Exception:
            results["tmp_executables"] = {"status": "clean", "output": "Check skipped"}

        # Failed systemd services
        try:
            r = subprocess.run(
                ["systemctl", "--failed", "--no-legend"],
                capture_output=True, text=True, timeout=10,
            )
            failed = [l for l in r.stdout.splitlines() if l.strip()]
            if failed:
                findings.append(f"Failed systemd services: {len(failed)}")
                results["systemd_failed"] = {"status": "warning", "output": "\n".join(failed[:5])}
            else:
                results["systemd_failed"] = {"status": "clean", "output": "All services running"}
        except Exception:
            results["systemd_failed"] = {"status": "clean", "output": "Check skipped"}

        # ── Malware / rootkit scans ───────────────────────────────
        # ClamAV
        try:
            r = subprocess.run(
                ["clamscan", "--infected", "--recursive", "--no-summary", str(kovo_dir() / "data"), str(kovo_dir() / "workspace")],
                capture_output=True, text=True, timeout=120,
            )
            if r.returncode != 0 and r.stdout.strip():
                findings.append("Malware detected by ClamAV")
            results["clamav"] = {
                "status": "clean" if r.returncode == 0 else "warning",
                "output": r.stdout.strip()[-500:] if r.stdout else "(no output)",
            }
        except FileNotFoundError:
            results["clamav"] = {"status": "not_installed", "output": "clamscan not found — install with: sudo apt install clamav"}
        except subprocess.TimeoutExpired:
            results["clamav"] = {"status": "timeout", "output": "Scan timed out (120s)"}
        except Exception as e:
            results["clamav"] = {"status": "error", "output": str(e)}

        # chkrootkit
        try:
            r = subprocess.run(
                ["sudo", "chkrootkit", "-q"],
                capture_output=True, text=True, timeout=60,
            )
            infected = [l for l in r.stdout.splitlines() if "INFECTED" in l]
            if infected:
                findings.append("Rootkit detected by chkrootkit")
            results["chkrootkit"] = {
                "status": "warning" if infected else "clean",
                "output": "\n".join(infected) if infected else "No rootkits found",
            }
        except FileNotFoundError:
            results["chkrootkit"] = {"status": "not_installed", "output": "chkrootkit not found"}
        except Exception as e:
            results["chkrootkit"] = {"status": "error", "output": str(e)}

        # rkhunter
        try:
            r = subprocess.run(
                ["sudo", "rkhunter", "--check", "--skip-keypress", "--report-warnings-only"],
                capture_output=True, text=True, timeout=120,
            )
            warnings = r.stdout.strip()
            if warnings:
                findings.append("rkhunter reported warnings")
            results["rkhunter"] = {
                "status": "warning" if warnings else "clean",
                "output": warnings[-500:] if warnings else "No warnings",
            }
        except FileNotFoundError:
            results["rkhunter"] = {"status": "not_installed", "output": "rkhunter not found"}
        except Exception as e:
            results["rkhunter"] = {"status": "error", "output": str(e)}

        # ── Overall status ────────────────────────────────────────
        statuses = [v["status"] for v in results.values()]
        if any(s == "warning" for s in statuses):
            overall = "warning"
        elif all(s in ("clean", "not_installed", "timeout") for s in statuses):
            overall = "clean"
        else:
            overall = "error"

        # Build summary
        summary = f"All clear — {pkg_count} packages, {suid_count} SUID binaries, {failed_logins} failed logins"
        if findings:
            summary = f"{len(findings)} issue(s) found"

        report = {
            "status": overall,
            "timestamp": timestamp,
            "checks": results,
            "findings": findings,
            "summary": summary,
        }

        # Save to disk
        _SEC_DIR.mkdir(parents=True, exist_ok=True)
        _SEC_LATEST.write_text(json.dumps(report, indent=2))
        _sec_append_history(report)

        return report

    # Run in background so the API responds immediately
    asyncio.create_task(_run_audit())
    return {"started": True}


@router.post("/security/baseline")
async def security_reset_baseline():
    """Reset the security baseline to the current system state."""
    _SEC_DIR.mkdir(parents=True, exist_ok=True)
    entry = {"reset_at": _tz_now().isoformat(), "note": "Baseline reset via dashboard"}
    _SEC_BASELINE.write_text(json.dumps(entry, indent=2))
    return {"reset": True}


@router.delete("/security/history")
async def clear_security_history():
    """Clear all security audit history."""
    if _SEC_HISTORY.exists():
        _SEC_HISTORY.write_text(json.dumps({"history": []}, indent=2))
    return {"cleared": True}


# ── Metrics ───────────────────────────────────────────────────────────────────

@router.get("/metrics")
async def get_metrics():
    """Return basic system metrics (CPU, RAM, disk, uptime)."""
    try:
        import psutil, time
        cpu = psutil.cpu_percent(interval=0.2)
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        boot = psutil.boot_time()
        uptime_sec = int(time.time() - boot)
        days, rem = divmod(uptime_sec, 86400)
        hours, rem = divmod(rem, 3600)
        mins = rem // 60
        if days:
            uptime_str = f"{days}d {hours}h {mins}m"
        elif hours:
            uptime_str = f"{hours}h {mins}m"
        else:
            uptime_str = f"{mins}m"
        return {
            "cpu_percent": round(cpu, 1),
            "cpu_cores": psutil.cpu_count(),
            "ram_percent": round(vm.percent, 1),
            "ram_used_gb": round(vm.used / 1e9, 1),
            "ram_total_gb": round(vm.total / 1e9, 1),
            "disk_percent": round(disk.percent, 1),
            "disk_used_gb": round(disk.used / 1e9, 1),
            "disk_total_gb": round(disk.total / 1e9, 1),
            "uptime": uptime_str,
        }
    except Exception as e:
        log.warning("Metrics error: %s", e)
        return {}


# ── ClawHub (DISABLED) ────────────────────────────────────────────────────────
# SECURITY/maintainability: these endpoints shelled out to a `clawhub` binary
# that is never shipped or documented, and would install third-party SKILL.md
# files straight into the agent's system prompt with no provenance or sandbox —
# a supply-chain / prompt-injection vector. They are disabled. Re-enable only
# with signed, sandboxed skill provenance.

class _ClawHubInstallReq(BaseModel):
    name: str


@router.get("/skills/clawhub/search")
async def clawhub_search(q: str = ""):
    return {"error": "ClawHub marketplace is disabled (no provenance/sandboxing).", "results": []}


@router.post("/skills/clawhub/install")
async def clawhub_install(body: _ClawHubInstallReq, request: Request):
    raise HTTPException(410, "ClawHub install is disabled — unvetted remote skills are not permitted.")


# ── Backup ────────────────────────────────────────────────────────────────────

_BACKUP_DIR = kovo_dir() / "data" / "backups"
_BACKUP_SCRIPT = kovo_dir() / "scripts" / "backup.sh"


def _human_size(size_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f}{unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f}TB"


@router.post("/backup")
async def run_backup(tier: str = "core"):
    """Run the backup script. tier: 'core' or 'full'."""
    _BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not _BACKUP_SCRIPT.exists():
        return {"ok": False, "error": "backup.sh not found"}
    cmd = ["bash", str(_BACKUP_SCRIPT)]
    if tier == "full":
        cmd.append("--full")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode == 0:
            files = sorted(_BACKUP_DIR.glob("kovo-backup-*"), key=lambda f: f.stat().st_mtime, reverse=True)
            if not files:
                files = sorted(_BACKUP_DIR.glob("*"), key=lambda f: f.stat().st_mtime, reverse=True)
            size = _human_size(files[0].stat().st_size) if files else "?"
            return {"ok": True, "output": result.stdout.strip()[-2000:], "size": size, "tier": tier}
        return {"ok": False, "error": result.stderr.strip() or "Backup script failed"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Backup timed out (5min)"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.get("/backup/list")
async def list_backups():
    """List all backup files with sizes."""
    _BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backups = []
    total = 0
    for f in sorted(_BACKUP_DIR.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True):
        if f.is_file():
            size = f.stat().st_size
            total += size
            backups.append({
                "name": f.name,
                "size": _human_size(size),
                "date": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
            })
    return {"backups": backups, "total_size": _human_size(total), "count": len(backups)}


@router.delete("/backup/{filename}")
async def delete_backup(filename: str):
    """Delete a specific backup file."""
    if ".." in filename or "/" in filename:
        raise HTTPException(400, "Invalid filename")
    target = _BACKUP_DIR / filename
    if not target.exists():
        raise HTTPException(404, "Backup not found")
    target.unlink()
    return {"deleted": True, "filename": filename}


@router.get("/backup/download/{filename}")
async def download_backup(filename: str):
    """Download a backup file."""
    if ".." in filename or "/" in filename:
        raise HTTPException(400, "Invalid filename")
    target = _BACKUP_DIR / filename
    if not target.exists():
        raise HTTPException(404, "Backup not found")
    return FileResponse(
        path=str(target),
        filename=filename,
        media_type="application/gzip",
    )




@router.get("/backup/manifest/{filename}")
async def get_backup_manifest(filename: str):
    """Read manifest.json from a backup archive."""
    if ".." in filename or "/" in filename:
        raise HTTPException(400, "Invalid filename")
    backup_path = _BACKUP_DIR / filename
    if not backup_path.exists():
        raise HTTPException(404, "Backup not found")
    try:
        import tarfile as _tf
        with _tf.open(str(backup_path), "r:gz") as tar:
            for name in ("./manifest.json", "manifest.json"):
                try:
                    mf = tar.extractfile(name)
                    if mf:
                        return json.loads(mf.read().decode())
                except Exception:
                    continue
        return {"error": "No manifest found (legacy backup)"}
    except Exception as e:
        return {"error": str(e)}

@router.post("/backup/restore")
async def restore_backup(file: UploadFile = File(...)):
    """Restore from a KOVO backup archive (v2 format with manifest)."""
    if not file.filename.endswith((".tar.gz", ".tgz")):
        return {"ok": False, "output": "Only .tar.gz backup files are accepted."}

    import tempfile
    tmp_path = None
    try:
        content = await file.read()
        tmp_fd, tmp_path = tempfile.mkstemp(suffix=".tar.gz", dir="/tmp")
        import os
        os.close(tmp_fd)
        with open(tmp_path, "wb") as f:
            f.write(content)

        # Save copy in backups dir
        _BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        import shutil as _sh
        _sh.copy2(tmp_path, _BACKUP_DIR / file.filename)

        # SECURITY (C7/H2): validate every archive member BEFORE extraction.
        # Previously the check only blocked absolute/traversal paths and src/*.py,
        # which let an attacker plant packages/crontab.txt (restore.sh ran
        # `crontab` on it), scripts/*.sh, or .claude/settings.local.json (the
        # Claude permission allowlist) and then auto-restart to activate them.
        # Now: reject symlinks/hardlinks/devices, any executable/code or
        # code-exec payloads, and confine writes to a small data allowlist.
        _ALLOWED_PREFIXES = ("workspace/", "data/media/", "data/photos/",
                             "data/documents/", "data/images/", "data/screenshots/",
                             "data/audio/")
        _ALLOWED_EXACT = {"manifest.json", "data/kovo.db"}
        _DENY_SUBSTR = ("crontab", "pip_delta", "settings.local.json")
        import tarfile as _tf_check
        try:
            with _tf_check.open(tmp_path, "r:gz") as check_tar:
                for member in check_tar.getmembers():
                    nm = member.name.lstrip("./")
                    if member.issym() or member.islnk() or member.isdev():
                        return {"ok": False, "output": f"Rejected: archive contains a link/device member '{member.name}'"}
                    if member.name.startswith("/") or ".." in member.name.split("/"):
                        return {"ok": False, "output": f"Rejected: unsafe path '{member.name}'"}
                    if nm.endswith((".py", ".sh", ".bash", ".zsh", ".service", ".plist")):
                        return {"ok": False, "output": f"Rejected: executable/code member '{member.name}' — use signed releases for code"}
                    if any(d in nm for d in _DENY_SUBSTR):
                        return {"ok": False, "output": f"Rejected: code-execution/permission member '{member.name}'"}
                    if member.isdir():
                        continue
                    if nm in _ALLOWED_EXACT or any(nm.startswith(p) for p in _ALLOWED_PREFIXES):
                        continue
                    return {"ok": False, "output": f"Rejected: member outside the restore allowlist '{member.name}'"}
        except Exception as e:
            return {"ok": False, "output": f"Invalid archive: {e}"}

        # Extract using restore.sh (preferred) or raw tar
        restore_script = kovo_dir() / "scripts" / "restore.sh"
        if restore_script.exists():
            result = subprocess.run(
                ["bash", str(restore_script), tmp_path],
                capture_output=True, text=True, timeout=300,
            )
        else:
            result = subprocess.run(
                ["tar", "xzf", tmp_path, "-C", str(kovo_dir()), "--overwrite"],
                capture_output=True, text=True, timeout=60,
            )

        # Read manifest if available
        manifest = None
        try:
            import tarfile as _tf
            with _tf.open(tmp_path, "r:gz") as tar:
                for name in ("./manifest.json", "manifest.json"):
                    try:
                        mf = tar.extractfile(name)
                        if mf:
                            manifest = json.loads(mf.read().decode())
                            break
                    except Exception:
                        continue
        except Exception:
            pass

        # SECURITY (C7/H2): do NOT auto-restart from attacker-supplied input.
        # A manual restart is required so planted files cannot be activated
        # automatically by an upload.
        return {
            "ok": result.returncode == 0,
            "output": result.stdout.strip()[-2000:] if result.stdout else "",
            "manifest": manifest,
            "restart_required": True,
            "note": "Restore staged. Review changes, then restart the service manually.",
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "output": "Restore timed out (5min)."}
    except Exception as e:
        return {"ok": False, "output": f"Restore error: {e}"}
    finally:
        if tmp_path:
            import os
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


# ── Security Tools Install ─────────────────────────────────────────

_INSTALL_LOG = kovo_dir() / "logs" / "security-install.log"
_INSTALL_LOCK = kovo_dir() / "logs" / ".security-install-running"


@router.get("/security/tools-status")
async def security_tools_status():
    """Check which security tools are installed."""
    import shutil
    installing = _INSTALL_LOCK.exists()
    log_content = ""
    if _INSTALL_LOG.exists():
        try:
            log_content = _INSTALL_LOG.read_text(encoding="utf-8", errors="ignore")[-2000:]
        except Exception:
            pass
    return {
        "clamav": bool(shutil.which("clamscan")),
        "chkrootkit": bool(shutil.which("chkrootkit")),
        "rkhunter": bool(shutil.which("rkhunter")),
        "installing": installing,
        "log": log_content if installing else "",
    }


@router.post("/security/install-tools")
async def security_install_tools():
    """Install ClamAV, chkrootkit, and rkhunter in the background."""
    import asyncio

    if _INSTALL_LOCK.exists():
        return {"ok": False, "error": "Installation already in progress"}

    async def _install():
        _INSTALL_LOCK.touch()
        _INSTALL_LOG.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Install each tool separately so one failure doesn't block others
            tools = [
                ("chkrootkit", ["sudo", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", "-qq", "--no-install-recommends", "chkrootkit"]),
                ("rkhunter", ["sudo", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", "-qq", "--no-install-recommends", "rkhunter"]),
                ("clamav", ["sudo", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", "-qq", "--no-install-recommends", "clamav"]),
            ]
            with open(_INSTALL_LOG, "w") as lf:
                for name, cmd in tools:
                    lf.write(f"Installing {name}...\n")
                    lf.flush()
                    try:
                        env = dict(__import__("os").environ, DEBIAN_FRONTEND="noninteractive")
                        result = subprocess.run(
                            cmd, capture_output=True, text=True, timeout=300, env=env,
                        )
                        if result.returncode == 0:
                            lf.write(f"  ✓ {name} installed\n")
                        else:
                            lf.write(f"  ✗ {name} failed: {result.stderr[:200]}\n")
                    except subprocess.TimeoutExpired:
                        lf.write(f"  ✗ {name} timed out (5min)\n")
                    except Exception as e:
                        lf.write(f"  ✗ {name} error: {e}\n")
                    lf.flush()

                # Stop freshclam service if it auto-started
                subprocess.run(
                    ["sudo", "systemctl", "stop", "clamav-freshclam"],
                    capture_output=True, timeout=10,
                )
                subprocess.run(
                    ["sudo", "systemctl", "disable", "clamav-freshclam"],
                    capture_output=True, timeout=10,
                )

                # Update virus DB in background
                subprocess.Popen(
                    ["sudo", "freshclam", "--quiet"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                lf.write("\nDone. Virus definitions updating in background.\n")
        finally:
            _INSTALL_LOCK.unlink(missing_ok=True)

    asyncio.create_task(_install())
    return {"ok": True, "message": "Installation started in background"}


# ── Security Fix (direct commands) ────────────────────────────────────────────

class SecurityFixRequest(BaseModel):
    action: str  # SECURITY (H3): a fixed action key, NOT a free-form command


# SECURITY (H3): the old endpoint accepted a (prefix-allowlisted) free-form
# command, which permitted `grep <any-path>` (arbitrary file read incl. secrets)
# and `sudo apt-get install <pkg>` (root code execution). It is now a closed set
# of fixed argv templates with NO caller-supplied arguments and NO sudo.
_SECURITY_ACTIONS: dict[str, list[str]] = {
    "list_world_writable_tmp": ["find", "/tmp", "-maxdepth", "2", "-type", "f", "-perm", "-002"],
    "list_shm": ["find", "/dev/shm", "-maxdepth", "2", "-type", "f"],
    "clamav_version": ["clamscan", "--version"],
    "chkrootkit_present": ["which", "chkrootkit"],
    "rkhunter_present": ["which", "rkhunter"],
}


@router.post("/security/fix")
async def security_fix(payload: SecurityFixRequest):
    """Run a fixed, read-only security diagnostic. No free-form commands."""
    args = _SECURITY_ACTIONS.get(payload.action)
    if not args:
        return {
            "ok": False,
            "output": f"Unknown action. Allowed: {', '.join(sorted(_SECURITY_ACTIONS))}",
        }
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=30)
        output = (result.stdout.strip() + "\n" + result.stderr.strip()).strip()
        return {"ok": True, "action": payload.action, "output": output or "(no output)"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "output": "Command timed out (30s)"}
    except FileNotFoundError:
        return {"ok": False, "output": f"Tool not installed for action '{payload.action}'"}
    except Exception as e:
        return {"ok": False, "output": f"Error: {e}"}


# ── Updates ───────────────────────────────────────────────────────────────────

_UPDATE_SCRIPT = kovo_dir() / "scripts" / "update.sh"
_UPDATE_LOG = kovo_dir() / "logs" / "update.log"


@router.get("/update/check")
async def update_check():
    """Check for available KOVO updates."""
    if not _UPDATE_SCRIPT.exists():
        return {"error": "update.sh not found"}
    try:
        result = subprocess.run(
            ["bash", str(_UPDATE_SCRIPT), "--json"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0 and result.stdout.strip():
            return json.loads(result.stdout.strip())
        return {"update_available": False, "error": result.stderr.strip() or "Check failed"}
    except subprocess.TimeoutExpired:
        return {"update_available": False, "error": "Timed out reaching GitHub"}
    except json.JSONDecodeError:
        return {"update_available": False, "error": "Invalid response from update script"}
    except Exception as e:
        return {"update_available": False, "error": str(e)}


@router.post("/update/apply")
async def update_apply():
    """Apply a KOVO update. Runs in background — check /update/log for progress."""
    if not _UPDATE_SCRIPT.exists():
        return {"ok": False, "error": "update.sh not found"}
    try:
        # Run in background so the API can respond immediately
        subprocess.Popen(
            ["bash", str(_UPDATE_SCRIPT), "--apply"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"ok": True, "message": "Update started. The service will restart automatically."}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.get("/update/log")
async def update_log(lines: int = 50):
    """Get the update log."""
    if not _UPDATE_LOG.exists():
        return {"lines": []}
    try:
        all_lines = _UPDATE_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()
        return {"lines": all_lines[-lines:]}
    except Exception as e:
        return {"lines": [], "error": str(e)}
