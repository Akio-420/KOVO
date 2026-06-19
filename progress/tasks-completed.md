# KOVO — Tasks Completed

Branch: `hardening/security-pass` · Baseline: `f1e9f8e`
Commits: `03bc90d` (Critical/High fixes) · `de63dee` (docs) · `8710a78` (dev proxy auth) · `be0e307` (in-SPA auth) · `2616bdb` (M5 doc fence)

## Repair & hardening (done)
- [x] **Authentication** — bearer-token auth on all `/api` + `/api/setup` routes and the chat WebSocket (`src/gateway/auth.py`); Telegram webhook secret-token verification.
- [x] **Network bind** — default `127.0.0.1` in `config/settings.yaml.template`, `systemd/kovo.service`, bootstrap launchd/systemd; systemd sandboxing.
- [x] **Privilege** — removed `NOPASSWD: ALL`; scoped sudoers to `systemctl restart kovo` + `freshclam`.
- [x] **Secret disclosure** — removed `POST /api/env/reveal`; `/memory/{filename}` traversal guard.
- [x] **Agent confinement** — minimal Claude allowlist + `permissions.deny` (secrets, dangerous bins); `add_permission` refuses dangerous binaries; subprocess `cwd` confined.
- [x] **Prompt-injection boundary** — `src/utils/untrusted.py` fence + standing system rule; web/link + **uploaded documents (M5)** fenced; side-effect tags suppressed on untrusted turns.
- [x] **SSRF guard** — `src/utils/net_guard.py`; applied to `link_reader`.
- [x] **Input validation** — `src/utils/names.py` (agent/skill name traversal); NL→SQL single-SELECT guard; env-key allowlist + ownership-change confirm; `/security/fix` fixed-action enum.
- [x] **Supply chain** — `update.sh` `--ignore-scripts`; restore member allowlist, no crontab/pip from archives, no auto-restart.
- [x] **Memory safety** — pinned-fact whitelist + instruction-marker rejection (`auto_extract`).
- [x] **Reliability** — `threading.RLock` around the shared SQLite connection; fixed `caller.call`→`call_user` reminder bug; disabled ClawHub (dead + supply-chain).
- [x] **Performance** — tightened Opus-escalation keywords; `claude_cli` default timeout 600→180s.
- [x] **Frontend auth (production)** — `src/dashboard/frontend/src/lib/auth.js` (global `/api` fetch interceptor + WS token + 401 handling), `AuthGate.jsx` (probe-based login gate), wired in `main.jsx`/`Chat.jsx`. Closes the frontend-token-UX gap.
- [x] **Google scopes** — narrowed to read-only in the settings template.

## Validation (done)
- [x] `compileall src` → OK (61 modules import, **0 hard failures**).
- [x] `bash -n` on `bootstrap.sh`/`update.sh`/`restore.sh` (bootstrap targets Linux bash≥4; macOS bash-3.2 parse limitation is pre-existing and documented).
- [x] Generated `.claude/settings.local.json` validated (17 deny / 40 allow, 0 dangerous entries).
- [x] **Unit/integration tests: 108 passed** (`tests/test_hardening_unit.py` + `tests/test_hardening_api.py` = 77; `tests/test_critical.py` = 31).
- [x] **Frontend production build** clean (1523 modules, 45 KB Tailwind CSS, 357 KB JS).
- [x] Live dashboard verified end-to-end via DOM inspection: styled layout (sidebar `flex`), live data (CPU/RAM/Disk), auth gate behaves (pass-through in dev, prompts in prod).

## Dev environment (set up)
- [x] Gateway venv (`.venv-test`) with import-time deps (fastapi, uvicorn, python-telegram-bot, pyyaml, python-dotenv, pydantic, python-multipart, psutil, apscheduler) — gateway runs in dashboard-only mode.
- [x] Dev `config/settings.yaml` (checkout paths) + dashboard token at `config/.dashboard_token`.
- [x] Both dev servers running: gateway `127.0.0.1:8080`, dashboard `127.0.0.1:3001/dashboard/`.

## Documentation (done)
- [x] `hardening/{critical-fixes,high-fixes,security-roadmap}.md`
- [x] `testing/{security,performance,reliability,end-to-end}-test-plan.md`
- [x] `progress/{security-progress,tasks-completed,issues-found,issues-fixed,remaining-work,testing-readiness}.md`
- [x] README Security Hardening section.
