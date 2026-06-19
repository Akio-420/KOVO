# KOVO — Issues Found

Source of truth: the security audit (11 Critical / 11 High / 8 Medium) + this stabilization cycle's runtime validation. Status of each is tracked in `issues-fixed.md` / `remaining-work.md`.

## From the audit (security)
**Critical (11):** C1 unauth control plane on 0.0.0.0 · C2 unauth `/ws/chat`→agent RCE · C3 unauth write to agent/skill files · C4 `NOPASSWD: ALL` root · C5 `/env/reveal` secret disclosure · C6 unauth self-update RCE · C7 unauth backup-restore RCE · C8 unauth admin API + NOPASSWD · C9 unauth secret backups/setup · C10 indirect prompt injection · C11 `acceptEdits` self-modification.

**High (11):** H1/H10 self-growing wildcard allowlist · H2 unauth restore overwrite+restart · H3 `/security/fix` file read + sudo · H4 config/owner takeover · H5 service-control DoS · H6 webhook spoofing · H7 no subprocess confinement · H8 unauth sudo+perms+644 · H9 memory poisoning · H11 SSRF.

**Medium (8):** M1 dead `shell.py` guardrail · M2 `/memory/{filename}` traversal · M3 `curl|bash` installer auto-accept · M4 tag-syntax exposure · M5 voice/photo/document treated as trusted · M6 output-tag side-effects fire unconfirmed · M7 weak NL→SQL guard · plus duplicate STT module / ClawHub dead code / `caller.call` bug.

## From this cycle's runtime validation (functional / operational)
| # | Issue | How found | Severity |
|---|-------|-----------|----------|
| R1 | **Dashboard unstyled** — Tailwind generated no layout utilities (everything stacked) | Live preview screenshot + compiled-CSS inspection | High (UX-blocking) |
| R2 | **Dashboard shows "Connecting…" / no data** — every `/api` call 401 because the SPA never sent the token | Gateway access logs (401 storm) + DOM | High (feature-blocking) |
| R3 | **`/api/ws/chat` 404** in the dev preview — WS not authenticated/upgraded | Gateway logs | Medium |
| R4 | **Production SPA has no token mechanism** — built dist served by the gateway would 401 on every call (dev proxy is dev-only) | Code review of `useApi.js` + auth design | High (prod-blocking) |
| R5 | **`apscheduler` / `psutil` absent** from the minimal gateway venv → scheduler import fails, metrics show "—" | Import sweep + metrics endpoint | Medium (operational) |
| R6 | **`bootstrap.sh` fails `bash -n` on macOS bash-3.2** | `bash -n` | Low (pre-existing; targets Linux bash≥4) |
| R7 | **Gateway needs `config/settings.yaml`** to start (only a template ships) | Startup trace | Low (bootstrap generates it; dev needs manual copy) |
| R8 | **Reminder voice calls never worked** — `caller.call(...)` vs defined `call_user(...)` | Audit + code | Medium (latent bug) |

## From the Phase 3 system review (post-hardening, 87 weaknesses)
| # | Issue | Severity | Status |
|---|-------|----------|--------|
| R9 | **Sub-agent creation crashes** — `_get_tz` NameError in `sub_agent._tz_today` | High | ✅ Fixed |
| R10 | Delegation resumes/corrupts the owner's main Claude session + drops the untrusted-content rule | High | ✅ Fixed |
| R11 | SQLite lock bypassed by `create_custom_table`/`increment_conversation_stats` (read-modify-write race) | High | ✅ Fixed |
| R12 | `WITH`/CTE queries returned the affected-count shape instead of rows | Medium | ✅ Fixed |
| R13 | 14 further high-severity items (markdown write race, `--file` containment, update lock/rollback, backup encryption, etc.) | High/Med | 📋 Dispositioned in `system-review.md` (by-design / mitigated / deferred) |

## Notes
- No hard import failures across 61 modules; no malware/backdoors (per audit).
- Heavy native deps (pyrogram/tgcalls/torch/playwright) are intentionally lazy — not required for dashboard-only mode; required only for the full agent (voice, browser, local STT).
