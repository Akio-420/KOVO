# KOVO Performance Test Plan

Branch under test: `hardening/security-pass`
Scope: validate the performance-relevant changes that landed alongside the
security pass, and establish a repeatable measurement harness for the
single-owner KOVO instance (FastAPI gateway + Telegram bot + Claude Code CLI
brain + faster-whisper transcription + React/Vite dashboard).

The performance changes under test:
- `claude_cli.call_claude` default timeout lowered **600s → 180s**.
- Opus-escalation keywords tightened in `src/router/classifier.py` (broad bare
  nouns removed) so everyday traffic stays on Sonnet.
- faster-whisper transcription with idle model unload.
- Persisted Claude sessions (`--resume <session_id>`) to avoid cold context.
- Prompt-caching opportunity on the large system prompt.
- A single shared SQLite connection guarded by an `RLock`
  (`src/memory/structured_store.py`) — correctness fix with a contention cost
  to measure.

---

## 1. Objectives

1. Quantify the latency and memory footprint of a single owner instance.
2. Confirm the routing change reduces the Opus (expensive) share of traffic
   without misrouting genuinely complex requests to Sonnet.
3. Confirm the 180s timeout bounds a hung `claude` spawn without truncating
   normal turns.
4. Measure SQLite contention introduced by the shared-connection lock under
   concurrent access.
5. Produce a baseline-vs-target scorecard and a per-turn cost estimate.

All numbers are for a single-owner host; absolute values depend on hardware,
so record the host spec (CPU, RAM, disk) alongside every run.

---

## 2. Metrics to measure

| # | Metric | Definition | Tool |
|---|--------|------------|------|
| P1 | Cold startup time | Process start → gateway answers `GET /api/status` (200) | `time`, curl poll |
| P2 | Idle RSS | Resident set after startup, no traffic, Whisper unloaded | `/usr/bin/time -l` / `ps -o rss` |
| P3 | Post-Whisper RSS | Peak RSS after one transcription, before idle unload | `ps`, repeated sampling |
| P4 | Idle-after-Whisper RSS | RSS after the idle-unload window elapses | `ps` sampling over time |
| P5 | System-prompt size | Tokens (and bytes) in the assembled system prompt per message | token counter / `wc -c` |
| P6 | Opus routing rate | % of messages classified `complex` (→ Opus) over a fixed corpus | log grep / classifier harness |
| P7 | End-to-end turn latency | Inbound message → reply sent, incl. `claude` CLI spawn | app log timestamps |
| P8 | `claude` spawn overhead | Wall time of the `claude -p` subprocess alone | wrapper timing log |
| P9 | SQLite contention | Added latency / throughput under N concurrent store ops with the RLock | load script + timing |

---

## 3. Baseline vs target

"Baseline" = pre-hardening behavior; "Target" = post-hardening expectation.
Fill the **Measured** column during execution. Targets are guidance for a
typical 2-core / 4 GB host; adjust to the actual host but keep the relative
direction.

| Metric | Baseline (pre) | Target (post) | Measured | Pass rule |
|--------|----------------|---------------|----------|-----------|
| P1 Startup | n/a | ≤ 8 s to first 200 | | within target |
| P2 Idle RSS | n/a | ≤ 300 MB (gateway, Whisper unloaded) | | within target |
| P3 Post-Whisper RSS | high (model resident, `base`) | bounded; returns toward idle after unload | | P4 < P3 |
| P4 Idle-after-Whisper RSS | stayed elevated (no unload) | ≈ P2 after idle window | | ≤ P2 + 10% |
| P5 System-prompt tokens | large, uncached every turn | same size but **cacheable** (stable prefix) | | prefix stable across turns |
| P6 Opus rate | inflated by bare-noun keywords (`api`, `query`, `database`, `plan`, `bug`, `class`, `schema`…) | materially lower on the everyday corpus | | Opus% (post) < Opus% (pre) on same corpus |
| P7 E2E latency (simple turn) | n/a | dominated by P8; gateway overhead < 200 ms | | gateway overhead within target |
| P8 `claude` spawn | timeout 600 s | timeout **180 s**; normal turns unaffected | | hung turn fails at ~180 s, not 600 s |
| P9 SQLite under load | unguarded shared conn (races) | serialized via RLock; no errors, bounded added latency | | 0 DB errors; p95 added latency acceptable |

---

## 4. Test procedures

### 4.1 P1 — Startup time
```bash
export KOVO_DIR=$(mktemp -d); mkdir -p "$KOVO_DIR/config" "$KOVO_DIR/workspace/memory" "$KOVO_DIR/data"
export KOVO_DASHBOARD_TOKEN="perf-$(openssl rand -hex 6)"
/usr/bin/time -p .venv-test/bin/python -m uvicorn src.gateway.main:app \
  --host 127.0.0.1 --port 8080 &
SP=$!
# Poll until the gateway answers, record elapsed:
t0=$(date +%s.%N)
until curl -fsS -H "Authorization: Bearer $KOVO_DASHBOARD_TOKEN" \
  http://127.0.0.1:8080/api/status >/dev/null 2>&1; do sleep 0.1; done
echo "startup=$(echo "$(date +%s.%N) - $t0" | bc)s"
```
Record P1 as median of 3 cold starts.

### 4.2 P2–P4 — Memory footprint
```bash
# Idle (no traffic, Whisper not loaded):
ps -o rss= -p $SP        # KB; P2 = value/1024 MB
```
For P3/P4: trigger one transcription (send a voice note / call the transcribe
path), sample RSS every 5 s for the idle-unload window, and record peak (P3)
and the settled value after unload (P4). On macOS, `/usr/bin/time -l <cmd>`
reports "maximum resident set size" for a bounded one-shot run.
Expected shape: P3 spikes when the faster-whisper model loads, P4 returns
toward P2 once the idle-unload fires.

### 4.3 P5 — System-prompt size & caching opportunity
Capture the assembled system prompt for a representative turn (log it or dump
the `--system-prompt` argument), then:
```bash
wc -c /tmp/system_prompt.txt          # bytes
# token estimate (≈ chars/4) or a real tokenizer if available
```
Verify the **prefix is stable** across turns (pinned memory + rules +
untrusted-content rule), which is the precondition for prompt caching. Record
size and the dynamic-tail boundary (where per-turn content begins).

### 4.4 P6 — Opus-vs-Sonnet routing rate
Drive the classifier directly over a fixed corpus (no network), counting how
many route to `complex`:
```bash
.venv-test/bin/python - <<'PY'
import asyncio
from src.router.classifier import MessageClassifier
corpus = [
  "hi", "what time is it", "remind me at 6pm", "thanks",
  "what's the status", "summarize this article",
  "what is the capital of France", "how's the weather",
  # genuinely complex:
  "debug this stack trace", "refactor the auth module",
  "design the architecture for a queue", "implement a retry algorithm",
  "investigate why the build fails", "write code for a parser",
]
mc = MessageClassifier()
async def main():
    c = {"simple":0,"medium":0,"complex":0}
    for m in corpus:
        c[(await mc.classify(m))["complexity"]] += 1
    opus = c["complex"]; total = sum(c.values())
    print(c, f"Opus rate = {opus}/{total} = {opus/total:.0%}")
asyncio.run(main())
PY
```
Pass: everyday phrases ("status", "api question" in chat, plain nouns) route
to `simple`/`medium`; only the genuinely complex set routes to `complex`.
Cross-check live traffic by counting model choices in the gateway log
(`grep -c "model.*opus"` vs `"model.*sonnet"`).

### 4.5 P7/P8 — End-to-end & spawn latency
Send N messages through the bot/gateway and read paired timestamps from the
app log (message received → reply sent) for P7; read the `claude_cli` wrapper
timing for P8. A simple load driver:
```bash
# N synthetic messages via the chat WS (token-authed), timing each round-trip.
.venv-test/bin/python scripts_perf_loadgen.py --n 20 --token "$KOVO_DASHBOARD_TOKEN"
```
(Author `scripts_perf_loadgen.py` under `/tests` or `/scripts` — it must not
live in repo root.) Report p50/p95 for P7; P8 should account for the bulk of
P7. Confirm gateway-only overhead (P7 − P8) stays small.

### 4.6 P8 timeout bound — hung claude
Simulate a hung CLI by pointing `claude` at a stub that sleeps > 180 s
(prepend a stub dir to `PATH`). Expected: `call_claude` raises
`ClaudeCLIError("claude -p timed out after 180s")` at ~180 s (not 600 s), and
the SIGTERM (143) retry is **skipped** when the host is shutting down.

### 4.7 P9 — SQLite contention under the RLock
```bash
.venv-test/bin/python - <<'PY'
import threading, time, statistics
from src.memory.structured_store import StructuredStore   # adjust ctor as needed
store = StructuredStore()  # uses temp KOVO_DIR
lat=[]
def worker():
    for _ in range(50):
        t=time.perf_counter()
        store.recent(limit=5)          # representative read through the lock
        lat.append(time.perf_counter()-t)
ts=[threading.Thread(target=worker) for _ in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
print("ops",len(lat),"p50",round(statistics.median(lat)*1000,2),"ms",
      "p95",round(sorted(lat)[int(len(lat)*0.95)]*1000,2),"ms")
PY
```
Pass: **zero** `sqlite3` "database is locked"/threading errors (the RLock
serializes access), and p95 added latency stays within budget for the
single-owner workload. Record the curve at 1/4/8/16 concurrent workers.

---

## 5. Pass/fail thresholds

| Metric | Fail if |
|--------|---------|
| P1 Startup | first 200 takes > 2× target on the chosen host |
| P2 Idle RSS | exceeds target by > 20% with Whisper unloaded |
| P4 vs P3 | RSS does not fall after the idle-unload window (unload broken) |
| P5 | system-prompt prefix changes every turn (caching impossible) |
| P6 | post-change Opus rate ≥ pre-change rate on the same corpus, OR any genuinely complex item misroutes to Sonnet |
| P8 timeout | a hung spawn is not bounded near 180 s |
| P9 | any DB threading/lock error, or p95 added latency above the agreed budget |

---

## 6. Cost-estimation method

KOVO's marginal cost per turn is dominated by Claude API usage via the CLI.

1. **Per-turn token capture:** the `claude -p --output-format json` response
   includes usage/cost fields; sum input+output tokens (and `cost_usd` when
   present) per turn from the wrapper log.
2. **Per-model split:** attribute tokens to Sonnet vs Opus using the routing
   decision (P6). Cost ≈ Σ(input_tokens × in_rate + output_tokens × out_rate)
   per model. (Opus ≈ ~5× Sonnet per the classifier comment — use current
   published rates from the claude-api reference, not memory.)
3. **System-prompt amortization:** with prompt caching, the stable system-prompt
   prefix (P5) is billed at the cache-read rate after the first turn — estimate
   savings as `(uncached_prefix_tokens − cached_prefix_tokens) × turns`.
4. **Projected monthly cost:** `avg_cost_per_turn × turns/day × 30`, reported
   separately for the pre-change Opus rate and the post-change Opus rate to
   show the routing-tightening saving.
5. **Sanity check:** compare the modeled cost against summed `cost_usd` from a
   real N-message run; they should agree within ~10%.

Report cost both as $/turn and projected $/month, and flag the delta
attributable to (a) tighter Opus routing and (b) system-prompt caching.
