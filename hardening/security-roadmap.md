# KOVO Security Roadmap

Branch: `hardening/security-pass`. Critical + High are **done** (`critical-fixes.md`, `high-fixes.md`). This roadmap tracks the Medium findings addressed in this pass, plus the remaining hardening to do before/after the first real-world test drive.

## Medium findings — addressed in this pass
| ID | Finding | Status | Fix |
|----|---------|--------|-----|
| M1 | `shell.py` dead-code guardrail (false safety) | ✅ Mitigated | Real path hardened (deny rules + `add_permission` deny-list); dangerous-binary list now enforced at grant time. `shell.py` `allow_caution` default left; module remains unwired — flagged for removal in Phase 2. |
| M2 | `/api/memory/{filename}` missing traversal guard | ✅ Fixed | Added `..`/separator rejection + `resolve().relative_to(workspace)` containment, matching the sibling routes. |
| M6 | Output-tag side-effects fire with no confirmation | ✅ Mitigated | `MAKE_CALL`/`SET_REMINDER` tags suppressed on any turn that ingested untrusted content (`bot.py`). |
| M7 | Weak NL→SQL guard | ✅ Fixed | `_is_safe_select` enforces a single read-only SELECT/CTE (no stacked statements, comments, or mutating keywords). |
| M-perf | Over-broad Opus routing | ✅ Improved | Tightened `_COMPLEX_KEYWORDS`; default `claude_cli` timeout 600→180s. |
| M-rel | Shared SQLite connection, no lock | ✅ Fixed | `threading.RLock` around `execute`/`insert`. |
| M-maint | ClawHub marketplace (dead + supply-chain) | ✅ Disabled | Endpoints stubbed (410); no shell-out to an unshipped binary. |
| M-bug | `caller.call` vs `call_user` (reminders) | ✅ Fixed | Scheduler now calls `call_user(...)` with the correct signature. |

## Medium findings — remaining / accepted-for-now
| ID | Finding | Plan |
|----|---------|------|
| M3 | `curl|bash` install auto-accepts privilege steps | Phase 2: ship a non-piped installer (download → review → run); the privilege-granting defaults are already removed (no NOPASSWD: ALL, loopback bind). |
| M4 | System-prompt tag syntax exposure aids forgery | Phase 2: move side-effect dispatch to a structured channel the model can't forge from text; currently mitigated by M6 (suppression on untrusted turns). |
| M5 | Voice/photo/document treated as trusted | Phase 2: fence transcription/OCR/document bodies like web content (the fence helper + suppression already exist; extend the call sites in `_handle_voice`/`_handle_photo`/document handlers). |

## Phase 2 — deeper hardening (post-first-test-drive)
1. **Signed updates.** Replace `git merge origin/main` in `update.sh` with verification of a signed, pinned release tag; keep `--ignore-scripts`. Hash-pin Python deps (`pip-tools`/`uv` → `requirements.lock`).
2. **Frontend auth UX.** Add a token-entry screen in the React SPA; `useApi.js` sends `Authorization: Bearer` and the WS uses `?token=`. (Backend is ready; frontend wiring is the remaining piece.)
3. **Secret vaulting + encrypted backups.** Encrypt `config/.env`, the pyrogram `.session`, and backup archives at rest; sign backups so restore can verify provenance.
4. **Least-privilege Google.** Scopes already narrowed to read-only; complete per-feature scoping and encrypted token storage.
5. **Per-action rate-limiting + confirmation** on `/service/restart`, `/update/apply`, `/backup/restore`.
6. **Remove `shell.py`** (dead code) or wire its classifier into a Claude Code `PreToolUse` hook.
7. **Pyrogram userbot** — isolate in a separate least-privilege process with an encrypted session + remote kill-switch, or drop the voice-call feature.
8. **Observability** — structured audit log for every tool call + permission change; tracing across the agent loop.

## Phase 3 — if integrating into Hamdan HQ
Re-platform onto Postgres + RLS + IAM, run the Claude/Ollama brain in the egress-permitted worker tier behind a typed adapter, and define agent capability via MCP tool grants. See the integration report from the audit.

## Verification status
- Automated: **77** regression tests passing (`tests/test_hardening_unit.py`, `tests/test_hardening_api.py`).
- Manual/integration: enumerated in `testing/security-test-plan.md` (SEC-01…SEC-14), to run on a sandbox host before the test drive.
