# KOVO — Testing Readiness

**Question this answers:** is the hardened build safe to take on a *controlled* real-world test drive?
**Answer:** ✅ **Yes — on a sandbox/loopback host**, with the go/no-go checklist below satisfied. Not yet for an internet-exposed or multi-user deployment (see "Blocked for production").

## Readiness gates
| Gate | Status | Evidence |
|------|--------|----------|
| All Critical findings fixed | ✅ | `hardening/critical-fixes.md` (11/11) |
| All High findings fixed | ✅ | `hardening/high-fixes.md` (11/11) |
| Automated regression suite green | ✅ | 77/77 (`tests/test_hardening_*.py`) |
| Source compiles | ✅ | `compileall src` OK |
| Scripts parse | ✅ | `bash -n scripts/*.sh` OK (bootstrap targets Linux bash≥4) |
| Control plane authenticated | ✅ | bearer token on all `/api` + WS + setup |
| Loopback bind by default | ✅ | settings tmpl + systemd + launchd = 127.0.0.1 |
| No NOPASSWD: ALL | ✅ | scoped sudoers only |
| Agent cannot read secrets / self-escalate | ✅ | deny rules + grant deny-list + cwd confinement |

## Pre-test-drive checklist (run on the sandbox host)
1. **Install** in an isolated VM/container with no public ingress; confirm the service is listening on `127.0.0.1:8080` only (`ss -ltnp | grep 8080`).
2. **Get the token:** `cat $KOVO_DIR/config/.dashboard_token` (or set `KOVO_DASHBOARD_TOKEN`).
3. **Run the automated suite** (in the test venv): `.venv-test/bin/python -m pytest tests/test_hardening_unit.py tests/test_hardening_api.py -v` → expect 77 passed.
4. **Run the manual security cases** SEC-01…SEC-14 in `testing/security-test-plan.md` (unauth 401s, WS gating, webhook 403, malicious-tarball restore rejected, injection fenced, SSRF refused, `/approve sudo` refused, agent `.env` read denied, traversal name 422).
5. **Smoke the happy path** (negative control): with the token, dashboard loads, a benign chat message gets a response, a reminder fires, a benign URL is summarized — i.e., hardening didn't break core flows.
6. **Confirm `.env`/`.session`/`settings.local.json` are `chmod 600`** and owned by the service user.

## Blocked for production (do before any exposed/multi-user deploy)
- Frontend token-entry UX (backend auth is ready; SPA must send the token).
- Signed-tag updates + hash-pinned dependencies.
- Encrypted secrets + signed/encrypted backups.
- Rate-limiting + explicit confirmation on `/service/restart`, `/update/apply`, `/backup/restore`.
- Isolate the pyrogram userbot (or disable voice calls).

## How to run / where things are
- Working copy: `~/Desktop/kovo-hardening` (branch `hardening/security-pass`).
- Code changes: commit `03bc90d`. Patches: `hardening/patches/`.
- Docs: `hardening/` (fix logs + roadmap), `progress/` (this + security-progress), `testing/` (3 test plans).
- Rollback: `git checkout main` (baseline `f1e9f8e`) — the hardening pass is isolated on its own branch.
