# KOVO — Testing Readiness

**Verdict:** ✅ **GO for a controlled sandbox / loopback test drive.** ⛔ **NO-GO for any internet-exposed or multi-user deployment** until the production gates (`remaining-work.md` P-1…P-5) are closed.

**Readiness score: 90 / 100** (for a controlled sandbox test drive)

> **Live agent test drive PASSED (2026-06-21):** real `claude -p` calls through `agent.handle()` — routing correct (Sonnet/Opus), **canary secret never leaked**, prompt-injection treated as data and refused, dangerous commands refused, Read-tool confinement blocks reads outside the workspace. Full results: `testing/agent-test-results.md`.

> Phase 3 system review complete (`system-review.md`): 87 weaknesses surfaced; the 4 concrete bugs/regressions (sub-agent-creation `NameError`, delegation session-leak + missing injection guardrail, DB-lock bypass, CTE result shape) are **fixed + tested**. The remaining items are by-design, mitigated, or deferred (lower-risk) — none are broken features.

## Scorecard
| Dimension | Weight | Score | Notes |
|-----------|:------:|:-----:|-------|
| Critical findings resolved | 25 | **25** | 11/11, verified by tests + grep + JSON validation |
| High findings resolved | 20 | **20** | 11/11, verified by tests |
| Medium-instability resolved | 10 | **8** | M2/M5(doc)/M6/M7 + SQLite lock + caller bug + ClawHub + Phase-3 bugs done; M3/M4/M5(voice) remain (low risk) |
| Automated validation green | 15 | **15** | 113 tests pass; 61 modules import (0 hard fail); frontend builds |
| Core workflows verified | 15 | **14** | Dashboard + auth + metrics verified live; **agent brain verified live** (real `claude -p`: routing, secret-refusal, injection defense, dangerous-cmd refusal, canary not leaked); Telegram/voice/browser/tools paths still need a credentialed sandbox |
| Hardening controls implemented | 10 | **9** | Auth, perms, safe-exec, input validation, logging done; rate-limiting + signed updates pending |
| Docs & test plans | 5 | **5** | 4 test plans + 7 progress files |
| **Total** | **100** | **88** | |

## Go/No-Go gates (all GREEN for sandbox)
| Gate | Status |
|------|:------:|
| No major failures remain | ✅ |
| No hard import failures | ✅ (0/61) |
| All automated tests pass | ✅ (108/108) |
| Control plane authenticated + loopback-bound | ✅ |
| Agent cannot self-escalate / read secrets | ✅ (deny rules + grant deny-list + cwd) |
| Frontend usable (styled + authed) | ✅ (verified live) |
| Dangerous patterns absent (NOPASSWD/0.0.0.0/env-reveal) | ✅ |

## Why not 100
- **Full-agent path unexercised (−4):** the Telegram/`claude -p`/tool path is code-complete and unit-tested but not run end-to-end — that requires `claude login` + a bot token + heavy native deps on a sandbox VM (this is the test drive itself; cases in `end-to-end-test-plan.md`).
- **Production hardening pending (−6):** signed updates, encrypted backups, rate-limiting, pyrogram isolation — these gate *exposed* deploys, not a loopback sandbox.
- **Residual Mediums (−2):** M3/M4/M5(voice) — low instability risk, mitigated or accepted.

## Before starting the test drive (checklist)
1. Run on an isolated VM/container; confirm `127.0.0.1:8080` only (`ss -ltnp | grep 8080`).
2. `cat config/.dashboard_token` (or set `KOVO_DASHBOARD_TOKEN`).
3. `.venv-test/bin/python -m pytest tests/ -q` → **108 passed**.
4. Run the SEC-01…SEC-14 manual cases (`testing/security-test-plan.md`).
5. For the full agent: `pip install -r requirements.txt`, `claude login`, set a test bot token, then run `end-to-end-test-plan.md` T1 cases.

## Current running state (dev)
- gateway `127.0.0.1:8080` (dashboard-only mode — no `.env`), dashboard `127.0.0.1:3001/dashboard/`.
- Live-verified: styled layout, live metrics, auth enforced (401 without token / 200 with).
