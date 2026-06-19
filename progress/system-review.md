# KOVO — Phase 3 System Review (post-hardening)

Parallel review of 10 subsystems (agent, memory, skills, dashboard, Claude, Ollama, tools, permissions, update, backup). **87 weaknesses (18 high / 41 medium / 28 low) + 70 improvements.** Raw data: `progress/_review_raw.json`.

This pass fixed the concrete bugs/regressions; the rest are dispositioned below (fixed / deferred-with-rationale / by-design). Tests: **113 passing**.

## High-severity findings — disposition (18)

| # | Subsystem | Finding | Disposition |
|---|-----------|---------|-------------|
| 1 | agent | `_get_tz` NameError → **sub-agent creation crashes** | ✅ **FIXED** — use `src.utils.tz.today` (`2616…`→`fix(phase3)`). Verified at runtime + test. |
| 2 | agent | Delegation **leaks/corrupts the main session** + missing untrusted rule | ✅ **FIXED** — sub-agents start a fresh session; `SYSTEM_RULE` prepended to sub-agent prompts. |
| 3 | memory | RLock **bypassed** by `create_custom_table` / `increment_conversation_stats` | ✅ **FIXED** — both wrapped in the shared lock; concurrency test added. |
| 4 | memory | `WITH`/CTE returns wrong shape | ✅ **FIXED** — `execute()` treats `WITH` as a read; test added. |
| 5 | memory | Markdown writes (`MEMORY.md`/daily logs) unprotected | ⏳ **DEFERRED (L)** — file-level lock; single-owner makes races rare; tracked in `remaining-work.md`. |
| 6 | skills | Skill body injected into prompt unfenced | 📋 **BY-DESIGN/DEFER** — skill bodies are owner-authored (authed API / owner Telegram); single-owner trust. Fence if skills ever ingest external content. |
| 7 | dashboard | "No CSRF protection" | 📋 **LOW/MITIGATED** — auth is a **bearer token in a header**, not a cookie; browsers don't auto-attach it cross-site and a foreign page can't read localStorage → classic CSRF doesn't apply. Loopback bind further limits exposure. |
| 8 | claude | Permission-grant scraped from model **reply text** | 📋 **MITIGATED/DEFER** — the grant deny-list (H1) blocks dangerous binaries regardless; residual is owner social-engineering for a benign binary. Documented. |
| 9 | claude | `--file` paths not validated vs workspace | ⏳ **DEFERRED (M)** — files originate from internal vision/document handlers (downloaded to `data/`); add realpath containment. Tracked. |
| 10 | tools | `shell.py` bypassable over `shell=True` | 📋 **DEAD CODE** — `shell.py` is imported nowhere on the live path (the real path is the Claude allowlist). Kept only because `test_critical.py` covers it; flagged for removal (`remaining-work.md` L-4). |
| 11 | perms | Allowlist still grants `node`/venv-`python`/`sed`/`tar`/`cp` | 📋 **RESIDUAL/BY-DESIGN** — an agent that runs dev tasks needs interpreters; the deny-list blocks **granting** these via `/approve`, and secrets are deny-protected. Net capability is intended; documented as accepted. |
| 12 | update | Unescaped version strings in `--json` | ⏳ **DEFERRED (S)** — robustness; version comes from `KOVO_VERSION`; update is now auth-gated. |
| 13 | update | `--apply` no failure detection / rollback | ⏳ **DEFERRED (M)** — folded into P-1 (signed updates) rework. |
| 14 | update | No concurrency lock on `--apply` | ⏳ **DEFERRED (S)** — add a lockfile like the security-install path. Tracked. |
| 15 | backup | API restore validator **rejects real backups** (they contain `config/`) | 📋 **BY-DESIGN** — the API restore is intentionally **data-only** (post-C7). Full restore (config/secrets/sessions) is the **CLI host path** (`restore.sh`), where the owner already has shell access. Documented; not loosened (would reopen H2). |
| 16 | backup | `restore.sh` ignores the API allowlist | 📋 **BY-DESIGN** — `restore.sh` is the trusted host/CLI path; the allowlist guards the network/API path. Consistent with #15. |
| 17 | backup | Secret-bearing archive staged world-readable in `/tmp` | ⏳ **DEFERRED (M)** — covered by P-2 (encrypted backups); interim: stage under `0700`. Tracked. |
| 18 | backup | (same archive) unencrypted at rest | ⏳ **DEFERRED (M)** — P-2. |

**Net:** 4 fixed (the genuine broken-feature + safety-regression + concurrency/correctness bugs), 14 dispositioned (by-design, mitigated, or deferred to `remaining-work.md` with rationale). No remaining **broken feature** or **safety regression**.

## Per-subsystem state (post-fix)
- **Agent architecture** — sub-agent creation works again; delegation is session-isolated and carries the injection guardrail. Residuals: greedy keyword delegation, no session persistence (improvements, not breakage).
- **Memory** — SQLite writes now fully lock-serialized; CTE reads correct. Markdown concurrency is the remaining (low) gap.
- **Skills** — loader/registry/creator clean; name-sanitized; body trust is single-owner.
- **Dashboard** — authed (bearer), styled, live data; in-SPA auth + dev proxy. CSRF N/A for bearer auth.
- **Claude integration** — cwd-confined, deny-protected, timeout 180s; `--file` containment is a deferred hardening.
- **Ollama** — clean httpx client; lightly used (heartbeat); egress-aware placement for Hamdan.
- **Tools** — SSRF guard, fences, name sanitization in place; `shell.py` is dead code.
- **Permissions** — deny-list + grant deny-list + cwd; residual interpreter grants are intended capability.
- **Update** — auth-gated, `--ignore-scripts`; robustness (lock, rollback, signed tags) deferred to P-1.
- **Backup** — API data-only + CLI full restore model; encryption deferred to P-2.

## Top improvements carried to `remaining-work.md`
Prompt-caching (token/latency), session persistence, smarter sub-agent delegation (scoring + stopwords), update lockfile + rollback, encrypted/0700 backup staging, `--file` containment, Markdown write lock.
