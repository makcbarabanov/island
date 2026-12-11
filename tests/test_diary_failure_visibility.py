"""Regression checks: a database failure must never look like an empty diary."""

from pathlib import Path

import psycopg2
import pytest
from fastapi import HTTPException

import main


ROOT = Path(__file__).parents[1]


class _FailingCursor:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, *args, **kwargs):
        raise psycopg2.OperationalError("simulated diary database outage")


class _FailingConnection:
    def __init__(self):
        self.rolled_back = False

    def cursor(self, *args, **kwargs):
        return _FailingCursor()

    def rollback(self):
        self.rolled_back = True


def test_diary_database_failure_is_explicit_and_connection_is_rolled_back(monkeypatch):
    connection = _FailingConnection()
    returned = []
    monkeypatch.setattr(main, "_require_session_user", lambda request: 71)
    monkeypatch.setattr(main, "get_db_connection", lambda: connection)
    monkeypatch.setattr(main, "_return_conn", lambda conn: returned.append(conn))

    with pytest.raises(HTTPException) as exc:
        main.list_step_events(user_id=71, request=object(), limit=100)

    assert exc.value.status_code == 503
    assert "Записи сохранены" in exc.value.detail
    assert connection.rolled_back
    assert returned == [connection]


def test_external_helpers_rollback_is_non_destructive():
    sql = (ROOT / "_sql/mig_tz009_external_helpers_down.sql").read_text(encoding="utf-8")
    assert "DROP COLUMN" not in sql
    assert "SELECT 1" in sql
