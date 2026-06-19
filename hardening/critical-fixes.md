# KOVO Hardening — Critical Fixes

Branch: `hardening/security-pass` · Baseline: `f1e9f8e` · Hardening commit: `03bc90d`

All **11 Critical** findings from the audit are remediated. Each entry: finding → root cause → fix → files → verification.

> **The single biggest change:** the dashboard/control plane is no longer unauthenticated or network-exposed. A bearer token (`config/.dashboard_token` or `KOVO_DASHBOARD_TOKEN`) gates every `/api` + `/api/setup` route and the chat WebSocket, and the service binds `127.0.0.1` by default. That alone neutralises the network-reachability of C1, C5, C6, C7, C8, C9 (and H2–H6); the remaining critical fixes harden the agent itself.

---

## C1 — Unauthenticated control plane bound to 0.0.0.0
- **Root cause:** FastAPI mounted ~60 routes with no auth; `settings.yaml.template`, `systemd/kovo.service`, and the launchd plist hardcoded `0.0.0.0`.
- **Fix:** New `src/gateway/auth.py` (`require_auth` dependency, constant-time `token_matches`). `main.py` mounts `setup_router` and `dashboard_api_router` with `dependencies=[Depends(require_auth)]`, adds a restrictive CORS policy (loopback origins), and calls `ensure_token()` at startup. Default bind changed to `127.0.0.1` in `config/settings.yaml.template`, `systemd/kovo.service`, and the bootstrap-generated systemd unit + launchd plist. systemd unit gains `NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome=read-only`, `PrivateTmp`.
- **Files:** `src/gateway/auth.py` (new), `src/gateway/main.py`, `config/settings.yaml.template`, `systemd/kovo.service`, `bootstrap.sh`.
- **Verify:** `test_hardening_api.py::test_routes_require_auth` (8 routes → 401), `::test_valid_token_passes_auth`.

## C2 — Unauthenticated RCE via `/api/ws/chat` WebSocket
- **Root cause:** `@router.websocket("/ws/chat")` accepted any connection and piped input to `agent.handle(user_id=0)` — the privileged agent.
- **Fix:** The handler now verifies a `?token=` query param via `token_matches` and closes with code 1008 before `accept()` if invalid. `require_auth` is WS-aware (uses `HTTPConnection`, lets WS through to the in-handler check, since browsers can't set an `Authorization` header on a WS handshake).
- **Files:** `src/dashboard/api.py`, `src/gateway/auth.py`.
- **Verify:** `test_hardening_api.py::test_ws_chat_rejects_without_token`, `::test_ws_chat_accepts_with_token`.

## C3 — Unauthenticated arbitrary write to agent/skill files (traversal + injection)
- **Root cause:** `POST /agents` and `POST /skills` used the caller-supplied `name` directly as a directory component (path traversal), and authored `SOUL.md`/`SKILL.md`/`tools.yaml` that become agent instructions.
- **Fix:** New `src/utils/names.py::sanitize_name` (1–64 chars `[a-z0-9_-]`, rejects separators/traversal/dotfiles). Called in `SubAgentRunner.create`, `SkillCreator.create`, and `SkillCreator.delete`. API handlers return `422` on `ValueError`. (Write of instruction files is now also behind auth (C1) and the agent is denied editing its own config (C11).)
- **Files:** `src/utils/names.py` (new), `src/agents/sub_agent.py`, `src/skills/creator.py`, `src/dashboard/api.py`.
- **Verify:** `test_hardening_unit.py::TestNameSanitization` (valid + 10 traversal/invalid cases).

## C4 — Passwordless root (`NOPASSWD: ALL`)
- **Root cause:** `bootstrap.sh` wrote `$USER ALL=(ALL) NOPASSWD: ALL` to `/etc/sudoers.d/kovo`.
- **Fix:** Replaced with a least-privilege sudoers file scoped to exactly `systemctl restart kovo` and `freshclam --quiet`, validated with `visudo -cf` before install.
- **Files:** `bootstrap.sh`.
- **Verify:** Manual (install-time) — see `testing/security-test-plan.md`. The dangerous grant string no longer exists in the repo (`grep -n 'NOPASSWD: ALL' bootstrap.sh` → none).

## C5 — Unauthenticated plaintext secret disclosure (`/api/env/reveal`)
- **Root cause:** Endpoint returned the cleartext value of any `.env` key, unauthenticated.
- **Fix:** Endpoint **removed**. Secrets are write-only via the dashboard; `GET /env` returns masked values only. Operators read `config/.env` on the host.
- **Files:** `src/dashboard/api.py`.
- **Verify:** `test_hardening_api.py::test_env_reveal_removed` (404).

## C6 — Unauthenticated self-update RCE (`/api/update/apply`)
- **Root cause:** Unauth `POST` ran `git merge origin/main` then `pip`/`npm` with lifecycle scripts.
- **Fix:** Endpoint now behind auth (C1). `scripts/update.sh` installs with `pip install --ignore-scripts` and `npm install --ignore-scripts` so dependency-change build hooks cannot execute.
- **Files:** `scripts/update.sh`, `src/gateway/main.py` (router auth).
- **Verify:** `test_hardening_api.py::test_routes_require_auth` (`/api/update/apply` → 401). Roadmap item: add signed-tag verification (see `security-roadmap.md`).

## C7 — Unauthenticated backup-restore RCE (crontab/pip from archive)
- **Root cause:** `POST /api/backup/restore` accepted an uploaded tarball; `restore.sh` ran `crontab` and `pip install` from it; weak member validation; auto-restart activated planted files.
- **Fix:** (1) `api.py` validates every tar member against a strict allowlist (`workspace/`, `data/media/...`, `manifest.json`, `data/kovo.db`), rejects symlinks/hardlinks/devices, `.py`/`.sh`/`.service`/`.plist`, and anything containing `crontab`/`pip_delta`/`settings.local.json`; **no auto-restart** (returns `restart_required`). (2) `restore.sh` no longer restores crontab, and only restores pip with `KOVO_RESTORE_ALLOW_PIP=1` + `--ignore-scripts`.
- **Files:** `src/dashboard/api.py`, `scripts/restore.sh`.
- **Verify:** Manual integration case SEC-08 in `testing/security-test-plan.md` (malicious tarball rejected); behind auth via C1.

## C8 — Unauthenticated admin API on 0.0.0.0 with NOPASSWD root
- **Root cause:** Composite of C1 + C4.
- **Fix:** Resolved by C1 (auth + loopback) and C4 (scoped sudoers). systemd sandboxing added.
- **Files:** `src/gateway/main.py`, `bootstrap.sh`, `systemd/kovo.service`.
- **Verify:** Covered by C1/C4 tests.

## C9 — Unauthenticated secret-bearing backups + env-reveal + setup-save
- **Root cause:** `/api/backup/download`, `/api/env/reveal`, `/api/setup/save` reachable with no auth; backups carry `.env` + the pyrogram `.session`.
- **Fix:** All now behind auth (C1); `/env/reveal` removed (C5). `/setup/save` requires the token; ownership changes additionally gated (H4).
- **Files:** `src/gateway/main.py`, `src/gateway/setup.py`, `src/dashboard/api.py`.
- **Verify:** `test_hardening_api.py::test_setup_save_requires_auth`, `::test_routes_require_auth`.

## C10 — Indirect prompt injection into the privileged Bash prompt
- **Root cause:** Fetched web/link/quote/doc/voice content was concatenated verbatim into the agent prompt with no trust boundary.
- **Fix:** New `src/utils/untrusted.py` — `fence(label, content)` wraps external content in hard-to-forge `⟦UNTRUSTED-EXTERNAL-CONTENT⟧` delimiters (and neutralises break-out attempts), plus a standing `SYSTEM_RULE` injected into **every** system prompt (`kovo.build_system_prompt`). `bot.py` fences auto-search results and link content. Combined with the tightened allowlist + deny rules (C11), injected commands are not executable.
- **Files:** `src/utils/untrusted.py` (new), `src/agents/kovo.py`, `src/telegram/bot.py`.
- **Verify:** `test_hardening_unit.py::TestUntrustedFence`; manual case SEC-09.

## C11 — `acceptEdits` self-modifying agent / no confinement
- **Root cause:** `claude -p --permission-mode acceptEdits` with no `cwd`/`--add-dir`, an `Edit(*)` grant, and the ability to edit its own allowlist + read `.env`.
- **Fix:** (1) Bootstrap-generated `.claude/settings.local.json` now ships a `permissions.deny` block for `Read(.env|*.session|settings.local.json|google creds|.dashboard_token)` and `Edit(config/**|.claude/**)`, plus dangerous Bash bins — **deny overrides allow** in Claude Code. (2) `Edit(*)` narrowed to `Edit($KOVO_DIR/workspace/**)`. (3) `call_claude` runs the subprocess with `cwd=workspace_path()`. (4) `add_permission` refuses dangerous-binary grants (see H1/H10).
- **Files:** `bootstrap.sh`, `src/tools/claude_cli.py`.
- **Verify:** `test_hardening_unit.py::TestPermissionGrantGuard`; JSON allowlist validated (17 deny / 40 allow, 0 dangerous entries). Manual case SEC-10 (agent cannot read `.env`).

---

### Critical findings status: 11 / 11 remediated ✅
Automated coverage: `tests/test_hardening_unit.py` + `tests/test_hardening_api.py` (77 tests, all passing). Items requiring host/integration validation (C4 sudoers, C7 restore, C10 injection, C11 deny rules) are enumerated as numbered manual cases in `testing/security-test-plan.md`.
