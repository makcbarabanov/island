"""Демонстрационная лента и фильтр колокольчика. База не нужна."""
from pathlib import Path
import json

from feed_demo import bell_keeps
from feed_demo_data import parse_scenario


def test_seed_counts():
    data = json.loads(Path("data/feed_demo_dec2026.json").read_text(encoding="utf-8"))
    kinds = {}
    for post in data["posts"]:
        kinds[post["post_type"]] = kinds.get(post["post_type"], 0) + 1
    assert kinds == {"day": 40, "event": 27, "news": 7}
    assert len(data["reactions"]) == 3
    assert data["virtual_date"] == "2026-12-30"
    days = {(post["author_key"], post["post_date"]) for post in data["posts"] if post["post_type"] == "day"}
    assert ("max", "2026-12-10") not in days
    assert ("timur", "2026-12-11") not in days
    assert not any(post["author_key"] == "svetlana" and post["post_type"] == "day" for post in data["posts"])


def test_parser_matches_seed():
    scenario = Path("/tmp/scenario.md")
    if not scenario.exists():
        return
    parsed = parse_scenario(scenario.read_text(encoding="utf-8"))
    saved = json.loads(Path("data/feed_demo_dec2026.json").read_text(encoding="utf-8"))
    assert len(parsed["posts"]) == len(saved["posts"])


def test_reactions_are_independent():
    from feed_demo_data import REACTIONS
    source = Path("feed_demo.py").read_text(encoding="utf-8")
    sql = Path("_sql/mig_feed_demo.sql").read_text(encoding="utf-8")
    assert REACTIONS["proud"] == "Горжусь"
    assert REACTIONS["believe"] == "Верю в тебя"
    assert REACTIONS["with_you"] == "Я с тобой"
    assert REACTIONS["together"] == "Мечты реальнее вместе"
    page = Path("index.html").read_text(encoding="utf-8")
    assert "Листайте вбок" not in page
    assert "feed-swipe-hint" not in page
    cards_css = Path("assets/ui/feed-cards.css").read_text(encoding="utf-8")
    assert ".feed-carousel { display: flex; gap: 8px;" in cards_css
    assert "formatShowcasePrice" in page
    assert "' млн'" in page
    assert "feed_demo_reactions_reaction_check" in sql
    assert "'together'" in sql
    assert "ON CONFLICT (run_id, post_id, viewer_id, reaction) DO NOTHING" in source
    assert "ON CONFLICT (run_id, post_id, viewer_id) DO UPDATE" not in source
    assert "DELETE FROM feed_demo_reactions" in source
    assert "feed_demo_reactions_user_post_kind" in sql
    assert "UNIQUE (run_id, post_id, viewer_id, reaction)" in sql or "feed_demo_reactions (run_id, post_id, viewer_id, reaction)" in sql


def test_bell_hides_obsolete_types():
    assert bell_keeps("like")
    assert bell_keeps("favorite")
    assert bell_keeps("proud")
    assert not bell_keeps("completion")
    assert not bell_keeps("steps_success_100")
    assert not bell_keeps("steps_missed")
    assert not bell_keeps("report_not_sent")
    assert not bell_keeps("together")
