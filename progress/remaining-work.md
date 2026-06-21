# KOVO — Remaining Work

No **major failures** remain: all Critical + High fixed, 108 tests pass, dashboard works, frontend auth implemented. The items below are improvements / lower-risk hardening / environment-dependent validation — none block a **controlled sandbox** test drive, but several gate **production / exposed** deployment.

> Phase 3 system-review findings are appended to this file (see `progress/system-review.md`) once the review completes; high-severity items from it are promoted here.

## Gates production / exposed deploy (do before any non-loopback exposure)
| # | Item | Effort | Why |
|---|------|--------|-----|
| P-1 | **Signed-tag updates + hash-pinned deps** — replace `git merge origin/main` with a verified signed release tag; generate `requirements.lock` (pip-tools/uv) | M | Supply-chain integrity (audit dep finding #2) |
| P-2 | **Encrypted secrets + signed/encrypted backups** — encrypt `.env`, pyrogram `.session`, backup archives at rest | M | Blast-radius of disk/backup theft |
| P-3 | **Rate-limiting + explicit confirm** on `/service/restart`, `/update/apply`, `/backup/restore` | S | Abuse/DoS even when authed |
| P-4 | **Isolate the pyrogram userbot** (separate least-priv process + remote kill-switch) or drop voice calls | M | Personal-account `.session` is the crown-jewel secret |
| P-5 | **Least-privilege Google** — complete per-feature scoping + encrypted token vault (template already read-only) | S | Mailbox/Drive blast radius |

## Lower-risk hardening (instability/quality)
| # | Item | Effort |
|---|------|--------|
| L-1 | M3 — ship a non-piped installer (download → review → run); privilege defaults already removed | S |
| L-2 | M4 — move side-effect dispatch off forgeable text tags to a structured channel (currently mitigated by M6) | M |
| L-3 | M5 (voice/photo) — owner-confirmation before acting on transcribed/vision-derived content (document path already fenced) | M |
| L-4 | Remove dead `src/tools/shell.py` (or wire its blocklist into a Claude `PreToolUse` hook) | S |
| L-5 | Remove duplicate STT (`whisper.py` superseded by `transcribe.py`); consolidate 3 web-fetch paths | S |
| L-6 | `bootstrap.sh` macOS bash-3.2 parse limitation — add a `#!/usr/bin/env bash` ≥4 guard / note | S |

## Validation not yet exercised (needs a real environment)
| # | Item | Needs |
|---|------|-------|
| V-1 | **Full-agent path** (`claude -p`, telegram, pyrogram, playwright, whisper) end-to-end | `claude login` + Telegram bot token + full `pip install -r requirements.txt` on a sandbox VM |
| V-2 | Heavy native deps install (tgcrypto/ntgcalls/torch/playwright) | Linux sandbox (native builds; macOS may differ) |
| V-3 | Integration tests against a real install (backup/restore round-trip, update apply, reminder firing) | T1 sandbox per `end-to-end-test-plan.md` |
| V-4 | Production frontend auth flow (gateway-served `dist`, no proxy) | restart gateway with `dist` present, then run E2E-01 |

## Phase 3 review — deferred items (rationale in `system-review.md`)
| # | Item | Effort | Disposition |
|---|------|--------|-------------|
| F-1 | Markdown write lock (`MEMORY.md`/daily logs) | M | Deferred — single-owner makes races rare |
| F-2 | `--file` path containment vs workspace (`claude_cli`) | M | Deferred — files come from internal handlers |
| F-3 | `update.sh` lockfile + exit-code checks + JSON escaping | S/M | Deferred — folds into P-1 signed-update rework |
| F-4 | Backup staging `0700` + encryption | M | Deferred — covered by P-2 |
| F-5 | Smarter sub-agent delegation (scoring + stopword filtering) | M | Improvement — current greedy match degrades with many agents |
| F-6 | Persist `_sessions`/topic counters across restarts | S | Improvement |
| F-7 | **Bash file-read utils can escape the workspace** (`Bash(cat/grep/head *)` could read parent-dir secrets if the model attempted it) — enable Claude Code sandbox mode for Bash / `--add-dir` / drop broad read utils | M | Deferred — layer-1 (model refusal) + Read-tool cwd confinement hold; validated in `testing/agent-test-results.md` |
| Note | Allowlist interpreter grants (`node`/`python`/`sed`/`tar`) | — | Accepted residual — intended agent capability; deny-list blocks *granting* dangerous bins + secret reads |
| Note | API restore is **data-only**; full restore (config/secrets) is CLI `restore.sh` on the host | — | By-design (post-C7); do not loosen |

## Observability / monitoring (improvement)
- Structured audit log for every tool call + permission change (partially present: `permission_log`).
- Tracing across the agent loop; health/metrics already exposed via `/api/metrics`.

## Performance (improvement — beyond what's done)
- Prompt caching of the static system-prefix (or move the text hot path to the Messages API) — biggest token/latency lever; not yet implemented.
- Persist `_sessions` across restarts; unload idle Whisper; make `faster-whisper` the sole local STT.
