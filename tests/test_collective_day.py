"""Коллективный итог дня: полнота отметок, пустой план, отказ и повтор."""

import os
from datetime import date

from feed_core import partial_day_title, publish_due_day_posts, redact_post, summarize_open_day


DAY = date(2026, 12, 2)


def step(user_id, dream_id, completed=False, waived=False):
    return {
        "user_id": user_id,
        "dream_id": dream_id,
        "completed": completed,
        "waived": waived,
    }


def test_victory_counts_waived_as_marked_but_not_done():
    summary = summarize_open_day([
        step(1, 10, completed=True),
        step(1, 10, waived=True),
        step(2, 11, waived=True),
    ])
    assert summary["mode"] == "victory"
    assert summary["title"] == "Сегодня на Острове праздник!"
    assert "общая победа" in summary["subtitle"]
    assert summary["participants_done"] == 2
    assert summary["participants_total"] == 2
    assert summary["dreams"] == 2
    assert summary["steps_done"] == 1
    assert summary["steps_total"] == 3
    assert summary["image"].endswith("feed-day-victory.png")


def test_partial_and_zero_fact_use_the_same_template():
    partial = summarize_open_day([
        step(1, 10, completed=True),
        step(2, 11, completed=False),
    ])
    assert partial["mode"] == "partial"
    assert partial["title"] == "Сегодня 1 из 2 жителей отметил свой день!"
    assert partial["participants_done"] == 1
    assert partial["participants_total"] == 2
    assert "Отличный результат" in partial["subtitle"]
    assert partial["image"].endswith("feed-day-partial.png")

    zero = summarize_open_day([step(1, 10), step(2, 11)])
    assert zero["mode"] == "partial"
    assert zero["title"] == "Сегодня 0 из 2 жителей отметили свой день!"
    assert zero["participants_done"] == 0
    assert zero["steps_done"] == 0


def test_resident_word_follows_the_number():
    assert partial_day_title(1, 1) == "Сегодня 1 из 1 жителя отметил свой день!"
    assert partial_day_title(2, 2) == "Сегодня 2 из 2 жителей отметили свой день!"
    assert partial_day_title(5, 11) == "Сегодня 5 из 11 жителей отметили свой день!"
    assert partial_day_title(21, 21) == "Сегодня 21 из 21 жителя отметил свой день!"
    assert partial_day_title(11, 22) == "Сегодня 11 из 22 жителей отметили свой день!"


def test_empty_plan_is_not_a_victory():
    assert summarize_open_day([]) is None


def test_redact_keeps_counts_and_drops_foreign_fields():
    visible = redact_post("news", {
        "slug": "island-day-2026-12-02",
        "author": "Остров",
        "kind": "Новости Острова",
        "image": "/assets/ui/feed-day-victory.png",
        "collective": {
            "mode": "victory",
            "title": "Сегодня на Острове праздник!",
            "subtitle": "",
            "participants_done": 2,
            "participants_total": 2,
            "dreams": 2,
            "steps_done": 1,
            "steps_total": 3,
            "user_ids": [1, 2],
            "dream_titles": ["секрет"],
        },
    }, set())
    assert "user_ids" not in visible["collective"]
    assert "dream_titles" not in visible["collective"]
    assert visible["collective"]["participants_done"] == 2
    assert visible["collective"]["participants_total"] == 2
    assert "residents_total" not in visible["collective"]
    assert "residents_new_24h" not in visible["collective"]


class ScriptedCursor:
    def __init__(self, replies):
        self.replies = list(replies)
        self.sql = []
        self.params = []
        self.pending = None

    def execute(self, sql, params=None):
        compact = " ".join(sql.split())
        self.sql.append(compact)
        self.params.append(params)
        if compact.startswith(("SAVEPOINT", "RELEASE", "ROLLBACK")):
            self.pending = None
            return
        if not self.replies:
            raise AssertionError(f"лишний запрос: {compact}")
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        self.pending = item

    def fetchall(self):
        return self.pending

    def fetchone(self):
        if isinstance(self.pending, list):
            return self.pending[0] if self.pending else None
        return self.pending


def _group_row():
    return {
        "dream_id": 10,
        "title": "Открытая",
        "step_title": "Шаг",
        "completed": False,
        "waived": False,
    }


def _open():
    os.environ["FEED_REAL_PUBLISH"] = "1"


def test_night_publishes_only_collective_summary():
    _open()
    cur = ScriptedCursor([
        [step(7, 10), step(8, 11, completed=True), step(8, 12)],
        None,
        {"residents_total": 120, "residents_new_24h": 2, "dreams_total": 406, "previous_dreams_total": 404},
        {"id": 5},
    ])
    result = publish_due_day_posts(cur, DAY)
    assert result == {"personal": 0, "collective": "created"}
    joined = "\n".join(cur.sql)
    assert "'day'" not in joined
    assert "is_public IS TRUE" in joined
    assert "archived" in joined
    assert any("island-day-" in sql or "payload->>'slug'" in sql for sql in cur.sql)
    assert "INTERVAL '24 hours'" in joined
    insert_index = next(i for i, sql in enumerate(cur.sql) if sql.startswith("INSERT"))
    payload = cur.params[insert_index][1].adapted
    assert payload["collective"]["residents_total"] == 120
    assert payload["collective"]["residents_new_24h"] == 2
    assert payload["collective"]["dreams_total"] == 406
    assert payload["collective"]["dreams_delta"] == 2
    assert "previous_dreams_total" not in payload["collective"]
    assert redact_post("news", payload, set())["collective"]["dreams_delta"] == 2
    assert redact_post("news", payload, set())["collective"]["residents_new_24h"] == 2


def test_repeat_does_not_create_a_second_summary():
    _open()
    cur = ScriptedCursor([
        [step(7, 10, completed=True)],
        [{"id": 5}],
    ])
    assert publish_due_day_posts(cur, DAY) == {"personal": 0, "collective": "already"}


def test_zero_plan_publishes_regular_summary():
    _open()
    cur = ScriptedCursor([[],None,
        {"residents_total":120,"residents_new_24h":0,"dreams_total":406,"previous_dreams_total":406},
        {"id":5}])
    assert publish_due_day_posts(cur, DAY) == {"personal":0,"collective":"created"}
    index=next(i for i,query in enumerate(cur.sql) if query.startswith('INSERT'))
    payload=cur.params[index][1].adapted['collective']
    assert payload['participants_done']==0 and payload['steps_total']==0


def test_stats_failure_does_not_publish_victory():
    _open()
    cur = ScriptedCursor([RuntimeError("обрыв")])
    assert publish_due_day_posts(cur, DAY) == {"personal": 0, "collective": "failed"}
    assert any(sql.startswith("ROLLBACK TO SAVEPOINT") for sql in cur.sql)
