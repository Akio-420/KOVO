"""
Regression tests for Phase 3 stabilization fixes (post-hardening review).
"""
import pytest


def test_subagent_tz_today_no_nameerror():
    # Was: NameError: _get_tz is not defined -> crashed sub-agent creation.
    from src.agents.sub_agent import _tz_today
    d = _tz_today()
    assert d is not None and hasattr(d, "isoformat")


def test_subagent_prompt_carries_untrusted_rule():
    # The delegation path must include the standing untrusted-content rule (C10)
    # and must NOT resume the main agent's session.
    from src.agents import sub_agent
    src = open(sub_agent.__file__, encoding="utf-8").read()
    assert "SYSTEM_RULE" in src
    assert "session_id=None" in src  # sub-agents never resume the main session


class TestStoreConcurrencyAndCTE:
    def _store(self, tmp_path):
        from src.memory.structured_store import StructuredStore
        return StructuredStore(db_path=tmp_path / "t.db")

    def test_with_cte_returns_rows(self, tmp_path):
        s = self._store(tmp_path)
        rows = s.execute("WITH x AS (SELECT 1 AS n) SELECT n FROM x")
        assert rows and rows[0]["n"] == 1

    def test_increment_stats_is_atomic_under_concurrency(self, tmp_path):
        import threading
        s = self._store(tmp_path)
        date = "2026-06-19"

        def bump():
            for _ in range(50):
                s.increment_conversation_stats(date, messages=1, model="sonnet")

        threads = [threading.Thread(target=bump) for _ in range(4)]
        for t in threads: t.start()
        for t in threads: t.join()

        row = s.execute("SELECT messages FROM conversation_stats WHERE date=?", (date,))
        assert row and row[0]["messages"] == 200  # 4 threads * 50, no lost updates

    def test_create_custom_table_locked(self, tmp_path):
        s = self._store(tmp_path)
        assert s.create_custom_table("notes", ["body TEXT"]) is True
        # table name is prefixed user_ and usable
        s.execute("INSERT INTO user_notes (body) VALUES ('hi')")
        rows = s.execute("SELECT body FROM user_notes")
        assert rows[0]["body"] == "hi"
