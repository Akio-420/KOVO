"""
Shared test setup for the hardening regression suite.

Sets a temp KOVO_DIR (so tests never touch a real install) and a fixed dashboard
token BEFORE any src module is imported, so module-level path/token resolution is
deterministic.
"""
import os
import sys
import tempfile
from pathlib import Path

# Repo root on sys.path so `import src....` works regardless of invocation dir.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_TMP = tempfile.mkdtemp(prefix="kovo-test-")
os.environ["KOVO_DIR"] = _TMP
os.environ["KOVO_DASHBOARD_TOKEN"] = "test-secret-token-ABC123"
os.environ.setdefault("KOVO_WEBHOOK_SECRET", "test-webhook-secret")

# Create the config dir the app expects.
(Path(_TMP) / "config").mkdir(parents=True, exist_ok=True)
(Path(_TMP) / "workspace" / "memory").mkdir(parents=True, exist_ok=True)
