"""Приветственный пост и видимость ленты. База не нужна."""
from pathlib import Path

from feed_core import WELCOME_AUTHOR, WELCOME_IMAGE, WELCOME_SLUG, redact_post


def test_welcome_text_is_the_approved_file():
    text = Path("data/feed_welcome_2026-12-01.txt").read_text(encoding="utf-8")
    assert text.startswith("Друзья, сегодня исторический момент!")
    assert text.rstrip().endswith("Команда «Творцы мечты».")
    assert "Тимуру Шамсутдинову" in text


def test_closed_dream_stays_out():
    assert redact_post("achievement", {"dream_id": 9, "title": "секрет"}, {3}) is None
    day = redact_post("day", {"dreams": [{"id": 9, "title": "секрет"}, {"id": 3, "title": "открытая"}]}, {3})
    assert [dream["id"] for dream in day["dreams"]] == [3]
    assert redact_post("day", {"dreams": [{"title": "без номера"}]}, {3}) is None
    news = redact_post("news", {"slug": WELCOME_SLUG, "author": WELCOME_AUTHOR, "text": "А", "image": WELCOME_IMAGE}, set())
    assert news["author"] == "Творцы мечты"
    assert "dream" not in news


def test_welcome_publisher_does_not_open_the_gate():
    source = Path("feed_core.py").read_text(encoding="utf-8")
    body = source.split("def publish_welcome", 1)[1].split("\ndef ", 1)[0]
    assert "real_publish_enabled" not in body
    assert "FEED_REAL_PUBLISH" not in body
