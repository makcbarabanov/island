"""Фото дня выбираются по мечтам и сохраняются в снимке публикации."""

import base64
import os

import pytest
from fastapi import HTTPException

from feed_core import decide_day
from fulfillment_core import decode_fulfillment_photo


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
DATA_URL = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")


class ExplodingCursor:
    def execute(self, *args, **kwargs):
        raise AssertionError("замок пропустил запрос к базе")

    def fetchone(self):
        raise AssertionError("замок пропустил чтение")


def test_day_photo_accepts_one_png():
    content, ext = decode_fulfillment_photo(DATA_URL)
    assert content == PNG
    assert ext == ".png"


def test_day_photo_rejects_other_payload():
    with pytest.raises(HTTPException) as err:
        decode_fulfillment_photo("data:image/gif;base64,AAAA")
    assert err.value.status_code == 422


def test_gate_still_blocks_day_photo(monkeypatch):
    monkeypatch.delenv("FEED_REAL_PUBLISH", raising=False)
    assert decide_day(ExplodingCursor(), 1, True, photo=DATA_URL) == {"ok": False, "reason": "not_launched"}


def test_posting_window_offers_per_dream_photo_slots():
    html = open(os.path.join(os.path.dirname(__file__), "..", "index.html"), encoding="utf-8").read()
    start = html.find('id="modal-feed-post"')
    modal = html[start:html.find('id="modal-archive-dream"', start)]
    assert 'id="feed-post-photos"' in modal
    assert 'id="feed-post-photo-input"' in modal
    assert 'id="feed-post-photo-camera-input"' in modal
    assert 'capture="environment"' in modal
    assert 'Поделись своим движением к мечте' in modal
    assert 'class="feed-post-question">Постим?</p>' in modal
    assert "feedPostPhotoDreams" in html
    assert "feed-post-photo-tool" in html
    assert 'data-photo-source="camera"' in html
    assert 'data-photo-source="gallery"' in html
    assert html.count("function openFeedPostPhotoPicker") == 1
    assert "feedPostPhotoDreamId = String(dreamId)" in html
    assert "feed-post-photo-pencil" not in html
    assert "font-weight: 400" in html
    assert "grid-column: 2" in html
    assert ">Заменить<" not in modal
    assert ">Удалить<" not in modal
    assert "day_photo" not in html[html.find("async function answerFeedPrompt"):html.find("async function maybeOfferDayPost")]
