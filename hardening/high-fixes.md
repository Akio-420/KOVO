# KOVO Hardening — High Fixes

Branch: `hardening/security-pass` · Hardening commit: `03bc90d`

All **11 High** findings remediated. Many were "unauthenticated X" and are eliminated at the root by the new auth layer (C1); the entries below note the specific defense-in-depth added on top.

---

## H1 / H10 — Self-growing wildcard Bash allowlist (one-tap escalation)
- **Root cause:** `/approve` scraped a binary name from model output and persisted a permanent wildcard `Bash(<bin> *)`; an injected prompt could request `sudo`/`bash`/`curl`.
- **Fix:** `src/tools/claude_cli.py` adds `_FORBIDDEN_PERMISSION_BINARIES` (sudo, bash, sh, curl, wget, nc, python, pip, node, rm, dd, chmod, chown, mount, systemctl, docker, git, env, …). `is_permission_allowed_to_grant(pattern)` + `_binary_from_pattern()` reject any grant for those binaries; `add_permission` refuses and logs (`permission_log` action `refused`). A dangerous grant can no longer be added even by the owner via `/approve`.
- **Files:** `src/tools/claude_cli.py`.
- **Verify:** `test_hardening_unit.py::TestPermissionGrantGuard` (11 dangerous refused, 4 safe allowed, `add_permission` refuses `Bash(sudo *)` / accepts `Bash(ls *)`).

## H2 — Unauthenticated backup restore overwrites security files + auto-restart
- **Root cause:** Restore allowed overwriting `.claude/settings.local.json`, `scripts/*.sh`, etc., then auto-restarted.
- **Fix:** Strict member allowlist + symlink rejection + no auto-restart (see C7). Behind auth (C1).
- **Files:** `src/dashboard/api.py`, `scripts/restore.sh`.
- **Verify:** Manual case SEC-08; route auth test.

## H3 — Unauthenticated `/api/security/fix` arbitrary file read + sudo
- **Root cause:** Prefix-allowlisted free-form command permitted `grep <any-path>` (secret read) and `sudo apt-get install <pkg>` (root).
- **Fix:** Replaced the free-form `command` with a fixed `action` enum (`_SECURITY_ACTIONS`) of read-only argv templates with **no caller-supplied arguments and no sudo**. Behind auth.
- **Files:** `src/dashboard/api.py`.
- **Verify:** `test_hardening_api.py::test_security_fix_rejects_free_form` (unknown action → `ok:false`).

## H4 — Unauthenticated config/credential write & owner takeover
- **Root cause:** `/api/env/update` + `/api/setup/save` could flip `OWNER_TELEGRAM_ID`/`TELEGRAM_BOT_TOKEN`/`WEBHOOK_URL`.
- **Fix:** Behind auth (C1). `/api/env/update` additionally requires `confirm=true` for the ownership keys (`_OWNERSHIP_KEYS`) → `409` otherwise.
- **Files:** `src/dashboard/api.py`.
- **Verify:** `test_hardening_api.py::test_env_update_owner_requires_confirm` (409).

## H5 — Unauthenticated service-control / DoS surface
- **Root cause:** Unauth restart, root scans, registry mutation.
- **Fix:** All now behind auth (C1). (Rate-limiting + per-action confirmation are roadmap items.)
- **Files:** `src/gateway/main.py` (router auth).
- **Verify:** Route auth tests (`/api/service/restart` → 401).

## H6 — Telegram owner-ID allowlist is the only authn; `/webhook` unverified
- **Root cause:** `/webhook` accepted any JSON; a forged update spoofing the owner id passed `auth_middleware`.
- **Fix:** `set_webhook(secret_token=webhook_secret())` in `main.py`; `routes.py` verifies the `X-Telegram-Bot-Api-Secret-Token` header (constant-time) and returns `403` on mismatch. `webhook_secret()` derives from the dashboard token (or `KOVO_WEBHOOK_SECRET`).
- **Files:** `src/gateway/auth.py`, `src/gateway/routes.py`, `src/gateway/main.py`.
- **Verify:** `test_hardening_unit.py::TestAuthPrimitives::test_webhook_secret_matches`; manual case SEC-06 (bad secret → 403).

## H7 — No cwd/sandbox confinement on the Claude subprocess
- **Root cause:** Subprocess inherited the install root; could read `.env`, edit `settings.local.json`.
- **Fix:** `call_claude` sets `cwd=workspace_path()`; `permissions.deny` blocks reading secrets and editing `config/`/`.claude/` (see C11). Pre-approved `Bash(cat *)`/`Bash(env *)` can no longer reach denied paths.
- **Files:** `src/tools/claude_cli.py`, `bootstrap.sh`.
- **Verify:** Manual case SEC-10; deny-block present in generated settings (validated JSON).

## H8 — Unauth sudo runner + auto-approved perms + curl|bash + 644 secrets
- **Root cause:** Composite of unauth API + sudo allowlist + NOPASSWD + pre-approved perms.
- **Fix:** Auth (C1), scoped sudoers (C4), minimal allowlist + deny (C2/C11), `/security/fix` enum (H3). `.env` perms remain `chmod 600` (bootstrap + restore.sh).
- **Files:** `bootstrap.sh`, `src/dashboard/api.py`.
- **Verify:** Covered by C1/C4/H3 tests.

## H9 — Memory poisoning (model-extracted text re-injected)
- **Root cause:** The daily extractor persisted arbitrary PINNED "facts" (including behavioural/permission directives) that load into every future system prompt and are never evicted.
- **Fix:** `src/memory/auto_extract.py` — `_is_safe_pinned(key, value)` restricts PINNED to a whitelist of benign profile keys (`_ALLOWED_PINNED_KEYS`) and rejects values containing instruction/secret/URL/command markers (`_INSTRUCTION_MARKERS`) or > 200 chars. Rejected facts are logged and dropped.
- **Files:** `src/memory/auto_extract.py`.
- **Verify:** `test_hardening_unit.py::TestPinnedFactGuard` (3 benign accepted, 5 malicious rejected).

## H11 — SSRF via link_reader / browser tools
- **Root cause:** Arbitrary URL fetched with no validation; redirects followed into internal/metadata addresses.
- **Fix:** New `src/utils/net_guard.py` — `is_safe_url` rejects non-http(s) schemes and any host resolving to private/loopback/link-local/reserved/multicast/metadata IPs; `safe_get` follows redirects manually and re-validates every hop. `link_reader.extract_sync` uses them and refuses unsafe URLs.
- **Files:** `src/utils/net_guard.py` (new), `src/tools/link_reader.py`.
- **Verify:** `test_hardening_unit.py::TestSSRFGuard` (8 internal/bad-scheme blocked, public IP allowed).

---

### High findings status: 11 / 11 remediated ✅
Automated coverage in `tests/test_hardening_unit.py` + `tests/test_hardening_api.py`. Host/integration items in `testing/security-test-plan.md` (SEC-06, SEC-08, SEC-10).
