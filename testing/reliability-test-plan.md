# KOVO Reliability Test Plan

Branch under test: `hardening/security-pass`
Scope: validate that KOVO degrades gracefully, recovers from failures, and
preserves data integrity after the hardening pass. KOVO is a single-owner
always-on service: gateway (FastAPI/uvicorn) + Telegram bot + Claude Code CLI
brain + SQLite structured store + reminder scheduler + voice calls.

Reliability-relevant changes under test:
- Threading `RLock` around the shared SQLite connection
  (`src/memory/structured_store.py`).
- `claude_cli.call_claude` default timeout **180s** + SIGTERM(143)
  retry-once that is **skipped during shutdown** (`_shutting_down`).
- Reminder caller bug fixed: `caller.call` → `call_user`
  (`src/tools/telegram_call.py::call_user`).
- Backup restore no longer auto-restarts the service and refuses
  crontab/pip/`*.sh`/symlinks from the archive (`scripts/restore.sh`).
- systemd `Restart=always`, `RestartSec=5`, `TimeoutStopSec=30`, sandboxing.

---

## 1. Objectives

1. Confirm each failure mode produces a defined, safe behavior (degrade,
   retry, or fail closed) rather than a crash or hang.
2. Confirm the SQLite RLock eliminates concurrent-writer corruption/errors.
3. Confirm a hung `claude` call is bounded at ~180s and does not wedge the
   event loop / thread pool.
4. Confirm reminders fire and the call path uses the corrected `call_user`.
5. Confirm backup/restore round-trips data without executing archive code or
   auto-restarting.
6. Confirm the service recovers from crash/restart and continues to serve.
7. Confirm graceful degradation to dashboard-only mode when `.env` is
   unconfigured (no bot token).

---

## 2. Failure-mode test cases

Each case: precondition → steps → expected behavior.

### REL-01 — Claude CLI missing
- **Precondition:** `claude` binary not on `PATH` (rename / empty PATH).
- **Steps:** Send a message that routes to the agent.
- **Expected:** `call_claude` fails fast with a clear `ClaudeCLIError`
  (FileNotFound surfaced), the gateway stays up, the owner gets an error
  reply (not silence), and no traceback crashes the worker. Other endpoints
  (`/api/status`) keep responding.

### REL-02 — Claude CLI misauthenticated
- **Precondition:** `claude` present but not logged in (`claude login` not run).
- **Steps:** Send an agent-routed message.
- **Expected:** Non-zero exit → `ClaudeCLIError` with the CLI's stderr
  (truncated to 500 chars) surfaced to logs; owner is told the brain needs
  re-auth (`claude login`); service remains healthy. No secret is logged.

### REL-03 — SQLite concurrent writers under load (RLock)
- **Precondition:** Temp `KOVO_DIR`; structured store initialized.
- **Steps:** Spawn 8–16 threads each performing mixed reads/writes
  (log_permission, recent, NL→SELECT) for ~1k total ops (reuse the P9 harness
  from the performance plan).
- **Expected:** **Zero** `sqlite3.OperationalError: database is locked` and
  zero interleaving corruption — the `RLock` serializes access to the single
  shared connection; nested helper calls on the same thread do not deadlock
  (re-entrant lock). Row counts after the run equal the number of write ops.

### REL-04 — Long / hung Claude call vs 180s timeout
- **Precondition:** Stub `claude` on `PATH` that sleeps > 180s.
- **Steps:** Trigger an agent turn; concurrently send a second simple message.
- **Expected:** The hung call raises
  `ClaudeCLIError("claude -p timed out after 180s")` at ~180s (the subprocess
  is killed by `subprocess.run(timeout=...)`); the event loop / thread pool is
  not blocked for other traffic — the second message is still handled. The
  143-retry does **not** double the wait, and is skipped entirely if the host
  is shutting down (`_shutting_down`).

### REL-05 — Service restart / crash recovery
- **Precondition:** Service managed by systemd (`Restart=always`,
  `RestartSec=5`) or the launchd plist on macOS.
- **Steps:** `kill -9` the gateway PID; observe respawn. Then `systemctl
  restart kovo` for a clean restart.
- **Expected:** Process respawns within ~5s; on restart it rebinds 127.0.0.1,
  re-reads the dashboard token, and `GET /api/status` returns 200. In-flight
  reminders persisted in SQLite are not lost. Clean stop honors
  `TimeoutStopSec=30` and the SIGTERM handler (no 143-retry storm on shutdown).

### REL-06 — Webhook vs polling
- **Precondition:** Two configs: (a) webhook set via `set_webhook` with the
  secret; (b) long-polling fallback.
- **Steps:** For (a) deliver an update with the correct
  `X-Telegram-Bot-Api-Secret-Token`; then with a wrong/absent secret. For (b)
  unset the webhook and confirm polling picks up messages.
- **Expected:** (a) correct-secret updates processed, wrong/absent → 403 and
  ignored; (b) polling mode receives and processes messages with no webhook
  configured. Switching modes does not duplicate or drop the owner's messages.

### REL-07 — Reminder delivery (incl. fixed `call_user` path)
- **Precondition:** A due reminder of type `message` and one of type `call`.
- **Steps:** Create a reminder in the past (`get_due()` returns it); let the
  scheduler fire. For the call type, ensure the caller session is configured.
- **Expected:** Due reminders are delivered once; the **call** path invokes
  `telegram_call.call_user(...)` (the corrected method name — the old
  `caller.call` `AttributeError` no longer occurs), places the voice call, and
  the reminder is marked delivered so it does not re-fire. Future-dated
  reminders are not returned by `get_due()`.

### REL-08 — Backup / restore round-trip integrity
- **Precondition:** Populate workspace memory, `kovo.db`, skills, and config.
- **Steps:** `scripts/backup.sh` → fresh `KOVO_DIR` → `scripts/restore.sh
  <archive>`.
- **Expected:** Config (`.env` merged: backup fills blanks, current wins),
  workspace (skills + memory), and `kovo.db` are restored byte-faithfully;
  permissions re-secured (config 700, secrets/`*.session`/db 600). The service
  is **not** auto-restarted (restore prints the manual restart hint). pip and
  crontab from the archive are skipped (see REL-09). Counts (skills, memory
  files) reported match the source.

### REL-09 — Malicious / untrusted archive is inert (reliability angle)
- **Precondition:** Archive containing `packages/crontab.txt`,
  `packages/pip_delta.txt`, an `evil.sh`, and a symlinked `*.session`.
- **Steps:** Restore with default env (`KOVO_RESTORE_ALLOW_PIP` unset).
- **Expected:** No crontab installed, no pip run (unless explicitly opted in,
  then `--ignore-scripts`), no `*.sh` executed, no symlink escape; restore
  completes without side effects and without restarting the service. (Cross-ref
  SEC-08 in the security plan.)

### REL-10 — Memory budget archival
- **Precondition:** Memory file / structured store grown past the configured
  budget (`memory.auto_extract.budget_max_lines: 500`,
  `archive_after_days: 90`).
- **Steps:** Run the consolidation/archival path (scheduled `sunday_3am`,
  or invoke manually).
- **Expected:** Entries beyond the budget / older than the window are archived
  (not silently dropped); the active memory file stays under the line cap;
  pinned facts survive; archival is idempotent (re-running does not double-archive
  or lose data). DB stays under `max_db_size_mb: 100` or triggers purge.

### REL-11 — Graceful degradation to dashboard-only mode
- **Precondition:** `.env` missing `TELEGRAM_BOT_TOKEN` (fresh install, not yet
  onboarded).
- **Steps:** Start the service.
- **Expected:** The gateway starts and the **setup/dashboard** API is reachable
  (authenticated) so the owner can complete onboarding; the Telegram bot
  component degrades cleanly (logs "not configured", does not crash-loop the
  whole process). Once the token is saved via `/api/setup/save`, the bot path
  activates without a full reinstall.

---

## 3. Soak / concurrency test

- **Duration:** ≥ 4 hours continuous.
- **Load:** A driver sends a mixed stream — simple chat, agent turns, reminder
  creation, NL→SQL reads, and periodic transcription — at a modest single-owner
  rate (e.g. 1 msg / 10–30 s) with occasional bursts of 5–10 concurrent ops to
  exercise the SQLite RLock and the thread pool.
- **Inject:** mid-soak, one `kill -9` (REL-05) and one hung-claude window
  (REL-04) to confirm recovery under load.
- **Watch:** RSS trend (no unbounded growth → no leak), open file descriptors,
  SQLite errors (must stay zero), reminder accuracy, and that no turn hangs
  past ~180s.
- **Pass:** service alive at end, RSS flat (within noise), 0 DB errors, 0 lost
  reminders, all injected faults recovered automatically.

---

## 4. Data-integrity checks

1. **SQLite:** `PRAGMA integrity_check;` on `kovo.db` before and after the soak
   → `ok`. Compare row counts of reminders/permissions/memories vs the number
   of operations issued.
2. **Reminders:** every created reminder is either delivered exactly once or
   still pending; none delivered twice, none stuck due in the past after firing.
3. **Memory:** pinned facts intact after archival (REL-10); MEMORY budget file
   parses (no truncation mid-record).
4. **Backup fidelity:** `sha256` of restored `kovo.db` and memory files equals
   the source for the clean round-trip (REL-08), modulo the documented `.env`
   merge.
5. **No secret leakage on failure:** error paths (REL-01/02) never write
   `.env`, tokens, or `*.session` contents to logs.

---

## 5. Observability / logging checks

- Gateway logs go to `logs/gateway.log` (systemd `StandardOutput/Error append`).
- Each failure mode emits a **distinct, greppable** log line:
  - missing/misauth CLI → `ClaudeCLIError` with truncated stderr,
  - timeout → `timed out after 180s`,
  - 143 retry → `exited 143 (SIGTERM) — retrying once` (and absent on shutdown),
  - refused permission grant → `REFUSED dangerous permission grant`,
  - blocked URL (SSRF) → `blocked URL (...)`,
  - skipped restore steps → `Skipping pip restore` / `refusing to install
    scheduled commands`.
- Permission grants/denials are recorded in the structured store
  (`log_permission`) **and** appended to the daily memory log.
- Health: `GET /api/status` (authed) reflects component state; the heartbeat
  scheduler (if enabled) reports without throwing.
- Verify no log line contains a plaintext secret value.

---

## 6. Rollback procedure

The hardening landed on `hardening/security-pass`; `main` is the last
known-good pre-hardening (or prior-release) state.

1. **Identify scope:** confirm the regression is in the hardening pass
   (re-run `pytest tests/test_hardening_unit.py tests/test_hardening_api.py`;
   77 passing = code intact, issue is operational).
2. **Service-level quick rollback (config only):** if the problem is a binding
   / token / sandbox setting, revert the specific config
   (`config/settings.yaml`, `systemd/kovo.service`) and
   `sudo systemctl daemon-reload && sudo systemctl restart kovo` — no code
   rollback needed.
3. **Code rollback:**
   ```bash
   git fetch origin
   git checkout main                 # or the prior release tag
   sudo systemctl restart kovo       # macOS: reload the launchd plist
   ```
   Do **not** force-push or delete `hardening/security-pass`; keep it for
   re-fix.
4. **Data safety:** rolling back code does **not** roll back `kovo.db` /
   workspace. Take a fresh `scripts/backup.sh` archive **before** rollback so
   the current data plane is recoverable; restore with `scripts/restore.sh`
   only if the on-disk state was corrupted.
5. **Re-auth note:** after any restart, the dashboard token is re-read from
   `KOVO_DASHBOARD_TOKEN` / `config/.dashboard_token`, and `claude login` /
   Telegram caller session may need re-auth (restore.sh prints the checklist).
6. **Verify recovery:** `GET /api/status` → 200, send one test message, fire
   one test reminder, confirm logs are clean. Re-open the failing reliability
   case as a regression before re-attempting the hardening change.
