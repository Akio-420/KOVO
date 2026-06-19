# KOVO — Issues Fixed

Every Critical + High from the audit, the priority Mediums, and all functional issues from this cycle. Each maps to a commit + verification.

## Security — Critical (11/11) ✅
| ID | Fix | Verified by |
|----|-----|-------------|
| C1 | Token auth on routers + 127.0.0.1 bind | `test_routes_require_auth` (401×8) |
| C2 | WS token check + WS-aware `require_auth` | `test_ws_chat_rejects/accepts` |
| C3 | `sanitize_name` on agent/skill create+delete | `TestNameSanitization` |
| C4 | Removed `NOPASSWD: ALL` → scoped sudoers | grep: assignment gone; visudo-validated |
| C5 | Removed `/env/reveal` | `test_env_reveal_removed` (404) |
| C6 | `/update/apply` behind auth + `--ignore-scripts` | route-auth test |
| C7 | Restore member allowlist + no crontab/pip + no auto-restart | code + `restore.sh` |
| C8 | Auth + scoped sudoers + systemd sandbox | C1/C4 tests |
| C9 | Auth on backup/env/setup | `test_setup_save_requires_auth` |
| C10 | Untrusted-content fence + system rule | `TestUntrustedFence` |
| C11 | `permissions.deny` + cwd confinement + grant deny-list | `TestPermissionGrantGuard`; JSON validated |

## Security — High (11/11) ✅
H1/H10 grant deny-list (`TestPermissionGrantGuard`) · H2 restore validation (raised to critical) · H3 `/security/fix` enum (`test_security_fix_rejects_free_form`) · H4 ownership-change confirm (`test_env_update_owner_requires_confirm`, 409) · H5 service-control behind auth · H6 webhook secret-token (`test_webhook_secret_matches`) · H7 subprocess `cwd` + deny rules · H8 scoped sudoers + minimal allowlist · H9 pinned-fact whitelist (`TestPinnedFactGuard`) · H11 SSRF guard (`TestSSRFGuard`).

## Security — Medium (priority) ✅
- M2 `/memory/{filename}` traversal guard — fixed.
- M5 uploaded-document body fenced — fixed (commit `2616bdb`). Voice left unfenced (owner command channel) — accepted, documented.
- M6 side-effect tags suppressed on untrusted turns — fixed.
- M7 NL→SQL single-SELECT guard — fixed (`TestSQLGuard`).
- M1 dead `shell.py` — grant deny-list wires the real path; module flagged for removal.

## Functional / operational (this cycle) ✅
| # | Fix | Commit | Verified |
|---|-----|--------|----------|
| R1 | Run Vite from the frontend cwd → Tailwind content scan works | launch.json | compiled CSS 58 KB; sidebar `display:flex` |
| R2 | Dev proxy injects `Authorization` on `/api` | `8710a78` | `/api/status` → 200 with data |
| R3 | Dev proxy injects token on WS handshake | `8710a78` | WS auth path covered |
| R4 | **In-SPA auth** — fetch interceptor + AuthGate + WS token | `be0e307` | build clean; dev pass-through verified, prod prompts |
| R5 | Added `apscheduler` + `psutil` to venv | env | scheduler imports; metrics return real CPU/RAM/Disk |
| R8 | `caller.call`→`call_user(...)` with correct signature | `03bc90d` | code; compiles |
| — | ClawHub disabled; Opus routing tightened; SQLite lock; timeout 180s | `03bc90d` | tests/compile |

## Phase 3 review fixes (commit `fix(phase3)`) ✅
| # | Fix | Verified |
|---|-----|----------|
| P3-1 | **Sub-agent creation broken** — `_get_tz` NameError → use `src.utils.tz.today` | runtime + `test_subagent_tz_today_no_nameerror` |
| P3-2 | Delegation **session leak** + missing untrusted rule → fresh session + `SYSTEM_RULE` in sub-agent prompt | `test_subagent_prompt_carries_untrusted_rule` |
| P3-3 | SQLite lock **bypassed** by `create_custom_table`/`increment_conversation_stats` → wrapped in lock | `test_increment_stats_is_atomic_under_concurrency` (200 writes, no lost updates) |
| P3-4 | `WITH`/CTE wrong result shape → `execute()` returns rows | `test_with_cte_returns_rows` |

## Reliability/perf improvements folded in
SQLite `RLock` (now covering all write paths); tightened Opus keywords; 180s interactive timeout; systemd sandboxing; read-only Google scopes.
