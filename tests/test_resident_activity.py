from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from resident_activity import (
    activity_sentence,
    can_publish_activity,
    count_active_residents,
    full_from_for,
    reaction_kind,
    residents_nominative,
    series_done_kind,
    step_mark_kind,
    with_island_activity,
)

MSK = ZoneInfo("Europe/Moscow")


def test_full_day_starts_the_next_moscow_date():
    moment = datetime(2026, 12, 2, 22, 3, tzinfo=MSK)
    assert full_from_for(moment) == date(2026, 12, 3)
    assert full_from_for(datetime(2026, 12, 3, 0, 1, tzinfo=MSK)) == date(2026, 12, 4)


def test_two_full_days_open_the_line():
    full_from = date(2026, 12, 3)
    assert can_publish_activity(date(2026, 12, 4), full_from) is False
    assert can_publish_activity(date(2026, 12, 5), full_from) is True
    assert can_publish_activity(date(2026, 12, 5), None) is False


def test_words_and_delta_sign():
    assert residents_nominative(1) == "житель"
    assert residents_nominative(2) == "жителя"
    assert residents_nominative(5) == "жителей"
    assert residents_nominative(11) == "жителей"
    assert residents_nominative(21) == "житель"
    line = activity_sentence(8, 7)
    assert line["sign"] == "+1"
    assert line["word"] == "жителей"
    assert activity_sentence(3, 3)["sign"] == "0"
    assert activity_sentence(2, 4)["sign"] == "-2"


def test_repeated_mark_and_uncheck_are_not_activity():
    assert step_mark_kind(False, False, True, None) == "step_done"
    assert step_mark_kind(True, False, True, None) is None
    assert step_mark_kind(True, False, False, None) is None
    assert step_mark_kind(False, False, None, True) == "step_waived"
    assert step_mark_kind(False, True, None, True) is None
    assert step_mark_kind(False, False, None, False) is None
    assert series_done_kind(2, True) == "step_done"
    assert series_done_kind(0, True) is None


def test_reaction_only_on_someone_elses_personal_post():
    assert reaction_kind(29, 1, "day", True) == "reaction"
    assert reaction_kind(1, 1, "day", True) is None
    assert reaction_kind(29, None, "news", True) is None
    assert reaction_kind(29, 1, "day", False) is None
    assert reaction_kind(29, 1, "achievement", True) == "reaction"


class Cursor:
    def __init__(self, full_from, counts):
        self.full_from = full_from
        self.counts = counts
        self.sql = ""
        self.params = None

    def execute(self, sql, params=None):
        self.sql = sql
        self.params = params

    def fetchone(self):
        if "resident_activity_epoch" in self.sql:
            return {"full_from": self.full_from}
        if "COUNT" in self.sql:
            return {"n": self.counts.get(self.params[0], 0)}
        return None


def test_missing_day_is_not_zero_and_excluded_user_is_filtered_by_query():
    full_from = date(2026, 12, 3)
    cur = Cursor(full_from, {})
    assert count_active_residents(cur, date(2026, 12, 2), full_from) is None
    assert count_active_residents(cur, date(2026, 12, 3), full_from) == 0
    assert "exclude_from_stat" in cur.sql


def test_snapshot_waits_and_then_sticks_to_dream_174_only():
    groups = [
        {"id": 22, "title": "Другая", "steps": []},
        {"id": 174, "title": "Соцсеть", "steps": [{"title": "Шаг"}]},
    ]
    early = Cursor(date(2026, 12, 3), {date(2026, 12, 4): 1, date(2026, 12, 3): 1})
    assert with_island_activity(early, 1, groups, date(2026, 12, 4)) is groups
    ready = Cursor(date(2026, 12, 3), {date(2026, 12, 5): 8, date(2026, 12, 4): 7})
    decorated = with_island_activity(ready, 1, groups, date(2026, 12, 5))
    assert "island_activity" not in decorated[0]
    assert decorated[1]["island_activity"]["current"] == 8
    assert decorated[1]["island_activity"]["previous"] == 7
    assert decorated[1]["steps"] == groups[1]["steps"]
    assert with_island_activity(ready, 29, groups, date(2026, 12, 5)) is groups


def test_excluded_paths_do_not_record_activity():
    main = Path("main.py").read_text(encoding="utf-8")
    diary = main.split("def _ensure_diary_journal_bucket", 1)[1].split("\ndef ", 1)[0]
    demo = main.split("def react_feed_demo", 1)[1].split("\ndef ", 1)[0]
    login = main.split("def login_user", 1)[1].split("\ndef ", 1)[0]
    assert "note_resident_activity" not in diary
    assert "note_resident_activity" not in demo
    assert "note_resident_activity" not in login
