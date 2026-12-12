"""Одно фото дня: без фото публикация прежняя, с фото файл сохраняется."""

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


def test_posting_window_offers_one_photo_slot():
    html = open(os.path.join(os.path.dirname(__file__), "..", "index.html"), encoding="utf-8").read()
    start = html.find('id="modal-feed-post"')
    modal = html[start:html.find('id="modal-archive-dream"', start)]
    assert 'id="feed-post-photo"' in modal
    assert "Добавить фото" in modal
    assert 'id="feed-post-photo-preview"' in modal
    assert 'id="feed-post-photo-remove"' in modal
    assert 'id="feed-post-photo-replace"' not in modal
    assert ">Заменить<" not in modal
    assert ">Удалить<" not in modal
    assert "multiple" not in modal[modal.find('id="feed-post-photo-input"'):modal.find('id="feed-post-photo-input"') + 180]
