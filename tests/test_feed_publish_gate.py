"""Замок C-01: без явного запуска настоящие публикации не пишутся."""

import pytest

from feed_core import decide_day, publish_achievement, publish_due_day_posts


class ExplodingCursor:
    def execute(self, *args, **kwargs):
        raise AssertionError("замок пропустил запрос к базе")

    def fetchone(self):
        raise AssertionError("замок пропустил чтение")

    def fetchall(self):
        raise AssertionError("замок пропустил чтение")


def test_gate_blocks_day_event_and_night_job(monkeypatch):
    monkeypatch.delenv("FEED_REAL_PUBLISH", raising=False)
    cur = ExplodingCursor()
    assert decide_day(cur, 1, True) == {"ok": False, "reason": "not_launched"}
    assert decide_day(cur, 1, False)["reason"] == "not_launched"
    assert publish_achievement(cur, 1, 22, 111, 111)["reason"] == "not_launched"
    assert publish_due_day_posts(cur) == {"personal": 0, "collective": "skipped"}


@pytest.mark.parametrize("flag", ["1", "true", "yes", "on"])
def test_gate_opens_only_for_explicit_flag(monkeypatch, flag):
    monkeypatch.setenv("FEED_REAL_PUBLISH", flag)
    cur = ExplodingCursor()
    with pytest.raises(AssertionError):
        decide_day(cur, 1, True)
