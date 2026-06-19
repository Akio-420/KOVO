# KOVO Security Hardening — Progress

**Branch:** `hardening/security-pass` · **Baseline:** `f1e9f8e` · **Hardening commit:** `03bc90d`
**Status:** Critical 11/11 ✅ · High 11/11 ✅ · Mediums (priority) addressed ✅ · Tests 77/77 passing ✅
**Last updated:** end of hardening pass.

## Summary
Every Critical and High finding from the audit is remediated with code, verified (automated + enumerated manual cases), and documented. The control plane is now authenticated and loopback-bound; the agent is confined (deny rules, scoped allowlist, no NOPASSWD, no self-grant of dangerous binaries); untrusted external content is fenced; supply-chain/restore/update paths no longer execute attacker code.

## Critical (11/11)
| ID | Title | Status | Key files | Test |
|----|-------|--------|-----------|------|
| C1 | Unauth control plane on 0.0.0.0 | ✅ | auth.py, main.py, settings tmpl, systemd | api: routes_require_auth |
| C2 | Unauth WS → agent RCE | ✅ | api.py, auth.py | api: ws_rejects/accepts |
| C3 | Unauth write to agent/skill files | ✅ | names.py, sub_agent.py, creator.py | unit: NameSanitization |
| C4 | NOPASSWD: ALL root | ✅ | bootstrap.sh | manual SEC-(install) |
| C5 | `/env/reveal` secret disclosure | ✅ | api.py | api: env_reveal_removed |
| C6 | Unauth self-update RCE | ✅ | update.sh, main.py | api: routes_require_auth |
| C7 | Unauth restore RCE (crontab/pip) | ✅ | api.py, restore.sh | manual SEC-08 |
| C8 | Unauth admin API + NOPASSWD | ✅ | main.py, bootstrap.sh, systemd | C1/C4 tests |
| C9 | Unauth secret backups/setup | ✅ | main.py, setup.py, api.py | api: setup_requires_auth |
| C10 | Indirect prompt injection | ✅ | untrusted.py, kovo.py, bot.py | unit: UntrustedFence |
| C11 | acceptEdits self-modification | ✅ | bootstrap.sh, claude_cli.py | unit: PermissionGrantGuard |

## High (11/11)
| ID | Title | Status | Key files | Test |
|----|-------|--------|-----------|------|
| H1/H10 | Self-growing wildcard allowlist | ✅ | claude_cli.py | unit: PermissionGrantGuard |
| H2 | Unauth restore overwrite + restart | ✅ | api.py, restore.sh | manual SEC-08 |
| H3 | `/security/fix` file read + sudo | ✅ | api.py | api: security_fix_rejects_free_form |
| H4 | Config/owner takeover | ✅ | api.py | api: env_update_owner_requires_confirm |
| H5 | Service-control DoS | ✅ | main.py | api: routes_require_auth |
| H6 | Webhook spoofing | ✅ | auth.py, routes.py, main.py | unit: webhook_secret_matches |
| H7 | No subprocess confinement | ✅ | claude_cli.py, bootstrap.sh | manual SEC-10 |
| H8 | Unauth sudo + perms + 644 | ✅ | bootstrap.sh, api.py | C1/C4/H3 tests |
| H9 | Memory poisoning | ✅ | auto_extract.py | unit: PinnedFactGuard |
| H11 | SSRF | ✅ | net_guard.py, link_reader.py | unit: SSRFGuard |

## Medium / quality (addressed)
M2 memory traversal ✅ · M6 tag suppression ✅ · M7 NL→SQL guard ✅ · SQLite lock ✅ · Opus routing + timeout ✅ · ClawHub disabled ✅ · caller.call bug ✅ · Google scopes → read-only ✅. Remaining (M3/M4/M5 deeper work) tracked in `hardening/security-roadmap.md`.

## Validation
- `python -m compileall src` → OK; `bash -n scripts/*.sh` → OK; `settings.yaml.template` valid YAML; generated `.claude/settings.local.json` validated (17 deny / 40 allow, 0 dangerous entries).
- `.venv-test/bin/python -m pytest tests/test_hardening_unit.py tests/test_hardening_api.py` → **77 passed**.
- One real bug caught + fixed during testing: router-level `require_auth` would have rejected all WebSocket connections (browsers can't set the header) — fixed by making `require_auth` `HTTPConnection`-aware and verifying the WS token in-handler.

## New files
`src/gateway/auth.py`, `src/utils/untrusted.py`, `src/utils/net_guard.py`, `src/utils/names.py`, `tests/conftest.py`, `tests/test_hardening_unit.py`, `tests/test_hardening_api.py`, plus the `hardening/`, `progress/`, `testing/` doc trees.

## Not yet done (must do before production, see roadmap)
Frontend token-entry UX; signed-tag updates + hash-pinned deps; encrypted secrets/backups; rate-limiting on destructive endpoints; remove dead `shell.py`; isolate the pyrogram userbot.
