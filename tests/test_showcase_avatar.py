"""Regression checks for resident avatars in showcase cards."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_showcase_payload_and_card_use_current_resident_avatar():
    backend = (ROOT / "main.py").read_text(encoding="utf-8")
    html = (ROOT / "index.html").read_text(encoding="utf-8")

    # Both the normal and favourites showcase queries must carry the current
    # users.avatar_path into the response consumed by the card renderer.
    assert backend.count("u.avatar_path AS user_avatar_path") >= 4
    assert backend.count('"user_avatar_path":') >= 2
    assert "showcase-author-avatar" in html
    assert "/public-media/" in html
