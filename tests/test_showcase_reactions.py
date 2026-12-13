"""Regression checks for showcase views, reaction retries, and the connection pool."""

from pathlib import Path

import main


ROOT = Path(__file__).parents[1]
HTML = (ROOT / "index.html").read_text(encoding="utf-8")
SOURCE = (ROOT / "main.py").read_text(encoding="utf-8")


def test_showcase_redraw_does_not_record_the_same_view_again():
    body = HTML.split("function recordDreamView(dreamId)", 1)[1].split("function showcaseReactionCounts", 1)[0]
    assert "if (showcaseViewRecorded[key]) return;" in body
    assert "showcaseViewRecorded = {};" not in HTML.split("function loadShowcase()", 1)[1].split("var userId", 1)[0]
    assert "SHOWCASE_VIEW_LIMIT = 3" in HTML
    assert "showcaseViewActive < SHOWCASE_VIEW_LIMIT" in HTML


def test_like_and_favorite_retry_only_temporary_failures():
    body = HTML.split("function toggleShowcaseFlag(dreamId, kind)", 1)[1].split("function toggleShowcaseLike", 1)[0]
    assert "function showcaseReactionRequest(attempt)" in body
    assert "r.status === 408 || r.status === 429 || r.status >= 500" in body
    assert "attempt < 2" in body
    assert "credentials: 'same-origin'" in body


def test_like_and_favorite_are_locked_until_the_request_finishes():
    body = HTML.split("function toggleShowcaseFlag(dreamId, kind)", 1)[1].split("function toggleShowcaseLike", 1)[0]
    assert "var pendingShowcaseReactions = new Map();" in HTML
    assert "if (pendingShowcaseReactions.has(pendingKey)) return;" in body
    assert "pendingShowcaseReactions.set(pendingKey, true);" in body
    assert "pendingShowcaseReactions.delete(pendingKey);" in body
    assert ".finally(function()" in body


def test_pool_size_stays_within_the_shared_postgres_budget():
    assert main.DB_POOL_MAX == 8
    assert "maxconn=DB_POOL_MAX" in SOURCE
    assert "maxconn=30" not in SOURCE


def test_reaction_failures_are_logged_without_secrets():
    assert "def _log_db_failure" in SOURCE
    for action in ("dream view", "dream like add", "dream like remove", "dream favorite add", "dream favorite remove"):
        assert action in SOURCE
    assert "password" in SOURCE.split("def _log_db_failure", 1)[1].split("def _get_pooled_connection", 1)[0]


def test_log_helper_hides_secret_text(monkeypatch):
    recorded = []
    monkeypatch.setattr(main.app_logger, "error", lambda *args: recorded.append(args))
    main._log_db_failure("dream like add", RuntimeError("password=hidden"), dream_id=589, user_id=1)
    assert recorded
    assert "hidden" not in str(recorded[0])
    assert recorded[0][4] == "RuntimeError"
